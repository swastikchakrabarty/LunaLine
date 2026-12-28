"""SQLAlchemy 2.0 models enforcing relational integrity, call outcomes, and race-safe slots."""

from datetime import datetime
from typing import Any

from sqlalchemy import (
    Boolean,
    CheckConstraint,
    DateTime,
    ForeignKey,
    Integer,
    String,
    Text,
    UniqueConstraint,
    func,
    text,
)
from sqlalchemy.dialects.postgresql import ExcludeConstraint, JSONB
from sqlalchemy.orm import DeclarativeBase, Mapped, mapped_column, relationship


class Base(DeclarativeBase):
    """Declarative base for PostgreSQL tables."""


class Customer(Base):
    """Authoritative customer record including opt-out / do-not-call preferences."""

    __tablename__ = "customers"
    __table_args__ = (
        CheckConstraint(
            "preferred_language IN ('en', 'hi', 'hinglish')",
            name="ck_customers_valid_language",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    preferred_language: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="en",
        server_default=text("'en'"),
    )
    address_landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    do_not_call: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    opted_out_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    opt_out_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    bookings: Mapped[list["Booking"]] = relationship(back_populates="customer")
    waiting_list_entries: Mapped[list["WaitingListCustomer"]] = relationship(
        back_populates="customer"
    )
    call_responses: Mapped[list["CallResponse"]] = relationship(back_populates="customer")


class Technician(Base):
    """Service technician with an authoritative schedule."""

    __tablename__ = "technicians"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    name: Mapped[str] = mapped_column(String(120), nullable=False)
    specialty: Mapped[str] = mapped_column(String(120), nullable=False)
    phone: Mapped[str] = mapped_column(String(32), nullable=False)
    is_active: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=True,
        server_default=text("true"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    bookings: Mapped[list["Booking"]] = relationship(back_populates="technician")


class Booking(Base):
    """Authoritative visit & final-schedule booking protected by GiST overlap exclusion."""

    __tablename__ = "bookings"
    __table_args__ = (
        CheckConstraint("end_time > start_time", name="ck_bookings_valid_time_range"),
        CheckConstraint(
            "status IN ('confirmed', 'pending', 'cancelled')",
            name="ck_bookings_valid_status",
        ),
        ExcludeConstraint(
            ("technician_id", "="),
            (text("tstzrange(start_time, end_time, '[)')"), "&&"),
            name="excl_bookings_active_technician_time",
            where=text("status IN ('confirmed', 'pending')"),
            using="gist",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    booking_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    technician_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("technicians.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(32), nullable=False)
    service_type: Mapped[str] = mapped_column(String(120), nullable=False)
    start_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    end_time: Mapped[datetime] = mapped_column(DateTime(timezone=True), nullable=False)
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="confirmed",
        server_default=text("'confirmed'"),
    )
    call_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    cancelled_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    customer: Mapped["Customer"] = relationship(back_populates="bookings")
    technician: Mapped["Technician"] = relationship(back_populates="bookings")
    call_responses: Mapped[list["CallResponse"]] = relationship(back_populates="booking")


class WaitingListCustomer(Base):
    """Customer waiting for an earlier or cancelled appointment slot."""

    __tablename__ = "waiting_list_customers"
    __table_args__ = (
        CheckConstraint("priority BETWEEN 1 AND 5", name="ck_waiting_list_priority_range"),
        CheckConstraint(
            "status IN ('waiting', 'notified', 'booked', 'cancelled')",
            name="ck_waiting_list_valid_status",
        ),
        CheckConstraint(
            "preferred_window_end IS NULL OR preferred_window_start IS NULL "
            "OR preferred_window_end > preferred_window_start",
            name="ck_waiting_list_valid_window",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_name: Mapped[str] = mapped_column(String(120), nullable=False)
    customer_phone: Mapped[str] = mapped_column(String(32), unique=True, nullable=False)
    preferred_service: Mapped[str] = mapped_column(String(120), nullable=False)
    preferred_technician_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("technicians.id", ondelete="SET NULL"),
        nullable=True,
    )
    preferred_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    preferred_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    priority: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=1,
        server_default=text("1"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="waiting",
        server_default=text("'waiting'"),
    )
    notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    customer: Mapped["Customer"] = relationship(back_populates="waiting_list_entries")


class CallResponse(Base):
    """Authoritative PostgreSQL record of a simulated confirmation/detail call attempt."""

    __tablename__ = "call_responses"
    __table_args__ = (
        CheckConstraint(
            "language IN ('en', 'hi', 'hinglish', 'unknown')",
            name="ck_call_responses_valid_language",
        ),
        CheckConstraint("retry_count >= 0", name="ck_call_responses_nonneg_retries"),
        CheckConstraint(
            "urgency IN ('normal', 'urgent', 'emergency')",
            name="ck_call_responses_valid_urgency",
        ),
        CheckConstraint(
            "mongo_sync_status IN ('pending', 'synced', 'failed')",
            name="ck_call_responses_valid_mongo_status",
        ),
        CheckConstraint(
            "preferred_window_end IS NULL OR preferred_window_start IS NULL "
            "OR preferred_window_end > preferred_window_start",
            name="ck_call_responses_valid_window",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    call_id: Mapped[str] = mapped_column(String(64), unique=True, nullable=False, index=True)
    run_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    call_attempt_id: Mapped[str] = mapped_column(
        String(64), unique=True, nullable=False, index=True
    )
    booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    customer_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=False,
        index=True,
    )
    provider: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="mock",
        server_default=text("'mock'"),
    )
    language: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="en",
        server_default=text("'en'"),
    )
    current_stage: Mapped[str] = mapped_column(String(32), nullable=False)
    outcome: Mapped[str] = mapped_column(String(40), nullable=False)
    dtmf_key: Mapped[str | None] = mapped_column(String(8), nullable=True)
    retry_count: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    intent: Mapped[str] = mapped_column(
        String(32),
        nullable=False,
        default="unknown",
        server_default=text("'unknown'"),
    )
    appliance_issue: Mapped[str | None] = mapped_column(Text, nullable=True)
    address_landmark: Mapped[str | None] = mapped_column(String(255), nullable=True)
    preferred_slot_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    preferred_window_start: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    preferred_window_end: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True),
        nullable=True,
    )
    is_time_uncertain: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    urgency: Mapped[str] = mapped_column(
        String(16),
        nullable=False,
        default="normal",
        server_default=text("'normal'"),
    )
    missing_fields: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    uncertain_fields: Mapped[list[str]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    faq_question: Mapped[str | None] = mapped_column(Text, nullable=True)
    requires_human_handoff: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    handoff_reason: Mapped[str | None] = mapped_column(String(255), nullable=True)
    opt_out_recorded: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    mongo_sync_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    mongo_sync_error: Mapped[str | None] = mapped_column(Text, nullable=True)
    last_turn_index: Mapped[int] = mapped_column(
        Integer,
        nullable=False,
        default=0,
        server_default=text("0"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )

    booking: Mapped["Booking"] = relationship(back_populates="call_responses")
    customer: Mapped["Customer"] = relationship(back_populates="call_responses")
    turns: Mapped[list["CallTurnRecord"]] = relationship(
        back_populates="call_response",
        order_by="CallTurnRecord.turn_index",
    )


class CallTurnRecord(Base):
    """Ordered, idempotent PostgreSQL turn ledger surviving MongoDB outages."""

    __tablename__ = "call_turn_records"
    __table_args__ = (
        UniqueConstraint("call_id", "turn_index", name="uq_call_turns_call_id_turn_index"),
        UniqueConstraint(
            "call_id",
            "idempotency_key",
            name="uq_call_turns_call_id_idempotency_key",
        ),
        CheckConstraint(
            "speaker IN ('caller', 'assistant', 'system')",
            name="ck_call_turns_speaker",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    call_response_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("call_responses.id", ondelete="CASCADE"),
        nullable=False,
        index=True,
    )
    call_id: Mapped[str] = mapped_column(String(64), nullable=False, index=True)
    turn_index: Mapped[int] = mapped_column(Integer, nullable=False)
    idempotency_key: Mapped[str | None] = mapped_column(String(64), nullable=True)
    speaker: Mapped[str] = mapped_column(String(16), nullable=False)
    input_type: Mapped[str] = mapped_column(String(24), nullable=False)
    raw_input: Mapped[str] = mapped_column(Text, nullable=False)
    response_text: Mapped[str | None] = mapped_column(Text, nullable=True)
    route: Mapped[str] = mapped_column(String(32), nullable=False)
    extracted_json: Mapped[dict[str, Any] | None] = mapped_column(JSONB, nullable=True)
    mongo_synced: Mapped[bool] = mapped_column(
        Boolean,
        nullable=False,
        default=False,
        server_default=text("false"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )

    call_response: Mapped["CallResponse"] = relationship(back_populates="turns")


class SchedulingDecision(Base):
    """Deterministic scheduling and routing audit record persisted in PostgreSQL."""

    __tablename__ = "scheduling_decisions"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    decision_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    call_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    booking_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    waitlist_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("waiting_list_customers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    technician_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("technicians.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    decision_type: Mapped[str] = mapped_column(String(40), nullable=False)
    rule_code: Mapped[str] = mapped_column(String(64), nullable=False)
    reason: Mapped[str] = mapped_column(Text, nullable=False)
    previous_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    new_status: Mapped[str | None] = mapped_column(String(32), nullable=True)
    previous_start_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    previous_end_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    new_start_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    new_end_time: Mapped[datetime | None] = mapped_column(
        DateTime(timezone=True), nullable=True
    )
    alternative_slots: Mapped[list[dict[str, Any]]] = mapped_column(
        JSONB,
        nullable=False,
        default=list,
        server_default=text("'[]'::jsonb"),
    )
    idempotency_key: Mapped[str | None] = mapped_column(String(64), unique=True, nullable=True)
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class WaitlistAssignment(Base):
    """Atomic 1-to-1 assignment preventing double-consumption of waitlist entries or freed slots."""

    __tablename__ = "waitlist_assignments"

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    waitlist_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("waiting_list_customers.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    released_booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    assigned_booking_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        unique=True,
        nullable=False,
    )
    decision_id: Mapped[int] = mapped_column(
        Integer,
        ForeignKey("scheduling_decisions.id", ondelete="RESTRICT"),
        nullable=False,
    )
    assigned_status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="pending",
        server_default=text("'pending'"),
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )


class HumanHandoff(Base):
    """Persisted human-escalation queue item supporting safe idempotent resolution."""

    __tablename__ = "human_handoffs"
    __table_args__ = (
        CheckConstraint(
            "status IN ('open', 'resolved', 'dismissed')",
            name="ck_human_handoffs_valid_status",
        ),
    )

    id: Mapped[int] = mapped_column(Integer, primary_key=True)
    handoff_ref: Mapped[str] = mapped_column(String(40), unique=True, nullable=False)
    call_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    run_id: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    booking_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("bookings.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    customer_id: Mapped[int | None] = mapped_column(
        Integer,
        ForeignKey("customers.id", ondelete="RESTRICT"),
        nullable=True,
        index=True,
    )
    reason_code: Mapped[str] = mapped_column(String(64), nullable=False)
    reason_detail: Mapped[str] = mapped_column(Text, nullable=False)
    context_json: Mapped[dict[str, Any]] = mapped_column(
        JSONB,
        nullable=False,
        default=dict,
        server_default=text("'{}'::jsonb"),
    )
    status: Mapped[str] = mapped_column(
        String(24),
        nullable=False,
        default="open",
        server_default=text("'open'"),
    )
    resolution_action: Mapped[str | None] = mapped_column(String(40), nullable=True)
    resolution_notes: Mapped[str | None] = mapped_column(Text, nullable=True)
    resolved_by: Mapped[str | None] = mapped_column(String(80), nullable=True)
    resolution_idempotency_key: Mapped[str | None] = mapped_column(
        String(64), unique=True, nullable=True
    )
    created_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
    )
    updated_at: Mapped[datetime] = mapped_column(
        DateTime(timezone=True),
        nullable=False,
        server_default=func.now(),
        onupdate=func.now(),
    )
    resolved_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True), nullable=True)

