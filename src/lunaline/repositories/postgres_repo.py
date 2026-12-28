"""PostgreSQL repository queries for schedules, customers, bookings, waiting list, and calls."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.orm import Session

from lunaline.contracts.domain import BookingStatus, WaitingListCreate, WaitlistStatus
from lunaline.models.postgres import (
    Booking,
    CallResponse,
    CallTurnRecord,
    Customer,
    HumanHandoff,
    SchedulingDecision,
    Technician,
    WaitingListCustomer,
    WaitlistAssignment,
)


class PostgresRepository:
    """Stateless repository helpers operating inside caller-managed transactions."""

    @staticmethod
    def upsert_customer_by_phone(
        session: Session,
        *,
        name: str,
        phone: str,
        preferred_language: str = "en",
    ) -> Customer:
        """Atomically fetch or insert a Customer row by phone (race-safe)."""
        ref = f"CUST-{uuid4().hex[:8].upper()}"
        stmt = (
            pg_insert(Customer)
            .values(
                customer_ref=ref,
                name=name,
                phone=phone,
                preferred_language=preferred_language,
            )
            .on_conflict_do_update(
                index_elements=[Customer.phone],
                set_={"updated_at": datetime.now(UTC)},
            )
            .returning(Customer.id)
        )
        customer_id = session.execute(stmt).scalar_one()
        return session.get_one(Customer, customer_id)

    @staticmethod
    def get_customer_by_id(
        session: Session,
        customer_id: int,
        *,
        for_update: bool = False,
    ) -> Customer | None:
        stmt = select(Customer).where(Customer.id == customer_id)
        if for_update:
            stmt = stmt.with_for_update()
        return session.scalars(stmt).one_or_none()

    @staticmethod
    def list_customers(session: Session) -> list[Customer]:
        return list(session.scalars(select(Customer).order_by(Customer.id)).all())

    @staticmethod
    def mark_customer_do_not_call(
        session: Session,
        customer_id: int,
        *,
        reason: str,
    ) -> Customer:
        customer = PostgresRepository.get_customer_by_id(
            session, customer_id, for_update=True
        )
        if customer is None:
            raise ValueError(f"Customer {customer_id} not found")
        if not customer.do_not_call:
            customer.do_not_call = True
            customer.opted_out_at = datetime.now(UTC)
            customer.opt_out_reason = reason[:255]
            session.flush()
        return customer

    @staticmethod
    def list_technicians(session: Session, *, active_only: bool = False) -> list[Technician]:
        stmt = select(Technician).order_by(Technician.id)
        if active_only:
            stmt = stmt.where(Technician.is_active.is_(True))
        return list(session.scalars(stmt).all())

    @staticmethod
    def get_technician_for_update(session: Session, technician_id: int) -> Technician | None:
        stmt = select(Technician).where(Technician.id == technician_id).with_for_update()
        return session.scalars(stmt).one_or_none()

    @staticmethod
    def list_bookings(
        session: Session,
        *,
        technician_id: int | None = None,
        status: BookingStatus | None = None,
    ) -> list[Booking]:
        stmt = select(Booking).order_by(Booking.start_time, Booking.id)
        if technician_id is not None:
            stmt = stmt.where(Booking.technician_id == technician_id)
        if status is not None:
            stmt = stmt.where(Booking.status == status.value)
        return list(session.scalars(stmt).all())

    @staticmethod
    def get_booking_by_id(
        session: Session,
        booking_id: int,
        *,
        for_update: bool = False,
    ) -> Booking | None:
        stmt = select(Booking).where(Booking.id == booking_id)
        if for_update:
            stmt = stmt.with_for_update()
        return session.scalars(stmt).one_or_none()

    @staticmethod
    def list_waiting_list(
        session: Session,
        *,
        status: WaitlistStatus | None = None,
    ) -> list[WaitingListCustomer]:
        stmt = select(WaitingListCustomer).order_by(
            WaitingListCustomer.priority,
            WaitingListCustomer.created_at,
            WaitingListCustomer.id,
        )
        if status is not None:
            stmt = stmt.where(WaitingListCustomer.status == status.value)
        return list(session.scalars(stmt).all())

    @staticmethod
    def add_waiting_list_customer(
        session: Session,
        payload: WaitingListCreate,
    ) -> WaitingListCustomer:
        customer = PostgresRepository.upsert_customer_by_phone(
            session,
            name=payload.customer_name,
            phone=payload.customer_phone,
        )
        entry = WaitingListCustomer(
            customer_id=customer.id,
            customer_name=payload.customer_name,
            customer_phone=payload.customer_phone,
            preferred_service=payload.preferred_service,
            preferred_technician_id=payload.preferred_technician_id,
            preferred_window_start=payload.preferred_window_start,
            preferred_window_end=payload.preferred_window_end,
            priority=payload.priority,
            notes=payload.notes,
        )
        session.add(entry)
        session.flush()
        return entry

    @staticmethod
    def get_call_response(
        session: Session,
        *,
        call_id: str | None = None,
        call_attempt_id: str | None = None,
        for_update: bool = False,
    ) -> CallResponse | None:
        stmt = select(CallResponse)
        if call_id is not None:
            stmt = stmt.where(CallResponse.call_id == call_id)
        elif call_attempt_id is not None:
            stmt = stmt.where(CallResponse.call_attempt_id == call_attempt_id)
        else:
            raise ValueError("Either call_id or call_attempt_id must be provided")
        if for_update:
            stmt = stmt.with_for_update()
        return session.scalars(stmt).one_or_none()

    @staticmethod
    def list_call_responses(
        session: Session,
        *,
        booking_id: int | None = None,
        run_id: str | None = None,
    ) -> list[CallResponse]:
        stmt = select(CallResponse).order_by(CallResponse.created_at, CallResponse.id)
        if booking_id is not None:
            stmt = stmt.where(CallResponse.booking_id == booking_id)
        if run_id is not None:
            stmt = stmt.where(CallResponse.run_id == run_id)
        return list(session.scalars(stmt).all())

    @staticmethod
    def get_call_turn_by_idempotency(
        session: Session,
        *,
        call_id: str,
        idempotency_key: str,
    ) -> CallTurnRecord | None:
        stmt = select(CallTurnRecord).where(
            CallTurnRecord.call_id == call_id,
            CallTurnRecord.idempotency_key == idempotency_key,
        )
        return session.scalars(stmt).one_or_none()

    @staticmethod
    def get_call_turns(session: Session, *, call_id: str) -> list[CallTurnRecord]:
        stmt = (
            select(CallTurnRecord)
            .where(CallTurnRecord.call_id == call_id)
            .order_by(CallTurnRecord.turn_index, CallTurnRecord.id)
        )
        return list(session.scalars(stmt).all())

    @staticmethod
    def list_scheduling_decisions(
        session: Session,
        *,
        booking_id: int | None = None,
        call_id: str | None = None,
        run_id: str | None = None,
    ) -> list[SchedulingDecision]:
        stmt = select(SchedulingDecision).order_by(
            SchedulingDecision.created_at, SchedulingDecision.id
        )
        if booking_id is not None:
            stmt = stmt.where(SchedulingDecision.booking_id == booking_id)
        if call_id is not None:
            stmt = stmt.where(SchedulingDecision.call_id == call_id)
        if run_id is not None:
            stmt = stmt.where(SchedulingDecision.run_id == run_id)
        return list(session.scalars(stmt).all())

    @staticmethod
    def list_waitlist_assignments(session: Session) -> list[WaitlistAssignment]:
        stmt = select(WaitlistAssignment).order_by(
            WaitlistAssignment.created_at, WaitlistAssignment.id
        )
        return list(session.scalars(stmt).all())

    @staticmethod
    def list_human_handoffs(
        session: Session,
        *,
        status: str | None = None,
    ) -> list[HumanHandoff]:
        stmt = select(HumanHandoff).order_by(HumanHandoff.created_at, HumanHandoff.id)
        if status is not None:
            stmt = stmt.where(HumanHandoff.status == status)
        return list(session.scalars(stmt).all())

    @staticmethod
    def get_human_handoff_by_id(
        session: Session,
        handoff_id: int,
        *,
        for_update: bool = False,
    ) -> HumanHandoff | None:
        stmt = select(HumanHandoff).where(HumanHandoff.id == handoff_id)
        if for_update:
            stmt = stmt.with_for_update()
        return session.scalars(stmt).one_or_none()
