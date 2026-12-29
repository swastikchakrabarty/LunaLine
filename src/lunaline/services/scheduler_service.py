"""Deterministic PostgreSQL scheduling, waitlist assignment, and handoff resolution service."""

from __future__ import annotations

from datetime import UTC, date, datetime, time, timedelta
from typing import Any
from uuid import uuid4
from zoneinfo import ZoneInfo

from sqlalchemy import or_, select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.orm import Session

from lunaline.contracts.domain import (
    AlternativeSlotOut,
    BookingNotFoundError,
    BookingOut,
    BookingStatus,
    DayScheduleResponse,
    HandoffNotFoundError,
    HumanHandoffOut,
    HumanHandoffResolveRequest,
    HumanHandoffResolveResponse,
    InvalidCallStateError,
    RescheduleRequest,
    RescheduleResultResponse,
    SchedulingDecisionOut,
    TechnicianDayScheduleOut,
    TechnicianInactiveError,
    TechnicianNotFoundError,
    TechnicianOut,
    WaitlistAssignResponse,
    WaitlistAssignmentOut,
    WaitlistStatus,
)
from lunaline.models.postgres import (
    Booking,
    HumanHandoff,
    SchedulingDecision,
    Technician,
    WaitingListCustomer,
    WaitlistAssignment,
)
from lunaline.repositories.postgres_repo import PostgresRepository
from lunaline.services.booking_service import BookingService, _is_slot_exclusion_violation
from lunaline.services.compatibility import is_specialty_compatible
from lunaline.observability.tracing import trace_span
from lunaline.time_utils import business_day_bounds_utc, format_business_tz


def _overlaps(a_start: datetime, a_end: datetime, b_start: datetime, b_end: datetime) -> bool:
    return a_start < b_end and b_start < a_end


