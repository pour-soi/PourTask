from datetime import UTC, date, datetime, timedelta
from uuid import uuid4

import pytest

from app.services import agenda_events
from app.services.agenda_events import iter_occurrences, local_time, validate_event


def event(**changes):
    row = dict(
        id=str(uuid4()), title="Visit", kind="work", timezone="America/Los_Angeles",
        starts_at="2026-03-07T17:00:00Z", ends_at="2026-03-07T18:00:00Z",
        intended_local_start="2026-03-07T09:00:00", intended_local_end="2026-03-07T10:00:00",
        status="confirmed", all_day=False, archived=False, updated_at="2026-03-01T20:00:00Z",
        recurrence_frequency=None, recurrence_interval=None, recurrence_until=None,
        recurrence_count=None, series_id=None, original_occurrence_start=None,
    )
    row.update(changes)
    validate_event(row)
    return row


def test_incomplete_or_malformed_snapshot_is_not_an_empty_calendar():
    valid = event()
    for key in valid:
        with pytest.raises(ValueError):
            validate_event({k: v for k, v in valid.items() if k != key})
    for change in (dict(id="bad"), dict(timezone="Area/Nowhere"), dict(archived=1),
                   dict(status="unexpected"), dict(all_day="true"), dict(series_id=str(uuid4())),
                   dict(ends_at=valid["starts_at"]), dict(updated_at="2026-01-01"),
                   dict(recurrence_frequency="daily", recurrence_interval=0)):
        with pytest.raises(ValueError):
            validate_event(valid | change)


def test_historical_and_distant_instants():
    for year in (1901, 2401):
        instant = datetime(year, 1, 1, tzinfo=UTC)
        assert local_time(instant).astimezone(UTC) == instant


def test_timed_crosses_local_midnight_but_all_day_preserves_calendar(monkeypatch):
    monkeypatch.setattr(agenda_events.QTimeZone, "systemTimeZoneId", lambda: b"Asia/Tokyo")
    timed = event(starts_at="2026-03-07T14:30:00Z", ends_at="2026-03-07T15:30:00Z")
    whole = event(all_day=True, intended_local_start="2026-03-06T00:00:00",
                  intended_local_end="2026-03-08T00:00:00",
                  starts_at="2026-03-06T00:00:00Z", ends_at="2026-03-09T00:00:00Z")
    a, b = iter_occurrences([timed, whole], date(2026, 3, 1))
    assert (a.scheduled_date, a.end_date) == (date(2026, 3, 7), date(2026, 3, 8))
    assert (b.scheduled_date, b.end_date) == (date(2026, 3, 6), date(2026, 3, 8))


def test_daily_keeps_local_time_across_dst_and_overrides_keep_identity():
    parent = event(recurrence_frequency="daily", recurrence_interval=1, recurrence_count=3)
    today = date(2026, 3, 1)
    one, two, three = iter_occurrences([parent], today)
    assert two.starts_at - one.starts_at == timedelta(hours=23)
    assert two.ends_at - two.starts_at == timedelta(hours=1)
    moved = event(series_id=parent["id"], original_occurrence_start="2026-03-08T09:00:00-07:00",
                  title="Moved", starts_at="2026-04-01T18:00:00Z", ends_at="2026-04-01T20:00:00Z")
    cancelled = event(series_id=parent["id"], original_occurrence_start=three.starts_at.isoformat(),
                      status="cancelled")
    first, second = iter_occurrences([cancelled, moved, parent], today)
    assert first == one
    assert second.key == two.key and second.source_id == moved["id"]
    assert second.title == "Moved" and second.starts_at.month == 4


def test_fortnightly_includes_until_and_monthly_keeps_original_anchor():
    weekly = event(recurrence_frequency="weekly", recurrence_interval=2, recurrence_until="2026-04-04")
    monthly = event(recurrence_frequency="monthly", recurrence_interval=1, recurrence_count=3,
                    intended_local_start="2024-01-31T09:00:00", intended_local_end="2024-01-31T10:00:00")
    today = date(2026, 3, 1)
    assert [i.starts_at.day for i in iter_occurrences([weekly], today)] == [7, 21, 4]
    assert [i.starts_at.day for i in iter_occurrences([monthly], today)] == [31, 29, 31]


def test_unbounded_history_and_finite_count_are_not_limited_to_first_500():
    daily = event(recurrence_frequency="daily", recurrence_interval=1)
    today = date(2028, 1, 1)
    normal = list(iter_occurrences([daily], today))
    extended = list(iter_occurrences([daily], today, date(2030, 1, 1)))
    assert normal[0].starts_at.date() == date(2026, 3, 7)
    assert normal[-1].starts_at.date() == date(2029, 1, 1)
    assert normal == extended[:len(normal)] and extended[-1].starts_at.date() == date(2030, 1, 1)
    assert len(list(iter_occurrences([daily | {"recurrence_count": 1000}], date(2020, 1, 1)))) == 1000


def test_future_series_and_explicit_move_are_visible_before_default_horizon():
    row = event(recurrence_frequency="daily", recurrence_interval=1)
    moved = event(series_id=row["id"], original_occurrence_start="2026-03-09T16:00:00Z",
                  starts_at="2020-05-02T01:00:00Z", ends_at="2020-05-02T02:00:00Z")
    first, exception = iter_occurrences([row, moved], date(2020, 1, 1))
    assert first.source_id == row["id"]
    assert exception.source_id == moved["id"]
    assert exception.starts_at.year == 2020
    with pytest.raises(ValueError):
        list(iter_occurrences([moved], date(2020, 1, 1)))


def test_all_day_series_matches_exceptions_at_utc_midnight_and_keeps_inclusive_span():
    row = event(all_day=True, recurrence_frequency="weekly", recurrence_interval=1, recurrence_count=3,
                intended_local_start="2026-03-07T00:00:00", intended_local_end="2026-03-08T00:00:00",
                starts_at="2026-03-07T00:00:00Z", ends_at="2026-03-09T00:00:00Z")
    skip = event(series_id=row["id"], original_occurrence_start="2026-03-14T00:00:00Z", status="cancelled")
    first, last = iter_occurrences([row, skip], date(2026, 3, 1))
    assert first.end_date == date(2026, 3, 8)
    assert (last.scheduled_date, last.end_date) == (date(2026, 3, 21), date(2026, 3, 22))
