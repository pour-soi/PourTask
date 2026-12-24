CREATE TABLE IF NOT EXISTS schema_version (
    version INTEGER PRIMARY KEY,
    applied_at TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS tasks (
    id TEXT PRIMARY KEY,
    title TEXT NOT NULL CHECK(length(trim(title)) > 0),
    notes TEXT NOT NULL DEFAULT '',
    scheduled_date TEXT,
    due_date TEXT,
    assigned_month TEXT CHECK(assigned_month IS NULL OR assigned_month GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]'),
    completed INTEGER NOT NULL DEFAULT 0 CHECK(completed IN (0, 1)),
    created_at TEXT NOT NULL,
    updated_at TEXT NOT NULL,
    completed_at TEXT,
    CHECK(scheduled_date IS NULL OR scheduled_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]'),
    CHECK(due_date IS NULL OR due_date GLOB '[0-9][0-9][0-9][0-9]-[0-9][0-9]-[0-9][0-9]')
);

CREATE INDEX IF NOT EXISTS idx_tasks_completed ON tasks(completed);
CREATE INDEX IF NOT EXISTS idx_tasks_scheduled_date ON tasks(scheduled_date);
CREATE INDEX IF NOT EXISTS idx_tasks_due_date ON tasks(due_date);
CREATE INDEX IF NOT EXISTS idx_tasks_assigned_month ON tasks(assigned_month);
CREATE INDEX IF NOT EXISTS idx_tasks_completed_at ON tasks(completed_at);

CREATE TABLE IF NOT EXISTS agenda_sources (
    id TEXT PRIMARY KEY,
    updated_at TEXT NOT NULL,
    payload TEXT NOT NULL
);

-- Links outlive a local deletion and may outlive a removed source.
CREATE TABLE IF NOT EXISTS agenda_links (
    occurrence_key TEXT PRIMARY KEY,
    task_id TEXT NOT NULL UNIQUE,
    source_id TEXT NOT NULL,
    time_label TEXT NOT NULL,
    present INTEGER NOT NULL DEFAULT 1,
    hidden INTEGER NOT NULL DEFAULT 0,
    title_edited INTEGER NOT NULL DEFAULT 0,
    date_edited INTEGER NOT NULL DEFAULT 0,
    completion_edited INTEGER NOT NULL DEFAULT 0
);

CREATE TABLE IF NOT EXISTS agenda_sync (
    singleton INTEGER PRIMARY KEY CHECK(singleton = 1),
    last_success TEXT NOT NULL,
    expanded_through TEXT NOT NULL
);

CREATE TABLE IF NOT EXISTS people (
    added_order INTEGER PRIMARY KEY,
    id TEXT NOT NULL UNIQUE,
    name TEXT NOT NULL CHECK(length(trim(name)) > 0),
    enrolled_at TEXT,
    exited_at TEXT,
    CHECK(exited_at IS NULL OR enrolled_at IS NOT NULL)
);
