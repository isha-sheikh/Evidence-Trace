"""Centralized UTC timestamp normalization, ISO-8601 serialization, and report timezone formatting."""

from __future__ import annotations

from datetime import datetime, timedelta, timezone, tzinfo
from typing import Annotated
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import AfterValidator, PlainSerializer


def utc_now() -> datetime:
    """Return the current instant as a timezone-aware UTC datetime."""
    return datetime.now(timezone.utc)


def ensure_utc(value: datetime) -> datetime:
    """Normalize any naive (assumed historical UTC) or aware datetime to UTC."""
    if value.tzinfo is None or value.utcoffset() is None:
        return value.replace(tzinfo=timezone.utc)
    return value.astimezone(timezone.utc)


def format_utc_iso(value: datetime | None) -> str | None:
    """Serialize a datetime to canonical UTC ISO-8601 with trailing 'Z'."""
    if value is None:
        return None
    return ensure_utc(value).isoformat().replace("+00:00", "Z")


UTCDatetime = Annotated[
    datetime,
    AfterValidator(ensure_utc),
    PlainSerializer(lambda dt: format_utc_iso(dt), return_type=str, when_used="json"),
]


def _format_utc_offset(offset: timedelta | None) -> str:
    if offset is None:
        return "UTC+00:00"
    total_minutes = int(offset.total_seconds() // 60)
    sign = "+" if total_minutes >= 0 else "-"
    abs_mins = abs(total_minutes)
    hours, minutes = divmod(abs_mins, 60)
    return f"UTC{sign}{hours:02d}:{minutes:02d}"


def resolve_report_timezone(
    tz_name: str | None = None,
    utc_offset_minutes: int | None = None,
) -> tuple[tzinfo, str]:
    """
    Resolve an IANA timezone or fixed UTC offset for forensic report presentation.
    Never alters stored UTC instants; safely falls back to UTC on invalid input.
    """
    cleaned = (tz_name or "").strip()
    if cleaned and cleaned.upper() != "UTC":
        try:
            zi = ZoneInfo(cleaned)
            return zi, cleaned
        except (ZoneInfoNotFoundError, KeyError, ValueError):
            pass
    if utc_offset_minutes is not None and -840 <= utc_offset_minutes <= 840:
        fixed = timezone(timedelta(minutes=utc_offset_minutes))
        return fixed, _format_utc_offset(timedelta(minutes=utc_offset_minutes))
    return timezone.utc, "UTC"


def describe_timezone_label(
    tz_name: str | None = None,
    utc_offset_minutes: int | None = None,
    *,
    at_instant: datetime | None = None,
) -> str:
    """Return human-readable report timezone identification, e.g. 'Asia/Kolkata (IST, UTC+05:30)'."""
    target_tz, zone_label = resolve_report_timezone(tz_name, utc_offset_minutes)
    ref = ensure_utc(at_instant or utc_now()).astimezone(target_tz)
    offset_str = _format_utc_offset(ref.utcoffset())
    abbr = ref.tzname() or ""
    if zone_label == "UTC":
        return "UTC (UTC+00:00)"
    if abbr and abbr != zone_label and not abbr.startswith(("+", "-")):
        return f"{zone_label} ({abbr}, {offset_str})"
    return f"{zone_label} ({offset_str})"


def format_report_timestamp(
    value: datetime | None,
    tz_name: str | None = None,
    utc_offset_minutes: int | None = None,
) -> str:
    """
    Format a stored UTC datetime into the requested local timezone with explicit zone/offset,
    e.g. '16 December 2026, 08:50:36 PM IST (UTC+05:30)'.
    """
    if value is None:
        return "-"
    utc_dt = ensure_utc(value)
    target_tz, _ = resolve_report_timezone(tz_name, utc_offset_minutes)
    local_dt = utc_dt.astimezone(target_tz)
    offset_str = _format_utc_offset(local_dt.utcoffset())
    abbr = local_dt.tzname() or ""
    date_part = local_dt.strftime("%d %B %Y, %I:%M:%S %p")
    if abbr and not abbr.startswith(("+", "-")) and abbr != offset_str:
        return f"{date_part} {abbr} ({offset_str})"
    return f"{date_part} ({offset_str})"

