"""Integration tests proving PostgreSQL atomic concurrency safety and cancellation/rebooking."""

from concurrent.futures import ThreadPoolExecutor
from datetime import UTC, datetime
from threading import Barrier

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import text
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.contracts.domain import BookingCreate, BookingStatus, SlotConflictError
from lunaline.main import create_app
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService


@pytest.mark.postgres
def test_concurrent_competing_exact_slot_reservations_allow_only_one_winner(
    seeded_pg: sessionmaker[Session],
) -> None:
    competitors = 8
    barrier = Barrier(competitors)
    start = datetime(2026, 12, 30, 14, 0, tzinfo=UTC)
    end = datetime(2026, 12, 30, 15, 0, tzinfo=UTC)

    def attempt(idx: int) -> tuple[str, str]:
        payload = BookingCreate(
            technician_id=1,
            customer_name=f"Concurrent Caller {idx}",
            customer_phone=f"+1-555-90{idx:02d}",
            service_type="Battery Diagnostic",
            start_time=start,
            end_time=end,
            call_id=f"race-exact-{idx}",
        )
        barrier.wait(timeout=10)
        with seeded_pg() as session:
            try:
                booking = BookingService.create_booking(session, payload)
                return ("booked", booking.booking_ref)
            except SlotConflictError as exc:
                return ("conflict", str(exc))

    with ThreadPoolExecutor(max_workers=competitors) as pool:
        outcomes = list(pool.map(attempt, range(competitors)))

    winners = [res for kind, res in outcomes if kind == "booked"]
    conflicts = [res for kind, res in outcomes if kind == "conflict"]

    assert len(winners) == 1
    assert len(conflicts) == competitors - 1

    with seeded_pg() as session, session.begin():
        all_tech1 = PostgresRepository.list_bookings(
            session, technician_id=1, status=BookingStatus.CONFIRMED
        )
        matching_slot = [b for b in all_tech1 if b.start_time == start and b.end_time == end]
        assert len(matching_slot) == 1
        assert matching_slot[0].booking_ref == winners[0]


@pytest.mark.postgres
def test_concurrent_overlapping_windows_allow_only_one_winner(
    seeded_pg: sessionmaker[Session],
) -> None:
    windows = [
        (datetime(2026, 12, 31, 10, 0, tzinfo=UTC), datetime(2026, 12, 31, 11, 0, tzinfo=UTC)),
        (datetime(2026, 12, 31, 10, 30, tzinfo=UTC), datetime(2026, 12, 31, 11, 30, tzinfo=UTC)),
        (datetime(2026, 12, 31, 9, 45, tzinfo=UTC), datetime(2026, 12, 31, 10, 45, tzinfo=UTC)),
        (datetime(2026, 12, 31, 10, 15, tzinfo=UTC), datetime(2026, 12, 31, 10, 45, tzinfo=UTC)),
    ]
    barrier = Barrier(len(windows))

    def attempt(idx: int) -> str:
        start, end = windows[idx]
        payload = BookingCreate(
            technician_id=2,
            customer_name=f"Overlap Caller {idx}",
            customer_phone=f"+1-555-91{idx:02d}",
            service_type="Full Tune-Up",
            start_time=start,
            end_time=end,
            call_id=f"race-overlap-{idx}",
        )
        barrier.wait(timeout=10)
        with seeded_pg() as session:
            try:
                BookingService.create_booking(session, payload)
                return "booked"
            except SlotConflictError:
                return "conflict"

    with ThreadPoolExecutor(max_workers=len(windows)) as pool:
        results = list(pool.map(attempt, range(len(windows))))

    assert results.count("booked") == 1
    assert results.count("conflict") == len(windows) - 1


