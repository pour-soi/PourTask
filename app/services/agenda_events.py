"""Validate the Agenda projection and expand series in their original wall-clock zone."""

from __future__ import annotations

from calendar import monthrange
from dataclasses import dataclass
from datetime import UTC, date, datetime, time, timedelta
from typing import Iterator
from uuid import UUID
from zoneinfo import ZoneInfo

from PySide6.QtCore import QTimeZone


@dataclass(frozen=True)
class Occurrence:
    key: str
    source_id: str
    title: str
    scheduled_date: date
    end_date: date
    starts_at: datetime
    ends_at: datetime
    status: str
    archived: bool


def _instant(value: str) -> datetime:
    parsed = datetime.fromisoformat(value)
    if parsed.tzinfo is None:
        raise ValueError
    return parsed.astimezone(UTC)


def _system_zone() -> ZoneInfo:
    return ZoneInfo(bytes(QTimeZone.systemTimeZoneId()).decode())


def local_time(instant: datetime) -> datetime:
    # Windows' default astimezone() cannot represent pre-1970 timestamps.
    return instant.astimezone(_system_zone())


def _valid_event(row: dict) -> bool:
    if (str(UUID(row["id"])) != row["id"]
            or not isinstance(row["title"], str) or not 1 <= len(row["title"].strip()) <= 180
            or row["kind"] not in ("work", "personal")
            or type(row["archived"]) is not bool or type(row["all_day"]) is not bool
            or row["status"] not in ("pending", "confirmed", "completed", "cancelled")):
        return False
    ZoneInfo(row["timezone"])
    _instant(row["updated_at"])
    local = datetime.fromisoformat(row["intended_local_start"])
    end = datetime.fromisoformat(row["intended_local_end"])
    if (local.tzinfo or end.tzinfo or _instant(row["starts_at"]) >= _instant(row["ends_at"])
            or (row["all_day"] and end.date() < local.date())):
        return False
    series, original = row["series_id"], row["original_occurrence_start"]
    if series is not None or original is not None:
        if str(UUID(series)) != series or series == row["id"]:
            return False
        _instant(original)
    frequency, interval = row["recurrence_frequency"], row["recurrence_interval"]
    until, count = row["recurrence_until"], row["recurrence_count"]
    if frequency is None:
        return interval is None and until is None and count is None
    if until is not None:
        date.fromisoformat(until)
    return (frequency in ("daily", "weekly", "monthly")
            and type(interval) is int and 1 <= interval <= 52
            and (count is None or (until is None and type(count) is int and 1 <= count <= 1000)))


def validate_event(record: dict) -> None:
    try:
        if isinstance(record, dict) and _valid_event(record):
            return
    except (KeyError, ValueError, TypeError, OverflowError, AttributeError, OSError):
        pass
    raise ValueError("Invalid PourAgenda event.")


def _series_start(local: datetime, zone: ZoneInfo, all_day: bool) -> datetime:
    # Match Agenda's localInputToUtc exactly, including ambiguous/skipped DST hours.
    if all_day:
        return datetime.combine(local.date(), time.min, UTC)
    candidate = local.replace(tzinfo=UTC)
    for _ in range(2):
        candidate += local - candidate.astimezone(zone).replace(tzinfo=None)
    return candidate


def _advance(base: datetime, frequency: str, offset: int) -> datetime:
    if frequency == "monthly":
        years, month = divmod(base.month - 1 + offset, 12)
        year = base.year + years
        day = min(base.day, monthrange(year, month + 1)[1])
        return base.replace(year=year, month=month + 1, day=day)
    return base + timedelta(days=offset * (7 if frequency == "weekly" else 1))


