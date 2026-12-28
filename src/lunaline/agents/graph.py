"""Full Phase 3 LangGraph StateGraph wiring Calling -> Detail -> RAG -> Decision."""

from __future__ import annotations

from datetime import date
from functools import partial
from typing import Any

from langgraph.graph import END, START, StateGraph

from lunaline.agents.calling_agent import calling_agent_node
from lunaline.agents.decision_agent import decision_agent_node
from lunaline.agents.detail_agent import detail_agent_node
from lunaline.agents.rag_agent import rag_faq_node
from lunaline.contracts.domain import CallStage
from lunaline.contracts.graph_state import CallGraphState, GraphRoute
from lunaline.llm.base import DetailExtractorProtocol
from lunaline.rag.generator import (
    FakeFaqGroundedChatModel,
    FaqAnswerGeneratorProtocol,
    LangChainFaqAnswerGenerator,
)
from lunaline.rag.retriever import SyntheticFaqRetriever


def _route_from_entry(state: CallGraphState) -> str:
    if state.get("current_stage") == CallStage.DETAIL_COLLECTION.value:
        return "detail_agent"
    return "calling_agent"


def _route_after_calling(state: CallGraphState) -> str:
    nxt = state.get("next_route")
    if nxt == GraphRoute.FAQ_RAG:
        return "rag_faq"
    if nxt == GraphRoute.DETAIL_AGENT and bool(state.get("latest_input")):
        return "detail_agent"
    if state.get("should_hangup") or nxt in (
        GraphRoute.HUMAN_ESCALATION,
        GraphRoute.CANCELLATION_FLOW,
        GraphRoute.END,
    ):
        return "decision_agent"
    return "terminal_handoff"


def _route_after_detail(state: CallGraphState) -> str:
    nxt = state.get("next_route")
    if nxt == GraphRoute.FAQ_RAG:
        return "rag_faq"
    if state.get("should_hangup") or nxt in (
        GraphRoute.DECISION_AGENT,
        GraphRoute.HUMAN_ESCALATION,
        GraphRoute.CANCELLATION_FLOW,
        GraphRoute.END,
    ):
        return "decision_agent"
    return "terminal_handoff"


def _route_after_rag(state: CallGraphState) -> str:
    if state.get("faq_abstained") or state.get("requires_human_intervention"):
        return "decision_agent"
    return "terminal_handoff"


def _terminal_handoff_node(state: CallGraphState) -> dict[str, Any]:
    return {}


def build_full_phase3_graph(
    *,
    extractor: DetailExtractorProtocol,
    faq_generator: FaqAnswerGeneratorProtocol | None = None,
    max_dtmf_retries: int = 2,
    max_clarifications: int = 3,
    business_timezone: str = "Asia/Kolkata",
    reference_date: date | None = None,
) -> Any:
    """Compile the full Phase 3 LangGraph workflow (Calling -> Detail -> RAG -> Decision)."""
    resolved_faq = faq_generator or LangChainFaqAnswerGenerator(
        retriever=SyntheticFaqRetriever(top_k=3),
        chat_model=FakeFaqGroundedChatModel(),
    )

    graph = StateGraph(CallGraphState)

    graph.add_node(
        "calling_agent",
        partial(calling_agent_node, max_dtmf_retries=max_dtmf_retries),
    )
    graph.add_node(
        "detail_agent",
        partial(
            detail_agent_node,
            extractor=extractor,
            business_timezone=business_timezone,
            reference_date=reference_date,
            max_clarifications=max_clarifications,
        ),
    )
    graph.add_node(
        "rag_faq",
        partial(rag_faq_node, faq_generator=resolved_faq),
    )
    graph.add_node("decision_agent", decision_agent_node)
    graph.add_node("terminal_handoff", _terminal_handoff_node)

    graph.add_conditional_edges(
        START,
        _route_from_entry,
        {
            "calling_agent": "calling_agent",
            "detail_agent": "detail_agent",
        },
    )
    graph.add_conditional_edges(
        "calling_agent",
        _route_after_calling,
        {
            "rag_faq": "rag_faq",
            "detail_agent": "detail_agent",
            "decision_agent": "decision_agent",
            "terminal_handoff": "terminal_handoff",
        },
    )
    graph.add_conditional_edges(
        "detail_agent",
        _route_after_detail,
        {
            "rag_faq": "rag_faq",
            "decision_agent": "decision_agent",
            "terminal_handoff": "terminal_handoff",
        },
    )
    graph.add_conditional_edges(
        "rag_faq",
        _route_after_rag,
        {
            "decision_agent": "decision_agent",
            "terminal_handoff": "terminal_handoff",
        },
    )
    graph.add_edge("decision_agent", "terminal_handoff")
    graph.add_edge("terminal_handoff", END)

    return graph.compile()


# Backwards-compatible alias preserved for Phase 2 unit callers
build_calling_detail_graph = build_full_phase3_graph
