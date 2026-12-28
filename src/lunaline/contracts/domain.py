"""Typed domain schemas and exceptions for authoritative schedule management and Phase 2 calls."""

from datetime import date, datetime
from enum import StrEnum
from typing import Any, Literal

from pydantic import BaseModel, ConfigDict, Field, computed_field, field_validator, model_validator

from lunaline.time_utils import format_business_tz


def _require_tz_aware(value: datetime, field_name: str) -> datetime:
    if value.tzinfo is None or value.utcoffset() is None:
        raise ValueError(f"{field_name} must include explicit timezone information")
    return value


class BookingStatus(StrEnum):
    """Authoritative booking/visit lifecycle states enforced in PostgreSQL."""

    CONFIRMED = "confirmed"
    PENDING = "pending"
    CANCELLED = "cancelled"


class WaitlistStatus(StrEnum):
    """Waiting-list customer states enforced in PostgreSQL."""

    WAITING = "waiting"
    NOTIFIED = "notified"
    BOOKED = "booked"
    CANCELLED = "cancelled"


class PreferredLanguage(StrEnum):
    """Supported customer call languages."""

    EN = "en"
    HI = "hi"
    HINGLISH = "hinglish"


class CallStage(StrEnum):
    """Calling -> Detail -> Terminal lifecycle stages."""

    AWAITING_DTMF = "awaiting_dtmf"
    DETAIL_COLLECTION = "detail_collection"
    COMPLETED = "completed"
    ESCALATED = "escalated"
    ENDED = "ended"


class CallOutcome(StrEnum):
    """Authoritative call response outcomes persisted to PostgreSQL."""

    IN_PROGRESS = "in_progress"
    CONFIRMED_WITH_DETAILS = "confirmed_with_details"
    CANCELLED = "cancelled"
    RESCHEDULE_REQUESTED = "reschedule_requested"
    RESCHEDULE_DETAILS_COLLECTED = "reschedule_details_collected"
    NO_ANSWER = "no_answer"
    INVALID_INPUT_EXHAUSTED = "invalid_input_exhausted"
    OPTED_OUT = "opted_out"
    CHANGED_MIND = "changed_mind"
    URGENT_ESCALATION = "urgent_escalation"
    FAQ_HANDOFF = "faq_handoff"
    HUMAN_HANDOFF = "human_handoff"


class UrgencyLevel(StrEnum):
    """Appliance hazard urgency classification."""

    NORMAL = "normal"
    URGENT = "urgent"
    EMERGENCY = "emergency"


class MongoSyncStatus(StrEnum):
    """Cross-database sync status tracked on PostgreSQL call_responses."""

    PENDING = "pending"
    SYNCED = "synced"
    FAILED = "failed"


class LunaLineError(Exception):
    """Base domain exception."""


class TechnicianNotFoundError(LunaLineError):
    """Raised when a requested technician does not exist."""


class TechnicianInactiveError(LunaLineError):
    """Raised when attempting to book an inactive technician."""


class BookingNotFoundError(LunaLineError):
    """Raised when a requested booking does not exist."""


class CustomerNotFoundError(LunaLineError):
    """Raised when a requested customer does not exist."""


class CustomerOptedOutError(LunaLineError):
    """Raised when automated contact is attempted for a do-not-call customer."""


class CallSessionNotFoundError(LunaLineError):
    """Raised when a simulated call session cannot be found."""


class InvalidCallStateError(LunaLineError):
    """Raised when an invalid turn operation is attempted against a closed call."""


class SlotConflictError(LunaLineError):
    """Raised when PostgreSQL rejects an overlapping active booking."""


class ModelExtractionError(LunaLineError):
    """Raised when structured LLM output is malformed or fails schema validation."""


class ModelTimeoutError(LunaLineError):
    """Raised when the LLM provider exceeds its configured timeout."""


class ModelUnavailableError(LunaLineError):
    """Raised when a live LLM provider is unconfigured or unreachable."""


