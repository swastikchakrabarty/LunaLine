"""Timezone utilities ensuring OS-independent Asia/Kolkata parsing and UTC persistence."""

from datetime import UTC, date, datetime, time, timedelta
from zoneinfo import ZoneInfo

DEFAULT_BUSINESS_TZ = "Asia/Kolkata"


def resolve_tz(tz_name: str = DEFAULT_BUSINESS_TZ) -> ZoneInfo:
    """Resolve an IANA timezone name."""
    return ZoneInfo(tz_name)


def to_utc(dt: datetime) -> datetime:
    """Convert an aware datetime to UTC."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime must be timezone-aware before converting to UTC")
    return dt.astimezone(UTC)


def to_business_tz(dt: datetime, business_tz: str = DEFAULT_BUSINESS_TZ) -> datetime:
    """Convert an aware datetime into the configured business timezone (Asia/Kolkata)."""
    if dt.tzinfo is None or dt.utcoffset() is None:
        raise ValueError("Datetime must be timezone-aware")
    return dt.astimezone(resolve_tz(business_tz))


def format_business_tz(
    dt: datetime | None,
    business_tz: str = DEFAULT_BUSINESS_TZ,
) -> str | None:
    """Format an aware datetime as an ISO-8601 string in the business timezone."""
    if dt is None:
        return None
    return to_business_tz(dt, business_tz).isoformat()


def business_today(business_tz: str = DEFAULT_BUSINESS_TZ) -> date:
    """Return current calendar date in the business timezone regardless of OS TZ."""
    return datetime.now(resolve_tz(business_tz)).date()


def business_day_bounds_utc(
    target_date: date,
    business_tz: str = DEFAULT_BUSINESS_TZ,
) -> tuple[datetime, datetime]:
    """Return [start_utc, end_utc) for a calendar date in the business timezone."""
    tz = resolve_tz(business_tz)
    start_local = datetime.combine(target_date, time(0, 0), tzinfo=tz)
    end_local = start_local + timedelta(days=1)
    return start_local.astimezone(UTC), end_local.astimezone(UTC)

