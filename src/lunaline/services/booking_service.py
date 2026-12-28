"""Transactional booking service enforcing database-level slot concurrency safety."""

from datetime import UTC, datetime
from uuid import uuid4

from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lunaline.contracts.domain import (
    BookingCreate,
    BookingNotFoundError,
    BookingStatus,
    SlotConflictError,
    TechnicianInactiveError,
    TechnicianNotFoundError,
)
from lunaline.models.postgres import Booking
from lunaline.repositories.postgres_repo import PostgresRepository


def _is_slot_exclusion_violation(exc: IntegrityError) -> bool:
    orig = exc.orig
    constraint_name = getattr(getattr(orig, "diag", None), "constraint_name", None)
    pgcode = getattr(orig, "pgcode", None) or getattr(orig, "sqlstate", None)
    return (
        constraint_name == "excl_bookings_active_technician_time"
        or pgcode == "23P01"
        or "excl_bookings_active_technician_time" in str(orig)
    )


class BookingService:
    """Authoritative PostgreSQL booking (visit & final schedule) operations."""

    @staticmethod
    def create_booking(
        session: Session,
        payload: BookingCreate,
        *,
        booking_ref: str | None = None,
    ) -> Booking:
        """Atomically book an active slot, relying on PostgreSQL exclusion constraints."""
        ref = booking_ref or f"BK-{uuid4().hex[:10].upper()}"
        try:
            with session.begin():
                technician = PostgresRepository.get_technician_for_update(
                    session, payload.technician_id
                )
                if technician is None:
                    raise TechnicianNotFoundError(
                        f"Technician {payload.technician_id} does not exist"
                    )
                if not technician.is_active:
                    raise TechnicianInactiveError(
                        f"Technician {payload.technician_id} is inactive"
                    )

                customer = PostgresRepository.upsert_customer_by_phone(
                    session,
                    name=payload.customer_name,
                    phone=payload.customer_phone,
                )

                booking = Booking(
                    booking_ref=ref,
                    customer_id=customer.id,
                    technician_id=payload.technician_id,
                    customer_name=payload.customer_name,
                    customer_phone=payload.customer_phone,
                    service_type=payload.service_type,
                    start_time=payload.start_time,
                    end_time=payload.end_time,
                    status=payload.status.value,
                    call_id=payload.call_id,
                    notes=payload.notes,
                )
                session.add(booking)
                session.flush()
                return booking
        except IntegrityError as exc:
            if _is_slot_exclusion_violation(exc):
                raise SlotConflictError(
                    f"Technician {payload.technician_id} already has an active booking "
                    f"overlapping {payload.start_time.isoformat()} - {payload.end_time.isoformat()}"
                ) from exc
            raise

    @staticmethod
    def cancel_booking_in_tx(
        session: Session,
        booking_id: int,
        *,
        reason: str | None = None,
    ) -> Booking:
        """Cancel a booking inside an existing caller-owned transaction."""
        booking = PostgresRepository.get_booking_by_id(session, booking_id, for_update=True)
        if booking is None:
            raise BookingNotFoundError(f"Booking {booking_id} does not exist")

        if booking.status != BookingStatus.CANCELLED.value:
            booking.status = BookingStatus.CANCELLED.value
            booking.cancelled_at = datetime.now(UTC)
            if reason:
                booking.notes = (
                    f"{booking.notes} | Cancelled: {reason}".strip(" |")
                    if booking.notes
                    else f"Cancelled: {reason}"
                )
            session.flush()
        return booking

    @staticmethod
    def cancel_booking(
        session: Session,
        booking_id: int,
        *,
        reason: str | None = None,
    ) -> Booking:
        """Cancel a booking inside a transaction, immediately freeing the slot."""
        with session.begin():
            return BookingService.cancel_booking_in_tx(session, booking_id, reason=reason)

    @staticmethod
    def confirm_booking_in_tx(session: Session, booking_id: int) -> Booking:
        """Transition a pending visit booking to confirmed inside an active transaction."""
        booking = PostgresRepository.get_booking_by_id(session, booking_id, for_update=True)
        if booking is None:
            raise BookingNotFoundError(f"Booking {booking_id} does not exist")
        if booking.status == BookingStatus.CANCELLED.value:
            raise SlotConflictError(f"Booking {booking_id} is already cancelled")
        booking.status = BookingStatus.CONFIRMED.value
        session.flush()
        return booking

    @staticmethod
    def revert_to_pending_in_tx(
        session: Session,
        booking_id: int,
        *,
        reason: str | None = None,
    ) -> Booking:
        """Remove a tentative confirmation (e.g. caller changed mind) without cancelling yet."""
        booking = PostgresRepository.get_booking_by_id(session, booking_id, for_update=True)
        if booking is None:
            raise BookingNotFoundError(f"Booking {booking_id} does not exist")
        if booking.status != BookingStatus.CANCELLED.value:
            booking.status = BookingStatus.PENDING.value
            if reason:
                booking.notes = (
                    f"{booking.notes} | {reason}".strip(" |")
                    if booking.notes
                    else reason
                )
            session.flush()
        return booking