class CustomerOut(BaseModel):
    """Read schema for an authoritative customer record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_ref: str
    name: str
    phone: str
    preferred_language: PreferredLanguage
    address_landmark: str | None
    do_not_call: bool
    opted_out_at: datetime | None
    opt_out_reason: str | None
    created_at: datetime
    updated_at: datetime


class TechnicianOut(BaseModel):
    """Read schema for a service technician."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    code: str
    name: str
    specialty: str
    phone: str
    is_active: bool
    created_at: datetime
    updated_at: datetime


class BookingCreate(BaseModel):
    """Validated input contract for creating a booking."""

    technician_id: int = Field(gt=0)
    customer_name: str = Field(min_length=1, max_length=120)
    customer_phone: str = Field(min_length=4, max_length=32)
    service_type: str = Field(min_length=1, max_length=120)
    start_time: datetime
    end_time: datetime
    status: Literal[BookingStatus.CONFIRMED, BookingStatus.PENDING] = BookingStatus.CONFIRMED
    call_id: str | None = Field(default=None, max_length=64)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("start_time", "end_time")
    @classmethod
    def validate_tz(cls, value: datetime, info) -> datetime:
        return _require_tz_aware(value, info.field_name)

    @model_validator(mode="after")
    def validate_window(self) -> "BookingCreate":
        if self.end_time <= self.start_time:
            raise ValueError("end_time must be strictly after start_time")
        return self


class BookingCancelRequest(BaseModel):
    """Optional cancellation metadata."""

    reason: str | None = Field(default=None, max_length=500)


class BookingOut(BaseModel):
    """Read schema for an authoritative booking (visit & final schedule) record."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    booking_ref: str
    customer_id: int
    technician_id: int
    customer_name: str
    customer_phone: str
    service_type: str
    start_time: datetime
    end_time: datetime
    status: BookingStatus
    call_id: str | None
    notes: str | None
    cancelled_at: datetime | None
    created_at: datetime
    updated_at: datetime

    @computed_field
    @property
    def start_time_ist(self) -> str:
        return format_business_tz(self.start_time) or ""

    @computed_field
    @property
    def end_time_ist(self) -> str:
        return format_business_tz(self.end_time) or ""


class WaitingListCreate(BaseModel):
    """Validated input contract for adding a waiting-list customer."""

    customer_name: str = Field(min_length=1, max_length=120)
    customer_phone: str = Field(min_length=4, max_length=32)
    preferred_service: str = Field(min_length=1, max_length=120)
    preferred_technician_id: int | None = Field(default=None, gt=0)
    preferred_window_start: datetime | None = None
    preferred_window_end: datetime | None = None
    priority: int = Field(default=1, ge=1, le=5)
    notes: str | None = Field(default=None, max_length=2000)

    @field_validator("preferred_window_start", "preferred_window_end")
    @classmethod
    def validate_optional_tz(cls, value: datetime | None, info) -> datetime | None:
        if value is not None:
            return _require_tz_aware(value, info.field_name)
        return value

    @model_validator(mode="after")
    def validate_optional_window(self) -> "WaitingListCreate":
        if (
            self.preferred_window_start is not None
            and self.preferred_window_end is not None
            and self.preferred_window_end <= self.preferred_window_start
        ):
            raise ValueError("preferred_window_end must be strictly after preferred_window_start")
        return self


class WaitingListOut(BaseModel):
    """Read schema for a waiting-list customer."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    customer_id: int
    customer_name: str
    customer_phone: str
    preferred_service: str
    preferred_technician_id: int | None
    preferred_window_start: datetime | None
    preferred_window_end: datetime | None
    priority: int
    status: WaitlistStatus
    notes: str | None
    created_at: datetime
    updated_at: datetime


class SeedSummary(BaseModel):
    """Exact counts verified after database seeding."""

    customers: int
    technicians: int
    bookings: int
    waiting_list_customers: int


class DependencyStatus(BaseModel):
    """Health report for a single backend dependency."""

    ok: bool
    detail: str


