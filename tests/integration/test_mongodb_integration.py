"""Integration tests against a live local MongoDB instance."""

import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts import CallTurnInputRequest, EndToEndScenarioRequest
from lunaline.llm.langchain_adapter import FakeStructuredChatModel, LangChainDetailExtractor
from lunaline.repositories.mongo_repo import (
    AgentLogDoc,
    ExtractedPayloadDoc,
    MongoRepository,
    TranscriptTurnDoc,
)
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.telephony import MockTelephonyProvider


@pytest.mark.mongo
def test_live_mongodb_transcripts_payloads_and_logs(live_mongo_repo: MongoRepository) -> None:
    assert live_mongo_repo.ping() is True

    live_mongo_repo.append_transcript_turn(
        TranscriptTurnDoc(
            call_id="live-call-01",
            turn_index=0,
            speaker="caller",
            text="I need a battery check tomorrow at 2pm.",
        )
    )
    live_mongo_repo.save_extracted_payload(
        ExtractedPayloadDoc(
            call_id="live-call-01",
            intent="book_appointment",
            payload={"service_type": "Battery Diagnostic", "technician_code": "tech-01"},
            booking_id=1,
        )
    )
    live_mongo_repo.append_agent_log(
        AgentLogDoc(
            call_id="live-call-01",
            node="booking_flow",
            level="INFO",
            event="booking_correlated",
            details={"booking_ref": "BK-1001"},
            booking_id=1,
        )
    )

    assert len(live_mongo_repo.get_transcript("live-call-01")) == 1
    assert len(live_mongo_repo.get_extracted_payloads("live-call-01")) == 1
    assert len(live_mongo_repo.get_agent_logs("live-call-01")) == 1


@pytest.mark.mongo
@pytest.mark.postgres
def test_live_mongodb_and_postgres_call_correlation(
    seeded_pg: sessionmaker[Session],
    live_mongo_repo: MongoRepository,
    test_settings: Settings,
) -> None:
    service = CallSimulationService(
        settings=test_settings,
        telephony=MockTelephonyProvider(),
        extractor=LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake"),
        mongo_repo=live_mongo_repo,
    )
    with seeded_pg() as session:
        res = service.run_scenario(
            session,
            EndToEndScenarioRequest(
                booking_id=1,
                run_id="run-live-mongo-1",
                call_attempt_id="att-live-mongo-1",
                turns=[
                    CallTurnInputRequest(input_type="dtmf", dtmf_key="1"),
                    CallTurnInputRequest(
                        input_type="text",
                        text="Washing machine not draining near Central Market 11 am",
                    ),
                ],
                require_mongo=True,
            ),
        )
    assert res.status == "ok"
    call_id = res.final_state.call_response.call_id
    assert res.final_state.transcript_source == "mongodb"
    assert len(live_mongo_repo.get_transcript(call_id)) >= 3
    assert len(live_mongo_repo.get_extracted_payloads(call_id)) >= 1
    logs = live_mongo_repo.get_agent_logs(call_id)
    assert len(logs) >= 3
    assert any(log.node == "decision_agent" for log in logs)
