"""Integration tests for Phase 2 Calling & Detail workflows against real PostgreSQL."""

from typing import Any

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts import StartCallRequest
from lunaline.llm.langchain_adapter import FakeStructuredChatModel, LangChainDetailExtractor
from lunaline.repositories.mongo_repo import MongoRepository
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.telephony import MockTelephonyProvider
from lunaline.main import create_app


@pytest.mark.postgres
def test_confirm_then_complete_three_details_persists_valid_state(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
    mongo_reachable: bool,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        start = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 1,
                "run_id": "run-confirm-1",
                "call_attempt_id": "att-confirm-1",
            },
        )
        assert start.status_code == 201
        call_id = start.json()["call_response"]["call_id"]
        assert "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule." in start.json()["assistant_message"]

        step1 = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "1", "idempotency_key": "turn-1"},
        )
        assert step1.status_code == 200
        assert step1.json()["booking_status"] == "confirmed"
        assert step1.json()["call_response"]["current_stage"] == "detail_collection"

        step2 = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={
                "input_type": "text",
                "text": "Washing machine not draining, near Apollo Pharmacy, 10 am to 11 am",
                "idempotency_key": "turn-2",
            },
        )
        assert step2.status_code == 200
        cr = step2.json()["call_response"]
        assert cr["outcome"] == "confirmed_with_details"
        assert cr["appliance_issue"] is not None
        assert "Apollo Pharmacy" in cr["address_landmark"]
        assert cr["preferred_window_start"] is not None
        assert cr["preferred_window_end"] is not None
        assert cr["missing_fields"] == []
        assert cr["mongo_sync_status"] == ("synced" if mongo_reachable else "failed")

        # Duplicate/replayed turn idempotency check
        replay = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={
                "input_type": "text",
                "text": "Washing machine not draining, near Apollo Pharmacy, 10 am to 11 am",
                "idempotency_key": "turn-2",
            },
        )
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True
        assert replay.json()["call_response"]["last_turn_index"] == cr["last_turn_index"]

        # Read snapshot remains usable even when MongoDB is unavailable
        snap = client.get(f"/api/v1/calls/{call_id}")
        assert snap.status_code == 200
        snap_body = snap.json()
        assert snap_body["booking_status"] == "confirmed"
        assert len(snap_body["turns"]) == 3
        assert snap_body["transcript_source"] == ("mongodb" if mongo_reachable else "postgres_fallback")


@pytest.mark.postgres
def test_cancel_press_2_records_history_and_releases_slot(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        start = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 1, "run_id": "run-cancel-1", "call_attempt_id": "att-cancel-1"},
        )
        assert start.status_code == 201
        call_id = start.json()["call_response"]["call_id"]

        resp = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "2", "idempotency_key": "cancel-1"},
        )
        assert resp.status_code == 200
        assert resp.json()["booking_status"] == "cancelled"
        assert resp.json()["call_response"]["outcome"] == "cancelled"
        assert resp.json()["should_hangup"] is True

        # Slot 2026-12-29 09:00-10:00 IST (03:30-04:30Z) on technician 1 is now freed
        rebook = client.post(
            "/api/v1/bookings",
            json={
                "technician_id": 1,
                "customer_name": "Kendra Morales",
                "customer_phone": "+1-555-0301",
                "service_type": "Washing Machine Service",
                "start_time": "2026-12-29T03:30:00Z",
                "end_time": "2026-12-29T04:30:00Z",
            },
        )
        assert rebook.status_code == 201


@pytest.mark.postgres
def test_reschedule_press_3_retains_pending_status_without_double_booking(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        before_count = len(client.get("/api/v1/bookings").json())
        scenario = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 3,
                "run_id": "run-resched-1",
                "call_attempt_id": "att-resched-1",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "3"},
                    {
                        "input_type": "text",
                        "text": "Washing machine not draining, near City Mall, 3 pm",
                    },
                ],
            },
        )
        assert scenario.status_code == 200
        final = scenario.json()["final_state"]
        assert final["booking_status"] == "pending"
        assert final["call_response"]["outcome"] == "reschedule_details_collected"
        assert final["call_response"]["preferred_window_start"] is not None

        # No premature second booking was created
        after_bookings = client.get("/api/v1/bookings").json()
        assert len(after_bookings) == before_count

        # Original slot (2026-12-29 13:00-14:00 IST == 07:30-08:30Z tech 1) remains protected
        conflict = client.post(
            "/api/v1/bookings",
            json={
                "technician_id": 1,
                "customer_name": "Rival Caller",
                "customer_phone": "+1-555-8881",
                "service_type": "Check",
                "start_time": "2026-12-29T07:30:00Z",
                "end_time": "2026-12-29T08:30:00Z",
            },
        )
        assert conflict.status_code == 409


