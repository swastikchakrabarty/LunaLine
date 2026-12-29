"""Service orchestrating Phase 2 simulated calls across PostgreSQL, LangGraph, and MongoDB."""

from __future__ import annotations

from collections.abc import Generator
from contextlib import contextmanager
from datetime import UTC, datetime
from typing import Any
from zoneinfo import ZoneInfo

from langsmith.run_helpers import get_tracing_context
from sqlalchemy.orm import Session

from lunaline.agents.calling_agent import build_dtmf_prompt
from lunaline.agents.graph import build_full_phase3_graph
from lunaline.config import Settings
from lunaline.contracts.domain import (
    BookingNotFoundError,
    BookingStatus,
    CallOutcome,
    CallResponseOut,
    CallSessionNotFoundError,
    CallStage,
    CallStateSnapshotResponse,
    CallTurnInputRequest,
    CallTurnOut,
    CallTurnResponse,
    CustomerNotFoundError,
    CustomerOptedOutError,
    EndToEndScenarioRequest,
    InvalidCallStateError,
    MongoSyncStatus,
    PersistenceStatus,
    ScenarioRunResponse,
    StartCallRequest,
)
from lunaline.contracts.graph_state import (
    AgentTraceEvent,
    CallerIntent,
    CallGraphState,
    ExtractedBookingParams,
    GraphRoute,
)
from lunaline.llm.base import DetailExtractorProtocol
from lunaline.models.postgres import Booking, CallResponse, CallTurnRecord, Customer, Technician
from lunaline.observability.tracing import (
    get_active_trace_recorder,
    langsmith_session_context,
    llm_provider_mode,
    trace_span,
)
from lunaline.rag.generator import FaqAnswerGeneratorProtocol, build_faq_components
from lunaline.repositories.mongo_repo import (
    AgentLogDoc,
    ExtractedPayloadDoc,
    MongoRepository,
    TranscriptTurnDoc,
)
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService
from lunaline.services.compatibility import check_service_mismatch
from lunaline.services.scheduler_service import SchedulerService
from lunaline.telephony.base import OutboundTurn, TelephonyProvider

_TERMINAL_STAGES = frozenset(
    {CallStage.ENDED.value, CallStage.COMPLETED.value, CallStage.ESCALATED.value}
)


def _intent_from_str(value: str) -> CallerIntent:
    try:
        return CallerIntent(value)
    except ValueError:
        return CallerIntent.UNKNOWN


def _build_persistence_status(call_resp: CallResponse) -> PersistenceStatus:
    sync_status = MongoSyncStatus(call_resp.mongo_sync_status)
    return PersistenceStatus(
        postgres_saved=True,
        mongo_synced=(sync_status == MongoSyncStatus.SYNCED),
        mongo_sync_status=sync_status,
        mongo_error=call_resp.mongo_sync_error,
    )


def _to_turn_response(
    call_resp: CallResponse,
    booking: Booking,
    customer: Customer,
    *,
    assistant_message: str,
    should_hangup: bool,
    next_route: str,
    idempotent_replay: bool = False,
    telephony_payload: dict[str, Any] | None = None,
) -> CallTurnResponse:
    persistence = _build_persistence_status(call_resp)
    return CallTurnResponse(
        status="ok" if persistence.mongo_synced else "degraded",
        idempotent_replay=idempotent_replay,
        assistant_message=assistant_message,
        should_hangup=should_hangup,
        next_route=next_route,
        booking_status=BookingStatus(booking.status),
        customer_do_not_call=customer.do_not_call,
        call_response=CallResponseOut.model_validate(call_resp),
        persistence=persistence,
        telephony_payload=telephony_payload,
    )


