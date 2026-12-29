from __future__ import annotations

from calendar import monthrange
from datetime import date, datetime, timedelta, timezone

from backend.config import DHAKA_TZ


def now_utc() -> datetime:
    return datetime.now(timezone.utc)


def now_utc_iso() -> str:
    return now_utc().isoformat(timespec="seconds")


def now_dhaka() -> datetime:
    return datetime.now(DHAKA_TZ)


def today_dhaka() -> date:
    return now_dhaka().date()


def parse_iso_date(value: str, field_name: str = "date") -> date:
    raw = (value or "").strip()
    try:
        return date.fromisoformat(raw)
    except ValueError as exc:
        raise ValueError(f"Invalid {field_name}. Expected YYYY-MM-DD.") from exc


def to_dhaka_date(iso_timestamp: str) -> date:
    dt = datetime.fromisoformat(iso_timestamp)
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt.astimezone(DHAKA_TZ).date()


def period_bounds(period_type: str, anchor: date | None = None) -> tuple[date, date]:
    """Return (start, end) inclusive bounds.

    - week: Sunday through Saturday containing `anchor`
    - month: calendar month containing `anchor`
    """
    ref = anchor or today_dhaka()
    if period_type == "week":
        # Python weekday(): Monday=0 ... Sunday=6
        days_since_sunday = (ref.weekday() + 1) % 7
        start = ref - timedelta(days=days_since_sunday)
        end = start + timedelta(days=6)
        return start, end
    if period_type == "month":
        start = ref.replace(day=1)
        last_day = monthrange(ref.year, ref.month)[1]
        end = ref.replace(day=last_day)
        return start, end
    raise ValueError("period_type must be 'week' or 'month'.")


def window_bounds(window_days: int, today: date | None = None) -> tuple[date, date]:
    """Return inclusive last-N-calendar-days window in Asia/Dhaka time."""
    if window_days <= 0:
        raise ValueError("window_days must be a positive integer.")
    end = today or today_dhaka()
    start = end - timedelta(days=window_days - 1)
    return start, end
