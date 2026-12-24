from pathlib import Path
import sqlite3

from app.services.backup_service import BackupService


def test_migration_is_idempotent(database):
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 1
    with database.connect() as connection:
        assert connection.execute("SELECT COUNT(*) FROM schema_version").fetchone()[0] == 1


def test_v1_backup_and_history_survive_upgrade(database, repository, tmp_path):
    legacy = tmp_path / "legacy.db"
    schema = Path("app/database/schema.sql").read_text(encoding="utf-8")
    with sqlite3.connect(legacy) as db:
        db.executescript(schema.split("-- Links")[0])
        db.execute("INSERT INTO schema_version VALUES (1,'2026-01-01')")
        db.execute("""INSERT INTO tasks VALUES
            ('old','Saved','Note',NULL,NULL,NULL,1,'2025-12-31','2026-01-01','2026-01-01')""")
    db.close()
    backups = BackupService(database, tmp_path / "backups")
    backups.replace(legacy)
    old = repository.get("old")
    assert old.completed and old.notes == "Note" and old.completed_at.year == 2026
    with database.session() as upgraded:
        assert upgraded.execute("SELECT max(version) FROM schema_version").fetchone()[0] == 3
        assert upgraded.execute("SELECT COUNT(*) FROM agenda_links").fetchone()[0] == 0
    assert backups.export().exists()


def test_v2_upgrade_excludes_only_untouched_sync_rows_and_preserves_originals(database, repository, tmp_path):
    legacy = tmp_path / "version2.db"
    schema = Path("app/database/schema.sql").read_text(encoding="utf-8")
    with sqlite3.connect(legacy) as db:
        db.executescript(schema.split("CREATE TABLE IF NOT EXISTS people")[0])
        db.execute("INSERT INTO schema_version VALUES (2,'2026-01-01')")
        for key in ("basic", "synced", "done", "title", "date", "restored", "notes", "due", "month", "hidden"):
            db.execute("""INSERT INTO tasks(id,title,created_at,updated_at)
                          VALUES (?,?, '2026-01-02', '2026-01-03')""", (key, key))
            if key != "basic":
                db.execute("""INSERT INTO agenda_links(occurrence_key,task_id,source_id,time_label)
                              VALUES (?,?,?,'09:00')""", (key, key, key))
        db.execute("UPDATE tasks SET completed=1,completed_at='2026-01-04' WHERE id='done'")
        db.execute("UPDATE tasks SET notes='private note' WHERE id='notes'")
        db.execute("UPDATE tasks SET due_date='2026-02-01' WHERE id='due'")
        db.execute("UPDATE tasks SET assigned_month='2026-03' WHERE id='month'")
        db.execute("UPDATE agenda_links SET title_edited=1,present=0 WHERE task_id='title'")
        db.execute("UPDATE agenda_links SET date_edited=1 WHERE task_id='date'")
        db.execute("UPDATE agenda_links SET completion_edited=1 WHERE task_id='restored'")
        db.execute("UPDATE agenda_links SET title_edited=1,hidden=1 WHERE task_id='hidden'")
        tasks = db.execute("SELECT * FROM tasks ORDER BY id").fetchall()
        links = db.execute("SELECT * FROM agenda_links ORDER BY task_id").fetchall()
    db.close()
    original = legacy.read_bytes()
    BackupService(database, tmp_path / "backups").replace(legacy)
    assert repository.people() == []
    assert {task.id for task in repository.all()} == {
        "basic", "done", "title", "date", "restored", "notes", "due", "month"
    }
    person = repository.add_person("basic")
    repository.set_enrolled(person, True)
    repository.set_exited(person, True)
    repository.delete_person(person)
    with database.session() as upgraded:
        assert upgraded.execute("SELECT max(version) FROM schema_version").fetchone()[0] == 3
        assert list(map(tuple, upgraded.execute("SELECT * FROM tasks ORDER BY id"))) == tasks
        assert list(map(tuple, upgraded.execute("SELECT * FROM agenda_links ORDER BY task_id"))) == links
    assert legacy.read_bytes() == original
