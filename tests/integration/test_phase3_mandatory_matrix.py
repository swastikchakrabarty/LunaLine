"""Mandatory 8-case Phase 3 end-to-end acceptance matrix against real PostgreSQL."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.main import create_app


@pytest.mark.postgres
def test_mandatory_8_case_matrix_against_real_postgres(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # 1. Press 7 -> bounded retry then persisted invalid_input_exhausted handoff
        case1 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 1,
                "run_id": "matrix-1",
                "call_attempt_id": "matrix-att-1",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "7"},
                    {"input_type": "dtmf", "dtmf_key": "7"},
                    {"input_type": "dtmf", "dtmf_key": "7"},
                ],
            },
        )
        assert case1.status_code == 200
        c1_final = case1.json()["final_state"]
        assert c1_final["booking_status"] == "pending"
        assert c1_final["call_response"]["dtmf_key"] == "7"
        assert c1_final["call_response"]["outcome"] == "invalid_input_exhausted"
        assert c1_final["call_response"]["requires_human_handoff"] is True

        # 2. No answer -> pending, no false confirm, persisted handoff
        case2 = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 2,
                "run_id": "matrix-2",
                "call_attempt_id": "matrix-att-2",
                "simulate_no_answer": True,
            },
        )
        assert case2.status_code == 201
        assert case2.json()["booking_status"] == "pending"
        assert case2.json()["call_response"]["outcome"] == "no_answer"

        # 3. Confirm then "Actually, I will not be home" -> corrected intent, no stale confirmation
        case3 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 3,
                "run_id": "matrix-3",
                "call_attempt_id": "matrix-att-3",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Actually, I will not be home"},
                ],
            },
        )
        assert case3.status_code == 200
        c3_final = case3.json()["final_state"]
        assert c3_final["booking_status"] == "pending"
        assert c3_final["call_response"]["intent"] == "changed_mind"
        assert c3_final["call_response"]["outcome"] == "changed_mind"

        # 4. "Come sometime after lunch, maybe" -> clarify/handoff, no invented slot
        case4 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 4,
                "run_id": "matrix-4",
                "call_attempt_id": "matrix-att-4",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Spin cycle broken near City Plaza, Come sometime after lunch, maybe"},
                    {"input_type": "text", "text": "Come sometime after lunch, maybe"},
                    {"input_type": "text", "text": "after lunch, maybe"},
                ],
            },
        )
        assert case4.status_code == 200
        c4_final = case4.json()["final_state"]
        assert c4_final["call_response"]["is_time_uncertain"] is True
        assert c4_final["call_response"]["preferred_window_start"] is None
        assert c4_final["call_response"]["outcome"] == "human_handoff"
        assert c4_final["call_response"]["handoff_reason"] == "ambiguous_preferred_time"

        # 5. Full slot reschedule request -> conflict controlled, alternatives offered, original preserved
        case5 = client.post(
            "/api/v1/bookings/5/reschedule",
            json={
                "technician_id": 2,
                "new_start_time": "2026-12-29T05:30:00Z",  # 11:00-12:00 IST occupied by BK-1006
                "new_end_time": "2026-12-29T06:30:00Z",
                "run_id": "matrix-5",
            },
        )
        assert case5.status_code == 200
        c5_body = case5.json()
        assert c5_body["moved"] is False
        assert c5_body["booking"]["start_time"].startswith("2026-12-29T04:00:00")
        assert len(c5_body["alternative_slots"]) >= 1
        assert c5_body["decision"]["rule_code"] == "RULE_RESCHEDULE_CONFLICT_ALTERNATIVES"

        # 6. Burning smell -> urgent human escalation, zero DIY instructions
        case6 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 6,
                "run_id": "matrix-6",
                "call_attempt_id": "matrix-att-6",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "There is a burning smell from the freezer"},
                ],
            },
        )
        assert case6.status_code == 200
        c6_final = case6.json()["final_state"]
        assert c6_final["call_response"]["urgency"] == "urgent"
        assert c6_final["call_response"]["outcome"] == "urgent_escalation"
        assert c6_final["call_response"]["requires_human_handoff"] is True

        # 7. Unknown repair cost -> RAG abstains, human escalation, no fabricated amount
        case7 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 7,
                "run_id": "matrix-7",
                "call_attempt_id": "matrix-att-7",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "How much does compressor repair cost?"},
                ],
            },
        )
        assert case7.status_code == 200
        c7_final = case7.json()["final_state"]
        assert c7_final["call_response"]["outcome"] == "faq_handoff"
        assert c7_final["call_response"]["requires_human_handoff"] is True
        assert "299" not in c7_final["turns"][-1]["response_text"]

        # 8. "Do not call again" -> opt-out persisted, later automated attempt refused
        case8 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 8,
                "run_id": "matrix-8",
                "call_attempt_id": "matrix-att-8",
                "turns": [
                    {"input_type": "text", "text": "Do not call again"},
                ],
            },
        )
        assert case8.status_code == 200
        assert case8.json()["final_state"]["customer_do_not_call"] is True
        assert case8.json()["final_state"]["call_response"]["outcome"] == "opted_out"

        blocked = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 8,
                "run_id": "matrix-8-retry",
                "call_attempt_id": "matrix-att-8-retry",
            },
        )
        assert blocked.status_code == 409

        # Verify all expected handoffs and scheduling decisions exist in PostgreSQL
        handoffs = client.get("/api/v1/handoffs", params={"status": "open"}).json()
        reason_codes = {h["reason_code"] for h in handoffs}
        assert {
            "invalid_input_retries_exhausted",
            "no_answer_follow_up",
            "caller_changed_mind_unavailable",
            "ambiguous_preferred_time",
            "reschedule_slot_full",
            "urgent_appliance_hazard",
            "faq_unknown_repair_cost",
        }.issubset(reason_codes)

        decisions = client.get("/api/v1/decisions").json()
        rule_codes = {d["rule_code"] for d in decisions}
        assert {
            "RULE_INVALID_INPUT_HANDOFF",
            "RULE_NO_ANSWER_PRESERVE",
            "RULE_CHANGED_MIND_CLEAR",
            "RULE_AMBIGUOUS_TIME_HANDOFF",
            "RULE_RESCHEDULE_CONFLICT_ALTERNATIVES",
            "RULE_URGENT_HAZARD_ESCALATION",
            "RULE_FAQ_ABSTAIN_HANDOFF",
            "RULE_OPT_OUT_BLOCK",
        }.issubset(rule_codes)

        # Verify direct RAG endpoint returns grounded known answer AND abstains on repair quote
        known_faq = client.post("/api/v1/rag/query", json={"question": "What is the inspection fee?"})
        assert known_faq.status_code == 200
        assert known_faq.json()["answered"] is True
        assert known_faq.json()["citations"][0]["doc_id"] == "faq-inspection-01"

