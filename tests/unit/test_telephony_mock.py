"""Unit tests for the dependency-injected MockTelephonyProvider."""

from fastapi.testclient import TestClient

from lunaline.config import Settings
from lunaline.main import create_app
from lunaline.telephony import MockTelephonyProvider, OutboundTurn, TelephonyProvider


def test_mock_telephony_provider_protocol_and_history() -> None:
    provider = MockTelephonyProvider()
    assert isinstance(provider, TelephonyProvider)
    assert provider.provider_name == "mock"
    assert provider.is_ready() is True

    turn0 = provider.normalize_inbound(
        {
            "call_id": "call-sim-1",
            "caller_phone": "+1-555-8888",
            "utterance": "  Need a tune-up tomorrow  ",
        }
    )
    turn1 = provider.normalize_inbound(
        {
            "call_id": "call-sim-1",
            "caller_phone": "+1-555-8888",
            "utterance": "10am works",
        }
    )
    assert turn0.turn_index == 0
    assert turn0.utterance == "Need a tune-up tomorrow"
    assert turn1.turn_index == 1

    outbound = provider.format_outbound(
        OutboundTurn(call_id="call-sim-1", message="Confirmed", should_hangup=True)
    )
    assert outbound["provider"] == "mock"
    assert outbound["should_hangup"] is True

    receipt = provider.end_call("call-sim-1", reason="caller_hangup")
    assert receipt.reason == "caller_hangup"
    assert len(provider.get_inbound_history("call-sim-1")) == 2
    assert len(provider.get_outbound_history("call-sim-1")) == 1
    assert provider.get_end_receipt("call-sim-1") is not None


def test_fastapi_dependency_injection_uses_mock_telephony() -> None:
    custom_mock = MockTelephonyProvider()
    app = create_app(Settings(app_env="test"), telephony_provider=custom_mock)

    with TestClient(app) as client:
        live = client.get("/health/live")
        assert live.status_code == 200
        assert live.json()["telephony_provider"] == "mock"

        turn_resp = client.post(
            "/api/v1/telephony/mock/turn",
            json={
                "call_id": "call-http-1",
                "caller_phone": "+1-555-7777",
                "utterance": "Hello Luna Line",
            },
        )
        assert turn_resp.status_code == 200
        body = turn_resp.json()
        assert body["inbound"]["call_id"] == "call-http-1"
        assert body["outbound"]["provider"] == "mock"
        assert len(custom_mock.get_inbound_history("call-http-1")) == 1

        bad_resp = client.post("/api/v1/telephony/mock/turn", json={"call_id": "x"})
        assert bad_resp.status_code == 422

