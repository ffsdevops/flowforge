"""Revocable sessions and workspace security records."""

from alembic import op

revision = "002"
down_revision = "001"


def upgrade():
    for sql in [
        "CREATE TABLE access_sessions (id TEXT PRIMARY KEY, digest TEXT UNIQUE, username TEXT, role TEXT, issued DOUBLE PRECISION, expires DOUBLE PRECISION, source TEXT, channel TEXT)",
        "CREATE INDEX access_user ON access_sessions(username,expires)",
        "CREATE TABLE audit_log (id TEXT PRIMARY KEY, created DOUBLE PRECISION, actor TEXT, action TEXT, target TEXT, status INTEGER)",
        "CREATE INDEX audit_time ON audit_log(created)",
        "CREATE TABLE factors (username TEXT PRIMARY KEY, secret TEXT, active INTEGER, last_step BIGINT)",
        "CREATE TABLE api_keys (id TEXT PRIMARY KEY, digest TEXT UNIQUE, label TEXT, permission TEXT, expires DOUBLE PRECISION, workflow_id TEXT)",
        "DELETE FROM sessions",
    ]:
        op.execute(sql)
