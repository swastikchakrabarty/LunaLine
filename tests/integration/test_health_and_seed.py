"""Integration tests verifying Phase 1 seed counts, API reads, and health endpoints."""

import pytest
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.db.seed import seed_database
from lunaline.main import create_app


@pytest.mark.postgres
def test_seed_produces_exact_phase1_counts_and_is_idempotent(
    pg_session_factory: sessionmaker[Session],
) -> None:
    with pg_session_factory() as session:
        summary = seed_database(session, reset=True)
    assert summary.customers == 14
    assert summary.technicians == 3
    assert summary.bookings == 10
    assert summary.waiting_list_customers == 4

    with pg_session_factory() as session:
        idempotent = seed_database(session, reset=False)
    assert idempotent == summary


@pytest.mark.postgres
def test_health_and_seeded_api_endpoints(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
    mongo_reachable: bool,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200
        assert live.json()["status"] == "alive"

        health = client.get("/health")
        expected_code = 200 if mongo_reachable else 503
        assert health.status_code == expected_code
        payload = health.json()
        assert payload["postgres"]["ok"] is True
        assert payload["mongo"]["ok"] is mongo_reachable
        assert payload["status"] == ("ok" if mongo_reachable else "degraded")

        techs = client.get("/api/v1/technicians")
        assert techs.status_code == 200
        assert len(techs.json()) == 3

        bookings = client.get("/api/v1/bookings")
        assert bookings.status_code == 200
        booking_rows = bookings.json()
        assert len(booking_rows) == 10
        assert sum(1 for row in booking_rows if row["status"] == "pending") == 10
        assert sum(1 for row in booking_rows if row["status"] == "cancelled") == 0

        waitlist = client.get("/api/v1/waiting-list")
        assert waitlist.status_code == 200
        assert len(waitlist.json()) == 4