@pytest.mark.postgres
def test_changed_mind_after_confirming_clears_confirmation(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        scenario = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 5,
                "run_id": "run-mind-1",
                "call_attempt_id": "att-mind-1",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Actually, I will not be home"},
                ],
            },
        )
        assert scenario.status_code == 200
        final = scenario.json()["final_state"]
        assert final["booking_status"] == "pending"
        assert final["call_response"]["intent"] == "changed_mind"
        assert final["call_response"]["outcome"] == "changed_mind"
        assert final["call_response"]["requires_human_handoff"] is True


@pytest.mark.postgres
def test_invalid_keys_no_answer_and_vague_time_handoff(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Invalid keys (7, 8, 9) exceed max retries=2 -> ends without confirming
        inv = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 6,
                "run_id": "run-inv-1",
                "call_attempt_id": "att-inv-1",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "7"},
                    {"input_type": "dtmf", "dtmf_key": "8"},
                    {"input_type": "dtmf", "dtmf_key": "9"},
                ],
            },
        )
        assert inv.status_code == 200
        inv_final = inv.json()["final_state"]
        assert inv_final["booking_status"] == "pending"
        assert inv_final["call_response"]["outcome"] == "invalid_input_exhausted"
        assert inv_final["call_response"]["retry_count"] == 3
        assert inv_final["call_response"]["requires_human_handoff"] is True

        # No answer -> records attempt without fictitious confirmation
        no_ans = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 7,
                "run_id": "run-noans-1",
                "call_attempt_id": "att-noans-1",
                "simulate_no_answer": True,
            },
        )
        assert no_ans.status_code == 201
        assert no_ans.json()["booking_status"] == "pending"
        assert no_ans.json()["call_response"]["outcome"] == "no_answer"
        assert no_ans.json()["call_response"]["requires_human_handoff"] is True

        # Vague time "after lunch, maybe" repeated -> hands off without fabricating slot
        vague = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 8,
                "run_id": "run-vague-1",
                "call_attempt_id": "att-vague-1",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Dishwasher leaking near River Road, after lunch, maybe"},
                    {"input_type": "text", "text": "after lunch, maybe"},
                    {"input_type": "text", "text": "not sure, sometime later"},
                ],
            },
        )
        assert vague.status_code == 200
        vague_final = vague.json()["final_state"]
        assert vague_final["call_response"]["is_time_uncertain"] is True
        assert vague_final["call_response"]["preferred_window_start"] is None
        assert vague_final["call_response"]["outcome"] == "human_handoff"
        assert vague_final["call_response"]["handoff_reason"] == "ambiguous_preferred_time"


@pytest.mark.postgres
def test_opt_out_hindi_blocks_future_automated_calls(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    mock_provider = MockTelephonyProvider()
    app = create_app(test_settings, telephony_provider=mock_provider)
    with TestClient(app) as client:
        # Booking 2 belongs to Hindi customer Aarav Sharma
        start = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 2, "run_id": "run-opt-1", "call_attempt_id": "att-opt-1"},
        )
        assert start.status_code == 201
        assert "1 दबाएँ" in start.json()["assistant_message"]
        call_id = start.json()["call_response"]["call_id"]

        opt = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "text", "text": "मुझे कॉल मत करना"},
        )
        assert opt.status_code == 200
        assert opt.json()["customer_do_not_call"] is True
        assert opt.json()["call_response"]["outcome"] == "opted_out"
        assert opt.json()["booking_status"] == "pending"

        # Future automated attempt MUST be rejected and NOT sent to TelephonyProvider
        blocked = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 2, "run_id": "run-opt-2", "call_attempt_id": "att-opt-2"},
        )
        assert blocked.status_code == 409
        assert mock_provider.get_outbound_history("call-att-opt-2") == []

        # Duplicate start of att-opt-1 replays idempotently
        replay = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 2, "run_id": "run-opt-1", "call_attempt_id": "att-opt-1"},
        )
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True


@pytest.mark.postgres
def test_missing_mongo_requires_explicit_failure_and_supports_replay_sync(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    # Point to an unreachable Mongo port to simulate MongoDB outage deterministically
    down_settings = test_settings.model_copy(
        update={
            "mongo_uri": "mongodb://127.0.0.1:27999",
            "mongo_server_selection_timeout_ms": 200,
        }
    )
    app = create_app(down_settings)
    with TestClient(app) as client:
        # Strict require_mongo=True surfaces explicit 503 failure
        strict = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 9,
                "run_id": "run-mfail-1",
                "call_attempt_id": "att-mfail-1",
                "require_mongo": True,
            },
        )
        assert strict.status_code == 503

        # Non-strict still persists to PostgreSQL and reports explicit degraded status
        degraded = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 10,
                "run_id": "run-mfail-2",
                "call_attempt_id": "att-mfail-2",
            },
        )
        assert degraded.status_code == 201
        body = degraded.json()
        assert body["status"] == "degraded"
        assert body["persistence"]["postgres_saved"] is True
        assert body["persistence"]["mongo_synced"] is False
        assert body["persistence"]["mongo_sync_status"] == "failed"

        call_id = body["call_response"]["call_id"]
        snap = client.get(f"/api/v1/calls/{call_id}")
        assert snap.status_code == 200
        assert snap.json()["mongo_available"] is False
        assert snap.json()["transcript_source"] == "postgres_fallback"
        assert len(snap.json()["turns"]) == 1

    # Verify PostgreSQL call_responses and FK relationships persisted cleanly
    with seeded_pg() as session, session.begin():
        rows = PostgresRepository.list_call_responses(session, booking_id=10)
        assert len(rows) == 1
        assert rows[0].mongo_sync_status == "failed"


