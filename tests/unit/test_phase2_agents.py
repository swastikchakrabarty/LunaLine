"""Unit tests for Calling Agent, Detail Agent, LangChain structured output, and failure paths."""

from datetime import date

import pytest

from lunaline.agents import build_calling_detail_graph, build_dtmf_prompt
from lunaline.config import Settings
from lunaline.contracts import (
    CallerIntent,
    CallStage,
    GraphRoute,
    ModelUnavailableError,
    initial_call_state,
)
from lunaline.llm.langchain_adapter import (
    FakeStructuredChatModel,
    LangChainDetailExtractor,
    build_detail_extractor,
)


def _fake_extractor(*, scripted: list[str] | None = None, exc: Exception | None = None) -> LangChainDetailExtractor:
    return LangChainDetailExtractor(
        FakeStructuredChatModel(scripted_responses=scripted, injected_exception=exc),
        provider_name="fake",
    )


def test_bilingual_dtmf_prompts() -> None:
    en_prompt = build_dtmf_prompt("en")
    hi_prompt = build_dtmf_prompt("hi")
    assert "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule." == en_prompt
    assert "1 दबाएँ" in hi_prompt and "2 दबाएँ" in hi_prompt and "3 दबाएँ" in hi_prompt


def test_calling_to_detail_english_incremental_and_vague_time() -> None:
    graph = build_calling_detail_graph(
        extractor=_fake_extractor(),
        reference_date=date(2026, 12, 29),
    )

    state = initial_call_state("call-u1", "+1-555-0201", language="en")
    state["latest_input"] = "1"
    state["latest_input_type"] = "dtmf"
    state = graph.invoke(state)
    assert state["intent"] == CallerIntent.CONFIRM
    assert state["current_stage"] == CallStage.DETAIL_COLLECTION.value

    # Supply issue + vague time ("after lunch, maybe") -> must NOT invent concrete time
    state["latest_input"] = "Washing machine is not draining, near Apollo Pharmacy, after lunch, maybe"
    state["latest_input_type"] = "text"
    state = graph.invoke(state)
    assert state["extracted"].appliance_issue is not None
    assert "Apollo Pharmacy" in (state["extracted"].address_landmark or "")
    assert state["extracted"].preferred_window_start is None
    assert state["extracted"].is_time_uncertain is True
    assert "preferred_time" in state["uncertain_fields"]
    assert state["current_stage"] == CallStage.DETAIL_COLLECTION.value
    assert "appliance problem" not in (state["assistant_reply"] or "").lower()

    # Follow-up clarifies concrete time -> completes cleanly (10-11 AM IST == 04:30Z-05:30Z)
    state["latest_input"] = "10 am to 11 am"
    state["latest_input_type"] = "text"
    state = graph.invoke(state)
    assert state["current_stage"] == CallStage.COMPLETED.value
    assert state["outcome"] == "confirmed_with_details"
    assert state["extracted"].preferred_window_start is not None
    assert state["extracted"].preferred_window_start.hour == 4
    assert state["extracted"].preferred_window_start.minute == 30
    assert state["extracted"].preferred_window_end.hour == 5
    assert state["extracted"].preferred_window_end.minute == 30


def test_hindi_and_roman_hindi_structured_extraction() -> None:
    graph = build_calling_detail_graph(
        extractor=_fake_extractor(),
        reference_date=date(2026, 12, 29),
    )

    # Devanagari Hindi incremental extraction
    hi_state = initial_call_state("call-hi", "+1-555-0202", language="hi")
    hi_state["latest_input"] = "1"
    hi_state["latest_input_type"] = "dtmf"
    hi_state = graph.invoke(hi_state)
    assert hi_state["current_stage"] == CallStage.DETAIL_COLLECTION.value

    hi_state["latest_input"] = "वॉशिंग मशीन से पानी नहीं निकल रहा, अपोलो फार्मेसी के पास"
    hi_state["latest_input_type"] = "text"
    hi_state = graph.invoke(hi_state)
    assert hi_state["language"] == "hi"
    assert hi_state["extracted"].appliance_issue is not None
    assert "अपोलो फार्मेसी" in (hi_state["extracted"].address_landmark or "")
    assert hi_state["missing_fields"] == ["preferred_time"]

    hi_state["latest_input"] = "सुबह 10 बजे"
    hi_state["latest_input_type"] = "text"
    hi_state = graph.invoke(hi_state)
    assert hi_state["outcome"] == "confirmed_with_details"
    assert hi_state["extracted"].preferred_window_start is not None
    assert hi_state["extracted"].preferred_window_start.hour == 4
    assert hi_state["extracted"].preferred_window_start.minute == 30

    # Roman Hindi single-turn full details (4 PM IST == 10:30Z)
    ro_state = initial_call_state("call-hinglish", "+1-555-0204", language="hinglish")
    ro_state["latest_input"] = "1"
    ro_state["latest_input_type"] = "dtmf"
    ro_state = graph.invoke(ro_state)
    ro_state["latest_input"] = "Mera washing machine ka pani nahi nikal raha, Apollo Pharmacy ke paas, shaam 4 baje"
    ro_state["latest_input_type"] = "text"
    ro_state = graph.invoke(ro_state)
    assert ro_state["language"] == "hinglish"
    assert ro_state["outcome"] == "confirmed_with_details"
    assert ro_state["extracted"].preferred_window_start is not None
    assert ro_state["extracted"].preferred_window_start.hour == 10
    assert ro_state["extracted"].preferred_window_start.minute == 30


