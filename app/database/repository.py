from __future__ import annotations

from dataclasses import replace
from datetime import date, datetime, timezone
from uuid import uuid4

from app.models import Task
from .connection import Database


_VISIBLE = """SELECT t.*, a.time_label AS agenda_time
              FROM tasks t LEFT JOIN agenda_links a ON t.id=a.task_id
              WHERE a.task_id IS NULL OR (a.hidden=0 AND (
                  t.completed=1 OR a.title_edited=1 OR a.date_edited=1 OR a.completion_edited=1
                  OR t.notes<>'' OR t.due_date IS NOT NULL OR t.assigned_month IS NOT NULL))"""


def _iso(value):
    return value.isoformat() if value is not None else None


def _local_date(timestamp):
    return datetime.fromisoformat(timestamp).astimezone().strftime("%m/%d/%Y") if timestamp else ""


def _person_name(name: str) -> str:
    if not isinstance(name, str) or not name.strip():
        raise ValueError("Name cannot be empty")
    return name.strip()


def _task(row) -> Task:
    return Task(
        id=row["id"], title=row["title"], notes=row["notes"],
        scheduled_date=date.fromisoformat(row["scheduled_date"]) if row["scheduled_date"] else None,
        due_date=date.fromisoformat(row["due_date"]) if row["due_date"] else None,
        assigned_month=row["assigned_month"], completed=bool(row["completed"]),
        created_at=datetime.fromisoformat(row["created_at"]),
        updated_at=datetime.fromisoformat(row["updated_at"]),
        completed_at=datetime.fromisoformat(row["completed_at"]) if row["completed_at"] else None,
        agenda_time=row["agenda_time"] or "",
    )


class TaskRepository:
    def __init__(self, database: Database):
        self.database = database

    def people(self) -> list[dict]:
        with self.database.session() as connection:
            rows = connection.execute(
                """SELECT id,name,enrolled_at,exited_at FROM people
                   ORDER BY exited_at IS NOT NULL, exited_at DESC, enrolled_at IS NOT NULL, added_order"""
            ).fetchall()
        return [
            {"taskId": row["id"], "title": row["name"],
             "enrolled": row["enrolled_at"] is not None, "enrolledDate": _local_date(row["enrolled_at"]),
             "exited": row["exited_at"] is not None, "exitedDate": _local_date(row["exited_at"])}
            for row in rows
        ]

    def add_person(self, name: str) -> str:
        person_id = str(uuid4())
        with self.database.session() as connection:
            connection.execute("INSERT INTO people(id,name) VALUES (?,?)", (person_id, _person_name(name)))
        return person_id

    def _change_person(self, person_id: str, sql: str, *values) -> None:
        if not isinstance(person_id, str) or not person_id:
            raise ValueError("Invalid person")
        with self.database.session() as connection:
            if not connection.execute(sql, (*values, person_id)).rowcount:
                raise ValueError("Person not found or invalid step")

    def rename_person(self, person_id: str, name: str) -> None:
        self._change_person(person_id, "UPDATE people SET name=? WHERE id=?", _person_name(name))

    def delete_person(self, person_id: str) -> None:
        self._change_person(person_id, "DELETE FROM people WHERE id=?")

    def set_enrolled(self, person_id: str, checked: bool) -> None:
        if not isinstance(checked, bool):
            raise ValueError("Invalid Enroll state")
        if checked:
            self._change_person(person_id, "UPDATE people SET enrolled_at=COALESCE(enrolled_at,?) WHERE id=?",
                                datetime.now(timezone.utc).isoformat())
        else:
            self._change_person(person_id, "UPDATE people SET enrolled_at=NULL WHERE id=? AND exited_at IS NULL")

    def set_exited(self, person_id: str, checked: bool) -> None:
        if not isinstance(checked, bool):
            raise ValueError("Invalid Exit state")
        if checked:
            self._change_person(person_id, """UPDATE people SET exited_at=COALESCE(exited_at,?)
                                             WHERE id=? AND enrolled_at IS NOT NULL""",
                                datetime.now(timezone.utc).isoformat())
        else:
            self._change_person(person_id, "UPDATE people SET exited_at=NULL WHERE id=?")

    def create(self, title: str, notes: str = "", scheduled_date: date | None = None,
               due_date: date | None = None, assigned_month: str | None = None) -> Task:
        title = title.strip()
        if not title:
            raise ValueError("Title cannot be empty")
        now = datetime.now(timezone.utc)
        task = Task(str(uuid4()), title, notes, scheduled_date, due_date, assigned_month,
                    False, now, now, None)
        with self.database.session() as connection:
            connection.execute(
                """INSERT INTO tasks(id,title,notes,scheduled_date,due_date,assigned_month,completed,created_at,updated_at,completed_at)
                   VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (task.id, task.title, task.notes, _iso(task.scheduled_date), _iso(task.due_date),
                 task.assigned_month, 0, _iso(now), _iso(now), None),
            )
        return task

    def get(self, task_id: str) -> Task | None:
        with self.database.session() as connection:
            row = connection.execute("SELECT * FROM (" + _VISIBLE + ") WHERE id=?", (task_id,)).fetchone()
        return _task(row) if row else None

    def all(self) -> list[Task]:
        with self.database.session() as connection:
            rows = connection.execute(_VISIBLE + " ORDER BY t.created_at, t.id").fetchall()
        return [_task(row) for row in rows]

    def update(self, task: Task) -> Task:
        title = task.title.strip()
        if not title:
            raise ValueError("Title cannot be empty")
        updated = replace(task, title=title, updated_at=datetime.now(timezone.utc))
        with self.database.session() as connection:
            connection.execute(
                """UPDATE agenda_links AS a SET
                     title_edited = title_edited OR t.title IS NOT ?,
                     date_edited = date_edited OR t.scheduled_date IS NOT ?,
                     completion_edited = completion_edited OR t.completed IS NOT ?
                   FROM tasks AS t WHERE t.id=a.task_id AND t.id=?""",
                (updated.title, _iso(updated.scheduled_date), int(updated.completed), updated.id),
            )
            cursor = connection.execute(
                """UPDATE tasks SET title=?,notes=?,scheduled_date=?,due_date=?,assigned_month=?,completed=?,updated_at=?,completed_at=? WHERE id=?""",
                (updated.title, updated.notes, _iso(updated.scheduled_date), _iso(updated.due_date),
                 updated.assigned_month, int(updated.completed), _iso(updated.updated_at),
                 _iso(updated.completed_at), updated.id),
            )
            if cursor.rowcount != 1:
                raise KeyError(task.id)
        return updated

    def delete(self, task_id: str) -> Task:
        task = self.get(task_id)
        if task is None:
            raise KeyError(task_id)
        with self.database.session() as connection:
            connection.execute("UPDATE agenda_links SET hidden=1 WHERE task_id=?", (task_id,))
            connection.execute("DELETE FROM tasks WHERE id = ?", (task_id,))
        return task

    def restore_record(self, task: Task) -> None:
        with self.database.session() as connection:
            connection.execute("UPDATE agenda_links SET hidden=0 WHERE task_id=?", (task.id,))
            connection.execute(
                """INSERT INTO tasks VALUES (?,?,?,?,?,?,?,?,?,?)""",
                (task.id, task.title, task.notes, _iso(task.scheduled_date), _iso(task.due_date),
                 task.assigned_month, int(task.completed), _iso(task.created_at), _iso(task.updated_at),
                 _iso(task.completed_at)),
            )
