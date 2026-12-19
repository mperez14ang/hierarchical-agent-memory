"""UTC timestamps in one canonical ISO-8601 format.

HAM stores timestamps as text such as ``2026-12-18T23:20:00.123+00:00``. Keeping one
format (UTC, millisecond precision, explicit offset) means timestamps sort correctly as
plain strings inside SQLite.
"""

from __future__ import annotations

from datetime import datetime, timezone


def utcnow() -> datetime:
    """Return the current time as an aware UTC datetime."""
    return datetime.now(timezone.utc)


def to_iso(moment: datetime) -> str:
    """Format an aware datetime in HAM's canonical UTC format."""
    return moment.astimezone(timezone.utc).isoformat(timespec="milliseconds")


def now_iso() -> str:
    """Return the current time in HAM's canonical UTC format."""
    return to_iso(utcnow())


def parse_iso(value: str) -> datetime:
    """Parse an ISO-8601 timestamp. A trailing ``Z`` and naive values are read as UTC."""
    if not isinstance(value, str):
        raise TypeError(f"timestamp must be a string, got {value!r}")
    text = value.strip()
    if text.endswith(("Z", "z")):
        text = text[:-1] + "+00:00"
    moment = datetime.fromisoformat(text)
    if moment.tzinfo is None:
        moment = moment.replace(tzinfo=timezone.utc)
    return moment


def normalize_iso(value: str) -> str:
    """Re-format any ISO-8601 timestamp in HAM's canonical UTC format."""
    return to_iso(parse_iso(value))