def test_urgent_hazard_and_unknown_faq_escalation() -> None:
    graph = build_calling_detail_graph(
        extractor=_fake_extractor(),
        reference_date=date(2026, 12, 29),
    )

    # Burning smell -> urgent escalation without troubleshooting or safety instructions
    haz_state = initial_call_state("call-haz", "+1-555-0201", language="en")
    haz_state["latest_input"] = "1"
    haz_state["latest_input_type"] = "dtmf"
    haz_state = graph.invoke(haz_state)
    haz_state["latest_input"] = "There is a burning smell from the washing machine"
    haz_state["latest_input_type"] = "text"
    haz_state = graph.invoke(haz_state)
    assert haz_state["urgency"] == "urgent"
    assert haz_state["outcome"] == "urgent_escalation"
    assert haz_state["requires_human_intervention"] is True
    assert haz_state["decision_rule_code"] == "RULE_URGENT_HAZARD_ESCALATION"
    reply_lower = (haz_state["assistant_reply"] or "").lower()
    assert "unplug" not in reply_lower and "breaker" not in reply_lower and "water" not in reply_lower

    # Unknown repair cost -> unresolved FAQ/handoff without guessing price
    faq_state = initial_call_state("call-faq", "+1-555-0205", language="en")
    faq_state["latest_input"] = "1"
    faq_state["latest_input_type"] = "dtmf"
    faq_state = graph.invoke(faq_state)
    faq_state["latest_input"] = "How much does a compressor repair cost? My fridge is not cooling near Metro Gate at 4 pm"
    faq_state["latest_input_type"] = "text"
    faq_state = graph.invoke(faq_state)
    assert faq_state["outcome"] == "faq_handoff"
    assert faq_state["faq_abstained"] is True
    assert faq_state["decision_rule_code"] == "RULE_FAQ_ABSTAIN_HANDOFF"
    assert faq_state["requires_human_intervention"] is True
    assert faq_state["faq_question"] is not None
    assert faq_state["extracted"].appliance_issue is not None
    assert "$" not in (faq_state["assistant_reply"] or "")


def test_ambiguous_dtmf_and_bounded_retries() -> None:
    graph = build_calling_detail_graph(
        extractor=_fake_extractor(),
        max_dtmf_retries=2,
        reference_date=date(2026, 12, 29),
    )

    state = initial_call_state("call-amb", "+1-555-0201", language="en")
    state["latest_input"] = "maybe, let me check"
    state["latest_input_type"] = "text"
    state = graph.invoke(state)
    assert state["intent"] == CallerIntent.UNKNOWN
    assert state["retry_count"] == 1
    assert state["current_stage"] == CallStage.AWAITING_DTMF.value

    state["latest_input"] = "7"
    state["latest_input_type"] = "dtmf"
    state = graph.invoke(state)
    assert state["dtmf_key"] == "7"
    assert state["retry_count"] == 2
    assert state["should_hangup"] is False

    state["latest_input"] = "9"
    state["latest_input_type"] = "dtmf"
    state = graph.invoke(state)
    assert state["outcome"] == "invalid_input_exhausted"
    assert state["requires_human_intervention"] is True
    assert state["should_hangup"] is True


def test_model_failures_and_unconfigured_live_adapter() -> None:
    # Missing API key for openai_compatible must fail explicitly without incurring cost
    with pytest.raises(ModelUnavailableError, match="LLM_API_KEY"):
        build_detail_extractor(Settings(llm_provider="openai_compatible", llm_api_key=None))

    # Malformed model JSON -> graceful human handoff
    malformed_graph = build_calling_detail_graph(
        extractor=_fake_extractor(scripted=["{not valid json"]),
        reference_date=date(2026, 12, 29),
    )
    st1 = initial_call_state("call-badjson", "+1-555-0201")
    st1["current_stage"] = CallStage.DETAIL_COLLECTION.value
    st1["intent"] = CallerIntent.CONFIRM
    st1["latest_input"] = "Washer broken near Main Street 10 am"
    st1 = malformed_graph.invoke(st1)
    assert st1["requires_human_intervention"] is True
    assert st1["escalation_reason"] == "malformed_model_output"

    # Model timeout -> explicit escalation
    timeout_graph = build_calling_detail_graph(
        extractor=_fake_extractor(exc=TimeoutError("model deadline exceeded")),
        reference_date=date(2026, 12, 29),
    )
    st2 = initial_call_state("call-timeout", "+1-555-0201")
    st2["current_stage"] = CallStage.DETAIL_COLLECTION.value
    st2["intent"] = CallerIntent.CONFIRM
    st2["latest_input"] = "Washer broken near Main Street 10 am"
    st2 = timeout_graph.invoke(st2)
    assert st2["requires_human_intervention"] is True
    assert st2["escalation_reason"] == "model_timeout"

    # Unavailable model -> explicit escalation
    unavail_graph = build_calling_detail_graph(
        extractor=_fake_extractor(exc=ConnectionError("model endpoint unreachable")),
        reference_date=date(2026, 12, 29),
    )
    st3 = initial_call_state("call-unavail", "+1-555-0201")
    st3["current_stage"] = CallStage.DETAIL_COLLECTION.value
    st3["intent"] = CallerIntent.CONFIRM
    st3["latest_input"] = "Washer broken near Main Street 10 am"
    st3 = unavail_graph.invoke(st3)
    assert st3["requires_human_intervention"] is True
    assert st3["escalation_reason"] == "model_unavailable"

