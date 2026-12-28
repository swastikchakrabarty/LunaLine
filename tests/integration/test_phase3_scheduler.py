"""Integration tests for deterministic scheduling, waitlist assignment, concurrency, and handoff resolution."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

from fastapi.testclient import TestClient
import pytest
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts import (
    HumanHandoffResolveRequest,
    RescheduleRequest,
)
from lunaline.main import create_app
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService
from lunaline.services.scheduler_service import SchedulerService


@pytest.mark.postgres
def test_tomorrow_schedule_and_atomic_reschedule_plus_full_slot_conflict(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        sched = client.get("/api/v1/schedule/tomorrow", params={"target_date": "2026-12-29"})
        assert sched.status_code == 200
        body = sched.json()
        assert body["business_timezone"] == "Asia/Kolkata"
        assert body["total_active_visits"] == 10
        assert body["total_cancelled_visits"] == 0
        assert len(body["technicians"]) == 3
        first_visit = body["technicians"][0]["active_visits"][0]
        assert first_visit["start_time_ist"].endswith("+05:30")

        # Attempt reschedule into FULL slot (BK-1002 on tech 1: 10:30-11:30 IST == 05:00-06:00Z)
        full_move = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T05:00:00Z",
                "new_end_time": "2026-12-29T06:00:00Z",
                "idempotency_key": "resched-full-1",
            },
        )
        assert full_move.status_code == 200
        full_body = full_move.json()
        assert full_body["moved"] is False
        # Original booking BK-1001 preserved untouched (03:30-04:30Z, pending)
        assert full_body["booking"]["start_time"].startswith("2026-12-29T03:30:00")
        assert full_body["booking"]["status"] == "pending"
        assert full_body["decision"]["rule_code"] == "RULE_RESCHEDULE_CONFLICT_ALTERNATIVES"
        assert len(full_body["alternative_slots"]) >= 1
        assert full_body["handoff"] is not None
        assert full_body["handoff"]["reason_code"] == "reschedule_slot_full"

        # Replaying the same reschedule idempotency key returns cached decision cleanly
        full_replay = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": 1,
                "new_start_time": "2026-12-29T05:00:00Z",
                "new_end_time": "2026-12-29T06:00:00Z",
                "idempotency_key": "resched-full-1",
            },
        )
        assert full_replay.status_code == 200
        assert full_replay.json()["idempotent_replay"] is True
        assert full_replay.json()["decision"]["id"] == full_body["decision"]["id"]

        # Now reschedule into a genuinely available alternative slot from the returned list
        alt = full_body["alternative_slots"][0]
        good_move = client.post(
            "/api/v1/bookings/1/reschedule",
            json={
                "technician_id": alt["technician_id"],
                "new_start_time": alt["start_time"],
                "new_end_time": alt["end_time"],
                "idempotency_key": "resched-good-1",
            },
        )
        assert good_move.status_code == 200
        assert good_move.json()["moved"] is True
        assert good_move.json()["booking"]["status"] == "confirmed"
        assert good_move.json()["decision"]["rule_code"] == "RULE_RESCHEDULE_ATOMIC_MOVE"


@pytest.mark.postgres
def test_freed_slot_waitlist_assignment_priority_and_no_double_consume(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Cancel BK-1001 (tech 1, 09:00-10:00 IST == 03:30-04:30Z)
        cancel = client.post("/api/v1/bookings/1/cancel", json={"reason": "Customer cancelled"})
        assert cancel.status_code == 200

        # Run waitlist assignment -> priority 1 Kendra Morales (tech 1, 09:00-12:00 IST) is chosen
        assigned = client.post(
            "/api/v1/schedule/assign-waitlist",
            json={"released_booking_id": 1, "run_id": "run-wl-1"},
        )
        assert assigned.status_code == 200
        ab = assigned.json()
        assert len(ab["assigned"]) == 1
        assert ab["assigned"][0]["waitlist_id"] == 1
        # Simulation explicitly leaves newly assigned booking as 'pending' (no implied consent)
        assert ab["assigned"][0]["assigned_status"] == "pending"
        assert ab["new_bookings"][0]["status"] == "pending"
        assert ab["decisions"][0]["rule_code"] == "RULE_WAITLIST_PRIORITY_FIFO"

        # Re-running assign-waitlist does NOT double-consume waitlist or double-assign freed slot
        second = client.post(
            "/api/v1/schedule/assign-waitlist",
            json={"released_booking_id": 1, "run_id": "run-wl-2"},
        )
        assert second.status_code == 200
        assert second.json()["assigned"] == []


@pytest.mark.postgres
def test_concurrent_waitlist_assignment_never_double_consumes_entry(
    seeded_pg: sessionmaker[Session],
) -> None:
    # Cancel two slots on technician 1 (BK-1001 and BK-1002) -> Kendra (tech 1) + Noah (flexible) eligible
    with seeded_pg() as session:
        BookingService.cancel_booking(session, 1, reason="Test release 1")
    with seeded_pg() as session:
        BookingService.cancel_booking(session, 2, reason="Test release 2")

    workers = 6
    barrier = Barrier(workers)

    def run_assign(idx: int) -> int:
        released_id = 1 if idx % 2 == 0 else 2
        barrier.wait(timeout=10)
        with seeded_pg() as session:
            res = SchedulerService.assign_waitlist_for_released_slots(
                session,
                released_booking_id=released_id,
                run_id=f"race-wl-{idx}",
            )
            return len(res.assigned)

    with ThreadPoolExecutor(max_workers=workers) as pool:
        counts = list(pool.map(run_assign, range(workers)))

    assert sum(counts) == 2

    with seeded_pg() as session, session.begin():
        assignments = PostgresRepository.list_waitlist_assignments(session)
        assert len(assignments) == 2
        assert len({a.waitlist_id for a in assignments}) == 2
        assert len({a.released_booking_id for a in assignments}) == 2


@pytest.mark.postgres
def test_concurrent_reschedule_to_same_open_slot_allows_only_one_move(
    seeded_pg: sessionmaker[Session],
) -> None:
    # Target open slot on tech 1: 16:30-17:30 IST (11:00Z-12:00Z)
    target_start = datetime(2026, 12, 29, 11, 0, tzinfo=UTC)
    target_end = datetime(2026, 12, 29, 12, 0, tzinfo=UTC)
    booking_ids = [1, 2, 3, 4]
    barrier = Barrier(len(booking_ids))

    def move(bid: int) -> bool:
        barrier.wait(timeout=10)
        with seeded_pg() as session:
            res = SchedulerService.reschedule_booking(
                session,
                bid,
                RescheduleRequest(
                    technician_id=1,
                    new_start_time=target_start,
                    new_end_time=target_end,
                    run_id=f"race-move-{bid}",
                    create_handoff_on_conflict=False,
                ),
            )
            return res.moved

    with ThreadPoolExecutor(max_workers=len(booking_ids)) as pool:
        outcomes = list(pool.map(move, booking_ids))

    assert outcomes.count(True) == 1
    assert outcomes.count(False) == len(booking_ids) - 1

    # Direct raw SQL double-book bypass still rejected by PostgreSQL GiST exclusion constraint
    with seeded_pg() as session:
        with pytest.raises(IntegrityError) as exc_info:
            with session.begin():
                session.execute(
                    text(
                        """
                        INSERT INTO bookings (
                            booking_ref, customer_id, technician_id, customer_name, customer_phone,
                            service_type, start_time, end_time, status
                        ) VALUES (
                            'BK-SQL-BYPASS', 1, 1, 'Bypass', '+1-555-7777',
                            'Check', '2026-12-29T11:00:00Z', '2026-12-29T12:00:00Z', 'confirmed'
                        )
                        """
                    )
                )
        assert "excl_bookings_active_technician_time" in str(exc_info.value)


@pytest.mark.postgres
def test_human_handoff_resolution_and_idempotency(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Trigger no_answer handoff on booking 7
        start = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 7,
                "run_id": "run-hnd-1",
                "call_attempt_id": "att-hnd-1",
                "simulate_no_answer": True,
            },
        )
        assert start.status_code == 201

        handoffs = client.get("/api/v1/handoffs", params={"status": "open"}).json()
        assert len(handoffs) == 1
        hid = handoffs[0]["id"]

        # Resolve idempotently by moving to free slot 16:30-17:30 IST (11:00Z-12:00Z) on tech 2
        res1 = client.post(
            f"/api/v1/handoffs/{hid}/resolve",
            json={
                "action": "reschedule_visit",
                "resolved_by": "ops-supervisor-1",
                "notes": "Customer confirmed new evening slot on callback",
                "new_technician_id": 2,
                "new_start_time": "2026-12-29T11:00:00Z",
                "new_end_time": "2026-12-29T12:00:00Z",
                "idempotency_key": "resolve-hnd-1",
            },
        )
        assert res1.status_code == 200
        assert res1.json()["idempotent_replay"] is False
        assert res1.json()["handoff"]["status"] == "resolved"
        assert res1.json()["booking"]["status"] == "confirmed"
        assert res1.json()["decision"]["rule_code"] == "RULE_HUMAN_RESCHEDULE_VISIT"

        # Exact replay returns idempotent_replay=True
        replay = client.post(
            f"/api/v1/handoffs/{hid}/resolve",
            json={
                "action": "reschedule_visit",
                "resolved_by": "ops-supervisor-1",
                "new_technician_id": 2,
                "new_start_time": "2026-12-29T11:00:00Z",
                "new_end_time": "2026-12-29T12:00:00Z",
                "idempotency_key": "resolve-hnd-1",
            },
        )
        assert replay.status_code == 200
        assert replay.json()["idempotent_replay"] is True

        # Second resolution attempt with a NEW key fails with 409 Conflict
        dup = client.post(
            f"/api/v1/handoffs/{hid}/resolve",
            json={
                "action": "cancel_visit",
                "resolved_by": "ops-supervisor-2",
                "idempotency_key": "resolve-hnd-2",
            },
        )
        assert dup.status_code == 409

