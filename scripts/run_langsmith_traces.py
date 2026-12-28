"""Reproducible CLI running Success and Controlled-Failure LangSmith trace workflows.

Uses only synthetic demo inputs and redacts phones/secrets prior to upload.
Never claims live LangSmith upload when LANGSMITH_TRACING=false or LANGSMITH_API_KEY is unset.
"""

from __future__ import annotations

import argparse
import json
from typing import Any
from uuid import uuid4

from lunaline.config import Settings, get_settings
from lunaline.contracts.domain import CallTurnInputRequest, EndToEndScenarioRequest
from lunaline.db.mongo import check_mongo_health, create_mongo_client, get_mongo_database
from lunaline.db.postgres import create_db_engine, create_session_factory
from lunaline.db.seed import seed_database
from lunaline.llm.langchain_adapter import (
    FakeStructuredChatModel,
    LangChainDetailExtractor,
    build_detail_extractor,
)
from lunaline.observability.tracing import (
    TraceRecorder,
    build_langsmith_client,
    is_langsmith_live_enabled,
    langsmith_session_context,
    llm_provider_mode,
    redact_trace_payload,
    share_langsmith_trace,
)
from lunaline.rag.generator import build_faq_components
from lunaline.repositories.mongo_repo import MongoRepository
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.telephony.mock import MockTelephonyProvider


