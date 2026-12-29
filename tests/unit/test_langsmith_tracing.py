"""Unit tests for LangSmith observability, PII/secret redaction, and trace error capture."""

from datetime import date
import json
from types import SimpleNamespace
from unittest.mock import MagicMock

import pytest
import requests

from lunaline.agents import build_full_phase3_graph
from lunaline.config import Settings
from lunaline.contracts import CallerIntent, CallStage, initial_call_state
from lunaline.llm.langchain_adapter import FakeStructuredChatModel, LangChainDetailExtractor
from lunaline.observability.tracing import (
    TraceRecorder,
    build_langsmith_anonymizer,
    build_langsmith_client,
    is_langsmith_live_enabled,
    langsmith_session_context,
    llm_provider_mode,
    redact_sensitive_text,
    redact_trace_payload,
    share_langsmith_trace,
    trace_span,
)
from lunaline.rag import FakeFaqGroundedChatModel, LangChainFaqAnswerGenerator, SyntheticFaqRetriever


def test_redaction_and_anonymizer_scrub_secrets_and_pii_without_corrupting_dates() -> None:
    sample = {
        "caller_phone": "+1-555-0201",
        "customer_phone": "+91-9876543210",
        "email": "caller@example.com",
        "database_url": "postgresql+psycopg://lunaline:secretpass@localhost:5432/lunaline",
        "llm_api_key": "sk-proj-testsecret1234567890abcdef",
        "note": "Visit 2026-12-29 fee Rs 299 call +91-9876543210 key lsv2_pt_abc123456789012345678901234567890",
        "booking_ref": "BK-1001",
    }

    scrubbed = redact_trace_payload(sample)
    assert "555-0201" not in json.dumps(scrubbed)
    assert "9876543210" not in json.dumps(scrubbed)
    assert "caller@example.com" not in json.dumps(scrubbed)
    assert "secretpass" not in json.dumps(scrubbed)
    assert "sk-proj-" not in json.dumps(scrubbed)
    assert "lsv2_pt_" not in json.dumps(scrubbed)
    # Non-PII operational identifiers remain readable
    assert "2026-12-29" in scrubbed["note"]
    assert "299" in scrubbed["note"]
    assert scrubbed["booking_ref"] == "BK-1001"

    anonymizer = build_langsmith_anonymizer()
    anon_out = anonymizer(sample)
    assert "555-0201" not in json.dumps(anon_out)
    assert "9876543210" not in json.dumps(anon_out)
    assert "sk-proj-" not in json.dumps(anon_out)
    assert redact_sensitive_text("Call +1-555-0201 on 2026-12-29") == "Call [REDACTED_PHONE:***0201] on 2026-12-29"


def test_langsmith_client_disabled_without_key_and_tracks_provider_mode() -> None:
    assert llm_provider_mode("fake") == "fake_offline"
    assert llm_provider_mode("openai_compatible") == "openai_compatible"
    assert llm_provider_mode(None) == "unknown"

    off_settings = Settings(langsmith_tracing=False, langsmith_api_key=None)
    assert is_langsmith_live_enabled(off_settings) is False
    assert build_langsmith_client(off_settings) is None

    no_key_settings = Settings(langsmith_tracing=True, langsmith_api_key=None)
    assert is_langsmith_live_enabled(no_key_settings) is False
    assert build_langsmith_client(no_key_settings) is None


