"""Deterministic Phase 1/2 database seed for Luna Line.

Creates exactly:
- 3 technicians
- 10 active tomorrow bookings awaiting confirmation (status='pending')
- 4 waiting-list customers
- 14 corresponding customer records
"""

from datetime import UTC, datetime
from zoneinfo import ZoneInfo

from sqlalchemy import func, select, text
from sqlalchemy.orm import Session

from lunaline.config import get_settings
from lunaline.contracts.domain import SeedSummary
from lunaline.db.postgres import create_db_engine, create_session_factory
from lunaline.models.postgres import (
    Booking,
    Customer,
    Technician,
    WaitingListCustomer,
)

EXPECTED_CUSTOMERS = 14
EXPECTED_TECHNICIANS = 3
EXPECTED_BOOKINGS = 10
EXPECTED_WAITLIST = 4
_IST = ZoneInfo("Asia/Kolkata")


def _ist(year: int, month: int, day: int, hour: int, minute: int = 0) -> datetime:
    """Construct a business-timezone (Asia/Kolkata) timestamp persisted in UTC."""
    return datetime(year, month, day, hour, minute, tzinfo=_IST).astimezone(UTC)


def seed_database(session: Session, *, reset: bool = True) -> SeedSummary:
    """Populate PostgreSQL with exact Phase 1 deterministic seed data."""
    with session.begin():
        if reset:
            session.execute(
                text(
                    "TRUNCATE TABLE human_handoffs, waitlist_assignments, scheduling_decisions, "
                    "call_turn_records, call_responses, bookings, "
                    "waiting_list_customers, customers, technicians RESTART IDENTITY CASCADE"
                )
            )
        else:
            existing_custs = session.scalar(select(func.count(Customer.id))) or 0
            existing_techs = session.scalar(select(func.count(Technician.id))) or 0
            existing_bookings = session.scalar(select(func.count(Booking.id))) or 0
            existing_waitlist = session.scalar(select(func.count(WaitingListCustomer.id))) or 0
            if (existing_custs, existing_techs, existing_bookings, existing_waitlist) == (
                EXPECTED_CUSTOMERS,
                EXPECTED_TECHNICIANS,
                EXPECTED_BOOKINGS,
                EXPECTED_WAITLIST,
            ):
                return SeedSummary(
                    customers=existing_custs,
                    technicians=existing_techs,
                    bookings=existing_bookings,
                    waiting_list_customers=existing_waitlist,
                )
            if any((existing_custs, existing_techs, existing_bookings, existing_waitlist)):
                raise RuntimeError(
                    "Database contains partial seed data; rerun with reset=True. "
                    f"Found customers={existing_custs}, technicians={existing_techs}, "
                    f"bookings={existing_bookings}, waiting_list_customers={existing_waitlist}"
                )

        technicians = [
            Technician(
                code="tech-01",
                name="Maya Lin",
                specialty="Washer & Dryer Repair",
                phone="+1-555-0101",
                is_active=True,
            ),
            Technician(
                code="tech-02",
                name="Carlos Vega",
                specialty="Refrigeration & Cooling",
                phone="+1-555-0102",
                is_active=True,
            ),
            Technician(
                code="tech-03",
                name="Priya Nair",
                specialty="Kitchen & Electrical Appliances",
                phone="+1-555-0103",
                is_active=True,
            ),
        ]
        session.add_all(technicians)

        visit_customers = [
            Customer(
                customer_ref="CUST-1001",
                name="Alice Mercer",
                phone="+1-555-0201",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-1002",
                name="Aarav Sharma",
                phone="+1-555-0202",
                preferred_language="hi",
            ),
            Customer(
                customer_ref="CUST-1003",
                name="Clara Osei",
                phone="+1-555-0203",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-1004",
                name="Rohan Verma",
                phone="+1-555-0204",
                preferred_language="hinglish",
            ),
            Customer(
                customer_ref="CUST-1005",
                name="Elena Rostova",
                phone="+1-555-0205",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-1006",
                name="Farid Hassan",
                phone="+1-555-0206",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-1007",
                name="Meera Joshi",
                phone="+1-555-0207",
                preferred_language="hi",
            ),
            Customer(
                customer_ref="CUST-1008",
                name="Henry Walsh",
                phone="+1-555-0208",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-1009",
                name="Neha Kapoor",
                phone="+1-555-0209",
                preferred_language="hinglish",
            ),
            Customer(
                customer_ref="CUST-1010",
                name="Jonas Lindqvist",
                phone="+1-555-0210",
                preferred_language="en",
            ),
        ]

        waitlist_customers_records = [
            Customer(
                customer_ref="CUST-2001",
                name="Kendra Morales",
                phone="+1-555-0301",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-2002",
                name="Liam Gallagher",
                phone="+1-555-0302",
                preferred_language="en",
            ),
            Customer(
                customer_ref="CUST-2003",
                name="Monica Patel",
                phone="+1-555-0303",
                preferred_language="hi",
            ),
            Customer(
                customer_ref="CUST-2004",
                name="Noah Brooks",
                phone="+1-555-0304",
                preferred_language="en",
            ),
        ]
        session.add_all(visit_customers + waitlist_customers_records)
        session.flush()

        tech1, tech2, tech3 = technicians

        # All 10 initial bookings are active tomorrow visits in Asia/Kolkata awaiting confirmation
        bookings = [
            Booking(
                booking_ref="BK-1001",
                customer_id=visit_customers[0].id,
                technician_id=tech1.id,
                customer_name=visit_customers[0].name,
                customer_phone=visit_customers[0].phone,
                service_type="Washing Machine Service",
                start_time=_ist(2026, 12, 29, 9, 0),
                end_time=_ist(2026, 12, 29, 10, 0),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1002",
                customer_id=visit_customers[1].id,
                technician_id=tech1.id,
                customer_name=visit_customers[1].name,
                customer_phone=visit_customers[1].phone,
                service_type="Dryer Diagnostic",
                start_time=_ist(2026, 12, 29, 10, 30),
                end_time=_ist(2026, 12, 29, 11, 30),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1003",
                customer_id=visit_customers[2].id,
                technician_id=tech1.id,
                customer_name=visit_customers[2].name,
                customer_phone=visit_customers[2].phone,
                service_type="Washer Drain Inspection",
                start_time=_ist(2026, 12, 29, 13, 0),
                end_time=_ist(2026, 12, 29, 14, 0),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1004",
                customer_id=visit_customers[3].id,
                technician_id=tech1.id,
                customer_name=visit_customers[3].name,
                customer_phone=visit_customers[3].phone,
                service_type="Spin Cycle Repair",
                start_time=_ist(2026, 12, 29, 14, 30),
                end_time=_ist(2026, 12, 29, 15, 30),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1005",
                customer_id=visit_customers[4].id,
                technician_id=tech2.id,
                customer_name=visit_customers[4].name,
                customer_phone=visit_customers[4].phone,
                service_type="Refrigerator Cooling Check",
                start_time=_ist(2026, 12, 29, 9, 30),
                end_time=_ist(2026, 12, 29, 10, 30),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1006",
                customer_id=visit_customers[5].id,
                technician_id=tech2.id,
                customer_name=visit_customers[5].name,
                customer_phone=visit_customers[5].phone,
                service_type="Freezer Seal Maintenance",
                start_time=_ist(2026, 12, 29, 11, 0),
                end_time=_ist(2026, 12, 29, 12, 0),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1007",
                customer_id=visit_customers[6].id,
                technician_id=tech2.id,
                customer_name=visit_customers[6].name,
                customer_phone=visit_customers[6].phone,
                service_type="AC Compressor Check",
                start_time=_ist(2026, 12, 29, 14, 0),
                end_time=_ist(2026, 12, 29, 15, 0),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1008",
                customer_id=visit_customers[7].id,
                technician_id=tech3.id,
                customer_name=visit_customers[7].name,
                customer_phone=visit_customers[7].phone,
                service_type="Dishwasher Leak Inspection",
                start_time=_ist(2026, 12, 29, 9, 0),
                end_time=_ist(2026, 12, 29, 10, 0),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1009",
                customer_id=visit_customers[8].id,
                technician_id=tech3.id,
                customer_name=visit_customers[8].name,
                customer_phone=visit_customers[8].phone,
                service_type="Microwave Heating Check",
                start_time=_ist(2026, 12, 29, 11, 30),
                end_time=_ist(2026, 12, 29, 12, 30),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
            Booking(
                booking_ref="BK-1010",
                customer_id=visit_customers[9].id,
                technician_id=tech3.id,
                customer_name=visit_customers[9].name,
                customer_phone=visit_customers[9].phone,
                service_type="Induction Cooktop Service",
                start_time=_ist(2026, 12, 29, 15, 30),
                end_time=_ist(2026, 12, 29, 16, 30),
                status="pending",
                notes="Tomorrow visit awaiting confirmation",
            ),
        ]
        session.add_all(bookings)

        waitlist = [
            WaitingListCustomer(
                customer_id=waitlist_customers_records[0].id,
                customer_name=waitlist_customers_records[0].name,
                customer_phone=waitlist_customers_records[0].phone,
                preferred_service="Washing Machine Service",
                preferred_technician_id=tech1.id,
                preferred_window_start=_ist(2026, 12, 29, 9, 0),
                preferred_window_end=_ist(2026, 12, 29, 12, 0),
                priority=1,
                status="waiting",
                notes="Requests earliest cancellation opening",
            ),
            WaitingListCustomer(
                customer_id=waitlist_customers_records[1].id,
                customer_name=waitlist_customers_records[1].name,
                customer_phone=waitlist_customers_records[1].phone,
                preferred_service="Refrigerator Cooling Check",
                preferred_technician_id=tech2.id,
                preferred_window_start=_ist(2026, 12, 29, 13, 0),
                preferred_window_end=_ist(2026, 12, 29, 17, 0),
                priority=2,
                status="waiting",
            ),
            WaitingListCustomer(
                customer_id=waitlist_customers_records[2].id,
                customer_name=waitlist_customers_records[2].name,
                customer_phone=waitlist_customers_records[2].phone,
                preferred_service="Microwave Heating Check",
                preferred_technician_id=tech3.id,
                preferred_window_start=_ist(2026, 12, 29, 9, 0),
                preferred_window_end=_ist(2026, 12, 29, 13, 0),
                priority=2,
                status="waiting",
            ),
            WaitingListCustomer(
                customer_id=waitlist_customers_records[3].id,
                customer_name=waitlist_customers_records[3].name,
                customer_phone=waitlist_customers_records[3].phone,
                preferred_service="Dishwasher Leak Inspection",
                preferred_technician_id=None,
                preferred_window_start=None,
                preferred_window_end=None,
                priority=3,
                status="waiting",
                notes="Flexible across any technician",
            ),
        ]
        session.add_all(waitlist)
        session.flush()

        cust_count = session.scalar(select(func.count(Customer.id))) or 0
        tech_count = session.scalar(select(func.count(Technician.id))) or 0
        booking_count = session.scalar(select(func.count(Booking.id))) or 0
        waitlist_count = session.scalar(select(func.count(WaitingListCustomer.id))) or 0

        if (cust_count, tech_count, booking_count, waitlist_count) != (
            EXPECTED_CUSTOMERS,
            EXPECTED_TECHNICIANS,
            EXPECTED_BOOKINGS,
            EXPECTED_WAITLIST,
        ):
            raise RuntimeError(
                f"Seed count mismatch: customers={cust_count}, technicians={tech_count}, "
                f"bookings={booking_count}, waiting_list_customers={waitlist_count}"
            )

        return SeedSummary(
            customers=cust_count,
            technicians=tech_count,
            bookings=booking_count,
            waiting_list_customers=waitlist_count,
        )


def run_seed(*, database_url: str | None = None, reset: bool = True) -> SeedSummary:
    """Create engine, run seed_database, and return verified counts."""
    url = database_url or get_settings().database_url
    engine = create_db_engine(url, pool_size=2, max_overflow=2)
    try:
        session_factory = create_session_factory(engine)
        with session_factory() as session:
            return seed_database(session, reset=reset)
    finally:
        engine.dispose()


if __name__ == "__main__":
    summary = run_seed(reset=True)
    print(
        f"Seeded Luna Line PostgreSQL: "
        f"{summary.customers} customers, "
        f"{summary.technicians} technicians, "
        f"{summary.bookings} bookings, "
        f"{summary.waiting_list_customers} waiting-list customers"
    )