class HealthResponse(BaseModel):
    """Combined service health payload."""

    status: Literal["ok", "degraded"]
    app: str
    telephony_provider: str
    postgres: DependencyStatus
    mongo: DependencyStatus


class PersistenceStatus(BaseModel):
    """Explicit cross-database persistence report for a simulated call operation."""

    postgres_saved: bool = True
    mongo_synced: bool
    mongo_sync_status: MongoSyncStatus
    mongo_error: str | None = None


class StartCallRequest(BaseModel):
    """Request contract to initiate a simulated confirmation/detail call."""

    booking_id: int = Field(gt=0)
    customer_id: int | None = Field(default=None, gt=0)
    run_id: str = Field(min_length=1, max_length=64)
    call_attempt_id: str = Field(min_length=1, max_length=64)
    language: PreferredLanguage | None = None
    simulate_no_answer: bool = False
    require_mongo: bool = False


class CallTurnInputRequest(BaseModel):
    """Request contract to submit DTMF keypad or free-text caller input."""

    input_type: Literal["dtmf", "text", "no_answer"] = "text"
    dtmf_key: str | None = Field(default=None, max_length=8)
    text: str | None = Field(default=None, max_length=2000)
    idempotency_key: str | None = Field(default=None, min_length=1, max_length=64)
    require_mongo: bool = False

    @model_validator(mode="after")
    def validate_payload(self) -> "CallTurnInputRequest":
        if self.input_type == "dtmf" and not (self.dtmf_key or self.text):
            raise ValueError("dtmf_key (or text) is required when input_type='dtmf'")
        if self.input_type == "text" and not (self.text and self.text.strip()):
            raise ValueError("non-empty text is required when input_type='text'")
        return self


class EndToEndScenarioRequest(BaseModel):
    """Test-friendly multi-turn simulation request running Calling -> Detail."""

    booking_id: int = Field(gt=0)
    customer_id: int | None = Field(default=None, gt=0)
    run_id: str = Field(min_length=1, max_length=64)
    call_attempt_id: str = Field(min_length=1, max_length=64)
    language: PreferredLanguage | None = None
    simulate_no_answer: bool = False
    turns: list[CallTurnInputRequest] = Field(default_factory=list, max_length=10)
    require_mongo: bool = False


class CallTurnOut(BaseModel):
    """Ordered PostgreSQL turn entry."""

    model_config = ConfigDict(from_attributes=True)

    turn_index: int
    idempotency_key: str | None
    speaker: str
    input_type: str
    raw_input: str
    response_text: str | None
    route: str
    extracted_json: dict[str, Any] | None
    mongo_synced: bool
    created_at: datetime


