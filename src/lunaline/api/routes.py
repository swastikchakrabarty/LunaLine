"""Phase 1 & Phase 2 REST API routes for schedules, customers, and call simulation."""

from datetime import date, timedelta
from typing import Any

from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import ValidationError
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lunaline.api.dependencies import (
    get_app_settings,
    get_call_simulation_service,
    get_db_session,
    get_faq_generator,
    get_langsmith_client,
    get_mongo_client,
    get_pg_engine,
    get_telephony_provider,
)
from lunaline.config import Settings
from lunaline.db.mongo import check_mongo_health
from lunaline.db.postgres import check_postgres_health
from lunaline.db.seed import seed_database
from lunaline.observability.tracing import (
    is_langsmith_live_enabled,
    langsmith_session_context,
    llm_provider_mode,
)
from lunaline.contracts.domain import (
    BookingCancelRequest,
    BookingCreate,
    BookingNotFoundError,
    BookingOut,
    BookingStatus,
    CallResponseOut,
    CallSessionNotFoundError,
    CallStateSnapshotResponse,
    CallTurnInputRequest,
    CallTurnResponse,
    CustomerNotFoundError,
    CustomerOptedOutError,
    CustomerOut,
    DayScheduleResponse,
    DemoResetRequest,
    EndCallRequest,
    EndToEndScenarioRequest,
    FaqQueryRequest,
    FaqQueryResponse,
    HandoffNotFoundError,
    HumanHandoffOut,
    HumanHandoffResolveRequest,
    HumanHandoffResolveResponse,
    InvalidCallStateError,
    PersistenceStatus,
    RescheduleRequest,
    RescheduleResultResponse,
    ScenarioRunResponse,
    SchedulingDecisionOut,
    SeedSummary,
    SlotConflictError,
    StartCallRequest,
    SystemStatusResponse,
    TechnicianInactiveError,
    TechnicianNotFoundError,
    TechnicianOut,
    WaitingListCreate,
    WaitingListOut,
    WaitlistAssignRequest,
    WaitlistAssignResponse,
    WaitlistAssignmentOut,
    WaitlistStatus,
)
from lunaline.rag.generator import FaqAnswerGeneratorProtocol
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.services.scheduler_service import SchedulerService
from lunaline.telephony.base import OutboundTurn, TelephonyProvider
from lunaline.time_utils import business_today

router = APIRouter(prefix="/api/v1", tags=["lunaline"])


@router.get("/customers", response_model=list[CustomerOut])
def list_customers(session: Session = Depends(get_db_session)) -> list[CustomerOut]:
    with session.begin():
        rows = PostgresRepository.list_customers(session)
    return [CustomerOut.model_validate(row) for row in rows]


@router.get("/technicians", response_model=list[TechnicianOut])
def list_technicians(
    active_only: bool = Query(default=False),
    session: Session = Depends(get_db_session),
) -> list[TechnicianOut]:
    with session.begin():
        rows = PostgresRepository.list_technicians(session, active_only=active_only)
    return [TechnicianOut.model_validate(row) for row in rows]


@router.get("/bookings", response_model=list[BookingOut])
def list_bookings(
    technician_id: int | None = Query(default=None, gt=0),
    booking_status: BookingStatus | None = Query(default=None, alias="status"),
    session: Session = Depends(get_db_session),
) -> list[BookingOut]:
    with session.begin():
        rows = PostgresRepository.list_bookings(
            session,
            technician_id=technician_id,
            status=booking_status,
        )
    return [BookingOut.model_validate(row) for row in rows]


@router.post("/bookings", response_model=BookingOut, status_code=status.HTTP_201_CREATED)
def create_booking(
    payload: BookingCreate,
    session: Session = Depends(get_db_session),
) -> BookingOut:
    try:
        booking = BookingService.create_booking(session, payload)
    except TechnicianNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TechnicianInactiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except SlotConflictError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc
    return BookingOut.model_validate(booking)


@router.post("/bookings/{booking_id}/cancel", response_model=BookingOut)
def cancel_booking(
    booking_id: int,
    payload: BookingCancelRequest | None = None,
    session: Session = Depends(get_db_session),
) -> BookingOut:
    reason = payload.reason if payload is not None else None
    try:
        booking = BookingService.cancel_booking(session, booking_id, reason=reason)
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    return BookingOut.model_validate(booking)


