"""Typed LangGraph state contracts for Phase 1 & Phase 2 Calling -> Detail graph."""

from datetime import UTC, datetime
from enum import StrEnum
from typing import Annotated, Literal, TypedDict

from langchain_core.messages import AnyMessage
from langgraph.graph.message import add_messages
from pydantic import BaseModel, Field


class CallerIntent(StrEnum):
    """Supported caller intents classified during call routing."""

    UNKNOWN = "unknown"
    CONFIRM = "confirm"
    FAQ = "faq"
    BOOK_APPOINTMENT = "book_appointment"
    CANCEL_BOOKING = "cancel_booking"
    RESCHEDULE_BOOKING = "reschedule_booking"
    CHANGED_MIND = "changed_mind"
    JOIN_WAITLIST = "join_waitlist"
    OPT_OUT = "opt_out"
    URGENT_HAZARD = "urgent_hazard"
    HUMAN_HANDOFF = "human_handoff"


class GraphRoute(StrEnum):
    """Explicit LangGraph routing targets including failure and HITL seams."""

    ROUTER = "router"
    CALLING_AGENT = "calling_agent"
    DETAIL_AGENT = "detail_agent"
    DECISION_AGENT = "decision_agent"
    FAQ_RAG = "faq_rag"
    BOOKING_FLOW = "booking_flow"
    CANCELLATION_FLOW = "cancellation_flow"
    WAITLIST_FLOW = "waitlist_flow"
    CLARIFY = "clarify"
    UNKNOWN_FALLBACK = "unknown_fallback"
    HUMAN_ESCALATION = "human_escalation"
    END = "end"


class ExtractedBookingParams(BaseModel):
    """Structured extraction target populated across conversation turns."""

    technician_id: int | None = None
    technician_name: str | None = None
    service_type: str | None = None
    start_time: datetime | None = None
    end_time: datetime | None = None
    customer_name: str | None = None
    customer_phone: str | None = None
    booking_ref: str | None = None
    appliance_issue: str | None = None
    address_landmark: str | None = None
    preferred_slot_text: str | None = None
    preferred_window_start: datetime | None = None
    preferred_window_end: datetime | None = None
    is_time_uncertain: bool = False


class DetailExtractionOutput(BaseModel):
    """Schema-constrained structured output produced by the Detail Agent LLM."""

    appliance_issue: str | None = Field(
        default=None,
        description="Concise appliance problem statement, or null if not yet provided.",
    )
    address_landmark: str | None = Field(
        default=None,
        description="Address landmark or locality, or null if not yet provided.",
    )
    preferred_time_text: str | None = Field(
        default=None,
        description="Raw preferred time phrase from caller, or null if not provided.",
    )
    preferred_date_iso: str | None = Field(
        default=None,
        description="Normalized YYYY-MM-DD date if explicitly clear, otherwise null.",
    )
    explicit_timezone: str | None = Field(
        default=None,
        description="Explicit timezone provided by caller (e.g. 'UTC', 'Asia/Kolkata', '+05:30'), or null.",
    )
    invalid_date_detected: bool = Field(
        default=False,
        description="True when caller provided an invalid calendar date such as Feb 30.",
    )
    preferred_start_hour_24: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Explicit 24h start hour only when unambiguous; null when vague/uncertain.",
    )
    preferred_start_minute: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Explicit start minute only when unambiguous; null when vague/uncertain.",
    )
    preferred_end_hour_24: int | None = Field(
        default=None,
        ge=0,
        le=23,
        description="Explicit 24h end hour when unambiguous; null when vague/uncertain.",
    )
    preferred_end_minute: int | None = Field(
        default=None,
        ge=0,
        le=59,
        description="Explicit end minute when unambiguous; null when vague/uncertain.",
    )
    is_time_uncertain: bool = Field(
        default=False,
        description="True whenever time preference is vague (e.g. 'after lunch, maybe').",
    )
    intent: Literal[
        "confirm",
        "cancel",
        "reschedule",
        "changed_mind",
        "faq_question",
        "opt_out",
        "urgent_hazard",
        "unknown",
    ] = "unknown"
    language: Literal["en", "hi", "hinglish", "unknown"] = "unknown"
    urgency: Literal["normal", "urgent", "emergency"] = "normal"
    missing_fields: list[Literal["appliance_issue", "address_landmark", "preferred_time"]] = Field(
        default_factory=list
    )
    uncertain_fields: list[str] = Field(default_factory=list)
    opt_out: bool = False
    faq_question: str | None = None
    human_handoff_reason: str | None = None
    follow_up_question: str | None = None


