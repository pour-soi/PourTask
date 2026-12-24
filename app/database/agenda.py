"""Reconcile a validated full Agenda snapshot in a single local transaction."""
import json
from datetime import UTC, date, datetime, timedelta

from app.services.agenda_events import Occurrence, iter_occurrences, local_time, series_overrides, validate_event
from .connection import Database


def last_success(database: Database) -> str:
    with database.session() as db:
        row = db.execute("SELECT last_success FROM agenda_sync").fetchone()
        return row[0] if row else ""


def expanded_through(database: Database) -> date | None:
    with database.session() as db:
        row = db.execute("SELECT expanded_through FROM agenda_sync").fetchone()
        return date.fromisoformat(row[0]) if row else None


def _label(item: Occurrence, all_day: bool, zone) -> str:
    first = item.scheduled_date.strftime("%m/%d/%Y ")
    end = item.end_date.strftime("%m/%d/%Y ") if item.end_date != item.scheduled_date else ""
    if all_day:
        return first + "All day" + (" – " + end.strip() if end else "")
    return f"{first}{item.starts_at.astimezone(zone):%H:%M} – {end}{item.ends_at.astimezone(zone):%H:%M}"


def upcoming_appointments(database: Database, now: datetime | None = None) -> list[dict]:
    now = local_time(now or datetime.now(UTC))
    today = now.date()
    horizon = max(today + timedelta(days=366), expanded_through(database) or today)
    with database.session() as db:
        db.execute("BEGIN")
        records = [json.loads(r[0]) for r in db.execute("SELECT payload FROM agenda_sources")]
        links = {r["occurrence_key"]: r for r in db.execute(
            """SELECT l.occurrence_key, l.hidden, t.completed, t.notes FROM agenda_links l
               LEFT JOIN tasks t ON t.id=l.task_id""")}
    sources = {r["id"]: r for r in records}
    rows = []
    next_month = ""
    excluded = {key for key, link in links.items() if link["hidden"] or link["completed"]}
    for item in iter_occurrences(records, today, horizon, upcoming=True, excluded=excluded):
        source = sources[item.source_id]
        link = links.get(item.key)
        all_day = source["all_day"]
        if item.archived or item.status == "completed":
            continue
        if (item.end_date < today if all_day else item.ends_at <= now.astimezone(UTC)):
            continue
        start = (datetime.combine(item.scheduled_date, datetime.min.time(), now.tzinfo).astimezone(UTC)
                 if all_day else item.starts_at)
        rows.append((start, {"key": item.key, "title": item.title, "whenText": _label(item, all_day, now.tzinfo),
                             "note": (link["notes"] or "") if link else "", "nextMonth": ""}))
        if source["recurrence_frequency"] and not source["recurrence_until"] and not source["recurrence_count"]:
            # The next request must also reach sparse series, e.g. every 52 months.
            month = max(horizon, item.scheduled_date)
            step = source["recurrence_interval"] if source["recurrence_frequency"] == "monthly" else 12
            year, index = divmod(month.year * 12 + month.month - 1 + max(12, step), 12)
            candidate = f"{year:04d}-{index + 1:02d}"
            if not next_month or candidate < next_month:
                next_month = candidate
    rows.sort(key=lambda pair: (pair[0], pair[1]["key"]))
    if rows:
        rows[-1][1]["nextMonth"] = next_month
    return [item for _, item in rows]


def _check(cancelled):
    if cancelled():
        raise InterruptedError


def reconcile(database: Database, records: list[dict], cancelled=lambda: False):
    for record in records:
        _check(cancelled)
        validate_event(record)
    if len({r["id"] for r in records}) != len(records):
        raise ValueError("Duplicate source")
    series_overrides(records)
    _check(cancelled)
    with database.session() as db:
        db.execute("BEGIN IMMEDIATE")
        previous = {r["id"]: r["payload"] for r in db.execute("SELECT id,payload FROM agenda_sources")}
        for record in records:
            _check(cancelled)
            payload = json.dumps(record, sort_keys=True, ensure_ascii=False)
            if previous.pop(record["id"], None) != payload:
                db.execute("""INSERT INTO agenda_sources VALUES (?,?,?)
                              ON CONFLICT(id) DO UPDATE SET updated_at=excluded.updated_at,
                              payload=excluded.payload""", (record["id"], record["updated_at"], payload))
        db.executemany("DELETE FROM agenda_sources WHERE id=?", ((key,) for key in previous))
        until = date.today() + timedelta(days=366)
        db.execute("""INSERT INTO agenda_sync VALUES (1,?,?) ON CONFLICT(singleton) DO UPDATE SET
                      last_success=excluded.last_success,
                      expanded_through=max(agenda_sync.expanded_through,excluded.expanded_through)""",
                   (datetime.now(UTC).isoformat(), until.isoformat()))
        _check(cancelled)


def extend_month(database: Database, through: date, cancelled=lambda: False):
    """Expand cached series when navigating beyond the window, even offline."""
    with database.session() as db:
        _check(cancelled)
        db.execute("UPDATE agenda_sync SET expanded_through=max(expanded_through,?)", (through.isoformat(),))
        _check(cancelled)