class CallResponseOut(BaseModel):
    """Authoritative PostgreSQL call response state."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    call_id: str
    run_id: str
    call_attempt_id: str
    booking_id: int
    customer_id: int
    provider: str
    language: str
    current_stage: str
    outcome: str
    dtmf_key: str | None
    retry_count: int
    intent: str
    appliance_issue: str | None
    address_landmark: str | None
    preferred_slot_text: str | None
    preferred_window_start: datetime | None
    preferred_window_end: datetime | None
    is_time_uncertain: bool
    urgency: str
    missing_fields: list[str]
    uncertain_fields: list[str]
    faq_question: str | None
    requires_human_handoff: bool
    handoff_reason: str | None
    opt_out_recorded: bool
    mongo_sync_status: str
    mongo_sync_error: str | None
    last_turn_index: int
    created_at: datetime
    updated_at: datetime


class CallTurnResponse(BaseModel):
    """Response returned by call start and turn simulation endpoints."""

    status: Literal["ok", "degraded"]
    idempotent_replay: bool = False
    assistant_message: str
    should_hangup: bool
    next_route: str
    booking_status: BookingStatus
    customer_do_not_call: bool
    call_response: CallResponseOut
    persistence: PersistenceStatus
    telephony_payload: dict[str, Any] | None = None


class CallStateSnapshotResponse(BaseModel):
    """Combined authoritative call state and transcript snapshot (works with Mongo unavailable)."""

    status: Literal["ok", "degraded"]
    call_response: CallResponseOut
    booking_status: BookingStatus
    customer_do_not_call: bool
    transcript_source: Literal["mongodb", "postgres_fallback"]
    mongo_available: bool
    mongo_error: str | None = None
    turns: list[CallTurnOut]
    mongo_transcripts: list[dict[str, Any]] = Field(default_factory=list)
    mongo_extracted_payloads: list[dict[str, Any]] = Field(default_factory=list)
    mongo_agent_logs: list[dict[str, Any]] = Field(default_factory=list)


class ScenarioRunResponse(BaseModel):
    """Final snapshot returned by the test-friendly end-to-end simulation endpoint."""

    status: Literal["ok", "degraded"]
    steps: list[CallTurnResponse]
    final_state: CallStateSnapshotResponse


class HandoffNotFoundError(LunaLineError):
    """Raised when a requested human handoff record does not exist."""


class AlternativeSlotOut(BaseModel):
    """Available business-hour slot formatted in both UTC and Asia/Kolkata (IST)."""

    technician_id: int
    technician_code: str
    technician_name: str
    start_time: datetime
    end_time: datetime
    start_time_ist: str
    end_time_ist: str


class SchedulingDecisionOut(BaseModel):
    """Read schema for deterministic scheduling audit records."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    decision_ref: str
    run_id: str | None
    call_id: str | None
    booking_id: int | None
    waitlist_id: int | None
    technician_id: int | None
    decision_type: str
    rule_code: str
    reason: str
    previous_status: str | None
    new_status: str | None
    previous_start_time: datetime | None
    previous_end_time: datetime | None
    new_start_time: datetime | None
    new_end_time: datetime | None
    alternative_slots: list[dict[str, Any]]
    created_at: datetime

    @computed_field
    @property
    def new_start_time_ist(self) -> str | None:
        return format_business_tz(self.new_start_time)

    @computed_field
    @property
    def new_end_time_ist(self) -> str | None:
        return format_business_tz(self.new_end_time)