class RagCitation(BaseModel):
    """Auditable FAQ source reference captured by RAG retrieval."""

    doc_id: str
    title: str
    score: float = Field(ge=0.0, le=1.0)
    excerpt: str


class AgentTraceEvent(BaseModel):
    """Structured per-node trace record persisted to MongoDB agent_logs."""

    node: str
    route: GraphRoute
    status: str
    detail: str
    timestamp: datetime = Field(default_factory=lambda: datetime.now(UTC))


class CallGraphState(TypedDict):
    """Shared LangGraph conversation state contract across Calling, Detail, RAG, and Decision nodes."""

    call_id: str
    run_id: str
    call_attempt_id: str
    booking_id: int | None
    customer_id: int | None
    caller_phone: str
    provider: str
    language: str
    current_stage: str
    prior_stage: str | None
    prior_intent: CallerIntent | None
    outcome: str
    messages: Annotated[list[AnyMessage], add_messages]
    intent: CallerIntent
    next_route: GraphRoute
    turn_count: int
    retry_count: int
    detail_clarification_count: int
    dtmf_key: str | None
    latest_input: str | None
    latest_input_type: str | None
    assistant_reply: str | None
    should_hangup: bool
    extracted: ExtractedBookingParams
    urgency: str
    missing_fields: list[str]
    uncertain_fields: list[str]
    faq_question: str | None
    faq_abstained: bool
    faq_abstain_reason: str | None
    opt_out: bool
    changed_mind: bool
    rag_citations: list[RagCitation]
    rag_confidence: float
    booking_ref: str | None
    conflict_detected: bool
    requires_human_intervention: bool
    escalation_reason: str | None
    decision_rule_code: str | None
    decision_type: str | None
    decision_reason: str | None
    error_message: str | None
    trace: list[AgentTraceEvent]


def initial_call_state(
    call_id: str,
    caller_phone: str,
    provider: str = "mock",
    *,
    run_id: str | None = None,
    call_attempt_id: str | None = None,
    booking_id: int | None = None,
    customer_id: int | None = None,
    language: str = "en",
) -> CallGraphState:
    """Construct a clean initial LangGraph state for a call session."""
    return CallGraphState(
        call_id=call_id,
        run_id=run_id or f"run-{call_id}",
        call_attempt_id=call_attempt_id or f"attempt-{call_id}",
        booking_id=booking_id,
        customer_id=customer_id,
        caller_phone=caller_phone,
        provider=provider,
        language=language,
        current_stage="awaiting_dtmf",
        prior_stage=None,
        prior_intent=None,
        outcome="in_progress",
        messages=[],
        intent=CallerIntent.UNKNOWN,
        next_route=GraphRoute.ROUTER,
        turn_count=0,
        retry_count=0,
        detail_clarification_count=0,
        dtmf_key=None,
        latest_input=None,
        latest_input_type=None,
        assistant_reply=None,
        should_hangup=False,
        extracted=ExtractedBookingParams(customer_phone=caller_phone),
        urgency="normal",
        missing_fields=["appliance_issue", "address_landmark", "preferred_time"],
        uncertain_fields=[],
        faq_question=None,
        faq_abstained=False,
        faq_abstain_reason=None,
        opt_out=False,
        changed_mind=False,
        rag_citations=[],
        rag_confidence=0.0,
        booking_ref=None,
        conflict_detected=False,
        requires_human_intervention=False,
        escalation_reason=None,
        decision_rule_code=None,
        decision_type=None,
        decision_reason=None,
        error_message=None,
        trace=[],
    )
