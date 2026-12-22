"""Adopt existing RC databases without rebuilding their tables."""

from pathlib import Path

from alembic import op

revision = "001"
down_revision = None


def upgrade():
    c = op.get_bind()
    for sql in [
        "CREATE TABLE IF NOT EXISTS workers (name TEXT PRIMARY KEY, slots INTEGER, seen DOUBLE PRECISION)",
        "CREATE TABLE IF NOT EXISTS outbox (id TEXT PRIMARY KEY, run_id TEXT,node_id TEXT,queue TEXT,due DOUBLE PRECISION)",
        "CREATE INDEX IF NOT EXISTS due_messages ON outbox(due)",
        "CREATE TABLE IF NOT EXISTS requests (workflow_id TEXT,k TEXT,run_id TEXT,PRIMARY KEY(workflow_id,k))",
        "CREATE TABLE IF NOT EXISTS schedules (workflow_id TEXT PRIMARY KEY,seconds INTEGER,due DOUBLE PRECISION,payload TEXT)",
        "CREATE TABLE IF NOT EXISTS workflows (id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL, version INTEGER NOT NULL)",
        "CREATE TABLE IF NOT EXISTS versions (workflow_id TEXT, version INTEGER, definition TEXT NOT NULL, PRIMARY KEY(workflow_id,version))",
        "CREATE TABLE IF NOT EXISTS runs (id TEXT PRIMARY KEY, workflow_id TEXT, version INTEGER, definition TEXT, input TEXT, status TEXT, created DOUBLE PRECISION)",
        "CREATE TABLE IF NOT EXISTS tasks (run_id TEXT, node_id TEXT, status TEXT, attempt INTEGER, available DOUBLE PRECISION, lease_until DOUBLE PRECISION, lease_token TEXT, output TEXT, error TEXT, PRIMARY KEY(run_id,node_id))",
        "CREATE TABLE IF NOT EXISTS events (id TEXT PRIMARY KEY, run_id TEXT, node_id TEXT, kind TEXT, created DOUBLE PRECISION, detail TEXT)",
        "CREATE INDEX IF NOT EXISTS task_ready ON tasks(status,available)",
        "CREATE INDEX IF NOT EXISTS event_run ON events(run_id,created)",
    ]:
        c.exec_driver_sql(sql)
    for sql in (
        (Path(__file__).resolve().parents[2] / "migration.sql").read_text().split(";")
    ):
        if sql.strip():
            c.exec_driver_sql(sql)