def run_trace_workflows(
    *,
    mode: str = "fake",
    share: bool = False,
    use_test_db: bool = True,
    settings: Settings | None = None,
) -> dict[str, Any]:
    """Execute one successful trace and one controlled-failure trace cleanly."""
    resolved = settings or get_settings()
    target_db_url = resolved.test_database_url if use_test_db else resolved.database_url
    target_mongo_db = resolved.test_mongo_db_name if use_test_db else resolved.mongo_db_name

    engine = create_db_engine(target_db_url)
    session_factory = create_session_factory(engine)
    mongo_client = create_mongo_client(
        resolved.mongo_uri,
        timeout_ms=resolved.mongo_server_selection_timeout_ms,
    )
    mongo_ok = check_mongo_health(mongo_client).ok
    mongo_repo = (
        MongoRepository(get_mongo_database(mongo_client, target_mongo_db))
        if mongo_ok
        else None
    )

    with session_factory() as session:
        seed_database(session, reset=True)

    ls_live = is_langsmith_live_enabled(resolved)
    ls_client = build_langsmith_client(resolved, auto_batch_tracing=False) if ls_live else None

    if mode == "live":
        live_settings = resolved.model_copy(update={"llm_provider": "openai_compatible"})
        success_extractor = build_detail_extractor(live_settings)
    else:
        success_extractor = LangChainDetailExtractor(
            FakeStructuredChatModel(),
            provider_name="fake",
        )

    _, faq_gen = build_faq_components(
        resolved if mode == "live" else resolved.model_copy(update={"llm_provider": "fake"})
    )

    run_suffix = uuid4().hex[:8]
    reports: dict[str, Any] = {
        "langsmith_live_enabled": ls_live,
        "langsmith_project": resolved.langsmith_project,
        "llm_provider_requested": mode,
        "llm_provider_mode": llm_provider_mode(success_extractor.provider_name),
        "postgres_target": "test_database_url" if use_test_db else "database_url",
        "mongo_reachable": mongo_ok,
        "workflows": {},
    }

    try:
        # 1. Successful workflow trace
        succ_rec = TraceRecorder()
        succ_service = CallSimulationService(
            settings=resolved,
            telephony=MockTelephonyProvider(),
            extractor=success_extractor,
            mongo_repo=mongo_repo,
            faq_generator=faq_gen,
            langsmith_client=ls_client,
        )
        with langsmith_session_context(
            client=ls_client,
            project_name=resolved.langsmith_project,
            tags=["phase4", "workflow:success", f"provider:{llm_provider_mode(success_extractor.provider_name)}"],
            metadata={"scenario": "successful_confirmation", "synthetic_demo": True},
            recorder=succ_rec,
        ):
            with session_factory() as session:
                succ_res = succ_service.run_scenario(
                    session,
                    EndToEndScenarioRequest(
                        booking_id=1,
                        run_id=f"trace-succ-{run_suffix}",
                        call_attempt_id=f"att-succ-{run_suffix}",
                        turns=[
                            CallTurnInputRequest(input_type="dtmf", dtmf_key="1", idempotency_key="t1"),
                            CallTurnInputRequest(
                                input_type="text",
                                text="Washing machine not draining, near Apollo Pharmacy, Dec 29, 10 am to 11 am",
                                idempotency_key="t2",
                            ),
                        ],
                    ),
                )

        succ_root = next((s for s in succ_rec.spans if s.name == "lunaline.call_workflow"), None)
        succ_share_url: str | None = None
        if share and ls_client is not None and succ_root and succ_root.run_id:
            succ_share_url = share_langsmith_trace(
                ls_client,
                run_id=succ_root.run_id,
                project_name=resolved.langsmith_project,
                trace_id=succ_root.trace_id,
            )

        reports["workflows"]["success"] = {
            "booking_status": succ_res.final_state.booking_status.value,
            "outcome": succ_res.final_state.call_response.outcome,
            "root_run_id": succ_root.run_id if succ_root else None,
            "trace_id": succ_root.trace_id if succ_root else None,
            "share_url": succ_share_url,
            "span_count": len(succ_rec.spans),
            "spans": [s.model_dump(mode="json") for s in succ_rec.spans],
        }

        # 2. Controlled failure workflow trace (injected malformed LLM JSON -> error span + safe human handoff)
        fail_rec = TraceRecorder()
        fail_extractor = LangChainDetailExtractor(
            FakeStructuredChatModel(scripted_responses=["{malformed-json-injected"]),
            provider_name="fake",
        )
        fail_service = CallSimulationService(
            settings=resolved,
            telephony=MockTelephonyProvider(),
            extractor=fail_extractor,
            mongo_repo=mongo_repo,
            faq_generator=faq_gen,
            langsmith_client=ls_client,
        )
        with langsmith_session_context(
            client=ls_client,
            project_name=resolved.langsmith_project,
            tags=["phase4", "workflow:controlled_failure", "injected:malformed_json"],
            metadata={"scenario": "controlled_model_failure_with_handoff", "synthetic_demo": True},
            recorder=fail_rec,
        ):
            with session_factory() as session:
                fail_res = fail_service.run_scenario(
                    session,
                    EndToEndScenarioRequest(
                        booking_id=3,
                        run_id=f"trace-fail-{run_suffix}",
                        call_attempt_id=f"att-fail-{run_suffix}",
                        turns=[
                            CallTurnInputRequest(input_type="dtmf", dtmf_key="1", idempotency_key="f1"),
                            CallTurnInputRequest(
                                input_type="text",
                                text="Washer leak near City Plaza 2 pm",
                                idempotency_key="f2",
                            ),
                        ],
                    ),
                )

        fail_root = next((s for s in fail_rec.spans if s.name == "lunaline.call_workflow"), None)
        fail_share_url: str | None = None
        if share and ls_client is not None and fail_root and fail_root.run_id:
            fail_share_url = share_langsmith_trace(
                ls_client,
                run_id=fail_root.run_id,
                project_name=resolved.langsmith_project,
                trace_id=fail_root.trace_id,
            )

        reports["workflows"]["controlled_failure"] = {
            "booking_status": fail_res.final_state.booking_status.value,
            "outcome": fail_res.final_state.call_response.outcome,
            "handoff_reason": fail_res.final_state.call_response.handoff_reason,
            "root_run_id": fail_root.run_id if fail_root else None,
            "trace_id": fail_root.trace_id if fail_root else None,
            "share_url": fail_share_url,
            "recorded_error_spans": [
                {"name": s.name, "error": s.error, "status": s.status}
                for s in fail_rec.spans
                if s.status == "error"
            ],
            "span_count": len(fail_rec.spans),
            "spans": [s.model_dump(mode="json") for s in fail_rec.spans],
        }
        return redact_trace_payload(reports)
    finally:
        if ls_client is not None:
            ls_client.flush()
        engine.dispose()
        mongo_client.close()


def main() -> None:
    parser = argparse.ArgumentParser(description="Run Phase 4 LangSmith success & failure trace workflows.")
    parser.add_argument(
        "--mode",
        choices=["fake", "live"],
        default="fake",
        help="Model mode: deterministic offline 'fake' or env-configured 'live' LLM.",
    )
    parser.add_argument(
        "--share",
        action="store_true",
        help="Generate reviewer-readable public LangSmith links (only when LANGSMITH_API_KEY is active).",
    )
    parser.add_argument(
        "--primary-db",
        action="store_true",
        help="Target primary DATABASE_URL instead of isolated TEST_DATABASE_URL.",
    )
    args = parser.parse_args()
    out = run_trace_workflows(
        mode=args.mode,
        share=args.share,
        use_test_db=not args.primary_db,
    )
    print(json.dumps(out, indent=2, default=str))


if __name__ == "__main__":
    main()