@router.get("/waiting-list", response_model=list[WaitingListOut])
def list_waiting_list(
    waitlist_status: WaitlistStatus | None = Query(default=None, alias="status"),
    session: Session = Depends(get_db_session),
) -> list[WaitingListOut]:
    with session.begin():
        rows = PostgresRepository.list_waiting_list(session, status=waitlist_status)
    return [WaitingListOut.model_validate(row) for row in rows]


@router.post(
    "/waiting-list",
    response_model=WaitingListOut,
    status_code=status.HTTP_201_CREATED,
)
def add_waiting_list(
    payload: WaitingListCreate,
    session: Session = Depends(get_db_session),
) -> WaitingListOut:
    try:
        with session.begin():
            entry = PostgresRepository.add_waiting_list_customer(session, payload)
    except IntegrityError as exc:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="Waiting-list entry violates constraint or already exists for phone",
        ) from exc
    return WaitingListOut.model_validate(entry)


@router.post("/telephony/mock/turn")
def receive_mock_turn(
    raw_payload: dict[str, Any],
    telephony: TelephonyProvider = Depends(get_telephony_provider),
) -> dict[str, Any]:
    """Phase 1 telephony normalization smoke endpoint using injected provider."""
    try:
        inbound = telephony.normalize_inbound(raw_payload)
    except ValidationError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=exc.errors(),
        ) from exc
    outbound = OutboundTurn(
        call_id=inbound.call_id,
        message=(
            f"Phase 1 telephony intake confirmed via {telephony.provider_name} "
            f"(turn {inbound.turn_index})."
        ),
    )
    return {
        "inbound": inbound.model_dump(mode="json"),
        "outbound": telephony.format_outbound(outbound),
    }


@router.get("/call-responses", response_model=list[CallResponseOut])
def list_call_responses(
    booking_id: int | None = Query(default=None, gt=0),
    run_id: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
) -> list[CallResponseOut]:
    with session.begin():
        rows = PostgresRepository.list_call_responses(
            session,
            booking_id=booking_id,
            run_id=run_id,
        )
    return [CallResponseOut.model_validate(row) for row in rows]


