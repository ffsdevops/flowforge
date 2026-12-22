"""Storage primitives shared by the API, scheduler and session store."""

import json
import os
import uuid
from contextlib import contextmanager
from pathlib import Path

from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, text

DB = os.getenv("DATABASE_URL", "sqlite:///./flowforge.db")
engine = create_engine(
    DB,
    hide_parameters=True,
    connect_args={"check_same_thread": False, "timeout": 30}
    if DB.startswith("sqlite")
    else {},
)


def uid():
    return str(uuid.uuid4())


def dump(v):
    return json.dumps(v, separators=(",", ":"))


def load(v):
    return json.loads(v) if v is not None else None


@contextmanager
def tx():
    with engine.connect() as c:
        if DB.startswith("sqlite"):
            c.exec_driver_sql("BEGIN IMMEDIATE")
        else:
            c.begin()

        try:
            yield c
            c.commit()
        except BaseException:
            c.rollback()
            raise


def q(c, sql, **params):
    return c.execute(text(sql), params)


def rows(c, sql, **params):
    return [dict(r) for r in q(c, sql, **params).mappings()]


def one(c, sql, **params):
    return next(iter(rows(c, sql, **params)), None)


def migrate(connection):
    cfg = Config()
    cfg.set_main_option("script_location", str(Path(__file__).with_name("migrations")))
    cfg.attributes["connection"] = connection
    command.upgrade(cfg, "head")


with tx() as connection:
    migrate(connection)

PG = DB.startswith("postgres")


def lock_run(c, r):
    if PG:
        q(c, "SELECT id FROM runs WHERE id=:r FOR UPDATE", r=r)
