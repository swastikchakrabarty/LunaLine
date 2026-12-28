"""Calling Agent node handling multilingual DTMF confirmation, cancel, reschedule, and opt-out."""

from __future__ import annotations

import re
from typing import Any

from langchain_core.messages import AIMessage, HumanMessage

from lunaline.contracts.domain import CallOutcome, CallStage
from lunaline.contracts.graph_state import (
    AgentTraceEvent,
    CallerIntent,
    CallGraphState,
    GraphRoute,
)

_DTMF_PROMPTS: dict[str, str] = {
    "en": "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule.",
    "hi": "कल की विज़िट कन्फ़र्म करने के लिए 1 दबाएँ, कैंसल करने के लिए 2 दबाएँ, या रीशेड्यूल करने के लिए 3 दबाएँ।",
    "hinglish": "Kal ki visit confirm karne ke liye 1 dabayein, cancel karne ke liye 2 dabayein, ya reschedule karne ke liye 3 dabayein.",
}

_DETAIL_OPENING_PROMPTS: dict[str, dict[str, str]] = {
    "confirm": {
        "en": "Thank you for confirming tomorrow's visit. Please tell me your appliance problem, your address landmark, and your preferred time slot.",
        "hi": "कल की विज़िट कन्फ़र्म करने के लिए धन्यवाद। कृपया अपनी मशीन की समस्या, पास का लैंडमार्क और पसंदीदा समय बताएं।",
        "hinglish": "Kal ki visit confirm karne ke liye dhanyavaad. Kripya apni appliance problem, address landmark aur preferred time slot batayein.",
    },
    "reschedule": {
        "en": "Got it, we will note your reschedule request without finalizing a new slot yet. Please share your appliance problem, address landmark, and preferred time slot.",
        "hi": "ठीक है, हम नया स्लॉट तय किए बिना आपका रीशेड्यूल अनुरोध दर्ज कर रहे हैं। कृपया समस्या, पास का लैंडमार्क और पसंदीदा समय बताएं।",
        "hinglish": "Theek hai, hum bina naya slot lock kiye aapka reschedule request note kar rahe hain. Kripya problem, landmark aur preferred time batayein.",
    },
}

_OPT_OUT_PHRASES = (
    "stop calling",
    "do not call",
    "don't call",
    "dont call",
    "opt out",
    "opt-out",
    "unsubscribe",
    "call mat karo",
    "mat call karo",
    "call mat karna",
    "कॉल मत करो",
    "कॉल मत करना",
    "कॉल मत कीजिए",
    "मुझे कॉल मत करना",
    "बंद करो",
    "ऑप्ट आउट",
)

_AMBIGUOUS_PHRASES = (
    "maybe",
    "not sure",
    "unsure",
    "let me check",
    "don't know",
    "dont know",
    "shayad",
    "pata nahi",
    "शायद",
    "पता नहीं",
)

_CALLING_FAQ_MARKERS = (
    "?",
    "what are your",
    "when do you",
    "when are you",
    "business hours",
    "opening hours",
    "how much",
    "inspection fee",
    "visit charge",
    "cancellation fee",
    "cancellation policy",
    "repair cost",
    "appliances do you",
    "kitna",
    "kharcha",
    "samay kya",
    "timing kya",
    "कितना",
    "समय क्या",
    "शुल्क",
)


def build_dtmf_prompt(language: str) -> str:
    """Return the exact confirmation/cancel/reschedule prompt in English or Hindi."""
    return _DTMF_PROMPTS.get(language, _DTMF_PROMPTS["en"])


def _build_retry_prompt(language: str, invalid_input: str) -> str:
    if language == "hi":
        return (
            f"अमान्य विकल्प '{invalid_input}'। कृपया कल की विज़िट कन्फ़र्म करने के लिए 1, "
            "कैंसल करने के लिए 2, या रीशेड्यूल के लिए 3 दबाएँ।"
        )
    if language == "hinglish":
        return (
            f"Invalid option '{invalid_input}'. Kripya confirm karne ke liye 1, "
            "cancel ke liye 2, ya reschedule ke liye 3 dabayein."
        )
    return (
        f"Invalid selection '{invalid_input}'. "
        "Press 1 to confirm tomorrow's visit, 2 to cancel, 3 to reschedule."
    )