def _occurrence(row: dict, key: str, display_zone: ZoneInfo, start: datetime | None = None) -> Occurrence:
    original = _instant(row["starts_at"])
    end = _instant(row["ends_at"])
    actual = start or original
    if row["all_day"]:
        # Agenda stores the inclusive final day. UTC midnight is only a transport detail.
        first = datetime.fromisoformat(row["intended_local_start"]).date()
        last = datetime.fromisoformat(row["intended_local_end"]).date()
        if start is not None:
            first, last = start.date(), start.date() + (last - first)
            end = datetime.combine(last + timedelta(days=1), time.min, UTC)
    else:
        if start is not None:
            end = start + (end - original)
        first = actual.astimezone(display_zone).date()
        last = end.astimezone(display_zone).date()
    return Occurrence(key, row["id"], row["title"], first, last, actual, end,
                      row["status"], row["archived"])


def series_overrides(records: list[dict]) -> dict[str, dict[datetime, dict]]:
    overrides: dict[str, dict[datetime, dict]] = {}
    for row in records:
        if row["series_id"]:
            entries = overrides.setdefault(row["series_id"], {})
            original = _instant(row["original_occurrence_start"])
            if original in entries:
                raise ValueError("Duplicate PourAgenda exception.")
            entries[original] = row
    if overrides.keys() - {r["id"] for r in records if not r["series_id"]}:
        raise ValueError("Missing PourAgenda series.")
    return overrides


def _near_today(row, base, today, exceptions):
    # Skip old cycles, allowing for multi-day events, time zones and moved exceptions.
    span = _instant(row["ends_at"]) - _instant(row["starts_at"])
    cutoff = today - timedelta(days=span.days + 3)
    for original, override in exceptions.items():
        if _instant(override["ends_at"]).date() >= cutoff:
            cutoff = min(cutoff, original.date() - timedelta(days=1))
    if row["recurrence_frequency"] == "monthly":
        units = (cutoff.year - base.year) * 12 + cutoff.month - base.month
    else:
        units = (cutoff - base.date()).days // (7 if row["recurrence_frequency"] == "weekly" else 1)
    return max(0, units // row["recurrence_interval"])


def iter_occurrences(records: list[dict], today: date, through: date | None = None,
                     *, upcoming=False, excluded=frozenset()) -> Iterator[Occurrence]:
    """Project a validated full snapshot, bounding only open-ended series."""
    display_zone = _system_zone()
    horizon = max(today + timedelta(days=366), through or today)
    overrides = series_overrides(records)
    for row in records:
        if row["series_id"]:
            continue
        parent = row["id"]
        exceptions = overrides.pop(parent, {})
        if row["status"] == "cancelled" or (upcoming and row["archived"]):
            continue
        frequency = row["recurrence_frequency"]
        if not frequency:
            if parent not in excluded:
                yield _occurrence(row, parent, display_zone)
            continue
        zone = ZoneInfo(row["timezone"])
        base = datetime.fromisoformat(row["intended_local_start"]).replace(second=0, microsecond=0)
        until = date.fromisoformat(row["recurrence_until"]) if row["recurrence_until"] else None
        count = row["recurrence_count"]
        # Explicit overrides can be moved into the past from well beyond the horizon.
        latest = max(exceptions).date() + timedelta(days=1) if exceptions else horizon
        index = _near_today(row, base, today, exceptions) if upcoming else 0
        # Include at least one future start for sparse open-ended series.
        future_start = False
        while count is None or index < count:
            local = _advance(base, frequency, index * row["recurrence_interval"])
            if until and local.date() > until:
                break
            past_horizon = not count and not until and future_start and local.date() > horizon
            if past_horizon and local.date() > latest:
                break
            start = _series_start(local, zone, row["all_day"])
            key = f"{parent}:{start.isoformat()}"
            exception = exceptions.get(start)
            if key in excluded:
                index += 1
                continue
            if exception:
                if exception["status"] != "cancelled":
                    yield _occurrence(exception, key, display_zone)
            elif not past_horizon:
                yield _occurrence(row, key, display_zone, start)
                future_start = not upcoming or local.date() > today + timedelta(days=1)
            index += 1
