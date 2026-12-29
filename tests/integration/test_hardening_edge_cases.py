"""Comprehensive hardening edge-case matrix tests (Fix 5, 6, 7 & Edge Cases A-I)."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import update
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts import RescheduleRequest, StartCallRequest
from lunaline.llm.langchain_adapter import FakeStructuredChatModel, LangChainDetailExtractor
from lunaline.main import create_app
from lunaline.models.postgres import Booking, Technician, WaitingListCustomer
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService
from lunaline.services.call_simulation_service import CallSimulationService
from lunaline.services.scheduler_service import SchedulerService
from lunaline.telephony import MockTelephonyProvider


@pytest.mark.postgres
def test_edge_a_cancelled_booking_blocked_at_api_with_zero_side_effects(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    mock_provider = MockTelephonyProvider()
    app = create_app(test_settings, telephony_provider=mock_provider)
    with TestClient(app) as client:
        cancel_res = client.post("/api/v1/bookings/1/cancel", json={"reason": "Customer cancelled early"})
        assert cancel_res.status_code == 200
        assert cancel_res.json()["status"] == "cancelled"

        # Both /calls/start and /calls/simulate-scenario must reject cancelled booking cleanly
        r1 = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 1, "run_id": "run-canc-start", "call_attempt_id": "att-canc-start"},
        )
        assert r1.status_code == 409
        assert "cancelled" in r1.json()["detail"].lower()

        r2 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 1,
                "run_id": "run-canc-scen",
                "call_attempt_id": "att-canc-scen",
                "turns": [{"input_type": "dtmf", "dtmf_key": "1"}],
            },
        )
        assert r2.status_code == 409
        assert mock_provider.get_outbound_history("call-att-canc-start") == []
        assert mock_provider.get_outbound_history("call-att-canc-scen") == []

        assert client.get("/api/v1/call-responses", params={"booking_id": 1}).json() == []
        assert client.get("/api/v1/waitlist-assignments").json() == []
        b1 = next(b for b in client.get("/api/v1/bookings").json() if b["id"] == 1)
        assert b1["status"] == "cancelled"


@pytest.mark.postgres
def test_edge_b_idempotency_replays_exact_and_rejects_conflicting_payloads(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # 1. Start Call exact replay vs conflicting booking_id / run_id / no_answer
        s1 = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 1, "run_id": "idem-r1", "call_attempt_id": "idem-att-1"},
        )
        assert s1.status_code == 201
        call_id = s1.json()["call_response"]["call_id"]

        s1_dup = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 1, "run_id": "idem-r1", "call_attempt_id": "idem-att-1"},
        )
        assert s1_dup.status_code == 200
        assert s1_dup.json()["idempotent_replay"] is True

        s1_conflict_booking = client.post(
            "/api/v1/calls/start",
            json={"booking_id": 2, "run_id": "idem-r1", "call_attempt_id": "idem-att-1"},
        )
        assert s1_conflict_booking.status_code == 409

        s1_conflict_no_ans = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 1,
                "run_id": "idem-r1",
                "call_attempt_id": "idem-att-1",
                "simulate_no_answer": True,
            },
        )
        assert s1_conflict_no_ans.status_code == 409

        # 2. Call turn idempotency exact vs conflicting dtmf/text
        t1 = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "1", "idempotency_key": "tkey-1"},
        )
        assert t1.status_code == 200
        t1_replay = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "1", "idempotency_key": "tkey-1"},
        )
        assert t1_replay.status_code == 200
        assert t1_replay.json()["idempotent_replay"] is True

        t1_conflict = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "2", "idempotency_key": "tkey-1"},
        )
        assert t1_conflict.status_code == 409

        # 3. Reschedule idempotency exact vs conflicting slot/booking
        r_ok = client.post(
            "/api/v1/bookings/3/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T11:00:00Z",  # 16:30-17:30 IST open slot
                "new_end_time": "2026-12-29T12:00:00Z",
                "idempotency_key": "res-key-1",
            },
        )
        assert r_ok.status_code == 200
        assert r_ok.json()["moved"] is True

        r_replay = client.post(
            "/api/v1/bookings/3/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T11:00:00Z",
                "new_end_time": "2026-12-29T12:00:00Z",
                "idempotency_key": "res-key-1",
            },
        )
        assert r_replay.status_code == 200
        assert r_replay.json()["idempotent_replay"] is True

        r_conflict = client.post(
            "/api/v1/bookings/4/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T11:00:00Z",
                "new_end_time": "2026-12-29T12:00:00Z",
                "idempotency_key": "res-key-1",
            },
        )
        assert r_conflict.status_code == 409

        # 4. Handoff resolution exact vs conflicting action/handoff_id
        na = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 5,
                "run_id": "idem-hnd-r",
                "call_attempt_id": "idem-hnd-a",
                "simulate_no_answer": True,
            },
        )
        assert na.status_code == 201
        h_id = client.get("/api/v1/handoffs", params={"status": "open"}).json()[0]["id"]
        hr1 = client.post(
            f"/api/v1/handoffs/{h_id}/resolve",
            json={
                "action": "manual_follow_up",
                "resolved_by": "ops-1",
                "idempotency_key": "hnd-key-1",
            },
        )
        assert hr1.status_code == 200
        hr_conflict = client.post(
            f"/api/v1/handoffs/{h_id}/resolve",
            json={
                "action": "cancel_visit",
                "resolved_by": "ops-1",
                "idempotency_key": "hnd-key-1",
            },
        )
        assert hr_conflict.status_code == 409

    # 5. Concurrent duplicate start_call attempts with identical call_attempt_id never create duplicate rows
    svc = CallSimulationService(
        settings=test_settings,
        telephony=MockTelephonyProvider(),
        extractor=LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake"),
    )
    barrier = Barrier(4)

    def _concurrent_start(_idx: int) -> bool:
        barrier.wait(timeout=10)
        with seeded_pg() as session:
            _, is_new = svc.start_call(
                session,
                StartCallRequest(
                    booking_id=6,
                    run_id="conc-start-r",
                    call_attempt_id="conc-start-att",
                ),
            )
            return is_new

    with ThreadPoolExecutor(max_workers=4) as pool:
        results = list(pool.map(_concurrent_start, range(4)))
    assert results.count(True) == 1
    assert results.count(False) == 3


@pytest.mark.postgres
def test_edge_c_neha_kapoor_service_issue_mismatch_preserves_service_and_flags_review(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # BK-1009 is Neha Kapoor (booking_id=9, tech-03 Priya Nair, Microwave Heating Check)
        resched = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 9,
                "run_id": "run-neha-mismatch",
                "call_attempt_id": "att-neha-mismatch",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "3"},
                    {
                        "input_type": "text",
                        "text": "Washing machine leakage near Metro Gate, 4 pm to 5 pm",
                    },
                ],
            },
        )
        assert resched.status_code == 200
        final = resched.json()["final_state"]
        assert final["booking_status"] == "pending"
        assert final["call_response"]["outcome"] == "reschedule_details_collected"
        assert "washing machine" in (final["call_response"]["appliance_issue"] or "").lower()
        assert final["call_response"]["requires_human_handoff"] is True
        assert final["call_response"]["handoff_reason"] == "service_classification_mismatch"

        # Original booking.service_type, technician_id, and time slot are NOT overwritten silently
        bk9 = next(b for b in client.get("/api/v1/bookings").json() if b["id"] == 9)
        assert bk9["service_type"] == "Microwave Heating Check"
        assert bk9["technician_id"] == 3
        assert bk9["start_time"].startswith("2026-12-29T06:00:00")

        handoffs = client.get("/api/v1/handoffs", params={"status": "open"}).json()
        mismatch = [h for h in handoffs if h["reason_code"] == "service_classification_mismatch"]
        assert len(mismatch) == 1
        assert mismatch[0]["context_json"]["original_service_type"] == "Microwave Heating Check"
        assert "washing machine" in mismatch[0]["context_json"]["extracted_appliance_issue"].lower()

        # Valid same-category issue on BK-1001 ("Washing Machine Service") does NOT raise false mismatch
        same_cat = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 1,
                "run_id": "run-same-cat",
                "call_attempt_id": "att-same-cat",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Washing machine not draining, near Apollo Pharmacy, 10 am"},
                ],
            },
        )
        assert same_cat.status_code == 200
        sc_final = same_cat.json()["final_state"]
        assert sc_final["call_response"]["outcome"] == "confirmed_with_details"
        assert sc_final["call_response"]["requires_human_handoff"] is False


@pytest.mark.postgres
def test_edge_d_waitlist_empty_inactive_tech_specialty_tiebreak_and_full_slots(
    seeded_pg: sessionmaker[Session],
) -> None:
    # 1. No cancelled/freed slots -> assigned=[] cleanly
    with seeded_pg() as session:
        empty_run = SchedulerService.assign_waitlist_for_released_slots(session, run_id="wl-none-freed")
        assert empty_run.assigned == []

    # 2. Deactivate technician 1, cancel BK-1001 -> waitlist must NOT assign to inactive tech
    with seeded_pg() as session:
        with session.begin():
            session.execute(update(Technician).where(Technician.id == 1).values(is_active=False))
        BookingService.cancel_booking(session, 1, reason="Test inactive tech")
        inact = SchedulerService.assign_waitlist_for_released_slots(session, released_booking_id=1)
        assert inact.assigned == []
        assert any("unavailable" in r.lower() for r in inact.skipped_reasons)

    # 3. Same-priority specialty tie-break + flagging cross-specialty Noah fallback + zero remaining waitlist
    with seeded_pg() as session:
        with session.begin():
            session.execute(update(Technician).where(Technician.id == 1).values(is_active=True))
            # Clear priority 1 Kendra & elevate both P2/flexible entries cleanly to test tie-break
            session.execute(
                update(WaitingListCustomer)
                .where(WaitingListCustomer.id == 1)
                .values(status="cancelled")
            )
            session.execute(
                update(WaitingListCustomer)
                .where(WaitingListCustomer.id == 4)
                .values(priority=2, preferred_technician_id=None)
            )
        # Cancel BK-1006 (tech 2: Refrigeration & Cooling, 11:00-12:00 IST) -> Liam prefers 13:00-17:00 IST,
        # so flexible Noah (Dishwasher = kitchen) fills tech 2 and triggers explicit specialty_review flag
        BookingService.cancel_booking(session, 6, reason="Test cross-specialty review")
        wl_cross = SchedulerService.assign_waitlist_for_released_slots(session, released_booking_id=6)
        assert len(wl_cross.assigned) == 1
        assert "specialty_review" in wl_cross.new_bookings[0].notes
        assert "specialty_review" in wl_cross.decisions[0].reason

        # Mark remaining waitlist cancelled -> zero waiting-list entries edge case
        with session.begin():
            session.execute(
                update(WaitingListCustomer)
                .where(WaitingListCustomer.status == "waiting")
                .values(status="cancelled")
            )
        BookingService.cancel_booking(session, 2, reason="Test empty waitlist")
        no_wl = SchedulerService.assign_waitlist_for_released_slots(session, released_booking_id=2)
        assert no_wl.assigned == []
        assert any("No eligible waiting-list customer" in r for r in no_wl.skipped_reasons)


@pytest.mark.postgres
def test_edge_h_and_i_time_boundaries_business_hours_opt_out_no_phone_and_live_health(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
    mongo_reachable: bool,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Business hours rejection (20:00-21:00 IST == 14:30-15:30Z) & cross-date overnight (23:30 IST -> 00:30 IST)
        late = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T14:30:00Z",
                "new_end_time": "2026-12-29T15:30:00Z",
                "idempotency_key": "late-bh-1",
            },
        )
        assert late.status_code == 200
        assert late.json()["moved"] is False
        assert late.json()["decision"]["rule_code"] == "RULE_BUSINESS_HOURS_GUARD"
        assert late.json()["booking"]["start_time"].startswith("2026-12-29T03:30:00")

        overnight = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T18:00:00Z",  # 23:30 IST
                "new_end_time": "2026-12-29T19:00:00Z",    # 00:30 IST Dec 30
                "idempotency_key": "overnight-bh-1",
            },
        )
        assert overnight.status_code == 200
        assert overnight.json()["moved"] is False
        assert overnight.json()["decision"]["rule_code"] == "RULE_BUSINESS_HOURS_GUARD"

        # Invalid duration end <= start -> 422
        bad_dur = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T10:00:00Z",
                "new_end_time": "2026-12-29T10:00:00Z",
            },
        )
        assert bad_dur.status_code == 422

        # Fix 7: Opt-out error detail must NEVER expose customer phone (+1-555-0208)
        opt = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 8,
                "run_id": "opt-privacy-1",
                "call_attempt_id": "att-opt-privacy-1",
                "turns": [{"input_type": "text", "text": "Do not call me again"}],
            },
        )
        assert opt.status_code == 200
        blocked = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 8,
                "run_id": "opt-privacy-2",
                "call_attempt_id": "att-opt-privacy-2",
            },
        )
        assert blocked.status_code == 409
        detail = blocked.json()["detail"]
        assert "555-0208" not in detail
        assert "CUST-1008" in detail
        assert "BK-1008" in detail

        # When real MongoDB is reachable, /health MUST return 200 ok
        if mongo_reachable:
            h = client.get("/health")
            assert h.status_code == 200
            assert h.json()["status"] == "ok"
            assert h.json()["postgres"]["ok"] is True
            assert h.json()["mongo"]["ok"] is True

