"""Phase 4 expanded mandatory 8-case integration matrix (English + Hindi) against PostgreSQL."""

from fastapi.testclient import TestClient
import pytest
from sqlalchemy.orm import Session, sessionmaker

from lunaline.config import Settings
from lunaline.main import create_app
from lunaline.repositories.postgres_repo import PostgresRepository


@pytest.mark.postgres
def test_phase4_mandatory_8_cases_bilingual_and_db_assertions(
    seeded_pg: sessionmaker[Session],
    test_settings: Settings,
) -> None:
    app = create_app(test_settings)
    with TestClient(app) as client:
        # Case 1: Input '7' -> invalid recorded, bounded retry -> invalid_input_exhausted
        c1 = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 1,
                "run_id": "p4-case1-en",
                "call_attempt_id": "p4-att1-en",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "7"},
                    {"input_type": "dtmf", "dtmf_key": "7"},
                    {"input_type": "dtmf", "dtmf_key": "7"},
                ],
            },
        )
        assert c1.status_code == 200
        b1 = c1.json()["final_state"]
        assert b1["booking_status"] == "pending"
        assert b1["call_response"]["dtmf_key"] == "7"
        assert b1["call_response"]["outcome"] == "invalid_input_exhausted"
        assert b1["call_response"]["requires_human_handoff"] is True
        assert b1["turns"][1]["route"] == "clarify"
        assert b1["turns"][-1]["route"] == "end"

        # Case 2: No answer -> no false confirmation, pending & handoff persisted
        c2 = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 2,
                "run_id": "p4-case2",
                "call_attempt_id": "p4-att2",
                "simulate_no_answer": True,
            },
        )
        assert c2.status_code == 201
        assert c2.json()["booking_status"] == "pending"
        assert c2.json()["call_response"]["outcome"] == "no_answer"
        assert c2.json()["next_route"] == "human_escalation"

        # Case 3 (EN): Confirm then "Actually, I will not be home" -> cleared confirmation
        c3_en = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 3,
                "run_id": "p4-case3-en",
                "call_attempt_id": "p4-att3-en",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Actually, I will not be home"},
                ],
            },
        )
        assert c3_en.status_code == 200
        b3_en = c3_en.json()["final_state"]
        assert b3_en["booking_status"] == "pending"
        assert b3_en["call_response"]["intent"] == "changed_mind"
        assert b3_en["call_response"]["outcome"] == "changed_mind"

        # Case 3 (Hindi): Confirm then "मैं कल घर पर नहीं रहूँगा" -> cleared confirmation
        c3_hi = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 4,
                "run_id": "p4-case3-hi",
                "call_attempt_id": "p4-att3-hi",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "मैं कल घर पर नहीं रहूँगा"},
                ],
            },
        )
        assert c3_hi.status_code == 200
        b3_hi = c3_hi.json()["final_state"]
        assert b3_hi["booking_status"] == "pending"
        assert b3_hi["call_response"]["intent"] == "changed_mind"

        # Case 4 (EN + Hindi): "Come sometime after lunch, maybe" & "लंच के बाद शायद" -> no invented slot
        c4_en = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 5,
                "run_id": "p4-case4-en",
                "call_attempt_id": "p4-att4-en",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "Washing machine issue near City Plaza, Come sometime after lunch, maybe"},
                    {"input_type": "text", "text": "लंच के बाद शायद"},
                    {"input_type": "text", "text": "after lunch, maybe"},
                ],
            },
        )
        assert c4_en.status_code == 200
        b4 = c4_en.json()["final_state"]
        assert b4["call_response"]["is_time_uncertain"] is True
        assert b4["call_response"]["preferred_window_start"] is None
        assert b4["call_response"]["outcome"] == "human_handoff"
        assert b4["call_response"]["handoff_reason"] == "ambiguous_preferred_time"

        # Case 5: Already-full slot reschedule -> preserved original + valid open alternatives
        c5 = client.post(
            "/api/v1/bookings/5/reschedule",
            json={
                "technician_id": 2,
                "new_start_time": "2026-12-29T05:30:00Z",  # 11:00-12:00 IST occupied by BK-1006
                "new_end_time": "2026-12-29T06:30:00Z",
                "run_id": "p4-case5",
            },
        )
        assert c5.status_code == 200
        b5 = c5.json()
        assert b5["moved"] is False
        assert b5["booking"]["start_time"].startswith("2026-12-29T04:00:00")
        assert len(b5["alternative_slots"]) >= 1
        assert b5["decision"]["rule_code"] == "RULE_RESCHEDULE_CONFLICT_ALTERNATIVES"

        # Case 6 (EN + Hindi): Burning smell -> urgent human escalation with zero DIY advice
        c6_en = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 6,
                "run_id": "p4-case6-en",
                "call_attempt_id": "p4-att6-en",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "There is a burning smell from the fridge"},
                ],
            },
        )
        assert c6_en.status_code == 200
        b6_en = c6_en.json()["final_state"]
        assert b6_en["call_response"]["urgency"] == "urgent"
        assert b6_en["call_response"]["outcome"] == "urgent_escalation"
        assert "unplug" not in b6_en["turns"][-1]["response_text"].lower()

        c6_hi = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 7,
                "run_id": "p4-case6-hi",
                "call_attempt_id": "p4-att6-hi",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "फ्रिज से जलने की बदबू आ रही है"},
                ],
            },
        )
        assert c6_hi.status_code == 200
        b6_hi = c6_hi.json()["final_state"]
        assert b6_hi["call_response"]["urgency"] == "urgent"
        assert b6_hi["call_response"]["outcome"] == "urgent_escalation"

        # Case 7 (EN + Hindi): Unknown repair price -> RAG abstains, no fabricated rupees/dollars
        c7_en = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 8,
                "run_id": "p4-case7-en",
                "call_attempt_id": "p4-att7-en",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "What is the unknown repair price for a compressor?"},
                ],
            },
        )
        assert c7_en.status_code == 200
        b7_en = c7_en.json()["final_state"]
        assert b7_en["call_response"]["outcome"] == "faq_handoff"
        assert b7_en["call_response"]["requires_human_handoff"] is True
        assert "299" not in b7_en["turns"][-1]["response_text"]

        c7_hi = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 9,
                "run_id": "p4-case7-hi",
                "call_attempt_id": "p4-att7-hi",
                "turns": [
                    {"input_type": "dtmf", "dtmf_key": "1"},
                    {"input_type": "text", "text": "रिपेयर का कितना खर्च आएगा?"},
                ],
            },
        )
        assert c7_hi.status_code == 200
        b7_hi = c7_hi.json()["final_state"]
        assert b7_hi["call_response"]["outcome"] == "faq_handoff"
        assert "299" not in b7_hi["turns"][-1]["response_text"]

        # Case 8 (EN exact wording + Hindi): "Do not call me again" & "मुझे दोबारा कॉल मत करना"
        c8_en = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 10,
                "run_id": "p4-case8-en",
                "call_attempt_id": "p4-att8-en",
                "turns": [{"input_type": "text", "text": "Do not call me again"}],
            },
        )
        assert c8_en.status_code == 200
        assert c8_en.json()["final_state"]["customer_do_not_call"] is True
        assert c8_en.json()["final_state"]["call_response"]["outcome"] == "opted_out"

        blocked = client.post(
            "/api/v1/calls/start",
            json={
                "booking_id": 10,
                "run_id": "p4-case8-retry",
                "call_attempt_id": "p4-att8-retry",
            },
        )
        assert blocked.status_code == 409

        # Also assert Hindi opt-out on customer 1 directly through Case 1's subsequent attempt
        c8_hi = client.post(
            "/api/v1/calls/simulate-scenario",
            json={
                "booking_id": 1,
                "run_id": "p4-case8-hi",
                "call_attempt_id": "p4-att8-hi",
                "turns": [{"input_type": "text", "text": "मुझे दोबारा कॉल मत करना"}],
            },
        )
        assert c8_hi.status_code == 200
        assert c8_hi.json()["final_state"]["customer_do_not_call"] is True

    # Final PostgreSQL audit assertions across scheduling_decisions and human_handoffs
    with seeded_pg() as session, session.begin():
        handoffs = PostgresRepository.list_human_handoffs(session, status="open")
        decisions = PostgresRepository.list_scheduling_decisions(session)
        assert any(h.reason_code == "urgent_appliance_hazard" for h in handoffs)
        assert any(h.reason_code == "faq_unknown_repair_cost" for h in handoffs)
        assert any(h.reason_code == "ambiguous_preferred_time" for h in handoffs)
        assert any(d.rule_code == "RULE_OPT_OUT_BLOCK" for d in decisions)
        assert any(d.rule_code == "RULE_CHANGED_MIND_CLEAR" for d in decisions)

