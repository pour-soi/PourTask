import json
import sqlite3
from datetime import UTC, date, datetime, timedelta
from uuid import UUID

import pytest

from app.database.agenda import (
    expanded_through, extend_month, last_success, reconcile, upcoming_appointments,
)
from app.services import agenda_events
from test_agenda_events import event


NOW = datetime(2026, 3, 7, 17, 30, tzinfo=UTC)


@pytest.fixture(autouse=True)
def local_zone(monkeypatch):
    monkeypatch.setattr(agenda_events.QTimeZone, "systemTimeZoneId", lambda: b"America/Los_Angeles")


def test_refresh_is_idempotent_and_separate_from_tasks(database, service, repository):
    local = service.create("Visit")
    reconcile(database, [])
    assert upcoming_appointments(database, NOW) == []
    rows = [event(id=str(UUID(int=i))) for i in range(1, 1003)]
    reconcile(database, rows[1:])
    assert len(upcoming_appointments(database, NOW)) == 1001
    reconcile(database, rows)
    reconcile(database, rows)
    assert {r["key"] for r in upcoming_appointments(database, NOW)} == {r["id"] for r in rows}
    assert repository.all() == [local]
    with database.session() as db:
        assert db.execute("SELECT count(*) FROM tasks").fetchone()[0] == 1
        assert db.execute("SELECT count(*) FROM agenda_links").fetchone()[0] == 0
    reconcile(database, [])
    assert upcoming_appointments(database, NOW) == []
    assert repository.all() == [local]


def test_order_includes_ongoing_and_today_all_day_but_not_ended_or_inactive(database):
    ongoing = event(title="Ongoing")
    all_day = event(title="Whole day", all_day=True, intended_local_start="2026-03-07T00:00:00",
                    intended_local_end="2026-03-07T00:00:00",
                    starts_at="2026-03-07T00:00:00Z", ends_at="2026-03-08T00:00:00Z")
    later = event(title="Later", starts_at="2026-03-07T19:00:00Z", ends_at="2026-03-07T20:00:00Z")
    records = [later, event(archived=True), event(status="completed"), event(status="cancelled"),
               event(ends_at=NOW.isoformat()), ongoing, all_day]
    reconcile(database, records)
    entries = upcoming_appointments(database, NOW)
    assert [r["title"] for r in entries] == ["Whole day", "Ongoing", "Later"]
    assert entries[0]["whenText"] == "03/07/2026 All day"
    assert entries[1]["whenText"] == "03/07/2026 09:00 – 10:00"
    assert all(not r["nextMonth"] and not r["note"] for r in entries)
    midnight = datetime(2026, 3, 8, 8, tzinfo=UTC)
    assert len(upcoming_appointments(database, midnight - timedelta(seconds=1))) == 1
    assert upcoming_appointments(database, midnight) == []
    with database.session() as db:
        assert db.execute("SELECT count(*) FROM agenda_sources").fetchone()[0] == len(records)


def test_legacy_notes_hidden_completed_and_personal_edits_survive(database, service):
    visible, hidden, completed = event(), event(), event()
    edited = service.create("Local", notes="Private note", scheduled_date=date(2027, 2, 2))
    done = service.set_completed(service.create("Done").id, True)
    with database.session() as db:
        db.executemany("""INSERT INTO agenda_links
            (occurrence_key,task_id,source_id,time_label,hidden,title_edited,date_edited)
            VALUES (?,?,?,'',?,?,?)""", [
                (visible["id"], edited.id, visible["id"], 0, 1, 1),
                (hidden["id"], "removed", hidden["id"], 1, 0, 0),
                (completed["id"], done.id, completed["id"], 0, 0, 0)])
        previous = db.execute("SELECT * FROM tasks ORDER BY id").fetchall()
    reconcile(database, [visible, hidden, completed])
    refreshed = visible | {"title": "Updated", "ends_at": "2026-03-07T22:00:00Z"}
    reconcile(database, [refreshed, hidden, completed])
    entry, = upcoming_appointments(database, NOW)
    assert entry["title"] == "Updated" and entry["note"] == "Private note"
    with database.session() as db:
        payload = db.execute("SELECT payload FROM agenda_sources WHERE id=?", (visible["id"],)).fetchone()[0]
    assert json.loads(payload) == refreshed
    reconcile(database, [])
    with database.session() as db:
        assert db.execute("SELECT * FROM tasks ORDER BY id").fetchall() == previous
        assert db.execute("SELECT count(*) FROM agenda_links").fetchone()[0] == 3
    reconcile(database, [visible, hidden, completed])
    assert [r["key"] for r in upcoming_appointments(database, NOW)] == [visible["id"]]