@router.post("/calls/start", response_model=CallTurnResponse)
def start_simulated_call(
    payload: StartCallRequest,
    response: Response,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> CallTurnResponse:
    """Start an automated confirmation call for a tomorrow visit."""
    try:
        result, is_new = service.start_call(session, payload)
    except (BookingNotFoundError, CustomerNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (CustomerOptedOutError, InvalidCallStateError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if payload.require_mongo and not result.persistence.mongo_synced:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Required MongoDB persistence failed: {result.persistence.mongo_error}",
        )

    response.status_code = status.HTTP_201_CREATED if is_new else status.HTTP_200_OK
    return result


@router.post("/calls/{call_id}/respond", response_model=CallTurnResponse)
def submit_call_response(
    call_id: str,
    payload: CallTurnInputRequest,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> CallTurnResponse:
    """Submit a keypad DTMF or text turn to an active simulated call."""
    try:
        result = service.submit_turn(session, call_id, payload)
    except CallSessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidCallStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if payload.require_mongo and not result.persistence.mongo_synced:
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail=f"Required MongoDB persistence failed: {result.persistence.mongo_error}",
        )
    return result


@router.get("/calls/{call_id}", response_model=CallStateSnapshotResponse)
def get_call_state(
    call_id: str,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> CallStateSnapshotResponse:
    """Fetch authoritative PostgreSQL call state and transcript (falls back cleanly if Mongo down)."""
    try:
        return service.get_call_snapshot(session, call_id)
    except CallSessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.post("/calls/{call_id}/sync-mongo", response_model=PersistenceStatus)
def retry_mongo_sync(
    call_id: str,
    response: Response,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> PersistenceStatus:
    """Retry syncing pending PostgreSQL turn records into MongoDB."""
    try:
        status_obj = service.sync_pending_to_mongo(session, call_id)
    except CallSessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    if not status_obj.mongo_synced:
        response.status_code = status.HTTP_503_SERVICE_UNAVAILABLE
    return status_obj


@router.post("/calls/simulate-scenario", response_model=ScenarioRunResponse)
def simulate_call_scenario(
    payload: EndToEndScenarioRequest,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> ScenarioRunResponse:
    """Execute a complete multi-turn simulated Calling -> Detail scenario."""
    try:
        result = service.run_scenario(session, payload)
    except (BookingNotFoundError, CustomerNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except (CustomerOptedOutError, InvalidCallStateError) as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc

    if payload.require_mongo and result.status != "ok":
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE,
            detail="Required MongoDB persistence failed during scenario execution",
        )
    return result


@router.get("/schedule/tomorrow", response_model=DayScheduleResponse)
def get_tomorrow_schedule(
    target_date: date | None = Query(default=None),
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> DayScheduleResponse:
    """Retrieve authoritative schedule grouped by technician in Asia/Kolkata."""
    resolved_date = target_date or (
        business_today(settings.business_timezone) + timedelta(days=1)
    )
    return SchedulerService.get_day_schedule(
        session,
        target_date=resolved_date,
        business_timezone=settings.business_timezone,
        hours_start=settings.business_hours_start,
        hours_end=settings.business_hours_end,
    )


@router.post("/bookings/{booking_id}/reschedule", response_model=RescheduleResultResponse)
def reschedule_visit(
    booking_id: int,
    payload: RescheduleRequest,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    langsmith_client: Any = Depends(get_langsmith_client),
) -> RescheduleResultResponse:
    """Atomically reschedule a visit or preserve original and return available alternatives."""
    try:
        with langsmith_session_context(
            client=langsmith_client,
            project_name=settings.langsmith_project,
            tags=["api:reschedule", "scheduler:deterministic"],
            metadata={"booking_id": booking_id, "run_id": payload.run_id, "synthetic_demo": True},
        ):
            return SchedulerService.reschedule_booking(
                session,
                booking_id,
                payload,
                business_timezone=settings.business_timezone,
                hours_start=settings.business_hours_start,
                hours_end=settings.business_hours_end,
            )
    except (BookingNotFoundError, TechnicianNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except TechnicianInactiveError as exc:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail=str(exc),
        ) from exc
    except InvalidCallStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/schedule/assign-waitlist", response_model=WaitlistAssignResponse)
def assign_waitlist(
    payload: WaitlistAssignRequest | None = None,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
) -> WaitlistAssignResponse:
    """Deterministically assign eligible waiting-list customers (priority, FIFO) to freed slots."""
    req = payload or WaitlistAssignRequest()
    try:
        return SchedulerService.assign_waitlist_for_released_slots(
            session,
            released_booking_id=req.released_booking_id,
            run_id=req.run_id,
            business_timezone=settings.business_timezone,
        )
    except BookingNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/decisions", response_model=list[SchedulingDecisionOut])
def list_decisions(
    booking_id: int | None = Query(default=None, gt=0),
    call_id: str | None = Query(default=None),
    run_id: str | None = Query(default=None),
    session: Session = Depends(get_db_session),
) -> list[SchedulingDecisionOut]:
    with session.begin():
        rows = PostgresRepository.list_scheduling_decisions(
            session,
            booking_id=booking_id,
            call_id=call_id,
            run_id=run_id,
        )
    return [SchedulingDecisionOut.model_validate(r) for r in rows]


@router.get("/waitlist-assignments", response_model=list[WaitlistAssignmentOut])
def list_waitlist_assignments(
    session: Session = Depends(get_db_session),
) -> list[WaitlistAssignmentOut]:
    with session.begin():
        rows = PostgresRepository.list_waitlist_assignments(session)
    return [WaitlistAssignmentOut.model_validate(r) for r in rows]


@router.post("/rag/query", response_model=FaqQueryResponse)
def query_faq_kb(
    payload: FaqQueryRequest,
    settings: Settings = Depends(get_app_settings),
    faq_generator: FaqAnswerGeneratorProtocol = Depends(get_faq_generator),
    langsmith_client: Any = Depends(get_langsmith_client),
) -> FaqQueryResponse:
    """Query the grounded synthetic FAQ retriever/generator directly."""
    with langsmith_session_context(
        client=langsmith_client,
        project_name=settings.langsmith_project,
        tags=["api:rag_query"],
        metadata={"llm_provider": settings.llm_provider, "synthetic_demo": True},
    ):
        res = faq_generator.answer_question(payload.question)
    return FaqQueryResponse(
        answered=res.answered,
        answer=res.answer,
        citations=[c.model_dump(mode="json") for c in res.citations],
        abstained=res.abstained,
        abstain_reason=res.abstain_reason,
        requires_human_handoff=res.requires_human_handoff,
        kb_version=res.kb_version,
    )


@router.get("/handoffs", response_model=list[HumanHandoffOut])
def list_handoffs(
    handoff_status: str | None = Query(default=None, alias="status"),
    session: Session = Depends(get_db_session),
) -> list[HumanHandoffOut]:
    with session.begin():
        rows = PostgresRepository.list_human_handoffs(session, status=handoff_status)
    return [HumanHandoffOut.model_validate(r) for r in rows]


@router.post("/handoffs/{handoff_id}/resolve", response_model=HumanHandoffResolveResponse)
def resolve_handoff(
    handoff_id: int,
    payload: HumanHandoffResolveRequest,
    session: Session = Depends(get_db_session),
    settings: Settings = Depends(get_app_settings),
    langsmith_client: Any = Depends(get_langsmith_client),
) -> HumanHandoffResolveResponse:
    """Resolve an open human handoff idempotently with explicit human consent."""
    try:
        with langsmith_session_context(
            client=langsmith_client,
            project_name=settings.langsmith_project,
            tags=["api:handoff_resolve"],
            metadata={"handoff_id": handoff_id, "synthetic_demo": True},
        ):
            return SchedulerService.resolve_human_handoff(
                session,
                handoff_id,
                payload,
                business_timezone=settings.business_timezone,
            )
    except (HandoffNotFoundError, BookingNotFoundError) as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc
    except InvalidCallStateError as exc:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=str(exc)) from exc


@router.post("/calls/{call_id}/end", response_model=CallTurnResponse)
def end_simulated_call(
    call_id: str,
    payload: EndCallRequest | None = None,
    session: Session = Depends(get_db_session),
    service: CallSimulationService = Depends(get_call_simulation_service),
) -> CallTurnResponse:
    """Safely terminate an active simulated call without falsely confirming it."""
    try:
        return service.end_call(
            session,
            call_id,
            reason=payload.reason if payload is not None else None,
        )
    except CallSessionNotFoundError as exc:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=str(exc)) from exc


@router.get("/system/status", response_model=SystemStatusResponse)
def get_system_status(
    settings: Settings = Depends(get_app_settings),
    pg_engine: Any = Depends(get_pg_engine),
    mongo_client: Any = Depends(get_mongo_client),
    telephony: TelephonyProvider = Depends(get_telephony_provider),
) -> SystemStatusResponse:
    """Return non-secret system health, model mode, timezone, and LangSmith status."""
    return SystemStatusResponse(
        app_name=settings.app_name,
        app_env=settings.app_env,
        business_timezone=settings.business_timezone,
        default_target_date=date(2026, 12, 29),
        llm_provider_mode=llm_provider_mode(settings.llm_provider),
        llm_model=(
            "fake-structured-lunaline"
            if settings.llm_provider == "fake"
            else settings.llm_model
        ),
        langsmith_project=settings.langsmith_project,
        langsmith_live_enabled=is_langsmith_live_enabled(settings),
        telephony_provider=telephony.provider_name,
        demo_reset_enabled=settings.app_env != "production",
        postgres=check_postgres_health(pg_engine),
        mongo=check_mongo_health(mongo_client),
    )


@router.post("/demo/reset", response_model=SeedSummary)
def reset_synthetic_demo_data(
    payload: DemoResetRequest,
    settings: Settings = Depends(get_app_settings),
    session: Session = Depends(get_db_session),
) -> SeedSummary:
    """Explicitly reset ONLY synthetic demo tables in non-production environments."""
    if settings.app_env == "production":
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Demo reset is disabled in production environments.",
        )
    if not payload.confirm_synthetic_reset:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_CONTENT,
            detail="confirm_synthetic_reset=true is required.",
        )
    return seed_database(session, reset=True)
