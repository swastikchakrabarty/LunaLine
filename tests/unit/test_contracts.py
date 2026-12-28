"""Unit tests for typed domain schemas and LangGraph CallGraphState contracts."""

from datetime import UTC, datetime

import pytest
from langchain_core.messages import AIMessage, HumanMessage
from langgraph.graph.message import add_messages
from pydantic import ValidationError

from lunaline.contracts import (
    AgentTraceEvent,
    BookingCreate,
    CallerIntent,
    GraphRoute,
    RagCitation,
    WaitingListCreate,
    initial_call_state,
)


def test_booking_create_requires_timezone_and_valid_range() -> None:
    with pytest.raises(ValidationError, match="timezone"):
        BookingCreate(
            technician_id=1,
            customer_name="Jane Doe",
            customer_phone="+1-555-0199",
            service_type="Battery Diagnostic",
            start_time=datetime(2026, 12, 30, 10, 0),
            end_time=datetime(2026, 12, 30, 11, 0),
        )

    with pytest.raises(ValidationError, match="strictly after"):
        BookingCreate(
            technician_id=1,
            customer_name="Jane Doe",
            customer_phone="+1-555-0199",
            service_type="Battery Diagnostic",
            start_time=datetime(2026, 12, 30, 11, 0, tzinfo=UTC),
            end_time=datetime(2026, 12, 30, 10, 0, tzinfo=UTC),
        )


def test_waitlist_create_validates_priority_and_window() -> None:
    with pytest.raises(ValidationError):
        WaitingListCreate(
            customer_name="Sam",
            customer_phone="+1-555-0999",
            preferred_service="Tune-Up",
            priority=9,
        )

    with pytest.raises(ValidationError, match="preferred_window_end"):
        WaitingListCreate(
            customer_name="Sam",
            customer_phone="+1-555-0999",
            preferred_service="Tune-Up",
            preferred_window_start=datetime(2026, 12, 30, 15, 0, tzinfo=UTC),
            preferred_window_end=datetime(2026, 12, 30, 14, 0, tzinfo=UTC),
        )


def test_call_graph_state_contract_and_reducers() -> None:
    state = initial_call_state(call_id="call-42", caller_phone="+1-555-0123")
    assert state["intent"] == CallerIntent.UNKNOWN
    assert state["next_route"] == GraphRoute.ROUTER
    assert state["extracted"].customer_phone == "+1-555-0123"
    assert state["requires_human_intervention"] is False

    updated_messages = add_messages(
        state["messages"],
        [HumanMessage(content="Are you open on Sundays?"), AIMessage(content="Checking FAQ.")],
    )
    assert len(updated_messages) == 2

    citation = RagCitation(
        doc_id="faq-hours-01",
        title="Shop Hours",
        score=0.91,
        excerpt="Open Mon-Sat 08:00-18:00",
    )
    trace_event = AgentTraceEvent(
        node="faq_rag",
        route=GraphRoute.FAQ_RAG,
        status="ok",
        detail="Answered from faq-hours-01",
    )
    assert citation.doc_id == "faq-hours-01"
    assert trace_event.route == GraphRoute.FAQ_RAG

