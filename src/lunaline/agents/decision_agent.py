"""Deterministic Decision Agent node translating validated call state into scheduling rules."""

from __future__ import annotations

from typing import Any

from lunaline.contracts.domain import CallOutcome
from lunaline.contracts.graph_state import (
    AgentTraceEvent,
    CallerIntent,
    CallGraphState,
    GraphRoute,
)


def decision_agent_node(state: CallGraphState) -> dict[str, Any]:
    """Deterministically assign rule code, decision type, and one-line audit reason.

    Never invokes an LLM and never invents confirmations from unclear/ambiguous states.
    """
    outcome = state.get("outcome", CallOutcome.IN_PROGRESS.value)
    intent = state.get("intent", CallerIntent.UNKNOWN)
    esc_reason = state.get("escalation_reason")
    trace = list(state.get("trace", []))

    if state.get("opt_out") or outcome == CallOutcome.OPTED_OUT.value:
        decision_type = "opted_out_blocked"
        rule_code = "RULE_OPT_OUT_BLOCK"
        reason = "Customer opted out; marked do_not_call=true and stopped automated contact."
    elif intent == CallerIntent.CANCEL_BOOKING or outcome == CallOutcome.CANCELLED.value:
        decision_type = "visit_cancelled"
        rule_code = "RULE_VISIT_CANCELLED"
        reason = "Caller cancelled tomorrow's visit; slot released safely in PostgreSQL."
    elif outcome == CallOutcome.NO_ANSWER.value:
        decision_type = "no_answer_retained"
        rule_code = "RULE_NO_ANSWER_PRESERVE"
        reason = "No answer on automated call; original visit retained as pending and queued for human follow-up."
    elif intent == CallerIntent.CHANGED_MIND or outcome == CallOutcome.CHANGED_MIND.value:
        decision_type = "changed_mind_reverted"
        rule_code = "RULE_CHANGED_MIND_CLEAR"
        reason = "Caller unavailable after initial confirmation; reverted to pending and routed for human follow-up."
    elif outcome == CallOutcome.URGENT_ESCALATION.value or intent == CallerIntent.URGENT_HAZARD:
        decision_type = "human_handoff"
        rule_code = "RULE_URGENT_HAZARD_ESCALATION"
        reason = "Urgent appliance hazard reported; routed to immediate human review with zero DIY repair advice."
    elif outcome == CallOutcome.FAQ_HANDOFF.value or state.get("faq_abstained"):
        decision_type = "human_handoff"
        rule_code = "RULE_FAQ_ABSTAIN_HANDOFF"
        reason = f"FAQ abstained ({state.get('faq_abstain_reason') or 'unsupported'}); escalated without guessing."
    elif outcome == CallOutcome.INVALID_INPUT_EXHAUSTED.value:
        decision_type = "human_handoff"
        rule_code = "RULE_INVALID_INPUT_HANDOFF"
        reason = "Invalid DTMF/decision retries exhausted; visit kept pending and routed to human."
    elif state.get("requires_human_intervention"):
        decision_type = "human_handoff"
        rule_code = (
            "RULE_AMBIGUOUS_TIME_HANDOFF"
            if esc_reason == "ambiguous_preferred_time"
            else "RULE_HUMAN_HANDOFF_FALLBACK"
        )
        reason = f"Escalated to human review ({esc_reason or 'incomplete_or_error'}); no autonomous confirmation."
    elif outcome == CallOutcome.RESCHEDULE_DETAILS_COLLECTED.value or (
        intent == CallerIntent.RESCHEDULE_BOOKING and not state.get("missing_fields")
    ):
        decision_type = "reschedule_requested_details_ready"
        rule_code = "RULE_RESCHEDULE_PENDING_DECISION"
        reason = "Reschedule details collected; original visit retained pending deterministic slot move."
    elif outcome == CallOutcome.CONFIRMED_WITH_DETAILS.value:
        decision_type = "schedule_confirmed"
        rule_code = "RULE_CONFIRMED_SLOT"
        reason = "Customer confirmed tomorrow's visit and supplied all three required details."
    else:
        decision_type = "human_handoff"
        rule_code = "RULE_UNCLEAR_STATE_GUARD"
        reason = "Non-deterministic state guarded against premature confirmation; escalated to human."

    trace.append(
        AgentTraceEvent(
            node="decision_agent",
            route=GraphRoute.END,
            status=rule_code,
            detail=reason,
        )
    )
    return {
        "decision_type": decision_type,
        "decision_rule_code": rule_code,
        "decision_reason": reason,
        "next_route": GraphRoute.END,
        "trace": trace,
    }