class SchedulerService:
    """Deterministic scheduling engine enforcing PostgreSQL constraints and clear audit reasons."""

    @staticmethod
    def record_decision_in_tx(
        session: Session,
        *,
        decision_type: str,
        rule_code: str,
        reason: str,
        run_id: str | None = None,
        call_id: str | None = None,
        booking_id: int | None = None,
        waitlist_id: int | None = None,
        technician_id: int | None = None,
        previous_status: str | None = None,
        new_status: str | None = None,
        previous_start_time: datetime | None = None,
        previous_end_time: datetime | None = None,
        new_start_time: datetime | None = None,
        new_end_time: datetime | None = None,
        alternative_slots: list[dict[str, Any]] | None = None,
        idempotency_key: str | None = None,
    ) -> SchedulingDecision:
        """Persist an auditable deterministic scheduling decision in the current transaction."""
        dec = SchedulingDecision(
            decision_ref=f"DEC-{uuid4().hex[:10].upper()}",
            run_id=run_id,
            call_id=call_id,
            booking_id=booking_id,
            waitlist_id=waitlist_id,
            technician_id=technician_id,
            decision_type=decision_type,
            rule_code=rule_code,
            reason=reason,
            previous_status=previous_status,
            new_status=new_status,
            previous_start_time=previous_start_time,
            previous_end_time=previous_end_time,
            new_start_time=new_start_time,
            new_end_time=new_end_time,
            alternative_slots=alternative_slots or [],
            idempotency_key=idempotency_key,
        )
        session.add(dec)
        session.flush()
        return dec

    @staticmethod
    def create_or_get_handoff_in_tx(
        session: Session,
        *,
        reason_code: str,
        reason_detail: str,
        call_id: str | None = None,
        run_id: str | None = None,
        booking_id: int | None = None,
        customer_id: int | None = None,
        context_json: dict[str, Any] | None = None,
    ) -> HumanHandoff:
        """Persist an open human handoff idempotently per (call_id, reason_code)."""
        if call_id is not None:
            existing = session.scalars(
                select(HumanHandoff).where(
                    HumanHandoff.call_id == call_id,
                    HumanHandoff.reason_code == reason_code,
                    HumanHandoff.status == "open",
                )
            ).first()
            if existing is not None:
                return existing

        handoff = HumanHandoff(
            handoff_ref=f"HND-{uuid4().hex[:10].upper()}",
            call_id=call_id,
            run_id=run_id,
            booking_id=booking_id,
            customer_id=customer_id,
            reason_code=reason_code,
            reason_detail=reason_detail,
            context_json=context_json or {},
            status="open",
        )
        session.add(handoff)
        session.flush()
        return handoff

    @staticmethod
    def _compute_open_slots_for_tech(
        tech: Technician,
        active_bookings: list[Booking],
        *,
        target_date: date,
        duration_minutes: int,
        business_timezone: str,
        hours_start: int = 9,
        hours_end: int = 18,
    ) -> list[AlternativeSlotOut]:
        tz = ZoneInfo(business_timezone)
        step = timedelta(minutes=30)
        duration = timedelta(minutes=duration_minutes)
        day_start = datetime.combine(target_date, time(hours_start, 0), tzinfo=tz)
        day_end = datetime.combine(target_date, time(hours_end, 0), tzinfo=tz)

        slots: list[AlternativeSlotOut] = []
        cursor = day_start
        while cursor + duration <= day_end:
            cand_start_utc = cursor.astimezone(UTC)
            cand_end_utc = (cursor + duration).astimezone(UTC)
            conflict = any(
                _overlaps(cand_start_utc, cand_end_utc, b.start_time, b.end_time)
                for b in active_bookings
            )
            if not conflict:
                slots.append(
                    AlternativeSlotOut(
                        technician_id=tech.id,
                        technician_code=tech.code,
                        technician_name=tech.name,
                        start_time=cand_start_utc,
                        end_time=cand_end_utc,
                        start_time_ist=format_business_tz(cand_start_utc, business_timezone) or "",
                        end_time_ist=format_business_tz(cand_end_utc, business_timezone) or "",
                    )
                )
                cursor += duration
            else:
                cursor += step
        return slots

    @staticmethod
    def find_available_slots_in_tx(
        session: Session,
        *,
        target_date: date,
        duration_minutes: int = 60,
        preferred_technician_id: int | None = None,
        business_timezone: str = "Asia/Kolkata",
        hours_start: int = 9,
        hours_end: int = 18,
        limit: int = 6,
    ) -> list[AlternativeSlotOut]:
        """Find genuinely available slots from authoritative PostgreSQL active bookings."""
        day_start_utc, day_end_utc = business_day_bounds_utc(target_date, business_timezone)
        techs = PostgresRepository.list_technicians(session, active_only=True)
        if preferred_technician_id is not None:
            techs.sort(key=lambda t: (0 if t.id == preferred_technician_id else 1, t.id))

        all_active = list(
            session.scalars(
                select(Booking).where(
                    Booking.status.in_(("confirmed", "pending")),
                    Booking.start_time < day_end_utc,
                    Booking.end_time > day_start_utc,
                )
            ).all()
        )
        by_tech: dict[int, list[Booking]] = {}
        for b in all_active:
            by_tech.setdefault(b.technician_id, []).append(b)

        collected: list[AlternativeSlotOut] = []
        for tech in techs:
            tech_slots = SchedulerService._compute_open_slots_for_tech(
                tech,
                by_tech.get(tech.id, []),
                target_date=target_date,
                duration_minutes=duration_minutes,
                business_timezone=business_timezone,
                hours_start=hours_start,
                hours_end=hours_end,
            )
            collected.extend(tech_slots)
            if len(collected) >= limit:
                break
        return collected[:limit]

    @staticmethod
    def get_day_schedule(
        session: Session,
        *,
        target_date: date,
        business_timezone: str = "Asia/Kolkata",
        hours_start: int = 9,
        hours_end: int = 18,
    ) -> DayScheduleResponse:
        """Generate authoritative schedule grouped by technician with IST displays."""
        day_start_utc, day_end_utc = business_day_bounds_utc(target_date, business_timezone)
        with session.begin():
            techs = PostgresRepository.list_technicians(session, active_only=True)
            bookings = list(
                session.scalars(
                    select(Booking)
                    .where(
                        Booking.start_time < day_end_utc,
                        Booking.end_time > day_start_utc,
                    )
                    .order_by(Booking.start_time, Booking.id)
                ).all()
            )

        by_tech: dict[int, list[Booking]] = {}
        for b in bookings:
            by_tech.setdefault(b.technician_id, []).append(b)

        tech_schedules: list[TechnicianDayScheduleOut] = []
        total_active = 0
        total_cancelled = 0

        for tech in techs:
            t_rows = by_tech.get(tech.id, [])
            active_rows = [r for r in t_rows if r.status in ("confirmed", "pending")]
            cancelled_rows = [r for r in t_rows if r.status == "cancelled"]
            total_active += len(active_rows)
            total_cancelled += len(cancelled_rows)
            open_slots = SchedulerService._compute_open_slots_for_tech(
                tech,
                active_rows,
                target_date=target_date,
                duration_minutes=60,
                business_timezone=business_timezone,
                hours_start=hours_start,
                hours_end=hours_end,
            )
            tech_schedules.append(
                TechnicianDayScheduleOut(
                    technician=TechnicianOut.model_validate(tech),
                    active_visits=[BookingOut.model_validate(r) for r in active_rows],
                    cancelled_visits=[BookingOut.model_validate(r) for r in cancelled_rows],
                    open_slots=open_slots,
                )
            )

        return DayScheduleResponse(
            target_date=target_date,
            business_timezone=business_timezone,
            total_active_visits=total_active,
            total_cancelled_visits=total_cancelled,
            technicians=tech_schedules,
        )

    @staticmethod
    def _reschedule_booking_in_tx(
        session: Session,
        booking_id: int,
        payload: RescheduleRequest,
        *,
        business_timezone: str = "Asia/Kolkata",
        hours_start: int = 9,
        hours_end: int = 18,
    ) -> RescheduleResultResponse:
        """Execute atomic move inside an existing caller-owned transaction."""
        new_start_utc = payload.new_start_time.astimezone(UTC)
        new_end_utc = payload.new_end_time.astimezone(UTC)
        tz = ZoneInfo(business_timezone)
        new_start_local = new_start_utc.astimezone(tz)
        new_end_local = new_end_utc.astimezone(tz)

        if payload.idempotency_key:
            prior_dec = session.scalars(
                select(SchedulingDecision).where(
                    SchedulingDecision.idempotency_key == payload.idempotency_key
                )
            ).one_or_none()
            if prior_dec is not None and prior_dec.booking_id is not None:
                expected_tech = payload.technician_id
                expected_ist_range = (
                    f"{new_start_local.strftime('%H:%M')}-{new_end_local.strftime('%H:%M')} IST"
                )
                conflict = prior_dec.booking_id != booking_id
                if not conflict:
                    if prior_dec.decision_type == "rescheduled":
                        if (
                            (expected_tech is not None and prior_dec.technician_id != expected_tech)
                            or prior_dec.new_start_time != new_start_utc
                            or prior_dec.new_end_time != new_end_utc
                        ):
                            conflict = True
                    elif expected_ist_range not in prior_dec.reason or (
                        prior_dec.decision_type == "reschedule_rejected_full"
                        and expected_tech is not None
                        and f"technician {expected_tech}" not in prior_dec.reason
                    ):
                        conflict = True
                if conflict:
                    raise InvalidCallStateError(
                        f"Idempotency conflict: reschedule key '{payload.idempotency_key}' "
                        "already bound to a different booking or slot"
                    )
                existing_b = PostgresRepository.get_booking_by_id(session, prior_dec.booking_id)
                assert existing_b is not None
                alts = [AlternativeSlotOut.model_validate(a) for a in prior_dec.alternative_slots]
                return RescheduleResultResponse(
                    moved=(prior_dec.decision_type == "rescheduled"),
                    idempotent_replay=True,
                    booking=BookingOut.model_validate(existing_b),
                    decision=SchedulingDecisionOut.model_validate(prior_dec),
                    alternative_slots=alts,
                    handoff=None,
                )

        booking = PostgresRepository.get_booking_by_id(session, booking_id, for_update=True)
        if booking is None:
            raise BookingNotFoundError(f"Booking {booking_id} does not exist")
        if booking.status == BookingStatus.CANCELLED.value:
            raise InvalidCallStateError(f"Cannot reschedule cancelled booking {booking_id}")

        target_tech_id = payload.technician_id or booking.technician_id
        # Lock technicians in deterministic ascending ID order to avoid deadlocks
        for tid in sorted({booking.technician_id, target_tech_id}):
            tech = PostgresRepository.get_technician_for_update(session, tid)
            if tech is None:
                raise TechnicianNotFoundError(f"Technician {tid} does not exist")
            if tid == target_tech_id and not tech.is_active:
                raise TechnicianInactiveError(f"Technician {tid} is inactive")

        prev_start = booking.start_time
        prev_end = booking.end_time
        prev_status = booking.status
        duration_mins = max(30, int((new_end_utc - new_start_utc).total_seconds() // 60))

        # Reject out-of-business-hours requests cleanly without altering original booking
        if (
            new_start_local.date() != new_end_local.date()
            or new_start_local.hour < hours_start
            or new_end_local.hour > hours_end
            or (new_end_local.hour == hours_end and new_end_local.minute > 0)
        ):
            alternatives = SchedulerService.find_available_slots_in_tx(
                session,
                target_date=new_start_local.date(),
                duration_minutes=duration_mins,
                preferred_technician_id=target_tech_id,
                business_timezone=business_timezone,
                hours_start=hours_start,
                hours_end=hours_end,
            )
            alt_dicts = [a.model_dump(mode="json") for a in alternatives]
            dec = SchedulerService.record_decision_in_tx(
                session,
                decision_type="reschedule_rejected_outside_hours",
                rule_code="RULE_BUSINESS_HOURS_GUARD",
                reason=(
                    f"Requested window {new_start_local.strftime('%H:%M')}-"
                    f"{new_end_local.strftime('%H:%M')} IST outside {hours_start:02d}:00-{hours_end:02d}:00 IST; "
                    "original visit preserved."
                ),
                run_id=payload.run_id,
                call_id=payload.call_id,
                booking_id=booking.id,
                technician_id=booking.technician_id,
                previous_status=prev_status,
                new_status=prev_status,
                previous_start_time=prev_start,
                previous_end_time=prev_end,
                new_start_time=prev_start,
                new_end_time=prev_end,
                alternative_slots=alt_dicts,
                idempotency_key=payload.idempotency_key,
            )
            handoff_obj = None
            if payload.create_handoff_on_conflict:
                handoff_obj = SchedulerService.create_or_get_handoff_in_tx(
                    session,
                    reason_code="reschedule_outside_business_hours",
                    reason_detail=dec.reason,
                    call_id=payload.call_id,
                    run_id=payload.run_id,
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    context_json={"alternative_slots": alt_dicts},
                )
            return RescheduleResultResponse(
                moved=False,
                booking=BookingOut.model_validate(booking),
                decision=SchedulingDecisionOut.model_validate(dec),
                alternative_slots=alternatives,
                handoff=HumanHandoffOut.model_validate(handoff_obj) if handoff_obj else None,
            )

        try:
            with session.begin_nested():
                booking.technician_id = target_tech_id
                booking.start_time = new_start_utc
                booking.end_time = new_end_utc
                booking.status = BookingStatus.CONFIRMED.value
                session.flush()

            target_tech_row = session.get(Technician, target_tech_id)
            specialty_note = ""
            if target_tech_row and not is_specialty_compatible(
                booking.service_type, target_tech_row.specialty
            ):
                specialty_note = (
                    f" [specialty_review: {booking.service_type} vs {target_tech_row.specialty}]"
                )
            dec = SchedulerService.record_decision_in_tx(
                session,
                decision_type="rescheduled",
                rule_code="RULE_RESCHEDULE_ATOMIC_MOVE",
                reason=(
                    f"Atomically moved {booking.booking_ref} to technician {target_tech_id} "
                    f"({new_start_local.strftime('%Y-%m-%d %H:%M')}-{new_end_local.strftime('%H:%M')} IST)."
                    f"{specialty_note}"
                ),
                run_id=payload.run_id,
                call_id=payload.call_id,
                booking_id=booking.id,
                technician_id=target_tech_id,
                previous_status=prev_status,
                new_status=booking.status,
                previous_start_time=prev_start,
                previous_end_time=prev_end,
                new_start_time=booking.start_time,
                new_end_time=booking.end_time,
                idempotency_key=payload.idempotency_key,
            )
            return RescheduleResultResponse(
                moved=True,
                booking=BookingOut.model_validate(booking),
                decision=SchedulingDecisionOut.model_validate(dec),
                alternative_slots=[],
                handoff=None,
            )
        except IntegrityError as exc:
            if not _is_slot_exclusion_violation(exc):
                raise
            session.refresh(booking)
            alternatives = SchedulerService.find_available_slots_in_tx(
                session,
                target_date=new_start_local.date(),
                duration_minutes=duration_mins,
                preferred_technician_id=target_tech_id,
                business_timezone=business_timezone,
                hours_start=hours_start,
                hours_end=hours_end,
            )
            alt_dicts = [a.model_dump(mode="json") for a in alternatives]
            dec = SchedulerService.record_decision_in_tx(
                session,
                decision_type="reschedule_rejected_full",
                rule_code="RULE_RESCHEDULE_CONFLICT_ALTERNATIVES",
                reason=(
                    f"Requested slot for technician {target_tech_id} "
                    f"({new_start_local.strftime('%H:%M')}-{new_end_local.strftime('%H:%M')} IST) is full; "
                    f"original {booking.booking_ref} preserved with {len(alternatives)} alternatives."
                ),
                run_id=payload.run_id,
                call_id=payload.call_id,
                booking_id=booking.id,
                technician_id=booking.technician_id,
                previous_status=prev_status,
                new_status=booking.status,
                previous_start_time=prev_start,
                previous_end_time=prev_end,
                new_start_time=booking.start_time,
                new_end_time=booking.end_time,
                alternative_slots=alt_dicts,
                idempotency_key=payload.idempotency_key,
            )
            handoff_obj = None
            if payload.create_handoff_on_conflict or not alternatives:
                handoff_obj = SchedulerService.create_or_get_handoff_in_tx(
                    session,
                    reason_code="reschedule_slot_full",
                    reason_detail=dec.reason,
                    call_id=payload.call_id,
                    run_id=payload.run_id,
                    booking_id=booking.id,
                    customer_id=booking.customer_id,
                    context_json={"alternative_slots": alt_dicts},
                )
            return RescheduleResultResponse(
                moved=False,
                booking=BookingOut.model_validate(booking),
                decision=SchedulingDecisionOut.model_validate(dec),
                alternative_slots=alternatives,
                handoff=HumanHandoffOut.model_validate(handoff_obj) if handoff_obj else None,
            )

    @staticmethod
    def reschedule_booking(
        session: Session,
        booking_id: int,
        payload: RescheduleRequest,
        *,
        business_timezone: str = "Asia/Kolkata",
        hours_start: int = 9,
        hours_end: int = 18,
    ) -> RescheduleResultResponse:
        """Atomically move an active booking; preserve original and suggest alternatives if full."""
        with trace_span(
            "lunaline.scheduler.reschedule_booking",
            run_type="tool",
            inputs={
                "booking_id": booking_id,
                "technician_id": payload.technician_id,
                "new_start_time": payload.new_start_time.isoformat(),
                "new_end_time": payload.new_end_time.isoformat(),
            },
            metadata={"run_id": payload.run_id, "call_id": payload.call_id},
        ) as span:
            with session.begin():
                result = SchedulerService._reschedule_booking_in_tx(
                    session,
                    booking_id,
                    payload,
                    business_timezone=business_timezone,
                    hours_start=hours_start,
                    hours_end=hours_end,
                )
            span.outputs = {
                "moved": result.moved,
                "idempotent_replay": result.idempotent_replay,
                "booking_status": result.booking.status.value,
                "decision_rule_code": result.decision.rule_code,
                "decision_reason": result.decision.reason,
                "alternative_count": len(result.alternative_slots),
                "handoff_ref": result.handoff.handoff_ref if result.handoff else None,
            }
            return result

    @staticmethod
    def assign_waitlist_for_released_slots(
        session: Session,
        *,
        released_booking_id: int | None = None,
        run_id: str | None = None,
        business_timezone: str = "Asia/Kolkata",
    ) -> WaitlistAssignResponse:
        """Deterministically assign eligible waiting-list customers (priority ASC, FIFO) to freed slots.

        Newly created bookings explicitly use status='pending' (awaiting customer consent).
        """
        with trace_span(
            "lunaline.scheduler.assign_waitlist",
            run_type="tool",
            inputs={"released_booking_id": released_booking_id},
            metadata={"run_id": run_id},
        ) as span:
            assigned_outs: list[WaitlistAssignmentOut] = []
            decision_outs: list[SchedulingDecisionOut] = []
            new_booking_outs: list[BookingOut] = []
            skipped: list[str] = []

            with session.begin():
                if released_booking_id is not None:
                    released_list = [
                        PostgresRepository.get_booking_by_id(
                            session, released_booking_id, for_update=True
                        )
                    ]
                    if released_list[0] is None:
                        raise BookingNotFoundError(f"Booking {released_booking_id} does not exist")
                else:
                    assigned_subq = select(WaitlistAssignment.released_booking_id)
                    released_list = list(
                        session.scalars(
                            select(Booking)
                            .where(
                                Booking.status == BookingStatus.CANCELLED.value,
                                Booking.id.not_in(assigned_subq),
                            )
                            .order_by(Booking.start_time, Booking.id)
                            .with_for_update(skip_locked=True)
                        ).all()
                    )

                for released in released_list:
                    assert released is not None
                    if released.status != BookingStatus.CANCELLED.value:
                        skipped.append(f"Booking {released.booking_ref} is not cancelled")
                        continue

                    already_filled = session.scalars(
                        select(WaitlistAssignment).where(
                            WaitlistAssignment.released_booking_id == released.id
                        )
                    ).first()
                    if already_filled is not None:
                        skipped.append(f"Released slot {released.booking_ref} already assigned")
                        continue

                    # Lock target technician row cleanly before slot assignment
                    tech = PostgresRepository.get_technician_for_update(
                        session, released.technician_id
                    )
                    if tech is None or not tech.is_active:
                        skipped.append(f"Technician {released.technician_id} unavailable")
                        continue

                    # Confirm the slot wasn't already reclaimed by another active booking
                    slot_occupied = session.scalars(
                        select(Booking).where(
                            Booking.technician_id == released.technician_id,
                            Booking.status.in_(("confirmed", "pending")),
                            Booking.start_time < released.end_time,
                            Booking.end_time > released.start_time,
                        )
                    ).first()
                    if slot_occupied is not None:
                        skipped.append(
                            f"Freed slot from {released.booking_ref} already occupied by {slot_occupied.booking_ref}"
                        )
                        continue

                    # Deterministic ordering: priority ASC, created_at ASC, id ASC
                    candidates = list(
                        session.scalars(
                            select(WaitingListCustomer)
                            .where(
                                WaitingListCustomer.status == WaitlistStatus.WAITING.value,
                                or_(
                                    WaitingListCustomer.preferred_technician_id.is_(None),
                                    WaitingListCustomer.preferred_technician_id == released.technician_id,
                                ),
                                or_(
                                    WaitingListCustomer.preferred_window_start.is_(None),
                                    (
                                        (WaitingListCustomer.preferred_window_start <= released.start_time)
                                        & (WaitingListCustomer.preferred_window_end >= released.end_time)
                                    ),
                                ),
                            )
                            .order_by(
                                WaitingListCustomer.priority.asc(),
                                WaitingListCustomer.created_at.asc(),
                                WaitingListCustomer.id.asc(),
                            )
                            .with_for_update(skip_locked=True)
                        ).all()
                    )

                    # Deterministic ordering: priority ASC, specialty/tech match tie-break, FIFO
                    candidates.sort(
                        key=lambda c: (
                            c.priority,
                            0 if c.preferred_technician_id == tech.id else 1,
                            0 if is_specialty_compatible(c.preferred_service, tech.specialty) else 1,
                            c.created_at,
                            c.id,
                        )
                    )
                    chosen: WaitingListCustomer | None = None
                    for cand in candidates:
                        # Never double-book the same customer in overlapping time slots
                        customer_overlap = session.scalars(
                            select(Booking).where(
                                Booking.customer_id == cand.customer_id,
                                Booking.status.in_(("confirmed", "pending")),
                                Booking.start_time < released.end_time,
                                Booking.end_time > released.start_time,
                            )
                        ).first()
                        if customer_overlap is None:
                            chosen = cand
                            break

                    if chosen is None:
                        skipped.append(f"No eligible waiting-list customer for {released.booking_ref}")
                        continue

                    try:
                        with session.begin_nested():
                            compat = is_specialty_compatible(chosen.preferred_service, tech.specialty)
                            specialty_flag = (
                                f" [specialty_review: {chosen.preferred_service} vs {tech.specialty}]"
                                if not compat
                                else ""
                            )
                            new_booking = Booking(
                                booking_ref=f"BK-WL-{uuid4().hex[:8].upper()}",
                                customer_id=chosen.customer_id,
                                technician_id=released.technician_id,
                                customer_name=chosen.customer_name,
                                customer_phone=chosen.customer_phone,
                                service_type=chosen.preferred_service,
                                start_time=released.start_time,
                                end_time=released.end_time,
                                status=BookingStatus.PENDING.value,
                                notes=(
                                    f"Waitlist assignment from {released.booking_ref}; "
                                    f"pending explicit customer confirmation (no implied consent).{specialty_flag}"
                                ),
                            )
                            session.add(new_booking)
                            session.flush()

                            chosen.status = WaitlistStatus.BOOKED.value
                            chosen.notes = (
                                f"{chosen.notes} | Assigned pending confirmation to {new_booking.booking_ref}".strip(" |")
                                if chosen.notes
                                else f"Assigned pending confirmation to {new_booking.booking_ref}"
                            )

                            ist_start = format_business_tz(new_booking.start_time, business_timezone)
                            dec = SchedulerService.record_decision_in_tx(
                                session,
                                decision_type="waitlist_assigned",
                                rule_code="RULE_WAITLIST_PRIORITY_FIFO",
                                reason=(
                                    f"Assigned waitlist customer {chosen.customer_name} (priority={chosen.priority}) "
                                    f"to freed slot {ist_start} as pending confirmation.{specialty_flag}"
                                ),
                                run_id=run_id,
                                booking_id=new_booking.id,
                                waitlist_id=chosen.id,
                                technician_id=released.technician_id,
                                previous_status=WaitlistStatus.WAITING.value,
                                new_status=BookingStatus.PENDING.value,
                                new_start_time=new_booking.start_time,
                                new_end_time=new_booking.end_time,
                            )
                            assignment = WaitlistAssignment(
                                waitlist_id=chosen.id,
                                released_booking_id=released.id,
                                assigned_booking_id=new_booking.id,
                                decision_id=dec.id,
                                assigned_status=BookingStatus.PENDING.value,
                            )
                            session.add(assignment)
                            session.flush()

                            assigned_outs.append(WaitlistAssignmentOut.model_validate(assignment))
                            decision_outs.append(SchedulingDecisionOut.model_validate(dec))
                            new_booking_outs.append(BookingOut.model_validate(new_booking))
                    except IntegrityError:
                        skipped.append(
                            f"Concurrent assignment conflict avoided for {released.booking_ref}"
                        )

            span.outputs = {
                "assigned_count": len(assigned_outs),
                "skipped_reasons": skipped,
            }
            return WaitlistAssignResponse(
                assigned=assigned_outs,
                decisions=decision_outs,
                new_bookings=new_booking_outs,
                skipped_reasons=skipped,
            )

    @staticmethod
    def resolve_human_handoff(
        session: Session,
        handoff_id: int,
        payload: HumanHandoffResolveRequest,
        *,
        business_timezone: str = "Asia/Kolkata",
    ) -> HumanHandoffResolveResponse:
        """Idempotently resolve an open human handoff with explicit human consent/action."""
        with trace_span(
            "lunaline.scheduler.resolve_human_handoff",
            run_type="tool",
            inputs={"handoff_id": handoff_id, "action": payload.action},
            metadata={"resolved_by": payload.resolved_by},
        ) as span:
            with session.begin():
                existing_idem = session.scalars(
                    select(HumanHandoff).where(
                        HumanHandoff.resolution_idempotency_key == payload.idempotency_key
                    )
                ).one_or_none()
                if existing_idem is not None:
                    dec_obj = session.scalars(
                        select(SchedulingDecision)
                        .where(SchedulingDecision.idempotency_key == f"handoff:{payload.idempotency_key}")
                    ).one()
                    conflict = (
                        existing_idem.id != handoff_id
                        or existing_idem.resolution_action != payload.action
                        or existing_idem.resolved_by != payload.resolved_by
                    )
                    if not conflict and payload.action == "reschedule_visit":
                        if (
                            (payload.new_technician_id is not None and dec_obj.technician_id != payload.new_technician_id)
                            or dec_obj.new_start_time != payload.new_start_time.astimezone(UTC)  # type: ignore[union-attr]
                            or dec_obj.new_end_time != payload.new_end_time.astimezone(UTC)  # type: ignore[union-attr]
                        ):
                            conflict = True
                    if conflict:
                        raise InvalidCallStateError(
                            f"Idempotency conflict: handoff key '{payload.idempotency_key}' "
                            "reused with different handoff or resolution parameters"
                        )
                    booking_obj = (
                        PostgresRepository.get_booking_by_id(session, existing_idem.booking_id)
                        if existing_idem.booking_id
                        else None
                    )
                    res = HumanHandoffResolveResponse(
                        idempotent_replay=True,
                        handoff=HumanHandoffOut.model_validate(existing_idem),
                        booking=BookingOut.model_validate(booking_obj) if booking_obj else None,
                        decision=SchedulingDecisionOut.model_validate(dec_obj),
                    )
                    span.outputs = {"idempotent_replay": True, "decision_rule_code": res.decision.rule_code}
                    return res

                handoff = PostgresRepository.get_human_handoff_by_id(
                    session, handoff_id, for_update=True
                )
                if handoff is None:
                    raise HandoffNotFoundError(f"HumanHandoff {handoff_id} does not exist")
                if handoff.status != "open":
                    raise InvalidCallStateError(
                        f"HumanHandoff {handoff_id} is already '{handoff.status}'"
                    )

                booking: Booking | None = None
                prev_status: str | None = None
                if handoff.booking_id is not None:
                    booking = PostgresRepository.get_booking_by_id(
                        session, handoff.booking_id, for_update=True
                    )
                    prev_status = booking.status if booking else None

                if payload.action == "confirm_visit":
                    if booking is None:
                        raise BookingNotFoundError("Handoff has no associated booking to confirm")
                    BookingService.confirm_booking_in_tx(session, booking.id)
                    rule_code = "RULE_HUMAN_CONFIRM_VISIT"
                    reason = f"Human operator {payload.resolved_by} explicitly confirmed {booking.booking_ref}."
                elif payload.action == "cancel_visit":
                    if booking is None:
                        raise BookingNotFoundError("Handoff has no associated booking to cancel")
                    BookingService.cancel_booking_in_tx(
                        session,
                        booking.id,
                        reason=payload.notes or f"Cancelled by human operator {payload.resolved_by}",
                    )
                    rule_code = "RULE_HUMAN_CANCEL_VISIT"
                    reason = f"Human operator {payload.resolved_by} cancelled {booking.booking_ref}."
                elif payload.action == "opt_out":
                    if handoff.customer_id is not None:
                        PostgresRepository.mark_customer_do_not_call(
                            session,
                            handoff.customer_id,
                            reason=payload.notes or f"Opt-out recorded by {payload.resolved_by}",
                        )
                    if booking is not None and booking.status == BookingStatus.CONFIRMED.value:
                        BookingService.revert_to_pending_in_tx(
                            session, booking.id, reason="Reverted confirmation on human opt-out"
                        )
                    rule_code = "RULE_HUMAN_OPT_OUT"
                    reason = f"Human operator {payload.resolved_by} marked customer do_not_call=true."
                elif payload.action == "manual_follow_up":
                    rule_code = "RULE_HUMAN_MANUAL_FOLLOW_UP"
                    reason = (
                        f"Human operator {payload.resolved_by} resolved handoff {handoff.handoff_ref}: "
                        f"{payload.notes or 'manual follow-up completed'}."
                    )
                else:  # reschedule_visit atomically inside the SAME transaction
                    assert payload.new_start_time is not None and payload.new_end_time is not None
                    assert booking is not None
                    resched = SchedulerService._reschedule_booking_in_tx(
                        session,
                        booking.id,
                        RescheduleRequest(
                            technician_id=payload.new_technician_id or booking.technician_id,
                            new_start_time=payload.new_start_time,
                            new_end_time=payload.new_end_time,
                            run_id=handoff.run_id,
                            call_id=handoff.call_id,
                            create_handoff_on_conflict=False,
                        ),
                        business_timezone=business_timezone,
                    )
                    if not resched.moved:
                        raise InvalidCallStateError(
                            "Requested reschedule slot is unavailable; original visit preserved."
                        )
                    rule_code = "RULE_HUMAN_RESCHEDULE_VISIT"
                    reason = (
                        f"Human operator {payload.resolved_by} moved {resched.booking.booking_ref} "
                        f"to {resched.booking.start_time_ist}."
                    )

                handoff.status = "resolved"
                handoff.resolution_action = payload.action
                handoff.resolution_notes = payload.notes
                handoff.resolved_by = payload.resolved_by
                handoff.resolution_idempotency_key = payload.idempotency_key
                handoff.resolved_at = datetime.now(UTC)

                dec = SchedulerService.record_decision_in_tx(
                    session,
                    decision_type=f"handoff_{payload.action}",
                    rule_code=rule_code,
                    reason=reason,
                    run_id=handoff.run_id,
                    call_id=handoff.call_id,
                    booking_id=booking.id if booking else None,
                    technician_id=booking.technician_id if booking else None,
                    previous_status=prev_status,
                    new_status=booking.status if booking else None,
                    new_start_time=booking.start_time if booking else None,
                    new_end_time=booking.end_time if booking else None,
                    idempotency_key=f"handoff:{payload.idempotency_key}",
                )
                session.flush()
                res = HumanHandoffResolveResponse(
                    idempotent_replay=False,
                    handoff=HumanHandoffOut.model_validate(handoff),
                    booking=BookingOut.model_validate(booking) if booking else None,
                    decision=SchedulingDecisionOut.model_validate(dec),
                )
                span.outputs = {
                    "idempotent_replay": False,
                    "handoff_status": res.handoff.status,
                    "decision_rule_code": res.decision.rule_code,
                }
                return res
