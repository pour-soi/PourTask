from datetime import datetime, timezone

import pytest

from app.database import Database, TaskRepository
from app.services.backup_service import BackupService


def test_enroll_then_exit_and_restore_preserve_each_step_date(repository, monkeypatch):
    class Clock(datetime):
        current = datetime(2026, 5, 1, 1, 45, tzinfo=timezone.utc)

        @classmethod
        def now(cls, tz):
            return cls.current.astimezone(tz)

    monkeypatch.setattr("app.database.repository.datetime", Clock)
    person = repository.add_person("  王 小明  ")
    assert repository.people() == [
        {"taskId": person, "title": "王 小明", "enrolled": False, "enrolledDate": "",
         "exited": False, "exitedDate": ""}
    ]
    with pytest.raises(ValueError):
        repository.set_exited(person, True)

    enrolled_date = Clock.current.astimezone().strftime("%m/%d/%Y")
    repository.set_enrolled(person, True)
    Clock.current = Clock.current.replace(day=3)
    repository.set_enrolled(person, True)
    repository.set_exited(person, True)
    exited_date = Clock.current.astimezone().strftime("%m/%d/%Y")
    Clock.current = Clock.current.replace(day=5)
    repository.set_exited(person, True)
    with pytest.raises(ValueError):
        repository.set_enrolled(person, False)
    assert repository.people() == [
        {"taskId": person, "title": "王 小明", "enrolled": True, "enrolledDate": enrolled_date,
         "exited": True, "exitedDate": exited_date}
    ]
    repository.set_exited(person, False)
    restored, = repository.people()
    assert restored["enrolledDate"] == enrolled_date and not restored["exitedDate"]
    repository.set_enrolled(person, False)
    assert not repository.people()[0]["enrolledDate"]


def test_people_sort_by_stage_and_entry_order_then_latest_exit(repository, database):
    first, second, third, fourth, fifth, sixth = [
        repository.add_person(name) for name in ("Z", "Y", "X", "W", "V", "U")
    ]
    for person in (sixth, fourth, third, first):
        repository.set_enrolled(person, True)
    for person in (third, fourth):
        repository.set_exited(person, True)
    with database.session() as db:
        db.execute("UPDATE people SET exited_at='2022-01-01T12:00:00+00:00' WHERE id=?", (third,))
    assert [person["taskId"] for person in repository.people()] == [
        second, fifth, first, sixth, fourth, third
    ]
    repository.set_exited(third, False)
    assert [person["taskId"] for person in repository.people()] == [
        second, fifth, first, third, sixth, fourth
    ]


def test_rename_delete_only_address_selected_person_even_for_duplicate_names(repository):
    old = repository.create("Same")
    one = repository.add_person("Same")
    two = repository.add_person("Same")
    for invalid in ("", "   ", None):
        with pytest.raises(ValueError):
            repository.add_person(invalid)
        with pytest.raises(ValueError):
            repository.rename_person(two, invalid)
    with pytest.raises(ValueError):
        repository.set_enrolled(one, "false")
    with pytest.raises(ValueError):
        repository.delete_person(old.id)
    repository.set_enrolled(two, True)
    repository.rename_person(two, " New ")
    repository.delete_person(one)
    with pytest.raises(ValueError):
        repository.set_exited(one, True)
    remaining, = repository.people()
    assert remaining["taskId"] == two and remaining["title"] == "New" and remaining["enrolled"]
    assert repository.all() == [old]


def test_backup_and_safety_copy_preserve_distinct_people_states(repository, database, tmp_path):
    backups = BackupService(database, tmp_path / "backups")
    person = repository.add_person("Saved")
    repository.set_enrolled(person, True)
    before = repository.people()
    exported = backups.export()
    repository.set_exited(person, True)
    after = repository.people()
    safety = backups.replace(exported)
    assert repository.people() == before
    assert TaskRepository(Database(safety)).people() == after