def test_failed_refresh_never_replaces_last_good_snapshot(database):
    row = event()
    reconcile(database, [row])
    before, stamp = upcoming_appointments(database, NOW), last_success(database)
    with pytest.raises(InterruptedError):
        reconcile(database, [], cancelled=lambda: True)
    with pytest.raises(ValueError):
        reconcile(database, [row, row])
    with pytest.raises(ValueError):
        reconcile(database, [event(series_id=row["id"], original_occurrence_start=row["starts_at"])])
    with database.session() as db:
        db.execute("CREATE TRIGGER fail BEFORE DELETE ON agenda_sources BEGIN SELECT RAISE(ABORT, 'full'); END")
    with pytest.raises(sqlite3.DatabaseError):
        reconcile(database, [event(title="Will fail")])
    assert upcoming_appointments(database, NOW) == before and last_success(database) == stamp


def test_moved_occurrence_keeps_key_and_cancelled_exception_disappears(database):
    parent = event(recurrence_frequency="daily", recurrence_interval=1, recurrence_count=2)
    override = event(title="Other", series_id=parent["id"], original_occurrence_start="2026-03-08T16:00:00Z",
                     starts_at="2026-07-08T16:00:00Z", ends_at="2026-07-08T17:00:00Z")
    reconcile(database, [parent])
    first, second = upcoming_appointments(database, NOW)
    reconcile(database, [parent, override])
    moved, = upcoming_appointments(database, datetime(2026, 7, 1, tzinfo=UTC))
    assert moved["key"] == second["key"] and moved["title"] == "Other"
    reconcile(database, [parent, override | {"status": "cancelled"}])
    assert upcoming_appointments(database, NOW) == [first]
    reconcile(database, [parent])
    assert upcoming_appointments(database, NOW) == [first, second]


def test_extend_month_offline_reads_cache_without_changing_last_sync(database):
    row = event(recurrence_frequency="weekly", recurrence_interval=1)
    reconcile(database, [row])
    before = upcoming_appointments(database, NOW)
    stamp, initial = last_success(database), expanded_through(database)
    assert before[-1]["nextMonth"] and not any(r["nextMonth"] for r in before[:-1])
    through = date.fromisoformat(before[-1]["nextMonth"] + "-01")
    extend_month(database, through)
    assert expanded_through(database) == through > initial
    assert last_success(database) == stamp
    assert len(upcoming_appointments(database, NOW)) > len(before)
    reconcile(database, [row])
    assert expanded_through(database) == through


def test_sparse_open_ended_series_keeps_its_next_appointment(database):
    row = event(recurrence_frequency="monthly", recurrence_interval=52)
    reconcile(database, [row])
    later = datetime(2040, 1, 1, tzinfo=UTC)
    entries = upcoming_appointments(database, later)
    assert entries and entries[-1]["nextMonth"]
    with database.session() as db:
        db.execute("""INSERT INTO agenda_links(occurrence_key,task_id,source_id,time_label,hidden)
                      VALUES (?,'hidden',?,'',1)""", (entries[0]["key"], row["id"]))
    following = upcoming_appointments(database, later)
    assert following and following[0]["key"] != entries[0]["key"]
    through = date.fromisoformat(following[-1]["nextMonth"] + "-28")
    extend_month(database, through)
    assert len(upcoming_appointments(database, later)) > len(following)
