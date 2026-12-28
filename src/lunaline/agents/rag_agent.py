"""Grounded RAG/FAQ node integrated into the Phase 3 LangGraph workflow."""

from __future__ import annotations

from typing import Any

from langchain_core.messages import AIMessage

from lunaline.agents.calling_agent import build_dtmf_prompt
from lunaline.contracts.domain import CallOutcome, CallStage
from lunaline.contracts.graph_state import (
    AgentTraceEvent,
    CallerIntent,
    CallGraphState,
    GraphRoute,
)
from lunaline.rag.generator import FaqAnswerGeneratorProtocol


def rag_faq_node(
    state: CallGraphState,
    *,
    faq_generator: FaqAnswerGeneratorProtocol,
) -> dict[str, Any]:
    """Answer grounded FAQ questions with source citations or abstain/escalate cleanly."""
    query = (state.get("faq_question") or state.get("latest_input") or "").strip()
    prior_stage = state.get("prior_stage") or CallStage.AWAITING_DTMF.value
    prior_intent = state.get("prior_intent") or CallerIntent.UNKNOWN
    language = state.get("language", "en")
    trace = list(state.get("trace", []))

    res = faq_generator.answer_question(query)

    if res.answered:
        resume_hint = (
            build_dtmf_prompt(language)
            if prior_stage == CallStage.AWAITING_DTMF.value
            else "Please share any remaining visit details (appliance issue, landmark, preferred time slot)."
        )
        reply = f"{res.answer} {resume_hint}"
        citations = list(state.get("rag_citations", [])) + list(res.citations)
        top_score = max((c.score for c in res.citations), default=0.0)
        trace.append(
            AgentTraceEvent(
                node="rag_faq",
                route=GraphRoute.FAQ_RAG,
                status="faq_answered",
                detail=f"Grounded answer using {[c.doc_id for c in res.citations]} (top_score={top_score})",
            )
        )
        return {
            "current_stage": prior_stage,
            "intent": prior_intent,
            "rag_citations": citations,
            "rag_confidence": top_score,
            "faq_abstained": False,
            "faq_abstain_reason": None,
            "next_route": GraphRoute.END,
            "assistant_reply": reply,
            "should_hangup": False,
            "messages": [AIMessage(content=reply)],
            "trace": trace,
        }

    reason_code = f"faq_{res.abstain_reason or 'unsupported'}"
    trace.append(
        AgentTraceEvent(
            node="rag_faq",
            route=GraphRoute.DECISION_AGENT,
            status="faq_abstained",
            detail=f"Abstained ({reason_code}); escalating to Decision/Human Handoff",
        )
    )
    return {
        "intent": CallerIntent.FAQ,
        "current_stage": CallStage.ESCALATED.value,
        "outcome": CallOutcome.FAQ_HANDOFF.value,
        "faq_abstained": True,
        "faq_abstain_reason": res.abstain_reason,
        "requires_human_intervention": True,
        "escalation_reason": reason_code,
        "next_route": GraphRoute.DECISION_AGENT,
        "assistant_reply": res.answer,
        "should_hangup": True,
        "messages": [AIMessage(content=res.answer)],
        "trace": trace,
    }

