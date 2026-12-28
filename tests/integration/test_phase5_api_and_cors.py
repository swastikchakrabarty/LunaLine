"""Phase 5 API & CORS verification for simulator console support endpoints."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.main import create_app


@pytest.mark.postgres
def test_phase5_cors_system_status_end_call_and_scoped_demo_reset(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # 1. Scoped CORS permits local dev UI origins and rejects unconfigured origins
        ok_cors = client.options(
            "/api/v1/system/status",
            headers={
                "Origin": "http://127.0.0.1:5173",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert ok_cors.status_code == 200
        assert ok_cors.headers.get("access-control-allow-origin") == "http://127.0.0.1:5173"

        bad_cors = client.options(
            "/api/v1/system/status",
            headers={
                "Origin": "https://untrusted.example.com",
                "Access-Control-Request-Method": "GET",
            },
        )
        assert bad_cors.headers.get("access-control-allow-origin") is None

        # 2. /api/v1/system/status exposes zero secrets and honest operational flags
        sys_res = client.get("/api/v1/system/status")
        assert sys_res.status_code == 200
        sys_body = sys_res.json()
        assert sys_body["business_timezone"] == "Asia/Kolkata"
        assert sys_body["default_target_date"] == "2026-12-29"
        assert sys_body["llm_provider_mode"] == "fake_offline"
        assert sys_body["langsmith_project"] == "lunaline-evaluation"
        assert "api_key" not in str(sys_body).lower()

        # 3. Start call -> Press 1 -> End Call early cleanly reverts tentative confirm -> pending
        start = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 1,
                "run_id": "p5-end-run",
                "call_attempt_id": "p5-end-att",
            },
        )
        assert start.status_code == 201
        call_id = start.json()["call_response"]["call_id"]

        press1 = client.post(
            f"/api/v1/calls/{call_id}/respond",
            json={"input_type": "dtmf", "dtmf_key": "1", "idempotency_key": "p5-k1"},
        )
        assert press1.status_code == 200
        assert press1.json()["booking_status"] == "confirmed"

        ended = client.post(
            f"/api/v1/calls/{call_id}/end",
            json={"reason": "Customer hung up early"},
        )
        assert ended.status_code == 200
        assert ended.json()["booking_status"] == "pending"
        assert ended.json()["call_response"]["requires_human_handoff"] is True
        assert ended.json()["call_response"]["handoff_reason"] == "call_ended_before_completion"

        ended_replay = client.post(f"/api/v1/calls/{call_id}/end", json={})
        assert ended_replay.status_code == 200
        assert ended_replay.json()["idempotent_replay"] is True

        # 4. /api/v1/demo/reset requires explicit confirm_synthetic_reset=true
        bad_reset = client.post("/api/v1/demo/reset", json={"confirm_synthetic_reset": False})
        assert bad_reset.status_code == 422

        good_reset = client.post("/api/v1/demo/reset", json={"confirm_synthetic_reset": True})
        assert good_reset.status_code == 200
        assert good_reset.json() == {
            "customers": 14,
            "technicians": 3,
            "bookings": 10,
            "waiting_list_customers": 4,
        }

    # Production environment guard blocks /api/v1/demo/reset cleanly (403 Forbidden)
    prod_settings = test_settings.model_copy(update={"app_env": "production"})
    prod_app = create_app(prod_settings)
    with TestClient(prod_app) as prod_client:
        denied = prod_client.post("/api/v1/demo/reset", json={"confirm_synthetic_reset": True})
        assert denied.status_code == 403