@pytest.mark.postgres
def test_hindi_incremental_burning_smell_and_faq_via_api(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Hindi incremental flow (booking 2 belongs to Hindi customer Aarav Sharma)
        hi_run = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 2,
                "run_id": "run-hi-api",
                "call_attempt_id": "att-hi-api",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "वॉशिंग मशीन से पानी नहीं निकल रहा, अपोलो फार्मेसी के पास"},
                    {"input_type": "text", "text": "सुबह 10 बजे"},
                ],
            },
        )
        assert hi_run.status_code == 200
        hi_final = hi_run.json()["final_state"]
        assert hi_final["booking_status"] == "confirmed"
        assert hi_final["call_response"]["outcome"] == "confirmed_with_details"
        assert hi_final["call_response"]["language"] == "hi"
        assert hi_final["call_response"]["preferred_window_start"] is not None

        # Burning smell urgent escalation (booking 4)
        haz_run = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 4,
                "run_id": "run-haz-api",
                "call_attempt_id": "att-haz-api",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "There is a burning smell from the appliance"},
                ],
            },
        )
        assert haz_run.status_code == 200
        haz_final = haz_run.json()["final_state"]
        assert haz_final["call_response"]["urgency"] == "urgent"
        assert haz_final["call_response"]["outcome"] == "urgent_escalation"
        assert haz_final["call_response"]["requires_human_handoff"] is True

        # Unknown repair cost FAQ handoff without guessing (booking 5)
        faq_run = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 5,
                "run_id": "run-faq-api",
                "call_attempt_id": "att-faq-api",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {
                        "input_type": "text",
                        "text": "How much does compressor repair cost? Fridge is not cooling near Metro Gate",
                    },
                ],
            },
        )
        assert faq_run.status_code == 200
        faq_final = faq_run.json()["final_state"]
        assert faq_final["call_response"]["outcome"] == "faq_handoff"
        assert faq_final["call_response"]["faq_question"] is not None
        assert faq_final["call_response"]["appliance_issue"] is not None
        assert faq_final["call_response"]["requires_human_handoff"] is True


@pytest.mark.postgres
def test_sync_pending_to_mongo_replays_when_mongo_repo_recovers(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    class _MemInsertRes:
        def __init__(self, oid: str) -> None:
            self.inserted_id = oid

    class _MemCol:
        def __init__(self) -> None:
            self.docs: list[dict[str, Any]] = []

        def insert_one(self, doc: dict[str, Any]) -> _MemInsertRes:
            self.docs.append(doc)
            return _MemInsertRes(str(len(self.docs)))

        def find(self, query: dict[str, Any]) -> Any:
            matched = [d for d in self.docs if all(d.get(k) == v for k, v in query.items())]

            class _Cur:
                def __init__(self, rows: list[dict[str, Any]]) -> None:
                    self._rows = rows

                def sort(self, field: str, _dir: int) -> "_Cur":
                    self._rows = sorted(self._rows, key=lambda r: r[field])
                    return self

                def __iter__(self):
                    return iter(self._rows)

            return _Cur(matched)

        def create_index(self, _keys: Any) -> str:
            return "idx"

    class _MemDB:
        def __init__(self) -> None:
            self._cols: dict[str, _MemCol] = {}

        def __getitem__(self, name: str) -> _MemCol:
            return self._cols.setdefault(name, _MemCol())

    extractor = LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake")
    telephony = MockTelephonyProvider()

    # Step 1: Run call with mongo_repo=None (simulating unavailable MongoDB)
    offline_service = CallSimulationService(
        settings=test_settings,
        telephony=telephony,
        extractor=extractor,
        mongo_repo=None,
    )
    with seeded_pg() as session:
        started, _ = offline_service.start_call(
            session,
            StartCallRequest(
                booking_id=4,
                run_id="run-replay-1",
                call_attempt_id="att-replay-1",
            ),
        )
        assert started.persistence.mongo_sync_status == "failed"
        call_id = started.call_response.call_id

    # Step 2: Replay unsynced turns once a healthy MongoRepository is attached
    healthy_repo = MongoRepository(_MemDB())  # type: ignore[arg-type]
    online_service = CallSimulationService(
        settings=test_settings,
        telephony=telephony,
        extractor=extractor,
        mongo_repo=healthy_repo,
    )
    with seeded_pg() as session:
        sync_res = online_service.sync_pending_to_mongo(session, call_id)
        assert sync_res.mongo_synced is True
        assert sync_res.mongo_sync_status == "synced"
        assert len(healthy_repo.get_transcript(call_id)) == 1