class CallSimulationService:
    """Coordinates Calling -> Detail simulation with authoritative PostgreSQL persistence."""

    def __init__(
        self,
        *,
        settings: Settings,
        telephony: TelephonyProvider,
        extractor: DetailExtractorProtocol,
        mongo_repo: MongoRepository | None = None,
        faq_generator: FaqAnswerGeneratorProtocol | None = None,
        langsmith_client: Any = None,
    ) -> None:
        self._settings = settings
        self._telephony = telephony
        self._extractor = extractor
        self._mongo_repo = mongo_repo
        self._faq_generator = faq_generator or build_faq_components(settings)[1]
        self._langsmith_client = langsmith_client

    @contextmanager
    def _maybe_trace_session(
        self,
        *,
        tags: list[str] | None = None,
        metadata: dict[str, Any] | None = None,
    ) -> Generator[None, None, None]:
        """Preserve an active caller trace/recorder context or open a new session context."""
        ctx = get_tracing_context()
        if get_active_trace_recorder() is not None or ctx.get("enabled") or ctx.get("client") is not None:
            yield
            return
        with langsmith_session_context(
            client=self._langsmith_client,
            project_name=self._settings.langsmith_project,
            tags=tags,
            metadata=metadata,
        ):
            yield

    def _sync_turn_to_mongo(
        self,
        session: Session,
        *,
        call_id: str,
        turn_ids: list[int],
        transcripts: list[TranscriptTurnDoc],
        extracted_docs: list[ExtractedPayloadDoc],
        agent_logs: list[AgentLogDoc],
    ) -> tuple[bool, str | None]:
        """Persist transcript, extracted JSON, and logs to MongoDB; record failure in PG."""
        with trace_span(
            "lunaline.mongo_sync",
            run_type="tool",
            inputs={"call_id": call_id, "turn_count": len(turn_ids)},
            metadata={"mongo_configured": self._mongo_repo is not None},
        ) as span:
            if self._mongo_repo is None:
                err = "MongoRepository not configured"
                span.error_override = err
                span.outputs = {"mongo_synced": False, "error": err}
                self._record_mongo_sync_state(session, call_id=call_id, turn_ids=turn_ids, ok=False, error=err)
                return False, err

            try:
                for item in transcripts:
                    self._mongo_repo.append_transcript_turn(item)
                for ext_doc in extracted_docs:
                    self._mongo_repo.save_extracted_payload(ext_doc)
                for log in agent_logs:
                    self._mongo_repo.append_agent_log(log)
                self._record_mongo_sync_state(session, call_id=call_id, turn_ids=turn_ids, ok=True, error=None)
                span.outputs = {"mongo_synced": True}
                return True, None
            except Exception as exc:
                err = f"{type(exc).__name__}: {exc}"
                span.error_override = err
                span.outputs = {"mongo_synced": False, "error": err}
                self._record_mongo_sync_state(session, call_id=call_id, turn_ids=turn_ids, ok=False, error=err)
                return False, err

    @staticmethod
    def _record_mongo_sync_state(
        session: Session,
        *,
        call_id: str,
        turn_ids: list[int],
        ok: bool,
        error: str | None,
    ) -> None:
        with session.begin():
            call_resp = PostgresRepository.get_call_response(session, call_id=call_id, for_update=True)
            if call_resp is None:
                return
            call_resp.mongo_sync_status = (
                MongoSyncStatus.SYNCED.value if ok else MongoSyncStatus.FAILED.value
            )
            call_resp.mongo_sync_error = None if ok else (error[:1000] if error else "mongo_sync_failed")
            if ok and turn_ids:
                turns = PostgresRepository.get_call_turns(session, call_id=call_id)
                for turn in turns:
                    if turn.id in turn_ids:
                        turn.mongo_synced = True
            session.flush()

    def start_call(
        self,
        session: Session,
        payload: StartCallRequest,
    ) -> tuple[CallTurnResponse, bool]:
        """Start a simulated call attempt idempotently; returns (response, is_new)."""
        call_id = f"call-{payload.call_attempt_id}"
        transcripts_to_sync: list[TranscriptTurnDoc] = []
        logs_to_sync: list[AgentLogDoc] = []
        turn_ids: list[int] = []

        with session.begin():
            existing = PostgresRepository.get_call_response(
                session,
                call_attempt_id=payload.call_attempt_id,
                for_update=True,
            )
            if existing is not None:
                turns = PostgresRepository.get_call_turns(session, call_id=existing.call_id)
                started_no_answer = bool(turns and turns[0].input_type == "no_answer")
                if (
                    existing.booking_id != payload.booking_id
                    or (payload.customer_id is not None and existing.customer_id != payload.customer_id)
                    or existing.run_id != payload.run_id
                    or started_no_answer != payload.simulate_no_answer
                ):
                    raise InvalidCallStateError(
                        f"Idempotency conflict: call_attempt_id '{payload.call_attempt_id}' "
                        "is already bound to a different call request"
                    )
                booking = PostgresRepository.get_booking_by_id(session, existing.booking_id)
                customer = PostgresRepository.get_customer_by_id(session, existing.customer_id)
                last_msg = (
                    turns[-1].response_text or turns[-1].raw_input
                    if turns
                    else build_dtmf_prompt(existing.language)
                )
                assert booking is not None and customer is not None
                return (
                    _to_turn_response(
                        existing,
                        booking,
                        customer,
                        assistant_message=last_msg,
                        should_hangup=existing.current_stage in _TERMINAL_STAGES,
                        next_route=turns[-1].route if turns else GraphRoute.CALLING_AGENT.value,
                        idempotent_replay=True,
                    ),
                    False,
                )

            booking = PostgresRepository.get_booking_by_id(
                session, payload.booking_id, for_update=True
            )
            if booking is None:
                raise BookingNotFoundError(f"Booking {payload.booking_id} does not exist")

            customer_id = payload.customer_id or booking.customer_id
            customer = PostgresRepository.get_customer_by_id(session, customer_id, for_update=True)
            if customer is None or customer.id != booking.customer_id:
                raise CustomerNotFoundError(
                    f"Customer {customer_id} does not match booking {booking.id}"
                )

            if booking.status == BookingStatus.CANCELLED.value:
                raise InvalidCallStateError(
                    f"Cannot start automated call for cancelled booking {booking.booking_ref}"
                )

            if customer.do_not_call:
                raise CustomerOptedOutError(
                    f"Customer {customer.customer_ref} ({customer.name}, booking {booking.booking_ref}) "
                    "opted out (do_not_call=true); automated call blocked"
                )

            language = payload.language.value if payload.language else customer.preferred_language
            prompt_text = build_dtmf_prompt(language)

            if payload.simulate_no_answer:
                stage = CallStage.ENDED.value
                outcome = CallOutcome.NO_ANSWER.value
                route = GraphRoute.HUMAN_ESCALATION.value
                reply = "No answer recorded; handing off for decision follow-up without confirming."
                handoff = True
                handoff_reason = "no_answer_follow_up"
                should_hangup = True
                input_type = "no_answer"
                raw_input = "[no_answer]"
                speaker = "system"
                telephony_payload = None
                self._telephony.end_call(call_id, reason="no_answer")
            else:
                stage = CallStage.AWAITING_DTMF.value
                outcome = CallOutcome.IN_PROGRESS.value
                route = GraphRoute.CALLING_AGENT.value
                reply = prompt_text
                handoff = False
                handoff_reason = None
                should_hangup = False
                input_type = "prompt"
                raw_input = prompt_text
                speaker = "assistant"
                telephony_payload = self._telephony.format_outbound(
                    OutboundTurn(call_id=call_id, message=prompt_text, should_hangup=False)
                )

            call_resp = CallResponse(
                call_id=call_id,
                run_id=payload.run_id,
                call_attempt_id=payload.call_attempt_id,
                booking_id=booking.id,
                customer_id=customer.id,
                provider=self._telephony.provider_name,
                language=language,
                current_stage=stage,
                outcome=outcome,
                intent=CallerIntent.UNKNOWN.value,
                missing_fields=["appliance_issue", "address_landmark", "preferred_time"],
                uncertain_fields=[],
                requires_human_handoff=handoff,
                handoff_reason=handoff_reason,
                mongo_sync_status=MongoSyncStatus.PENDING.value,
                last_turn_index=0,
            )
            session.add(call_resp)
            session.flush()

            turn_rec = CallTurnRecord(
                call_response_id=call_resp.id,
                call_id=call_id,
                turn_index=0,
                idempotency_key=f"start:{payload.call_attempt_id}",
                speaker=speaker,
                input_type=input_type,
                raw_input=raw_input,
                response_text=reply,
                route=route,
                extracted_json=None,
                mongo_synced=False,
            )
            session.add(turn_rec)
            session.flush()
            turn_ids = [turn_rec.id]

            if payload.simulate_no_answer:
                SchedulerService.record_decision_in_tx(
                    session,
                    decision_type="no_answer_retained",
                    rule_code="RULE_NO_ANSWER_PRESERVE",
                    reason="No answer on automated call; visit kept pending and queued for human follow-up.",
                    run_id=payload.run_id,
                    call_id=call_id,
                    booking_id=booking.id,
                    technician_id=booking.technician_id,
                    previous_status=booking.status,
                    new_status=booking.status,
                    idempotency_key=f"call:{call_id}:turn:0",
                )
                SchedulerService.create_or_get_handoff_in_tx(
                    session,
                    reason_code="no_answer_follow_up",
                    reason_detail="No answer on automated confirmation call; requires follow-up without confirming.",
                    call_id=call_id,
                    run_id=payload.run_id,
                    booking_id=booking.id,
                    customer_id=customer.id,
                    context_json={"booking_ref": booking.booking_ref},
                )

            transcripts_to_sync.append(
                TranscriptTurnDoc(
                    call_id=call_id,
                    turn_index=0,
                    speaker=speaker,  # type: ignore[arg-type]
                    text=reply,
                    provider=self._telephony.provider_name,
                    metadata={"run_id": payload.run_id, "call_attempt_id": payload.call_attempt_id},
                )
            )
            logs_to_sync.append(
                AgentLogDoc(
                    call_id=call_id,
                    event_key=f"{call_id}:turn:0:calling_agent:{'no_answer' if payload.simulate_no_answer else 'call_started'}:0",
                    node="calling_agent",
                    level="INFO",
                    event="call_started" if not payload.simulate_no_answer else "no_answer",
                    details={
                        "run_id": payload.run_id,
                        "call_attempt_id": payload.call_attempt_id,
                        "language": language,
                        "stage": stage,
                    },
                    booking_id=booking.id,
                )
            )

        with self._maybe_trace_session(
            tags=[f"provider:{llm_provider_mode(self._extractor.provider_name)}", "operation:call_start"],
            metadata={
                "call_id": call_id,
                "run_id": payload.run_id,
                "call_attempt_id": payload.call_attempt_id,
                "booking_id": payload.booking_id,
                "llm_provider_mode": llm_provider_mode(self._extractor.provider_name),
                "synthetic_demo": True,
            },
        ), trace_span(
            "lunaline.call_start",
            run_type="chain",
            inputs={
                "call_id": call_id,
                "booking_id": payload.booking_id,
                "simulate_no_answer": payload.simulate_no_answer,
            },
            metadata={
                "run_id": payload.run_id,
                "call_attempt_id": payload.call_attempt_id,
                "llm_provider_mode": llm_provider_mode(self._extractor.provider_name),
            },
        ) as span:
            self._sync_turn_to_mongo(
                session,
                call_id=call_id,
                turn_ids=turn_ids,
                transcripts=transcripts_to_sync,
                extracted_docs=[],
                agent_logs=logs_to_sync,
            )

            with session.begin():
                refreshed = PostgresRepository.get_call_response(session, call_id=call_id)
                assert refreshed is not None
                booking = PostgresRepository.get_booking_by_id(session, refreshed.booking_id)  # type: ignore[assignment]
                customer = PostgresRepository.get_customer_by_id(session, refreshed.customer_id)  # type: ignore[assignment]
                resp = _to_turn_response(
                    refreshed,
                    booking,  # type: ignore[arg-type]
                    customer,  # type: ignore[arg-type]
                    assistant_message=reply,
                    should_hangup=should_hangup,
                    next_route=route,
                    idempotent_replay=False,
                    telephony_payload=telephony_payload,
                )
            span.outputs = {
                "call_id": call_id,
                "booking_status": resp.booking_status.value,
                "outcome": resp.call_response.outcome,
                "next_route": resp.next_route,
                "mongo_synced": resp.persistence.mongo_synced,
            }
            return resp, True

    def submit_turn(
        self,
        session: Session,
        call_id: str,
        payload: CallTurnInputRequest,
    ) -> CallTurnResponse:
        """Process one caller keypad/text turn through Calling -> Detail graph."""
        transcripts_to_sync: list[TranscriptTurnDoc] = []
        logs_to_sync: list[AgentLogDoc] = []
        extracted_doc: ExtractedPayloadDoc | None = None
        turn_ids: list[int] = []
        reply = ""
        should_hangup = False
        next_route = GraphRoute.END.value
        telephony_payload: dict[str, Any] | None = None

        with session.begin():
            call_resp = PostgresRepository.get_call_response(
                session, call_id=call_id, for_update=True
            )
            if call_resp is None:
                raise CallSessionNotFoundError(f"Call session '{call_id}' not found")

            booking = PostgresRepository.get_booking_by_id(
                session, call_resp.booking_id, for_update=True
            )
            customer = PostgresRepository.get_customer_by_id(
                session, call_resp.customer_id, for_update=True
            )
            assert booking is not None and customer is not None

            raw_text = (
                payload.dtmf_key
                if payload.input_type == "dtmf" and payload.dtmf_key
                else (payload.text or "[no_answer]")
            )

            if payload.idempotency_key:
                prior_turn = PostgresRepository.get_call_turn_by_idempotency(
                    session,
                    call_id=call_id,
                    idempotency_key=payload.idempotency_key,
                )
                if prior_turn is not None:
                    if prior_turn.input_type != payload.input_type or prior_turn.raw_input != raw_text:
                        raise InvalidCallStateError(
                            f"Idempotency conflict: key '{payload.idempotency_key}' "
                            "reused with different turn input payload"
                        )
                    return _to_turn_response(
                        call_resp,
                        booking,
                        customer,
                        assistant_message=prior_turn.response_text or "",
                        should_hangup=call_resp.current_stage in _TERMINAL_STAGES,
                        next_route=prior_turn.route,
                        idempotent_replay=True,
                    )

            if call_resp.current_stage in _TERMINAL_STAGES:
                raise InvalidCallStateError(
                    f"Call '{call_id}' already ended in stage '{call_resp.current_stage}' "
                    f"(outcome='{call_resp.outcome}')"
                )

            next_turn_idx = call_resp.last_turn_index + 1

            if payload.input_type != "no_answer":
                self._telephony.normalize_inbound(
                    {
                        "call_id": call_id,
                        "caller_phone": customer.phone,
                        "utterance": raw_text,
                        "turn_index": next_turn_idx,
                    }
                )

            prior_turns = PostgresRepository.get_call_turns(session, call_id=call_id)
            detail_clarifications = sum(
                1
                for t in prior_turns
                if t.route == GraphRoute.CLARIFY.value
                and t.extracted_json is not None
                and t.extracted_json.get("intent") in (CallerIntent.CONFIRM.value, CallerIntent.RESCHEDULE_BOOKING.value)
            )

            state: CallGraphState = {
                "call_id": call_id,
                "run_id": call_resp.run_id,
                "call_attempt_id": call_resp.call_attempt_id,
                "booking_id": booking.id,
                "customer_id": customer.id,
                "caller_phone": customer.phone,
                "provider": self._telephony.provider_name,
                "language": call_resp.language,
                "current_stage": call_resp.current_stage,
                "prior_stage": None,
                "prior_intent": None,
                "outcome": call_resp.outcome,
                "messages": [],
                "intent": _intent_from_str(call_resp.intent),
                "next_route": GraphRoute.ROUTER,
                "turn_count": call_resp.last_turn_index,
                "retry_count": call_resp.retry_count,
                "detail_clarification_count": detail_clarifications,
                "dtmf_key": call_resp.dtmf_key,
                "latest_input": raw_text,
                "latest_input_type": payload.input_type,
                "assistant_reply": None,
                "should_hangup": False,
                "extracted": ExtractedBookingParams(
                    customer_name=customer.name,
                    customer_phone=customer.phone,
                    booking_ref=booking.booking_ref,
                    appliance_issue=call_resp.appliance_issue,
                    address_landmark=call_resp.address_landmark,
                    preferred_slot_text=call_resp.preferred_slot_text,
                    preferred_window_start=call_resp.preferred_window_start,
                    preferred_window_end=call_resp.preferred_window_end,
                    is_time_uncertain=call_resp.is_time_uncertain,
                ),
                "urgency": call_resp.urgency,
                "missing_fields": list(call_resp.missing_fields or []),
                "uncertain_fields": list(call_resp.uncertain_fields or []),
                "faq_question": call_resp.faq_question,
                "faq_abstained": False,
                "faq_abstain_reason": None,
                "opt_out": call_resp.opt_out_recorded,
                "changed_mind": False,
                "rag_citations": [],
                "rag_confidence": 0.0,
                "booking_ref": booking.booking_ref,
                "conflict_detected": False,
                "requires_human_intervention": call_resp.requires_human_handoff,
                "escalation_reason": call_resp.handoff_reason,
                "decision_rule_code": None,
                "decision_type": None,
                "decision_reason": None,
                "error_message": None,
                "trace": [],
            }

            biz_tz = ZoneInfo(self._settings.business_timezone)
            graph = build_full_phase3_graph(
                extractor=self._extractor,
                faq_generator=self._faq_generator,
                max_dtmf_retries=self._settings.max_dtmf_retries,
                max_clarifications=self._settings.max_detail_clarifications,
                business_timezone=self._settings.business_timezone,
                reference_date=booking.start_time.astimezone(biz_tz).date(),
            )
            provider_mode = llm_provider_mode(self._extractor.provider_name)
            with self._maybe_trace_session(
                tags=[f"provider:{provider_mode}", "operation:call_turn"],
                metadata={
                    "call_id": call_id,
                    "run_id": call_resp.run_id,
                    "call_attempt_id": call_resp.call_attempt_id,
                    "booking_id": booking.id,
                    "booking_ref": booking.booking_ref,
                    "llm_provider_mode": provider_mode,
                    "business_timezone": self._settings.business_timezone,
                    "synthetic_demo": True,
                },
            ), trace_span(
                "lunaline.call_turn",
                run_type="chain",
                inputs={
                    "call_id": call_id,
                    "turn_index": next_turn_idx,
                    "input_type": payload.input_type,
                    "raw_input": raw_text,
                    "current_stage": call_resp.current_stage,
                },
                metadata={
                    "run_id": call_resp.run_id,
                    "call_attempt_id": call_resp.call_attempt_id,
                    "booking_ref": booking.booking_ref,
                    "llm_provider_mode": provider_mode,
                },
            ) as turn_span:
                result_state: CallGraphState = graph.invoke(
                    state,
                    config={
                        "run_name": "lunaline.langgraph",
                        "tags": [f"provider:{provider_mode}"],
                        "metadata": {
                            "call_id": call_id,
                            "run_id": call_resp.run_id,
                            "turn_index": next_turn_idx,
                            "llm_provider_mode": provider_mode,
                        },
                    },
                )

                new_intent = result_state["intent"]
                reply = result_state.get("assistant_reply") or ""
                should_hangup = bool(result_state.get("should_hangup", False))
                next_route = result_state["next_route"].value
                extracted: ExtractedBookingParams = result_state["extracted"]
                prev_booking_status = booking.status

                with trace_span(
                    "lunaline.scheduler_persistence",
                    run_type="tool",
                    inputs={
                        "booking_id": booking.id,
                        "booking_ref": booking.booking_ref,
                        "intent": new_intent.value,
                        "outcome": result_state["outcome"],
                    },
                    metadata={
                        "decision_rule_code": result_state.get("decision_rule_code"),
                        "requires_human_intervention": bool(
                            result_state.get("requires_human_intervention", False)
                        ),
                    },
                ) as sched_span:
                    # Apply authoritative PostgreSQL transitions atomically
                    if result_state.get("opt_out"):
                        PostgresRepository.mark_customer_do_not_call(
                            session,
                            customer.id,
                            reason=f"Caller opted out during call {call_id}",
                        )
                        if booking.status == BookingStatus.CONFIRMED.value:
                            BookingService.revert_to_pending_in_tx(
                                session,
                                booking.id,
                                reason=f"Reverted confirmation on opt-out ({call_id})",
                            )
                    elif new_intent == CallerIntent.CANCEL_BOOKING:
                        BookingService.cancel_booking_in_tx(
                            session,
                            booking.id,
                            reason=f"Cancelled by caller in {call_id}",
                        )
                    elif new_intent == CallerIntent.CHANGED_MIND or result_state.get("changed_mind"):
                        BookingService.revert_to_pending_in_tx(
                            session,
                            booking.id,
                            reason=f"Caller changed mind ({call_id}); cleared confirmation",
                        )
                    elif result_state.get("escalation_reason") in {
                        "malformed_model_output",
                        "model_timeout",
                        "model_unavailable",
                    }:
                        if booking.status == BookingStatus.CONFIRMED.value:
                            BookingService.revert_to_pending_in_tx(
                                session,
                                booking.id,
                                reason=(
                                    f"Reverted tentative confirmation after model failure "
                                    f"({result_state.get('escalation_reason')}) in {call_id}"
                                ),
                            )
                    elif (
                        new_intent == CallerIntent.CONFIRM
                        and not result_state.get("requires_human_intervention")
                        and booking.status == BookingStatus.PENDING.value
                    ):
                        BookingService.confirm_booking_in_tx(session, booking.id)

                    if result_state.get("decision_rule_code"):
                        SchedulerService.record_decision_in_tx(
                            session,
                            decision_type=result_state.get("decision_type") or "call_outcome",
                            rule_code=str(result_state["decision_rule_code"]),
                            reason=result_state.get("decision_reason") or "Decision Agent recorded outcome.",
                            run_id=call_resp.run_id,
                            call_id=call_id,
                            booking_id=booking.id,
                            technician_id=booking.technician_id,
                            previous_status=prev_booking_status,
                            new_status=booking.status,
                            new_start_time=extracted.preferred_window_start or booking.start_time,
                            new_end_time=extracted.preferred_window_end or booking.end_time,
                            idempotency_key=f"call:{call_id}:turn:{next_turn_idx}",
                        )

                    handoff_ref: str | None = None
                    if result_state.get("requires_human_intervention"):
                        hnd = SchedulerService.create_or_get_handoff_in_tx(
                            session,
                            reason_code=result_state.get("escalation_reason") or "human_handoff",
                            reason_detail=result_state.get("decision_reason") or reply,
                            call_id=call_id,
                            run_id=call_resp.run_id,
                            booking_id=booking.id,
                            customer_id=customer.id,
                            context_json={
                                "intent": new_intent.value,
                                "appliance_issue": extracted.appliance_issue,
                                "address_landmark": extracted.address_landmark,
                                "preferred_slot_text": extracted.preferred_slot_text,
                                "faq_question": result_state.get("faq_question"),
                                "missing_fields": list(result_state.get("missing_fields", [])),
                                "uncertain_fields": list(result_state.get("uncertain_fields", [])),
                            },
                        )
                        handoff_ref = hnd.handoff_ref

                    tech_row = session.get(Technician, booking.technician_id)
                    mismatch_info = check_service_mismatch(
                        booking_service_type=booking.service_type,
                        technician_specialty=tech_row.specialty if tech_row else None,
                        extracted_issue=extracted.appliance_issue,
                    )
                    mismatch_flagged = bool(
                        mismatch_info["mismatch"]
                        and new_intent not in (CallerIntent.CANCEL_BOOKING, CallerIntent.OPT_OUT)
                        and not result_state.get("opt_out")
                    )
                    if mismatch_flagged and not result_state.get("requires_human_intervention"):
                        mismatch_hnd = SchedulerService.create_or_get_handoff_in_tx(
                            session,
                            reason_code="service_classification_mismatch",
                            reason_detail=str(mismatch_info["detail"]),
                            call_id=call_id,
                            run_id=call_resp.run_id,
                            booking_id=booking.id,
                            customer_id=customer.id,
                            context_json={
                                "booking_ref": booking.booking_ref,
                                "original_service_type": booking.service_type,
                                "technician_specialty": tech_row.specialty if tech_row else None,
                                "extracted_appliance_issue": extracted.appliance_issue,
                                "original_service_category": mismatch_info["original_service_category"],
                                "extracted_issue_category": mismatch_info["extracted_issue_category"],
                            },
                        )
                        handoff_ref = mismatch_hnd.handoff_ref

                    sched_span.outputs = {
                        "previous_status": prev_booking_status,
                        "booking_status": booking.status,
                        "decision_rule_code": result_state.get("decision_rule_code"),
                        "decision_reason": result_state.get("decision_reason"),
                        "handoff_ref": handoff_ref,
                    }

                turn_span.outputs = {
                    "current_stage": result_state["current_stage"],
                    "outcome": result_state["outcome"],
                    "next_route": next_route,
                    "booking_status": booking.status,
                    "decision_rule_code": result_state.get("decision_rule_code"),
                    "retriever_source_ids": [c.doc_id for c in result_state.get("rag_citations", [])],
                    "requires_human_handoff": bool(
                        result_state.get("requires_human_intervention", False) or mismatch_flagged
                    ),
                    "handoff_reason": result_state.get("escalation_reason")
                    or ("service_classification_mismatch" if mismatch_flagged else None),
                    "error_message": result_state.get("error_message"),
                }

            call_resp.language = result_state.get("language", call_resp.language)
            call_resp.current_stage = result_state["current_stage"]
            call_resp.outcome = result_state["outcome"]
            call_resp.dtmf_key = result_state.get("dtmf_key")
            call_resp.retry_count = result_state.get("retry_count", call_resp.retry_count)
            call_resp.intent = new_intent.value
            call_resp.appliance_issue = extracted.appliance_issue
            call_resp.address_landmark = extracted.address_landmark
            call_resp.preferred_slot_text = extracted.preferred_slot_text
            call_resp.preferred_window_start = extracted.preferred_window_start
            call_resp.preferred_window_end = extracted.preferred_window_end
            call_resp.is_time_uncertain = extracted.is_time_uncertain
            call_resp.urgency = result_state.get("urgency", "normal")
            call_resp.missing_fields = list(result_state.get("missing_fields", []))
            call_resp.uncertain_fields = list(result_state.get("uncertain_fields", []))
            call_resp.faq_question = result_state.get("faq_question")
            call_resp.requires_human_handoff = bool(
                result_state.get("requires_human_intervention", False) or mismatch_flagged
            )
            call_resp.handoff_reason = result_state.get("escalation_reason") or (
                "service_classification_mismatch" if mismatch_flagged else None
            )
            call_resp.opt_out_recorded = bool(result_state.get("opt_out", False))
            call_resp.last_turn_index = next_turn_idx
            call_resp.mongo_sync_status = MongoSyncStatus.PENDING.value

            extracted_snapshot = {
                "intent": new_intent.value,
                "language": call_resp.language,
                "urgency": call_resp.urgency,
                "original_service_type": booking.service_type,
                "technician_specialty": tech_row.specialty if tech_row else None,
                "appliance_issue": call_resp.appliance_issue,
                "service_classification_mismatch": mismatch_flagged,
                "mismatch_detail": mismatch_info["detail"],
                "address_landmark": call_resp.address_landmark,
                "preferred_slot_text": call_resp.preferred_slot_text,
                "preferred_window_start": (
                    call_resp.preferred_window_start.isoformat()
                    if call_resp.preferred_window_start
                    else None
                ),
                "preferred_window_end": (
                    call_resp.preferred_window_end.isoformat()
                    if call_resp.preferred_window_end
                    else None
                ),
                "is_time_uncertain": call_resp.is_time_uncertain,
                "missing_fields": call_resp.missing_fields,
                "uncertain_fields": call_resp.uncertain_fields,
                "opt_out": call_resp.opt_out_recorded,
                "faq_question": call_resp.faq_question,
                "rag_citations": [c.model_dump(mode="json") for c in result_state.get("rag_citations", [])],
                "human_handoff_reason": call_resp.handoff_reason,
                "decision_rule_code": result_state.get("decision_rule_code"),
                "decision_reason": result_state.get("decision_reason"),
            }

            turn_rec = CallTurnRecord(
                call_response_id=call_resp.id,
                call_id=call_id,
                turn_index=next_turn_idx,
                idempotency_key=payload.idempotency_key,
                speaker="caller",
                input_type=payload.input_type,
                raw_input=raw_text,
                response_text=reply,
                route=next_route,
                extracted_json=extracted_snapshot,
                mongo_synced=False,
            )
            session.add(turn_rec)
            session.flush()
            turn_ids = [turn_rec.id]

            telephony_payload = self._telephony.format_outbound(
                OutboundTurn(
                    call_id=call_id,
                    message=reply,
                    should_hangup=should_hangup,
                )
            )
            if should_hangup:
                self._telephony.end_call(call_id, reason=call_resp.outcome)

            transcripts_to_sync = [
                TranscriptTurnDoc(
                    call_id=call_id,
                    turn_index=(next_turn_idx * 2) - 1,
                    speaker="caller",
                    text=raw_text,
                    provider=self._telephony.provider_name,
                    metadata={"input_type": payload.input_type},
                ),
                TranscriptTurnDoc(
                    call_id=call_id,
                    turn_index=next_turn_idx * 2,
                    speaker="assistant",
                    text=reply,
                    provider=self._telephony.provider_name,
                    metadata={"route": next_route, "outcome": call_resp.outcome},
                ),
            ]
            extracted_doc = ExtractedPayloadDoc(
                call_id=call_id,
                turn_index=next_turn_idx,
                schema_version="v1",
                intent=new_intent.value,
                payload=extracted_snapshot,
                booking_id=booking.id,
            )
            trace_events: list[AgentTraceEvent] = result_state.get("trace", [])
            logs_to_sync = [
                AgentLogDoc(
                    call_id=call_id,
                    event_key=f"{call_id}:turn:{next_turn_idx}:idx:{idx}:{ev.node}:{ev.status}",
                    node=ev.node,
                    level="WARNING" if call_resp.requires_human_handoff else "INFO",
                    event=ev.status,
                    details={"route": ev.route.value, "detail": ev.detail},
                    booking_id=booking.id,
                )
                for idx, ev in enumerate(trace_events)
            ]

        with self._maybe_trace_session(
            tags=[f"provider:{llm_provider_mode(self._extractor.provider_name)}", "operation:mongo_sync"],
            metadata={"call_id": call_id, "run_id": call_resp.run_id, "synthetic_demo": True},
        ):
            self._sync_turn_to_mongo(
                session,
                call_id=call_id,
                turn_ids=turn_ids,
                transcripts=transcripts_to_sync,
                extracted_docs=[extracted_doc],
                agent_logs=logs_to_sync,
            )

        with session.begin():
            refreshed = PostgresRepository.get_call_response(session, call_id=call_id)
            assert refreshed is not None
            booking = PostgresRepository.get_booking_by_id(session, refreshed.booking_id)  # type: ignore[assignment]
            customer = PostgresRepository.get_customer_by_id(session, refreshed.customer_id)  # type: ignore[assignment]
            return _to_turn_response(
                refreshed,
                booking,  # type: ignore[arg-type]
                customer,  # type: ignore[arg-type]
                assistant_message=reply,
                should_hangup=should_hangup,
                next_route=next_route,
                idempotent_replay=False,
                telephony_payload=telephony_payload,
            )

    def end_call(
        self,
        session: Session,
        call_id: str,
        *,
        reason: str | None = None,
    ) -> CallTurnResponse:
        """Terminate an in-progress call cleanly without creating a false confirmation."""
        with session.begin():
            call_resp = PostgresRepository.get_call_response(
                session, call_id=call_id, for_update=True
            )
            if call_resp is None:
                raise CallSessionNotFoundError(f"Call session '{call_id}' not found")
            booking = PostgresRepository.get_booking_by_id(
                session, call_resp.booking_id, for_update=True
            )
            customer = PostgresRepository.get_customer_by_id(
                session, call_resp.customer_id, for_update=True
            )
            assert booking is not None and customer is not None

            if call_resp.current_stage in _TERMINAL_STAGES:
                return _to_turn_response(
                    call_resp,
                    booking,
                    customer,
                    assistant_message=f"Call '{call_id}' already ended ({call_resp.outcome}).",
                    should_hangup=True,
                    next_route=GraphRoute.END.value,
                    idempotent_replay=True,
                )

            next_turn_idx = call_resp.last_turn_index + 1
            prev_status = booking.status
            if booking.status == BookingStatus.CONFIRMED.value and call_resp.outcome != CallOutcome.CONFIRMED_WITH_DETAILS.value:
                BookingService.revert_to_pending_in_tx(
                    session,
                    booking.id,
                    reason=f"Call ended before details completed ({call_id})",
                )

            end_msg = (
                "Call ended before visit details were completed; keeping status pending for human review."
            )
            call_resp.current_stage = CallStage.ENDED.value
            call_resp.outcome = CallOutcome.HUMAN_HANDOFF.value
            call_resp.requires_human_handoff = True
            call_resp.handoff_reason = "call_ended_before_completion"
            call_resp.last_turn_index = next_turn_idx
            call_resp.mongo_sync_status = MongoSyncStatus.PENDING.value

            SchedulerService.record_decision_in_tx(
                session,
                decision_type="call_ended_incomplete",
                rule_code="RULE_CALL_ENDED_INCOMPLETE",
                reason=reason or end_msg,
                run_id=call_resp.run_id,
                call_id=call_id,
                booking_id=booking.id,
                technician_id=booking.technician_id,
                previous_status=prev_status,
                new_status=booking.status,
                idempotency_key=f"call:{call_id}:turn:{next_turn_idx}",
            )
            SchedulerService.create_or_get_handoff_in_tx(
                session,
                reason_code="call_ended_before_completion",
                reason_detail=reason or end_msg,
                call_id=call_id,
                run_id=call_resp.run_id,
                booking_id=booking.id,
                customer_id=customer.id,
                context_json={"ended_early": True, "previous_booking_status": prev_status},
            )
            turn_rec = CallTurnRecord(
                call_response_id=call_resp.id,
                call_id=call_id,
                turn_index=next_turn_idx,
                idempotency_key=f"end:{call_id}:{next_turn_idx}",
                speaker="system",
                input_type="end_call",
                raw_input=reason or "[operator_end_call]",
                response_text=end_msg,
                route=GraphRoute.HUMAN_ESCALATION.value,
                extracted_json={"ended_early": True, "human_handoff_reason": "call_ended_before_completion"},
                mongo_synced=False,
            )
            session.add(turn_rec)
            session.flush()
            turn_ids = [turn_rec.id]
            self._telephony.end_call(call_id, reason="operator_end_call")

            transcripts_to_sync = [
                TranscriptTurnDoc(
                    call_id=call_id,
                    turn_index=(next_turn_idx * 2) - 1,
                    speaker="system",
                    text=reason or "[operator_end_call]",
                    provider=self._telephony.provider_name,
                ),
                TranscriptTurnDoc(
                    call_id=call_id,
                    turn_index=next_turn_idx * 2,
                    speaker="assistant",
                    text=end_msg,
                    provider=self._telephony.provider_name,
                ),
            ]
            logs_to_sync = [
                AgentLogDoc(
                    call_id=call_id,
                    event_key=f"{call_id}:turn:{next_turn_idx}:system:call_ended:0",
                    node="calling_agent",
                    level="WARNING",
                    event="call_ended_before_completion",
                    details={"reason": reason or "operator_end_call"},
                    booking_id=booking.id,
                )
            ]

        self._sync_turn_to_mongo(
            session,
            call_id=call_id,
            turn_ids=turn_ids,
            transcripts=transcripts_to_sync,
            extracted_docs=[],
            agent_logs=logs_to_sync,
        )
        with session.begin():
            refreshed = PostgresRepository.get_call_response(session, call_id=call_id)
            assert refreshed is not None
            booking = PostgresRepository.get_booking_by_id(session, refreshed.booking_id)  # type: ignore[assignment]
            customer = PostgresRepository.get_customer_by_id(session, refreshed.customer_id)  # type: ignore[assignment]
            return _to_turn_response(
                refreshed,
                booking,  # type: ignore[arg-type]
                customer,  # type: ignore[arg-type]
                assistant_message=end_msg,
                should_hangup=True,
                next_route=GraphRoute.HUMAN_ESCALATION.value,
                idempotent_replay=False,
            )

    def get_call_snapshot(
        self,
        session: Session,
        call_id: str,
    ) -> CallStateSnapshotResponse:
        """Read authoritative PostgreSQL call state & turns, enriching from MongoDB if available."""
        with session.begin():
            call_resp = PostgresRepository.get_call_response(session, call_id=call_id)
            if call_resp is None:
                raise CallSessionNotFoundError(f"Call session '{call_id}' not found")
            booking = PostgresRepository.get_booking_by_id(session, call_resp.booking_id)
            customer = PostgresRepository.get_customer_by_id(session, call_resp.customer_id)
            turns = PostgresRepository.get_call_turns(session, call_id=call_id)
            assert booking is not None and customer is not None

            call_resp_out = CallResponseOut.model_validate(call_resp)
            turn_outs = [CallTurnOut.model_validate(t) for t in turns]
            booking_status = BookingStatus(booking.status)
            do_not_call = customer.do_not_call

        mongo_available = False
        mongo_error: str | None = None
        mongo_transcripts: list[dict[str, Any]] = []
        mongo_extracted: list[dict[str, Any]] = []
        mongo_logs: list[dict[str, Any]] = []

        if self._mongo_repo is not None:
            try:
                mongo_transcripts = [
                    doc.model_dump(mode="json")
                    for doc in self._mongo_repo.get_transcript(call_id)
                ]
                mongo_extracted = [
                    doc.model_dump(mode="json")
                    for doc in self._mongo_repo.get_extracted_payloads(call_id)
                ]
                mongo_logs = [
                    doc.model_dump(mode="json")
                    for doc in self._mongo_repo.get_agent_logs(call_id)
                ]
                mongo_available = True
            except Exception as exc:
                mongo_error = f"{type(exc).__name__}: {exc}"
        else:
            mongo_error = "MongoRepository not configured"

        overall_status = (
            "ok"
            if mongo_available and call_resp_out.mongo_sync_status == MongoSyncStatus.SYNCED.value
            else "degraded"
        )
        return CallStateSnapshotResponse(
            status=overall_status,  # type: ignore[arg-type]
            call_response=call_resp_out,
            booking_status=booking_status,
            customer_do_not_call=do_not_call,
            transcript_source="mongodb" if mongo_available else "postgres_fallback",
            mongo_available=mongo_available,
            mongo_error=mongo_error,
            turns=turn_outs,
            mongo_transcripts=mongo_transcripts,
            mongo_extracted_payloads=mongo_extracted,
            mongo_agent_logs=mongo_logs,
        )

    def sync_pending_to_mongo(self, session: Session, call_id: str) -> PersistenceStatus:
        """Retry syncing unsynced PostgreSQL turns for a call into MongoDB."""
        with session.begin():
            call_resp = PostgresRepository.get_call_response(session, call_id=call_id)
            if call_resp is None:
                raise CallSessionNotFoundError(f"Call session '{call_id}' not found")
            turns = PostgresRepository.get_call_turns(session, call_id=call_id)
            pending = [t for t in turns if not t.mongo_synced]
            booking_id = call_resp.booking_id
            current_sync_status = call_resp.mongo_sync_status
            current_sync_error = call_resp.mongo_sync_error

        if not pending:
            return PersistenceStatus(
                postgres_saved=True,
                mongo_synced=current_sync_status == MongoSyncStatus.SYNCED.value,
                mongo_sync_status=MongoSyncStatus(current_sync_status),
                mongo_error=current_sync_error,
            )

        transcripts: list[TranscriptTurnDoc] = []
        logs: list[AgentLogDoc] = []
        extracted_docs: list[ExtractedPayloadDoc] = []
        turn_ids: list[int] = []

        for t in pending:
            turn_ids.append(t.id)
            if t.turn_index == 0:
                transcripts.append(
                    TranscriptTurnDoc(
                        call_id=call_id,
                        turn_index=0,
                        speaker=t.speaker,  # type: ignore[arg-type]
                        text=t.response_text or t.raw_input,
                        provider=self._telephony.provider_name,
                    )
                )
                logs.append(
                    AgentLogDoc(
                        call_id=call_id,
                        event_key=f"{call_id}:turn:0:calling_agent:{'no_answer' if t.input_type == 'no_answer' else 'call_started'}:0",
                        node="calling_agent",
                        level="INFO",
                        event="no_answer" if t.input_type == "no_answer" else "call_started",
                        details={"turn_index": 0, "replayed": True},
                        booking_id=booking_id,
                    )
                )
            else:
                transcripts.append(
                    TranscriptTurnDoc(
                        call_id=call_id,
                        turn_index=(t.turn_index * 2) - 1,
                        speaker="caller",
                        text=t.raw_input,
                        provider=self._telephony.provider_name,
                    )
                )
                if t.response_text:
                    transcripts.append(
                        TranscriptTurnDoc(
                            call_id=call_id,
                            turn_index=t.turn_index * 2,
                            speaker="assistant",
                            text=t.response_text,
                            provider=self._telephony.provider_name,
                        )
                    )
                if t.extracted_json:
                    extracted_docs.append(
                        ExtractedPayloadDoc(
                            call_id=call_id,
                            turn_index=t.turn_index,
                            intent=str(t.extracted_json.get("intent", "unknown")),
                            payload=t.extracted_json,
                            booking_id=booking_id,
                        )
                    )
                logs.append(
                    AgentLogDoc(
                        call_id=call_id,
                        event_key=f"{call_id}:turn:{t.turn_index}:replay:{t.route}",
                        node=t.route,
                        level="WARNING" if t.extracted_json and t.extracted_json.get("human_handoff_reason") else "INFO",
                        event="replayed_sync",
                        details={"turn_index": t.turn_index},
                        booking_id=booking_id,
                    )
                )

        ok, err = self._sync_turn_to_mongo(
            session,
            call_id=call_id,
            turn_ids=turn_ids,
            transcripts=transcripts,
            extracted_docs=extracted_docs,
            agent_logs=logs,
        )
        return PersistenceStatus(
            postgres_saved=True,
            mongo_synced=ok,
            mongo_sync_status=MongoSyncStatus.SYNCED if ok else MongoSyncStatus.FAILED,
            mongo_error=err,
        )

    def run_scenario(
        self,
        session: Session,
        payload: EndToEndScenarioRequest,
    ) -> ScenarioRunResponse:
        """Run start_call + sequential turns for test-friendly end-to-end verification."""
        call_id = f"call-{payload.call_attempt_id}"
        provider_mode = llm_provider_mode(self._extractor.provider_name)
        with self._maybe_trace_session(
            tags=[f"provider:{provider_mode}", "workflow:lunaline_scenario"],
            metadata={
                "call_id": call_id,
                "run_id": payload.run_id,
                "call_attempt_id": payload.call_attempt_id,
                "booking_id": payload.booking_id,
                "llm_provider_mode": provider_mode,
                "business_timezone": self._settings.business_timezone,
                "synthetic_demo": True,
            },
        ), trace_span(
            "lunaline.call_workflow",
            run_type="chain",
            inputs={
                "booking_id": payload.booking_id,
                "run_id": payload.run_id,
                "call_attempt_id": payload.call_attempt_id,
                "turn_count_planned": len(payload.turns),
                "simulate_no_answer": payload.simulate_no_answer,
            },
            metadata={
                "call_id": call_id,
                "llm_provider_mode": provider_mode,
            },
        ) as wf_span:
            steps: list[CallTurnResponse] = []
            first, _ = self.start_call(
                session,
                StartCallRequest(
                    booking_id=payload.booking_id,
                    customer_id=payload.customer_id,
                    run_id=payload.run_id,
                    call_attempt_id=payload.call_attempt_id,
                    language=payload.language,
                    simulate_no_answer=payload.simulate_no_answer,
                    require_mongo=payload.require_mongo,
                ),
            )
            steps.append(first)
            call_id = first.call_response.call_id

            for turn in payload.turns:
                if steps[-1].should_hangup:
                    break
                turn_resp = self.submit_turn(session, call_id, turn)
                steps.append(turn_resp)

            final_state = self.get_call_snapshot(session, call_id)
            overall = "ok" if final_state.status == "ok" and all(s.status == "ok" for s in steps) else "degraded"
            if final_state.call_response.outcome == CallOutcome.HUMAN_HANDOFF.value and final_state.call_response.handoff_reason in {
                "malformed_model_output",
                "model_timeout",
                "model_unavailable",
            }:
                wf_span.metadata["controlled_model_failure"] = True
            wf_span.outputs = {
                "workflow_status": overall,
                "booking_status": final_state.booking_status.value,
                "outcome": final_state.call_response.outcome,
                "requires_human_handoff": final_state.call_response.requires_human_handoff,
                "handoff_reason": final_state.call_response.handoff_reason,
                "step_count": len(steps),
            }
            return ScenarioRunResponse(
                status=overall,  # type: ignore[arg-type]
                steps=steps,
                final_state=final_state,
            )
