"""Detail Agent node collecting appliance issue, landmark, and preferred time slot."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta, timezone, tzinfo
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from langchain_core.messages import AIMessage, HumanMessage

from lunaline.contracts.domain import (
    CallOutcome,
    CallStage,
    ModelExtractionError,
    ModelTimeoutError,
    ModelUnavailableError,
)
from lunaline.contracts.graph_state import (
    AgentTraceEvent,
    CallerIntent,
    CallGraphState,
    DetailExtractionOutput,
    GraphRoute,
)
from lunaline.llm.base import DetailExtractionInput, DetailExtractorProtocol

_FIELD_LABELS = {
    "en": {
        "appliance_issue": "the appliance problem",
        "address_landmark": "your address landmark",
        "preferred_time": "a clear preferred time slot (for example, 10 AM - 11 AM)",
    },
    "hi": {
        "appliance_issue": "मशीन की समस्या",
        "address_landmark": "पास का लैंडमार्क",
        "preferred_time": "स्पष्ट पसंदीदा समय (जैसे सुबह 10 से 11 बजे)",
    },
    "hinglish": {
        "appliance_issue": "appliance ki problem",
        "address_landmark": "address landmark",
        "preferred_time": "clear preferred time slot (jaise subah 10 se 11 baje)",
    },
}


def _resolve_source_tz(explicit_tz: str | None, business_timezone: str) -> tzinfo:
    if not explicit_tz:
        return ZoneInfo(business_timezone)
    cleaned = explicit_tz.strip()
    if cleaned.startswith(("+", "-")) and len(cleaned) in (5, 6):
        sign = 1 if cleaned[0] == "+" else -1
        hh_mm = cleaned[1:].replace(":", "")
        if len(hh_mm) == 4 and hh_mm.isdigit():
            delta = timedelta(hours=int(hh_mm[:2]), minutes=int(hh_mm[2:])) * sign
            return timezone(delta)
    try:
        return ZoneInfo(cleaned)
    except ZoneInfoNotFoundError:
        return ZoneInfo(business_timezone)


def _normalize_business_window(
    extraction: DetailExtractionOutput,
    *,
    reference_date: date,
    timezone_name: str,
) -> tuple[datetime | None, datetime | None, bool]:
    """Convert clear hour/minute values to UTC, respecting explicit caller TZ or Asia/Kolkata."""
    if (
        extraction.invalid_date_detected
        or extraction.is_time_uncertain
        or extraction.preferred_start_hour_24 is None
    ):
        return None, None, extraction.is_time_uncertain or extraction.invalid_date_detected

    source_tz = _resolve_source_tz(extraction.explicit_timezone, timezone_name)
    business_tz = ZoneInfo(timezone_name)
    target_date = reference_date
    if extraction.preferred_date_iso:
        try:
            target_date = date.fromisoformat(extraction.preferred_date_iso)
        except ValueError:
            return None, None, True

    start_h = extraction.preferred_start_hour_24
    start_m = extraction.preferred_start_minute or 0
    end_h = extraction.preferred_end_hour_24
    end_m = extraction.preferred_end_minute or 0

    if end_h is None:
        end_h = start_h + 1
        end_m = start_m

    start_local = datetime.combine(target_date, time(hour=start_h, minute=start_m), tzinfo=source_tz)
    end_local = datetime.combine(target_date, time(hour=end_h, minute=end_m), tzinfo=source_tz)
    if end_local <= start_local:
        end_local = start_local + timedelta(hours=1)

    # Validate converted time against business hours in configured business_timezone (Asia/Kolkata)
    start_biz = start_local.astimezone(business_tz)
    end_biz = end_local.astimezone(business_tz)
    if start_biz.hour < 8 or end_biz.hour > 20 or (end_biz.hour == 20 and end_biz.minute > 0):
        return None, None, True

    return start_local.astimezone(UTC), end_local.astimezone(UTC), False


def _format_missing_followup(
    language: str,
    missing_fields: list[str],
    *,
    time_uncertain: bool,
) -> str:
    labels = _FIELD_LABELS.get(language, _FIELD_LABELS["en"])
    parts = [labels[f] for f in missing_fields if f in labels]
    joined = ", ".join(parts)
    if language == "hi":
        prefix = "आपका समय अभी स्पष्ट नहीं है। " if time_uncertain else ""
        return f"{prefix}कृपया केवल यह जानकारी साझा करें: {joined}।"
    if language == "hinglish":
        prefix = "Preferred time abhi clear nahi hai. " if time_uncertain else ""
        return f"{prefix}Kripya sirf yeh details batayein: {joined}."
    prefix = "That time is a bit uncertain. " if time_uncertain else ""
    return f"{prefix}Could you please share {joined}?"


def detail_agent_node(
    state: CallGraphState,
    *,
    extractor: DetailExtractorProtocol,
    business_timezone: str = "Asia/Kolkata",
    reference_date: date | None = None,
    max_clarifications: int = 3,
) -> dict[str, Any]:
    """Collect appliance problem, landmark, and preferred time slot incrementally."""
    raw_input = (state.get("latest_input") or "").strip()
    prior_intent = state.get("intent", CallerIntent.CONFIRM)
    language = state.get("language", "en")
    extracted = state["extracted"].model_copy()
    turn_count = state.get("turn_count", 0) + 1
    trace = list(state.get("trace", []))
    ref_date = reference_date or datetime.now(ZoneInfo(business_timezone)).date()

    already_collected = {
        "appliance_issue": extracted.appliance_issue,
        "address_landmark": extracted.address_landmark,
        "preferred_slot_text": extracted.preferred_slot_text,
        "preferred_window_start": (
            extracted.preferred_window_start.isoformat()
            if extracted.preferred_window_start
            else None
        ),
    }

    try:
        model_out = extractor.extract_details(
            DetailExtractionInput(
                utterance=raw_input,
                language_hint=language,
                current_intent=(
                    "reschedule"
                    if prior_intent == CallerIntent.RESCHEDULE_BOOKING
                    else "confirm"
                ),
                reference_date=ref_date,
                timezone_name=business_timezone,
                already_collected=already_collected,
                missing_fields=list(state.get("missing_fields", [])),
            )
        )
    except (ModelTimeoutError, ModelUnavailableError, ModelExtractionError) as exc:
        reason = (
            "model_timeout"
            if isinstance(exc, ModelTimeoutError)
            else "model_unavailable"
            if isinstance(exc, ModelUnavailableError)
            else "malformed_model_output"
        )
        reply = "We could not process those details automatically right now; escalating to human review."
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.HUMAN_ESCALATION,
                status=reason,
                detail=str(exc),
            )
        )
        return {
            "turn_count": turn_count,
            "current_stage": CallStage.ESCALATED.value,
            "outcome": CallOutcome.HUMAN_HANDOFF.value,
            "next_route": GraphRoute.HUMAN_ESCALATION,
            "requires_human_intervention": True,
            "escalation_reason": reason,
            "error_message": str(exc),
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    detected_lang = model_out.language if model_out.language != "unknown" else language

    # 1. Opt-out takes immediate precedence
    if model_out.opt_out or model_out.intent == "opt_out":
        reply = (
            "आपका नंबर डू-नॉट-कॉल सूची में जोड़ दिया गया है। अब आपको कॉल नहीं की जाएगी।"
            if detected_lang == "hi"
            else "Understood. You have been opted out and will not receive further automated calls."
        )
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.END,
                status="opted_out",
                detail="Opt-out detected during Detail Agent turn",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "intent": CallerIntent.OPT_OUT,
            "opt_out": True,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.OPTED_OUT.value,
            "next_route": GraphRoute.END,
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    # Merge any extracted facts present even on hazard / FAQ turns
    if model_out.appliance_issue:
        extracted.appliance_issue = model_out.appliance_issue
    if model_out.address_landmark:
        extracted.address_landmark = model_out.address_landmark

    # 2. Urgent hazard -> immediate human review, ZERO troubleshooting or safety instructions
    if model_out.urgency in ("urgent", "emergency") or model_out.intent == "urgent_hazard":
        reply = (
            "इस समस्या को तत्काल मानवीय समीक्षा के लिए भेजा जा रहा है। हमारी टीम अभी आपसे संपर्क करेगी।"
            if detected_lang == "hi"
            else "I have flagged this as an urgent issue and routed it for immediate human review. Our team will contact you shortly."
        )
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.HUMAN_ESCALATION,
                status="urgent_escalation",
                detail="Urgent appliance hazard routed to human review without troubleshooting advice",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "intent": CallerIntent.URGENT_HAZARD,
            "urgency": model_out.urgency if model_out.urgency != "normal" else "urgent",
            "extracted": extracted,
            "current_stage": CallStage.ESCALATED.value,
            "outcome": CallOutcome.URGENT_ESCALATION.value,
            "next_route": GraphRoute.HUMAN_ESCALATION,
            "requires_human_intervention": True,
            "escalation_reason": model_out.human_handoff_reason or "urgent_appliance_hazard",
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    # 3. Changed mind / cancellation after pressing 1
    if model_out.intent == "cancel":
        reply = "Understood. I have cancelled tomorrow's visit."
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.CANCELLATION_FLOW,
                status="cancelled",
                detail="Caller cancelled during Detail Agent turn",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "intent": CallerIntent.CANCEL_BOOKING,
            "changed_mind": prior_intent == CallerIntent.CONFIRM,
            "extracted": extracted,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.CANCELLED.value,
            "next_route": GraphRoute.CANCELLATION_FLOW,
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    if model_out.intent == "changed_mind":
        reply = (
            "समझ गए। मैंने कल की विज़िट की पुष्टि हटा दी है और आपकी कॉल को फ़ॉलो-अप के लिए भेज दिया है।"
            if detected_lang == "hi"
            else "Understood. I have cleared the confirmation for tomorrow's visit so you are not marked as confirmed, and routed this for follow-up."
        )
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.HUMAN_ESCALATION,
                status="changed_mind",
                detail="Caller changed mind; cleared confirmation to prevent false confirmed state",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "intent": CallerIntent.CHANGED_MIND,
            "changed_mind": True,
            "extracted": extracted,
            "current_stage": CallStage.ENDED.value,
            "outcome": CallOutcome.CHANGED_MIND.value,
            "next_route": GraphRoute.HUMAN_ESCALATION,
            "requires_human_intervention": True,
            "escalation_reason": model_out.human_handoff_reason or "caller_changed_mind_unavailable",
            "assistant_reply": reply,
            "should_hangup": True,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
            "trace": trace,
        }

    # 4. FAQ / pricing question -> route to Phase 3 RAG node preserving prior_stage & prior_intent
    if model_out.intent == "faq_question" or model_out.faq_question:
        faq_text = model_out.faq_question or raw_input
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.FAQ_RAG,
                status="routing_to_rag_faq",
                detail="Routing FAQ/pricing inquiry to grounded RAG node without guessing",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "prior_stage": CallStage.DETAIL_COLLECTION.value,
            "prior_intent": prior_intent,
            "faq_question": faq_text,
            "extracted": extracted,
            "next_route": GraphRoute.FAQ_RAG,
            "messages": [HumanMessage(content=raw_input)],
            "trace": trace,
        }

    # 5. Time normalization (never fabricate an exact slot from vague text)
    if model_out.preferred_time_text:
        extracted.preferred_slot_text = model_out.preferred_time_text

    win_start, win_end, time_uncertain = _normalize_business_window(
        model_out,
        reference_date=ref_date,
        timezone_name=business_timezone,
    )
    if time_uncertain:
        extracted.preferred_window_start = None
        extracted.preferred_window_end = None
        extracted.is_time_uncertain = True
    elif win_start is not None and win_end is not None:
        extracted.preferred_window_start = win_start
        extracted.preferred_window_end = win_end
        extracted.is_time_uncertain = False

    missing_fields: list[str] = []
    if not extracted.appliance_issue:
        missing_fields.append("appliance_issue")
    if not extracted.address_landmark:
        missing_fields.append("address_landmark")
    if extracted.preferred_window_start is None or extracted.is_time_uncertain:
        missing_fields.append("preferred_time")

    uncertain_fields = ["preferred_time"] if extracted.is_time_uncertain else []

    if missing_fields or uncertain_fields:
        clarifications = state.get("detail_clarification_count", 0) + 1
        if clarifications >= max_clarifications:
            reason = (
                "ambiguous_preferred_time"
                if extracted.is_time_uncertain
                else "incomplete_visit_details"
            )
            reply = "I am handing this over to our team to clarify the remaining details."
            trace.append(
                AgentTraceEvent(
                    node="detail_agent",
                    route=GraphRoute.HUMAN_ESCALATION,
                    status="clarification_limit_reached",
                    detail=f"Clarification bound {max_clarifications} reached; missing={missing_fields}",
                )
            )
            return {
                "turn_count": turn_count,
                "language": detected_lang,
                "detail_clarification_count": clarifications,
                "extracted": extracted,
                "missing_fields": missing_fields,
                "uncertain_fields": uncertain_fields,
                "current_stage": CallStage.ESCALATED.value,
                "outcome": CallOutcome.HUMAN_HANDOFF.value,
                "next_route": GraphRoute.HUMAN_ESCALATION,
                "requires_human_intervention": True,
                "escalation_reason": reason,
                "assistant_reply": reply,
                "should_hangup": True,
                "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
                "trace": trace,
            }

        followup = _format_missing_followup(
            detected_lang,
            missing_fields,
            time_uncertain=extracted.is_time_uncertain,
        )
        trace.append(
            AgentTraceEvent(
                node="detail_agent",
                route=GraphRoute.CLARIFY,
                status="incremental_followup",
                detail=f"Asking focused follow-up for {missing_fields}",
            )
        )
        return {
            "turn_count": turn_count,
            "language": detected_lang,
            "detail_clarification_count": clarifications,
            "extracted": extracted,
            "missing_fields": missing_fields,
            "uncertain_fields": uncertain_fields,
            "current_stage": CallStage.DETAIL_COLLECTION.value,
            "outcome": (
                CallOutcome.RESCHEDULE_REQUESTED.value
                if prior_intent == CallerIntent.RESCHEDULE_BOOKING
                else CallOutcome.IN_PROGRESS.value
            ),
            "next_route": GraphRoute.CLARIFY,
            "assistant_reply": followup,
            "should_hangup": False,
            "messages": [HumanMessage(content=raw_input), AIMessage(content=followup)],
            "trace": trace,
        }

    # 6. All three details collected cleanly
    is_reschedule = prior_intent == CallerIntent.RESCHEDULE_BOOKING
    outcome = (
        CallOutcome.RESCHEDULE_DETAILS_COLLECTED.value
        if is_reschedule
        else CallOutcome.CONFIRMED_WITH_DETAILS.value
    )
    if detected_lang == "hi":
        reply = (
            "धन्यवाद। हमने आपकी समस्या, लैंडमार्क और पसंदीदा समय दर्ज कर लिया है।"
            if not is_reschedule
            else "धन्यवाद। हमने आपके रीशेड्यूल के लिए सभी विवरण दर्ज कर लिए हैं; नया स्लॉट आगे की समीक्षा के बाद तय होगा।"
        )
    else:
        reply = (
            "Thank you. I have recorded your appliance issue, landmark, and preferred time slot for tomorrow's visit."
            if not is_reschedule
            else "Thank you. I have recorded your details and preferred time window for rescheduling; final slot selection will be handled next."
        )

    trace.append(
        AgentTraceEvent(
            node="detail_agent",
            route=GraphRoute.DECISION_AGENT,
            status=outcome,
            detail="Collected all three required visit details; routing to Decision Agent",
        )
    )
    return {
        "turn_count": turn_count,
        "language": detected_lang,
        "extracted": extracted,
        "missing_fields": [],
        "uncertain_fields": [],
        "current_stage": CallStage.COMPLETED.value,
        "outcome": outcome,
        "next_route": GraphRoute.DECISION_AGENT,
        "assistant_reply": reply,
        "should_hangup": True,
        "messages": [HumanMessage(content=raw_input), AIMessage(content=reply)],
        "trace": trace,
    }