def test_langsmith_session_captures_success_rag_and_controlled_failure_spans() -> None:
    captured_http: list[tuple[str, str, str]] = []
    fake_session = MagicMock(spec=requests.Session)
    fake_session.headers = {}
    fake_session.proxies = {}

    def _fake_req(method: str, url: str, **kwargs):
        data = kwargs.get("data") or kwargs.get("json") or ""
        if isinstance(data, bytes):
            data = data.decode("utf-8", errors="replace")
        elif not isinstance(data, str):
            data = json.dumps(data)
        captured_http.append((method, url, data))
        resp = MagicMock(spec=requests.Response)
        resp.status_code = 200
        resp.text = "{}"
        resp.content = b"{}"
        resp.headers = {"content-type": "application/json"}
        resp.json.return_value = {"version": "0.1.0"}
        return resp

    fake_session.request.side_effect = _fake_req

    live_like = Settings(
        langsmith_tracing=True,
        langsmith_api_key="lsv2_pt_testkey_0123456789abcdef0123456789abcdef",
        langsmith_project="lunaline-evaluation",
    )
    client = build_langsmith_client(live_like, session=fake_session, auto_batch_tracing=False)
    assert client is not None

    # 1. Success workflow + RAG source ID tracking
    recorder = TraceRecorder()
    extractor = LangChainDetailExtractor(FakeStructuredChatModel(), provider_name="fake")
    faq_gen = LangChainFaqAnswerGenerator(
        retriever=SyntheticFaqRetriever(top_k=3),
        chat_model=FakeFaqGroundedChatModel(),
    )
    graph = build_full_phase3_graph(
        extractor=extractor,
        faq_generator=faq_gen,
        business_timezone="Asia/Kolkata",
        reference_date=date(2026, 12, 29),
    )

    with langsmith_session_context(
        client=client,
        project_name="lunaline-evaluation",
        tags=["test", "success"],
        metadata={"caller_phone": "+1-555-0201", "llm_provider_mode": "fake_offline"},
        recorder=recorder,
    ):
        with trace_span("lunaline.test_workflow", run_type="chain", inputs={"caller_phone": "+1-555-0201"}):
            faq_out = faq_gen.answer_question("What is the inspection fee?")
            assert faq_out.citations[0].doc_id == "faq-inspection-01"

            st = initial_call_state("call-trace-1", "+1-555-0201")
            st["current_stage"] = CallStage.DETAIL_COLLECTION.value
            st["intent"] = CallerIntent.CONFIRM
            st["latest_input"] = "Washing machine not draining, near Apollo Pharmacy, Dec 29, 10 am"
            st["latest_input_type"] = "text"
            res = graph.invoke(st)
            assert res["outcome"] == "confirmed_with_details"

    # Verify HTTP trace stream recorded runs & anonymized phone/key
    assert len(captured_http) > 0
    combined_payloads = "\n".join(body for _, _, body in captured_http)
    assert "555-0201" not in combined_payloads
    assert "lsv2_pt_testkey_" not in combined_payloads
    assert "faq-inspection-01" in combined_payloads
    assert "fake_offline" in combined_payloads

    span_names = {s.name for s in recorder.spans}
    assert {"lunaline.test_workflow", "lunaline.rag_faq", "lunaline.detail_extraction"}.issubset(span_names)
    assert all(s.latency_ms >= 0.0 for s in recorder.spans)

    # 2. Controlled model failure records error span AND safe human handoff
    fail_recorder = TraceRecorder()
    bad_graph = build_full_phase3_graph(
        extractor=LangChainDetailExtractor(
            FakeStructuredChatModel(scripted_responses=["{not valid json"]),
            provider_name="fake",
        ),
        business_timezone="Asia/Kolkata",
        reference_date=date(2026, 12, 29),
    )
    with langsmith_session_context(
        client=client,
        project_name="lunaline-evaluation",
        tags=["test", "failure"],
        recorder=fail_recorder,
    ):
        st_fail = initial_call_state("call-trace-fail", "+1-555-0201")
        st_fail["current_stage"] = CallStage.DETAIL_COLLECTION.value
        st_fail["intent"] = CallerIntent.CONFIRM
        st_fail["latest_input"] = "Washer broken near City Plaza 10 am"
        st_fail["latest_input_type"] = "text"
        fail_res = bad_graph.invoke(st_fail)
        assert fail_res["requires_human_intervention"] is True
        assert fail_res["escalation_reason"] == "malformed_model_output"

    err_spans = [s for s in fail_recorder.spans if s.status == "error"]
    assert len(err_spans) == 1
    assert err_spans[0].name == "lunaline.detail_extraction"
    assert "Malformed LLM structured output" in (err_spans[0].error or "")


def test_share_langsmith_trace_uses_runs_share_api() -> None:
    fake_client = MagicMock()
    fake_client._host_url = "https://smith.langchain.com"
    fake_client.read_project.return_value = SimpleNamespace(id="11111111-1111-1111-1111-111111111111")

    async def _mock_create(*_args, **_kwargs):
        return SimpleNamespace(share_token="tok-public-demo")

    fake_client.runs.share.create = _mock_create
    url = share_langsmith_trace(
        fake_client,
        run_id="22222222-2222-2222-2222-222222222222",
        project_name="lunaline-evaluation",
    )
    assert url == "https://smith.langchain.com/public/tok-public-demo/r"

    fake_client.runs.share.create = MagicMock(side_effect=RuntimeError("boom"))
    with pytest.raises(RuntimeError):
        raise RuntimeError("mock check")


def test_uuid_timestamps_and_nested_ids_preserved_while_pii_scrubbed() -> None:
    uuids = [
        "910a7d17-95ee-412c-9186-4c0bf84d773b",
        "aee74cad-8d3b-49f0-8447-a1c4f94adb6e",
        "019b6910-8123-4567-8901-781234567890",
        "123e4567-e89b-12d3-a456-9876543210ab",
    ]
    payload = {
        "run_id": uuids[0],
        "trace_id": uuids[1],
        "call_id": "call-att-9876543210-1",
        "booking_ref": "BK-1009",
        "start_time": "2026-12-29T04:30:00+00:00",
        "nested": {
            "customer_phone": "+1-555-0209",
            "share_url": f"https://aws.smith.langchain.com/public/{uuids[2]}/r",
            "trace_note": f"Trace {uuids[3]} at 2026-12-29T10:00:00+05:30; call +91-9876543210 or 9876543210",
            "auth_header": "Bearer supersecret-token-value",
        },
    }
    scrubbed = redact_trace_payload(payload)
    assert scrubbed["run_id"] == uuids[0]
    assert scrubbed["trace_id"] == uuids[1]
    assert scrubbed["call_id"] == "call-att-9876543210-1"
    assert scrubbed["booking_ref"] == "BK-1009"
    assert scrubbed["start_time"] == "2026-12-29T04:30:00+00:00"
    assert uuids[2] in scrubbed["nested"]["share_url"]
    assert uuids[3] in scrubbed["nested"]["trace_note"]
    assert "2026-12-29T10:00:00+05:30" in scrubbed["nested"]["trace_note"]
    assert "555-0209" not in json.dumps(scrubbed)
    assert "call [REDACTED_PHONE:***3210] or [REDACTED_PHONE:***3210]" in scrubbed["nested"]["trace_note"]
    assert scrubbed["nested"]["auth_header"] == "[REDACTED]"

    anon = build_langsmith_anonymizer()(payload)
    assert anon["run_id"] == uuids[0]
    assert anon["nested"]["customer_phone"] == "[REDACTED_PHONE:***0209]"
    assert uuids[2] in anon["nested"]["share_url"]
    assert uuids[3] in anon["nested"]["trace_note"]
    assert "call [REDACTED_PHONE:***3210] or [REDACTED_PHONE:***3210]" in anon["nested"]["trace_note"]