@pytest.mark.postgres
def test_adjacent_and_cross_technician_slots_succeed(
    seeded_pg: sessionmaker[Session],
) -> None:
    start_a = datetime(2026, 12, 30, 16, 0, tzinfo=UTC)
    end_a = datetime(2026, 12, 30, 17, 0, tzinfo=UTC)
    end_b = datetime(2026, 12, 30, 18, 0, tzinfo=UTC)

    with seeded_pg() as session:
        b1 = BookingService.create_booking(
            session,
            BookingCreate(
                technician_id=1,
                customer_name="Adjacent One",
                customer_phone="+1-555-9201",
                service_type="Diagnostic",
                start_time=start_a,
                end_time=end_a,
            ),
        )
        b2 = BookingService.create_booking(
            session,
            BookingCreate(
                technician_id=1,
                customer_name="Adjacent Two",
                customer_phone="+1-555-9202",
                service_type="Diagnostic",
                start_time=end_a,
                end_time=end_b,
            ),
        )
        b3 = BookingService.create_booking(
            session,
            BookingCreate(
                technician_id=2,
                customer_name="Other Tech Same Time",
                customer_phone="+1-555-9203",
                service_type="Tune-Up",
                start_time=start_a,
                end_time=end_a,
            ),
        )
        assert b1.id != b2.id != b3.id


@pytest.mark.postgres
def test_cancellation_frees_slot_for_competing_rebooking(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    slot_body = {
        "technician_id": 3,
        "customer_name": "Original Caller",
        "customer_phone": "+1-555-9301",
        "service_type": "Warranty Inspection",
        "start_time": "2026-12-30T15:00:00Z",
        "end_time": "2026-12-30T16:00:00Z",
    }

    with TestClient(app) as client:
        created = client.post("/api/v1/bookings", json=slot_body)
        assert created.status_code == 201
        booking_id = created.json()["id"]

        blocked = client.post(
            "/api/v1/bookings",
            json={**slot_body, "customer_name": "Early Rival", "customer_phone": "+1-555-9302"},
        )
        assert blocked.status_code == 409

        cancelled = client.post(
            f"/api/v1/bookings/{booking_id}/cancel",
            json={"reason": "Caller rescheduled"},
        )
        assert cancelled.status_code == 200
        assert cancelled.json()["status"] == "cancelled"
        assert cancelled.json()["cancelled_at"] is not None

        competitors = 4
        barrier = Barrier(competitors)

        def rebook(idx: int) -> int:
            payload = BookingCreate(
                technician_id=3,
                customer_name=f"Rebooker {idx}",
                customer_phone=f"+1-555-94{idx:02d}",
                service_type="Warranty Inspection",
                start_time=datetime(2026, 12, 30, 15, 0, tzinfo=UTC),
                end_time=datetime(2026, 12, 30, 16, 0, tzinfo=UTC),
            )
            barrier.wait(timeout=10)
            with seeded_pg() as session:
                try:
                    BookingService.create_booking(session, payload)
                    return 201
                except SlotConflictError:
                    return 409

        with ThreadPoolExecutor(max_workers=competitors) as pool:
            statuses = list(pool.map(rebook, range(competitors)))

        assert statuses.count(201) == 1
        assert statuses.count(409) == competitors - 1

        all_tech3 = client.get("/api/v1/bookings", params={"technician_id": 3}).json()
        slot_rows = [
            row for row in all_tech3 if row["start_time"].startswith("2026-12-30T15:00:00")
        ]
        assert len(slot_rows) == 2
        assert sorted(row["status"] for row in slot_rows) == ["cancelled", "confirmed"]


@pytest.mark.postgres
def test_raw_sql_double_booking_rejected_by_database_constraint(
    seeded_pg: sessionmaker[Session],
) -> None:
    """Prove double-booking prevention is enforced by PostgreSQL even outside ORM/service code."""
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
                            'BK-RAW-CONFLICT',
                            1,
                            1,
                            'Direct SQL Intruder',
                            '+1-555-9999',
                            'Battery Diagnostic',
                            '2026-12-29T09:30:00Z',
                            '2026-12-29T10:30:00Z',
                            'confirmed'
                        )
                        """
                    )
                )
        assert "excl_bookings_active_technician_time" in str(exc_info.value)