def _extract_choice_and_inline_details(
    raw_input: str,
    input_type: str,
) -> tuple[str | None, str | None]:
    cleaned = raw_input.strip()
    if input_type == "dtmf":
        if cleaned in ("1", "2", "3"):
            return cleaned, None
        return None, None

    lowered = cleaned.lower()
    if any(phrase in lowered or phrase in cleaned for phrase in _AMBIGUOUS_PHRASES):
        return None, None

    # Allow explicit "1, <details>" or "press 1 <details>"
    digit_prefix = re.match(r"^(?:press\s+)?([123])(?:\s*[,;:\-]\s*|\s+)(.+)$", cleaned, re.I)
    if digit_prefix:
        return digit_prefix.group(1), digit_prefix.group(2).strip()

    if re.fullmatch(r"(?:press\s+)?1", lowered) or lowered in ("confirm", "yes confirm", "haan", "जी", "हाँ"):
        return "1", None
    if re.fullmatch(r"(?:press\s+)?2", lowered) or lowered in ("cancel", "cancel visit", "कैंसल"):
        return "2", None
    if re.fullmatch(r"(?:press\s+)?3", lowered) or lowered in ("reschedule", "move visit", "रीशेड्यूल"):
        return "3", None
    return None, None


def calling_agent_node(
    state: CallGraphState,
    *,
    max_dtmf_retries: int = 2,
) -> dict[str, Any]:
    """Process Calling Agent DTMF/text response and route to Detail Agent or terminal state."""
    language = state.get("language", "en")
    raw_input = (state.get("latest_input") or "").strip()
    input_type = state.get("latest_input_type") or "text"
    turn_count = state.get("turn_count", 0) + 1
    trace = list(state.get("trace", []))

    if input_type == "no_answer":
        reply = "No answer recorded; handing off for decision follow-up without confirming."
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.HUMAN_ESCALATION,
                status="no_answer",
                detail="No answer; ended without fictitious confirmation",
            )
        )
        return {
            "turn_count": turn_count,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.NO_ANSWER.value,
            "intent": CallerIntent.UNKNOWN,
            "next_route": GraphRoute.HUMAN_ESCALATION,
            "requires_human_intervention": True,
            "escalation_reason": "no_answer_follow_up",
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [AIMessage(content=reply)],
            "trace": trace,
        }

    lowered = raw_input.lower()
    if any(phrase in lowered or phrase in raw_input for phrase in _OPT_OUT_PHRASES):
        reply = (
            "आपका नंबर डू-नॉट-कॉल सूची में जोड़ दिया गया है। अब आपको ऑटोमेटेड कॉल नहीं की जाएगी।"
            if language == "hi"
            else "You have been added to our do-not-call list. We will not contact you again."
        )
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.END,
                status="opted_out",
                detail="Caller opted out; do_not_call flagged",
            )
        )
        return {
            "turn_count": turn_count,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.OPTED_OUT.value,
            "intent": CallerIntent.OPT_OUT,
            "opt_out": True,
            "next_route": GraphRoute.END,
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    choice, inline_details = _extract_choice_and_inline_details(raw_input, input_type)

    if choice is None and input_type == "text":
        if not any(phrase in lowered or phrase in raw_input for phrase in _AMBIGUOUS_PHRASES):
            if any(marker in lowered or marker in raw_input for marker in _CALLING_FAQ_MARKERS):
                trace.append(
                    AgentTraceEvent(
                        node="calling_agent",
                        route=GraphRoute.FAQ_RAG,
                        status="faq_interruption",
                        detail="Caller asked an FAQ/pricing question at DTMF stage; routing to RAG",
                    )
                )
                return {
                    "turn_count": turn_count,
                    "prior_stage": CallStage.AWAITING_DTMF.value,
                    "prior_intent": state.get("intent", CallerIntent.UNKNOWN),
                    "faq_question": raw_input,
                    "next_route": GraphRoute.FAQ_RAG,
                    "messages": [HumanMessage(content=raw_input)],
                    "trace": trace,
                }

    if choice == "1":
        reply = _DETAIL_OPENING_PROMPTS["confirm"].get(
            language, _DETAIL_OPENING_PROMPTS["confirm"]["en"]
        )
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.DETAIL_AGENT,
                status="confirmed_routing_to_detail",
                detail="Caller pressed 1; routing to Detail Agent",
            )
        )
        return {
            "turn_count": turn_count,
            "dtmf_key": "1",
            "intent": CallerIntent.CONFIRM,
            "current_stage": CallStage.DETAIL_COLLECTION.value,
            "outcome": CallOutcome.IN_PROGRESS.value,
            "next_route": GraphRoute.DETAIL_AGENT,
            "latest_input": inline_details if inline_details else None,
            "latest_input_type": "text" if inline_details else input_type,
            "assistant_reply": reply,
            "should_hangup": False,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    if choice == "2":
        reply = (
            "आपकी कल की विज़िट कैंसल कर दी गई है। संपर्क करने के लिए धन्यवाद।"
            if language == "hi"
            else "Your visit for tomorrow has been cancelled. Thank you for letting us know."
        )
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.CANCELLATION_FLOW,
                status="cancelled",
                detail="Caller pressed 2; cancellation routed to BookingService",
            )
        )
        return {
            "turn_count": turn_count,
            "dtmf_key": "2",
            "intent": CallerIntent.CANCEL_BOOKING,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.CANCELLED.value,
            "next_route": GraphRoute.CANCELLATION_FLOW,
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    if choice == "3":
        reply = _DETAIL_OPENING_PROMPTS["reschedule"].get(
            language, _DETAIL_OPENING_PROMPTS["reschedule"]["en"]
        )
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.DETAIL_AGENT,
                status="reschedule_routing_to_detail",
                detail="Caller pressed 3; routing to Detail Agent without premature booking",
            )
        )
        return {
            "turn_count": turn_count,
            "dtmf_key": "3",
            "intent": CallerIntent.RESCHEDULE_BOOKING,
            "current_stage": CallStage.DETAIL_COLLECTION.value,
            "outcome": CallOutcome.RESCHEDULE_REQUESTED.value,
            "next_route": GraphRoute.DETAIL_AGENT,
            "latest_input": inline_details if inline_details else None,
            "latest_input_type": "text" if inline_details else input_type,
            "assistant_reply": reply,
            "should_hangup": False,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    # Invalid key or ambiguous utterance: bounded retries, never treated as confirmation
    new_retries = state.get("retry_count", 0) + 1
    dtmf_recorded = raw_input[:8] if input_type == "dtmf" or raw_input.isdigit() else state.get("dtmf_key")

    if new_retries > max_dtmf_retries:
        reply = (
            "अधिक प्रयास पूरे हो गए हैं। हमारी टीम आपसे संपर्क करेगी।"
            if language == "hi"
            else "Maximum invalid attempts reached. Escalating for follow-up without confirming tomorrow's visit."
        )
        trace.append(
            AgentTraceEvent(
                node="calling_agent",
                route=GraphRoute.HUMAN_ESCALATION,
                status="invalid_retries_exhausted",
                detail=f"Invalid input '{raw_input}' exceeded max_dtmf_retries={max_dtmf_retries}",
            )
        )
        return {
            "turn_count": turn_count,
            "retry_count": new_retries,
            "dtmf_key": dtmf_recorded,
            "intent": CallerIntent.UNKNOWN,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.INVALID_INPUT_EXHAUSTED.value,
            "next_route": GraphRoute.HUMAN_ESCALATION,
            "requires_human_intervention": True,
            "escalation_reason": "invalid_input_retries_exhausted",
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    retry_reply = _build_retry_prompt(language, raw_input)
    trace.append(
        AgentTraceEvent(
            node="calling_agent",
            route=GraphRoute.CLARIFY,
            status="invalid_input_retry",
            detail=f"Invalid/ambiguous input '{raw_input}' (retry {new_retries}/{max_dtmf_retries})",
        )
    )
    return {
        "turn_count": turn_count,
        "retry_count": new_retries,
        "dtmf_key": dtmf_recorded,
        "intent": CallerIntent.UNKNOWN,
        "current_stage": CallStage.AWAITING_DTMF.value,
        "outcome": CallOutcome.IN_PROGRESS.value,
        "next_route": GraphRoute.CLARIFY,
        "assistant_reply": retry_reply,
        "should_hangup": False,
        "messages": [HumanMessage(content=raw_input), AIMessage(content=retry_reply)],
        "trace": trace,
    }