class WaitlistAssignmentOut(BaseModel):
    """Read schema for freed-slot waitlist assignment events."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    waitlist_id: int
    released_booking_id: int
    assigned_booking_id: int
    decision_id: int
    assigned_status: str
    created_at: datetime


class HumanHandoffOut(BaseModel):
    """Read schema for persisted human-escalation items."""

    model_config = ConfigDict(from_attributes=True)

    id: int
    handoff_ref: str
    call_id: str | None
    run_id: str | None
    booking_id: int | None
    customer_id: int | None
    reason_code: str
    reason_detail: str
    context_json: dict[str, Any]
    status: str
    resolution_action: str | None
    resolution_notes: str | None
    resolved_by: str | None
    created_at: datetime
    updated_at: datetime
    resolved_at: datetime | None


class TechnicianDayScheduleOut(BaseModel):
    """Technician schedule grouped with active/cancelled visits and open IST slots."""

    technician: TechnicianOut
    active_visits: list[BookingOut]
    cancelled_visits: list[BookingOut]
    open_slots: list[AlternativeSlotOut]


class DayScheduleResponse(BaseModel):
    """Authoritative schedule view for a target business day."""

    target_date: date
    business_timezone: str
    total_active_visits: int
    total_cancelled_visits: int
    technicians: list[TechnicianDayScheduleOut]


class RescheduleRequest(BaseModel):
    """Request to atomically move an active visit to a requested time window."""

    technician_id: int | None = Field(default=None, gt=0)
    new_start_time: datetime
    new_end_time: datetime
    run_id: str | None = Field(default=None, max_length=64)
    call_id: str | None = Field(default=None, max_length=64)
    idempotency_key: str | None = Field(default=None, max_length=64)
    create_handoff_on_conflict: bool = True

    @field_validator("new_start_time", "new_end_time")
    @classmethod
    def validate_tz(cls, value: datetime, info) -> datetime:
        return _require_tz_aware(value, info.field_name)

    @model_validator(mode="after")
    def validate_window(self) -> "RescheduleRequest":
        if self.new_end_time <= self.new_start_time:
            raise ValueError("new_end_time must be strictly after new_start_time")
        return self


class RescheduleResultResponse(BaseModel):
    """Result of an atomic reschedule attempt."""

    moved: bool
    idempotent_replay: bool = False
    booking: BookingOut
    decision: SchedulingDecisionOut
    alternative_slots: list[AlternativeSlotOut] = Field(default_factory=list)
    handoff: HumanHandoffOut | None = None


class WaitlistAssignRequest(BaseModel):
    """Request to deterministically assign eligible waitlist customers to freed slots."""

    released_booking_id: int | None = Field(default=None, gt=0)
    run_id: str | None = Field(default=None, max_length=64)


class WaitlistAssignResponse(BaseModel):
    """Summary of deterministic waitlist assignments executed."""

    assigned: list[WaitlistAssignmentOut]
    decisions: list[SchedulingDecisionOut]
    new_bookings: list[BookingOut]
    skipped_reasons: list[str] = Field(default_factory=list)


class HumanHandoffResolveRequest(BaseModel):
    """Explicit human resolution decision for an open handoff."""

    action: Literal[
        "confirm_visit",
        "cancel_visit",
        "reschedule_visit",
        "manual_follow_up",
        "opt_out",
    ]
    resolved_by: str = Field(min_length=1, max_length=80)
    notes: str | None = Field(default=None, max_length=1000)
    new_technician_id: int | None = Field(default=None, gt=0)
    new_start_time: datetime | None = None
    new_end_time: datetime | None = None
    idempotency_key: str = Field(min_length=1, max_length=64)

    @field_validator("new_start_time", "new_end_time")
    @classmethod
    def validate_optional_tz(cls, value: datetime | None, info) -> datetime | None:
        if value is not None:
            return _require_tz_aware(value, info.field_name)
        return value

    @model_validator(mode="after")
    def validate_reschedule_action(self) -> "HumanHandoffResolveRequest":
        if self.action == "reschedule_visit":
            if self.new_start_time is None or self.new_end_time is None:
                raise ValueError("new_start_time and new_end_time are required for reschedule_visit")
            if self.new_end_time <= self.new_start_time:
                raise ValueError("new_end_time must be strictly after new_start_time")
        return self


class HumanHandoffResolveResponse(BaseModel):
    """Result of resolving a human handoff item."""

    idempotent_replay: bool = False
    handoff: HumanHandoffOut
    booking: BookingOut | None = None
    decision: SchedulingDecisionOut


class FaqQueryRequest(BaseModel):
    """Grounded FAQ query request."""

    question: str = Field(min_length=1, max_length=1000)


class FaqQueryResponse(BaseModel):
    """Grounded FAQ response with source citations or explicit abstention."""

    answered: bool
    answer: str
    citations: list[dict[str, Any]]
    abstained: bool
    abstain_reason: str | None
    requires_human_handoff: bool
    kb_version: str


class EndCallRequest(BaseModel):
    """Request to terminate an in-progress call safely without inventing confirmation."""

    reason: str | None = Field(default=None, max_length=255)


class DemoResetRequest(BaseModel):
    """Explicit opt-in payload for resetting synthetic demo seed records."""

    confirm_synthetic_reset: bool = False


class SystemStatusResponse(BaseModel):
    """Non-secret operational metadata for the simulator console."""

    app_name: str
    app_env: str
    business_timezone: str
    default_target_date: date
    llm_provider_mode: str
    llm_model: str
    langsmith_project: str
    langsmith_live_enabled: bool
    telephony_provider: str
    demo_reset_enabled: bool
    postgres: DependencyStatus
    mongo: DependencyStatus
