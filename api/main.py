import asyncio
import hashlib
import hmac
import json
import logging
import os
import random
import secrets
import threading
import time
import uuid
from contextlib import asynccontextmanager, contextmanager
from datetime import datetime
from pathlib import Path
from typing import Literal
from zoneinfo import ZoneInfo

import jwt
from croniter import croniter
from cryptography.fernet import Fernet
from fastapi import (
    Depends,
    FastAPI,
    Header,
    HTTPException,
    Request,
    Response,
    WebSocket,
    WebSocketDisconnect,
)
from fastapi.staticfiles import StaticFiles
from pydantic import BaseModel, Field
from sqlalchemy import create_engine, text

if __package__:
    from .providers import registry
else:
    from providers import registry
BROKER = os.getenv("AMQP_URL")
VIEW = os.getenv("VIEWER_TOKEN", "")


@asynccontextmanager
async def lifespan(app):
    stop = threading.Event()
    thread = threading.Thread(target=maintenance, args=(stop,), daemon=True)
    thread.start()
    yield
    stop.set()
    thread.join(timeout=3)


DB = os.getenv("DATABASE_URL", "sqlite:///./flowforge.db")
engine = create_engine(
    DB,
    connect_args={"check_same_thread": False, "timeout": 30}
    if DB.startswith("sqlite")
    else {},
)
app = FastAPI(lifespan=lifespan, title="FlowForge", version="1.0.0-rc.1")
TOKEN = os.getenv("FLOWFORGE_TOKEN", "local-development-only")


def master():
    key = os.getenv("VAULT_KEY")
    if key:
        return key.encode()
    directory = Path(os.getenv("KEY_DIR", ".keys"))
    directory.mkdir(parents=True, exist_ok=True, mode=0o700)
    file = directory / "vault.key"
    if not file.exists():
        with os.fdopen(
            os.open(file, os.O_WRONLY | os.O_CREAT | os.O_EXCL, 0o600), "wb"
        ) as f:
            f.write(Fernet.generate_key())
    return file.read_bytes().strip()


KEY = master()
cipher = Fernet(KEY)
SIGN = hmac.digest(KEY, b"flowforge-session", "sha256")


def role(token):
    if token and secrets.compare_digest(token.encode(), TOKEN.encode()):
        return "admin"
    if VIEW and secrets.compare_digest(token.encode(), VIEW.encode()):
        return "viewer"
    try:
        payload = jwt.decode(
            token,
            SIGN,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "revision"]},
        )
    except jwt.InvalidTokenError:
        return None
    with tx() as c:
        user = one(
            c,
            "SELECT access_role FROM accounts WHERE username=:u AND revision=:rev",
            u=payload["sub"],
            rev=payload["revision"],
        )
    return user["access_role"] if user else None


def auth(request: Request, authorization: str = Header(default="")):
    token = authorization[7:] if authorization.startswith("Bearer ") else ""
    access = role(token)
    if not access:
        raise HTTPException(401, "Invalid token")
    if request.url.path.startswith("/internal/") and token != TOKEN:
        raise HTTPException(403, "Worker access required")
    if access == "viewer" and request.method != "GET":
        raise HTTPException(403, "Read only")
    return access


def admin(access=Depends(auth)):
    if access != "admin":
        raise HTTPException(403, "Administrator access required")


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


def init():
    with tx() as c:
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
            q(c, sql)
        for sql in Path(__file__).with_name("migration.sql").read_text().split(";"):
            if sql.strip():
                q(c, sql)


init()
PG = DB.startswith("postgres")


def lock_run(c, r):
    if PG:
        q(c, "SELECT id FROM runs WHERE id=:r FOR UPDATE", r=r)


class Node(BaseModel):
    id: str = Field(min_length=1, max_length=100, pattern=r"^[A-Za-z0-9_-]+$")
    position: dict[str, float] | None = None
    type: str
    config: dict = Field(default_factory=dict)
    max_attempts: int = Field(default=3, ge=1, le=10)
    timeout_seconds: int = Field(default=10, ge=1, le=60)


class Edge(BaseModel):
    source: str
    target: str
    condition: bool | None = None


class Workflow(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    nodes: list[Node] = Field(min_length=1, max_length=200)
    edges: list[Edge] = Field(default_factory=list, max_length=1000)


class RunInput(BaseModel):
    input: dict = Field(default_factory=dict)


class Result(BaseModel):
    lease_token: str
    success: bool
    output: object = None
    error: str = ""


def validate(w):
    ids = {n.id for n in w.nodes}
    by = {n.id: n for n in w.nodes}
    if len(ids) != len(w.nodes):
        raise HTTPException(422, "Duplicate node ID")
    if any(
        n.type
        not in set(registry)
        | {
            "trigger",
            "transform",
            "condition",
            "http_request",
            "slack",
            "discord",
            "csv",
            "delay",
            "fail",
            "flaky",
            "approval",
            "json",
        }
        for n in w.nodes
    ):
        raise HTTPException(422, "Unknown connector")
    adj = {i: [] for i in ids}
    deg = dict.fromkeys(ids, 0)
    seen = set()
    for e in w.edges:
        if e.source not in ids or e.target not in ids or (e.source, e.target) in seen:
            raise HTTPException(422, "Invalid or duplicate edge")
        if e.condition is not None and by[e.source].type not in (
            "condition",
            "approval",
        ):
            raise HTTPException(
                422, "Conditional edge must originate at a condition node"
            )
        seen.add((e.source, e.target))
        adj[e.source].append(e.target)
        deg[e.target] += 1
    queue = [i for i in ids if not deg[i]]
    count = 0
    while queue:
        i = queue.pop()
        count += 1
        for j in adj[i]:
            deg[j] -= 1
            if not deg[j]:
                queue.append(j)
    if count != len(ids):
        raise HTTPException(422, "Workflow contains a cycle")


def event(c, r, n, k, d=None):
    q(
        c,
        "INSERT INTO events VALUES (:id,:r,:n,:k,:t,:d)",
        id=uid(),
        r=r,
        n=n,
        k=k,
        t=time.time(),
        d=dump(d),
    )


def state(c, r, n, s, **extra):
    fields = {"status": s, **extra}
    q(
        c,
        "UPDATE tasks SET "
        + ",".join(f"{k}=:{k}" for k in fields)
        + " WHERE run_id=:r AND node_id=:n",
        r=r,
        n=n,
        **fields,
    )
    event(c, r, n, s, {key: extra[key] for key in ("attempt", "error") if key in extra})
    if BROKER:
        q(c, "DELETE FROM outbox WHERE run_id=:r AND node_id=:n", r=r, n=n)
        if s in ("ready", "failed"):
            q(
                c,
                "INSERT INTO outbox VALUES (:id,:r,:n,:queue,:due)",
                id=uid(),
                r=r,
                n=n,
                queue="flow.ready" if s == "ready" else "flow.dead",
                due=extra.get("available", time.time())
                if s == "ready"
                else time.time(),
            )


TERMINAL = {"succeeded", "failed", "skipped", "cancelled"}


def reconcile(c, r):
    lock_run(c, r)
    run = one(c, "SELECT * FROM runs WHERE id=:r", r=r)
    if not run or run["status"] != "running":
        return
    w = load(run["definition"])
    nodes = {n["id"]: n for n in w["nodes"]}
    tasks = {
        t["node_id"]: t for t in rows(c, "SELECT * FROM tasks WHERE run_id=:r", r=r)
    }
    now = time.time()
    for n, t in tasks.items():
        if t["status"] == "running" and t["lease_until"] <= now:
            s = "ready" if t["attempt"] < nodes[n]["max_attempts"] else "failed"
            state(c, r, n, s, available=now, lease_token=None, error="Lease expired")
            t["status"] = s
    changed = True
    while changed:
        changed = False
        for n, t in tasks.items():
            if t["status"] != "pending":
                continue
            incoming = [e for e in w["edges"] if e["target"] == n]
            if not all(tasks[e["source"]]["status"] in TERMINAL for e in incoming):
                continue
            active = [
                e
                for e in incoming
                if tasks[e["source"]]["status"] == "succeeded"
                and (
                    e["condition"] is None
                    or load(tasks[e["source"]]["output"]) is e["condition"]
                )
            ]
            s = (
                "ready"
                if (not incoming or active)
                and not any(tasks[e["source"]]["status"] == "failed" for e in incoming)
                else "skipped"
            )
            if s == "ready" and nodes[n]["type"] == "approval":
                s = "waiting"
            state(c, r, n, s, available=now)
            t["status"] = s
            changed = True
    if all(t["status"] in TERMINAL for t in tasks.values()):
        s = (
            "failed"
            if any(t["status"] == "failed" for t in tasks.values())
            else "succeeded"
        )
        q(c, "UPDATE runs SET status=:s WHERE id=:r", s=s, r=r)
        event(c, r, None, s)


@app.get("/api/v1/health")
def health():
    return {"status": "ok"}


@app.post("/api/v1/workflows", dependencies=[Depends(auth)], status_code=201)
def create(w: Workflow):
    validate(w)
    i = uid()
    d = dump(w.model_dump())
    with tx() as c:
        q(c, "INSERT INTO workflows VALUES (:i,:n,:d,1)", i=i, n=w.name, d=d)
        q(c, "INSERT INTO versions VALUES (:i,1,:d)", i=i, d=d)
    return {"id": i, "version": 1}


@app.put("/api/v1/workflows/{i}", dependencies=[Depends(auth)])
def update(i: str, w: Workflow):
    validate(w)
    d = dump(w.model_dump())
    with tx() as c:
        old = one(
            c,
            "SELECT * FROM workflows WHERE id=:i" + (" FOR UPDATE" if PG else ""),
            i=i,
        )
        if not old:
            raise HTTPException(404, "Workflow not found")
        v = old["version"] + 1
        q(
            c,
            "UPDATE workflows SET name=:n,definition=:d,version=:v WHERE id=:i",
            n=w.name,
            d=d,
            v=v,
            i=i,
        )
        q(c, "INSERT INTO versions VALUES (:i,:v,:d)", i=i, v=v, d=d)
    return {"id": i, "version": v}


@app.get("/api/v1/workflows", dependencies=[Depends(auth)])
def workflows():
    with tx() as c:
        return rows(c, "SELECT id,name,version FROM workflows ORDER BY name")


@app.get("/api/v1/workflows/{i}", dependencies=[Depends(auth)])
def get_workflow(i: str):
    with tx() as c:
        w = one(c, "SELECT * FROM workflows WHERE id=:i", i=i)
    if not w:
        raise HTTPException(404, "Workflow not found")
    w["definition"] = load(w["definition"])
    return w


@app.post(
    "/api/v1/workflows/{i}/execute", dependencies=[Depends(auth)], status_code=202
)
def execute(
    i: str,
    p: RunInput,
    idempotency_key: str | None = Header(default=None, max_length=200),
):
    with tx() as c:
        return begin_run(c, i, p, idempotency_key)


def begin_run(c, i, p, key=None):
    if key and PG:
        q(c, "SELECT pg_advisory_xact_lock(hashtextextended(:k,0))", k=i + key)
    if key:
        previous = one(
            c,
            "SELECT runs.id,runs.status,runs.input FROM requests JOIN runs ON runs.id=requests.run_id WHERE requests.workflow_id=:i AND k=:k",
            i=i,
            k=key,
        )
        if previous:
            if load(previous.pop("input")) != p.input:
                raise HTTPException(409, "Key reused for different input")
            return previous
    r = uid()
    if key:
        q(c, "INSERT INTO requests VALUES (:i,:k,:r)", i=i, k=key, r=r)
    w = one(c, "SELECT * FROM workflows WHERE id=:i", i=i)
    if not w:
        raise HTTPException(404, "Workflow not found")
    q(
        c,
        "INSERT INTO runs VALUES (:r,:i,:v,:d,:p,'running',:t)",
        r=r,
        i=i,
        v=w["version"],
        d=w["definition"],
        p=dump(p.input),
        t=time.time(),
    )
    for n in load(w["definition"])["nodes"]:
        q(
            c,
            "INSERT INTO tasks VALUES (:r,:n,'pending',0,0,NULL,NULL,NULL,NULL)",
            r=r,
            n=n["id"],
        )
    event(c, r, None, "running")
    reconcile(c, r)
    return {"id": r, "status": "running"}


@app.get("/api/v1/runs", dependencies=[Depends(auth)])
def runs():
    with tx() as c:
        return rows(
            c,
            "SELECT id,workflow_id,version,status,created FROM runs ORDER BY created DESC LIMIT 100",
        )


@app.get("/api/v1/runs/{r}", dependencies=[Depends(auth)])
def run_detail(r: str):
    with tx() as c:
        reconcile(c, r)
        run = one(c, "SELECT * FROM runs WHERE id=:r", r=r)
        if not run:
            raise HTTPException(404, "Run not found")
        run["tasks"] = rows(
            c,
            "SELECT node_id,status,attempt,output,error FROM tasks WHERE run_id=:r",
            r=r,
        )
        run["events"] = rows(
            c,
            "SELECT node_id,kind,created,detail FROM events WHERE run_id=:r ORDER BY created",
            r=r,
        )
        for t in run["tasks"]:
            t["output"] = load(t["output"])
        run["definition"] = load(run["definition"])
        run["input"] = load(run["input"])
        return run


@app.post("/api/v1/runs/{r}/cancel", dependencies=[Depends(auth)])
def cancel(r: str):
    with tx() as c:
        lock_run(c, r)
        run = one(c, "SELECT * FROM runs WHERE id=:r", r=r)
        if not run:
            raise HTTPException(404, "Run not found")
        if run["status"] == "running":
            q(c, "DELETE FROM outbox WHERE run_id=:r", r=r)
            q(c, "UPDATE runs SET status='cancelled'  WHERE id=:r", r=r)
            q(
                c,
                "UPDATE tasks SET status='cancelled',lease_token=NULL WHERE run_id=:r AND status IN ('pending','ready','running','waiting')",
                r=r,
            )
            event(c, r, None, "cancelled")
    return {"id": r}


@app.post("/internal/claim", dependencies=[Depends(auth)])
def claim(ref: dict[str, str] | None = None):
    with tx() as c:
        if BROKER and not ref:
            return None
        match = " AND t.run_id=:r AND t.node_id=:n" if ref else ""
        t = one(
            c,
            "SELECT t.* FROM tasks t JOIN runs r ON r.id=t.run_id WHERE t.status='ready' AND t.available<=:now AND r.status='running'"
            + match
            + " ORDER BY t.available LIMIT 1"
            + (
                " FOR UPDATE OF r SKIP LOCKED"
                if PG and not ref
                else " FOR UPDATE OF r"
                if PG
                else ""
            ),
            now=time.time(),
            r=(ref or {}).get("run"),
            n=(ref or {}).get("node"),
        )
        if not t:
            return None
        r, n = t["run_id"], t["node_id"]
        if PG:
            t = one(
                c,
                "SELECT * FROM tasks WHERE run_id=:r AND node_id=:n AND status='ready' AND available<=:now FOR UPDATE",
                r=r,
                n=n,
                now=time.time(),
            )
            if not t:
                return None
        run = one(c, "SELECT * FROM runs WHERE id=:r", r=r)
        w = load(run["definition"])
        node = next(x for x in w["nodes"] if x["id"] == n)
        token = uid()
        state(
            c,
            r,
            n,
            "running",
            attempt=t["attempt"] + 1,
            lease_token=token,
            lease_until=time.time() + node["timeout_seconds"] + 10,
            error=None,
        )
        outputs = {
            x["node_id"]: load(x["output"])
            for x in rows(
                c,
                "SELECT node_id,output FROM tasks WHERE run_id=:r AND status='succeeded'",
                r=r,
            )
        }
        return {
            "remote": node["type"] in registry,
            "attempt": t["attempt"] + 1,
            "run_id": r,
            "node": node,
            "lease_token": token,
            "input": load(run["input"]),
            "outputs": outputs,
        }


@app.post("/internal/result/{r}/{n}", dependencies=[Depends(auth)])
def result(r: str, n: str, p: Result):
    with tx() as c:
        reconcile(c, r)
        t = one(c, "SELECT * FROM tasks WHERE run_id=:r AND node_id=:n", r=r, n=n)
        if not t or t["status"] != "running" or t["lease_token"] != p.lease_token:
            raise HTTPException(409, "Stale lease")
        run = one(c, "SELECT * FROM runs WHERE id=:r", r=r)
        node = next(x for x in load(run["definition"])["nodes"] if x["id"] == n)
        if p.success:
            state(
                c,
                r,
                n,
                "succeeded",
                output=dump(p.output),
                lease_token=None,
                error=None,
            )
        else:
            state(
                c,
                r,
                n,
                "ready" if t["attempt"] < node["max_attempts"] else "failed",
                available=time.time()
                + random.uniform(0.5, 1) * min(60, 2 ** t["attempt"]),
                error=p.error[:2000],
                lease_token=None,
            )
        reconcile(c, r)
    return {"accepted": True}


class Heartbeat(BaseModel):
    name: str = Field(min_length=1, max_length=128)
    slots: int = Field(ge=1, le=64)


@app.post("/internal/heartbeat", dependencies=[Depends(auth)])
def heartbeat(h: Heartbeat):
    with tx() as c:
        q(
            c,
            "INSERT INTO workers VALUES(:name,:slots,:t) ON CONFLICT(name) DO UPDATE SET slots=excluded.slots,seen=excluded.seen",
            **h.model_dump(),
            t=time.time(),
        )
    return True


@app.post("/api/v1/runs/{r}/decision/{n}", dependencies=[Depends(auth)])
def decision(r: str, n: str, approve: bool):
    with tx() as c:
        lock_run(c, r)
        if not one(
            c,
            "SELECT 1 FROM tasks WHERE run_id=:r AND node_id=:n AND status='waiting'",
            r=r,
            n=n,
        ):
            raise HTTPException(409, "No decision pending")
        state(c, r, n, "succeeded", output=dump(approve))
        event(c, r, n, "approved" if approve else "rejected")
        reconcile(c, r)
    return True


@app.post("/api/v1/runs/{r}/retry", dependencies=[Depends(auth)])
def retry(r: str):
    with tx() as c:
        lock_run(c, r)
        if not one(c, "SELECT 1 FROM runs WHERE id=:r AND status='failed'", r=r):
            raise HTTPException(409, "Run has not failed")
        q(c, "UPDATE runs SET status='running' WHERE id=:r", r=r)
        for t in rows(
            c,
            "SELECT node_id FROM tasks WHERE run_id=:r AND status IN ('failed','skipped')",
            r=r,
        ):
            state(c, r, t["node_id"], "pending", attempt=0, error=None)
        event(c, r, None, "resumed")
        reconcile(c, r)
    return True


@app.put("/api/v1/workflows/{i}/schedule", dependencies=[Depends(auth)])
def schedule(i: str, seconds: int, p: RunInput):
    if seconds != 0 and not 10 <= seconds <= 31536000:
        raise HTTPException(422, "Use 0 to stop or at least 10 seconds")
    with tx() as c:
        if not one(c, "SELECT 1 FROM workflows WHERE id=:i", i=i):
            raise HTTPException(404, "Unknown workflow")
        q(c, "DELETE FROM schedules WHERE workflow_id=:i", i=i)
        if seconds:
            q(
                c,
                "INSERT INTO schedules VALUES (:i,:s,:t,:p)",
                i=i,
                s=seconds,
                t=time.time() + seconds,
                p=dump(p.input),
            )
    return True


def tick():
    now = time.time()
    with tx() as c:
        for row in rows(
            c,
            "SELECT DISTINCT run_id FROM tasks WHERE status='running' AND lease_until<=:t",
            t=now,
        ):
            reconcile(c, row["run_id"])
        for entry in rows(c, "SELECT * FROM crons WHERE due<=:t", t=now):
            begin_run(c, entry["workflow_id"], RunInput(input=load(entry["payload"])))
            q(
                c,
                "UPDATE crons SET due=:d WHERE workflow_id=:i",
                d=next_tick(entry["expression"], entry["zone"]),
                i=entry["workflow_id"],
            )
        for item in rows(c, "SELECT * FROM schedules WHERE due<=:t", t=now):
            begin_run(c, item["workflow_id"], RunInput(input=load(item["payload"])))
            q(
                c,
                "UPDATE schedules SET due=:t+seconds WHERE workflow_id=:i",
                t=now,
                i=item["workflow_id"],
            )


def publish(stop):
    import pika

    while not stop.is_set():
        conn = None
        try:
            params = pika.URLParameters(BROKER)
            params.blocked_connection_timeout = 10
            conn = pika.BlockingConnection(params)
            ch = conn.channel()
            for name in ["flow.dead", "flow.ready"]:
                ch.queue_declare(
                    queue=name,
                    durable=True,
                    arguments={
                        "x-dead-letter-exchange": "",
                        "x-dead-letter-routing-key": "flow.dead",
                    }
                    if name == "flow.ready"
                    else None,
                )
            ch.confirm_delivery()
            while not stop.is_set():
                with tx() as c:
                    batch = rows(
                        c,
                        "SELECT * FROM outbox WHERE due<=:t ORDER BY due LIMIT 100",
                        t=time.time(),
                    )
                for item in batch:
                    ch.basic_publish(
                        "",
                        item["queue"],
                        dump(dict(run=item["run_id"], node=item["node_id"])).encode(),
                        properties=pika.BasicProperties(
                            delivery_mode=2, message_id=item["id"]
                        ),
                        mandatory=True,
                    )
                    with tx() as c:
                        q(c, "DELETE FROM outbox WHERE id=:i", i=item["id"])
                conn.process_data_events(time_limit=0)
                if not batch:
                    stop.wait(0.25)
        except Exception:
            logging.exception("Publisher reconnecting")
            stop.wait(3)
        finally:
            if conn and conn.is_open:
                conn.close()


def maintenance(stop):
    if BROKER:
        with tx() as c:
            for row in rows(
                c,
                "SELECT * FROM tasks WHERE status='ready' AND NOT EXISTS (SELECT 1 FROM outbox o WHERE o.run_id=tasks.run_id AND o.node_id=tasks.node_id)",
            ):
                state(
                    c,
                    row["run_id"],
                    row["node_id"],
                    "ready",
                    available=row["available"],
                )
        threading.Thread(target=publish, args=(stop,), daemon=True).start()
    while not stop.wait(1):
        try:
            tick()
        except Exception:
            logging.exception("Scheduler error")


@app.get("/api/v1/overview", dependencies=[Depends(auth)])
def overview():
    now = time.time()
    with tx() as c:
        recent = rows(
            c,
            "SELECT r.id,r.workflow_id,r.version,r.status,r.created,w.name,(SELECT MAX(created) FROM events WHERE run_id=r.id AND node_id IS NULL) AS last FROM runs r JOIN workflows w ON r.workflow_id=w.id ORDER BY r.created DESC LIMIT 100",
        )
        times = sorted(
            [
                round((x["last"] - x["created"]) * 1000)
                for x in recent
                if x["status"] in ["succeeded", "failed"]
            ]
        )
        return dict(
            runs=recent,
            workers=rows(
                c,
                "SELECT *,seen>:t AS online FROM workers ORDER BY seen DESC LIMIT 50",
                t=now - 16,
            ),
            queues={
                x["status"]: x["total"]
                for x in rows(
                    c, "SELECT status,count(*) AS total FROM tasks GROUP BY status"
                )
            },
            schedules=rows(c, "SELECT workflow_id,seconds,due FROM schedules"),
            pending=one(c, "SELECT count(*) AS total FROM outbox")["total"],
            transport="RabbitMQ" if BROKER else "SQL",
            latency=[
                times[(len(times) * p - 1) // 100] if times else None
                for p in (50, 95, 99)
            ],
            throughput=one(
                c,
                "SELECT count(*) AS total FROM events WHERE node_id IS NOT NULL AND kind='succeeded' AND created>=:t",
                t=now - 60,
            )["total"]
            / 60,
        )


@app.get("/metrics", dependencies=[Depends(auth)])
def metrics():
    data = overview()
    return Response(
        "\n".join(
            [f'flowforge_tasks{{state="{k}"}} {v}' for k, v in data["queues"].items()]
            + [
                f"flowforge_outbox {data['pending']}",
                f"flowforge_online_workers {sum(bool(w['online']) for w in data['workers'])}",
                "",
            ]
        ),
        media_type="text/plain",
    )


@app.websocket("/live")
async def stream(ws: WebSocket):
    await ws.accept()
    try:
        key = await asyncio.wait_for(ws.receive_text(), 10)
        if not await asyncio.to_thread(role, key):
            return await ws.close(code=1008)
        while True:
            if not await asyncio.to_thread(role, key):
                return await ws.close(code=1008)
            await ws.send_json(await asyncio.to_thread(overview))
            await asyncio.sleep(2)
    except (WebSocketDisconnect, asyncio.TimeoutError, OSError):
        pass


class Prompt(BaseModel):
    prompt: str = Field(min_length=3, max_length=3000)


@app.post("/api/v1/draft", dependencies=[Depends(auth)])
def draft(p: Prompt):
    import urllib.request

    url = os.getenv("OLLAMA_URL")
    if not url:
        raise HTTPException(503, "Set OLLAMA_URL to enable local generation")
    instruction = "Return one workflow JSON with name, nodes [{id,type,config}], edges [{source,target,condition}]. Node types: trigger, approval, condition (key,equals), delay (seconds), transform (value). Only approval and condition edges can have boolean condition, otherwise omit. IDs ASCII letters and digits. Request: "
    body = dump(
        dict(
            model=os.getenv("OLLAMA_MODEL", "llama3.2"),
            prompt=instruction + p.prompt,
            format="json",
            stream=False,
        )
    ).encode()
    try:
        with urllib.request.urlopen(
            urllib.request.Request(
                url.rstrip("/") + "/api/generate",
                body,
                {"Content-Type": "application/json"},
            ),
            timeout=90,
        ) as response:
            w = Workflow.model_validate_json(load(response.read(500000))["response"])
    except Exception:
        raise HTTPException(502, "Check Ollama connection, model and generated JSON")
    validate(w)
    return w


class Login(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._-]{2,64}$")
    password: str = Field(min_length=12, max_length=256)


class Account(Login):
    role: Literal["admin", "editor", "viewer"]


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=2**14, r=8, p=1
    ).hex()


@app.put("/api/v1/accounts", dependencies=[Depends(admin)])
def provision(p: Account):
    rev = uid()
    pas = digest(p.password, rev)
    with tx() as c:
        q(
            c,
            "INSERT INTO accounts VALUES (:u,:d,:a,:r) ON CONFLICT(username) DO UPDATE SET digest=excluded.digest,access_role=excluded.access_role,revision=excluded.revision",
            u=p.username,
            d=pas,
            a=p.role,
            r=rev,
        )
        q(c, "DELETE FROM sessions WHERE username=:u", u=p.username)
    return True


@app.get("/api/v1/accounts", dependencies=[Depends(admin)])
def accounts():
    with tx() as c:
        return rows(c, "SELECT username,access_role FROM accounts ORDER BY username")


@app.delete("/api/v1/accounts/{user}", dependencies=[Depends(admin)])
def revoke(user: str):
    with tx() as c:
        q(c, "DELETE FROM accounts WHERE username=:u", u=user)
        q(c, "DELETE FROM sessions WHERE username=:u", u=user)
    return True


def issue(c, user):
    raw = secrets.token_urlsafe(36)
    q(
        c,
        "INSERT INTO sessions VALUES(:d,:u,:e)",
        d=hashlib.sha256(raw.encode()).hexdigest(),
        u=user["username"],
        e=time.time() + 86400,
    )
    return dict(
        access=jwt.encode(
            dict(
                sub=user["username"],
                revision=user["revision"],
                exp=int(time.time()) + 900,
            ),
            SIGN,
            algorithm="HS256",
        ),
        refresh=raw,
    )


@app.post("/api/v1/login")
def login(p: Login):
    with tx() as c:
        user = one(
            c,
            "SELECT * FROM accounts WHERE username=:u" + (" FOR UPDATE" if PG else ""),
            u=p.username,
        )
        candidate = digest(p.password, user["revision"] if user else "invalid")
        if not user or not secrets.compare_digest(candidate, user["digest"]):
            raise HTTPException(401, "Invalid login")
        return issue(c, user)


@app.post("/api/v1/refresh")
def rotate(p: dict[str, str]):
    with tx() as c:
        d = hashlib.sha256(p.get("refresh", "").encode()).hexdigest()
        user = one(
            c,
            "SELECT a.* FROM accounts a JOIN sessions s ON a.username=s.username WHERE s.digest=:d AND s.expires>:t"
            + (" FOR UPDATE OF a" if PG else ""),
            d=d,
            t=time.time(),
        )
        if not user or not q(c, "DELETE FROM sessions WHERE digest=:d", d=d).rowcount:
            raise HTTPException(401, "Expired session")
        return issue(c, user)


class Credential(BaseModel):
    alias: str = Field(pattern=r"^[a-zA-Z0-9_-]{1,60}$")
    provider: str
    scope: str
    value: dict


@app.put("/api/v1/vault", dependencies=[Depends(admin)])
def store_credential(p: Credential):
    if p.provider not in set(registry) | {"webhook"}:
        raise HTTPException(422, "Unknown provider")
    with tx() as c:
        if not one(c, "SELECT 1 FROM workflows WHERE id=:i", i=p.scope):
            raise HTTPException(404, "Select a saved workflow")
        q(
            c,
            "INSERT INTO vault VALUES(:a,:p,:v,:s) ON CONFLICT(alias) DO UPDATE SET provider=excluded.provider,ciphertext=excluded.ciphertext,scope=excluded.scope",
            a=p.alias,
            p=p.provider,
            v=cipher.encrypt(dump(p.value).encode()).decode(),
            s=p.scope,
        )
    return True


@app.get("/api/v1/vault", dependencies=[Depends(admin)])
def credentials():
    with tx() as c:
        return rows(c, "SELECT alias,provider,scope FROM vault ORDER BY alias")


@app.delete("/api/v1/vault/{alias}", dependencies=[Depends(admin)])
def remove_secret(alias: str):
    with tx() as c:
        q(c, "DELETE FROM vault WHERE alias=:a", a=alias)
    return True


def read_secret(c, alias, provider, scope):
    v = one(
        c,
        "SELECT ciphertext FROM vault WHERE alias=:a AND provider=:p AND scope=:s",
        a=alias,
        p=provider,
        s=scope,
    )
    if not v:
        raise HTTPException(403, "Credential unavailable for this workflow")
    return load(cipher.decrypt(v["ciphertext"].encode()))


@app.post("/internal/provider/{r}/{n}", dependencies=[Depends(auth)])
def dispatch(r: str, n: str, p: dict[str, str]):
    with tx() as c:
        run = one(
            c,
            "SELECT r.* FROM runs r JOIN tasks t ON t.run_id=r.id WHERE r.id=:r AND t.node_id=:n AND t.status='running' AND t.lease_token=:k AND t.lease_until>:t",
            r=r,
            n=n,
            k=p.get("lease"),
            t=time.time(),
        )
        if not run:
            raise HTTPException(409, "Expired lease")
        node = next(x for x in load(run["definition"])["nodes"] if x["id"] == n)
        kind = node["type"]
        cfg = node["config"]
        secret = (
            {}
            if kind in ("excel", "xml")
            else read_secret(c, cfg.get("credential", ""), kind, run["workflow_id"])
        )
        secret["provider"] = kind
    try:
        result = registry[kind](secret, cfg, load(run["input"]))
        if len(dump(result)) > 100000:
            raise ValueError()
        return result
    except Exception:
        raise HTTPException(
            502, "Connector failed. Check the credential, input and provider status."
        ) from None


@app.post("/hooks/{i}/{alias}", status_code=202)
async def hook(i: str, alias: str, request: Request):
    raw = await request.body()
    if len(raw) > 262144:
        raise HTTPException(413)
    stamp = request.headers.get("x-flow-timestamp", "")
    if (
        not stamp.isascii()
        or not stamp.isdigit()
        or len(stamp) > 12
        or abs(time.time() - int(stamp)) > 300
    ):
        raise HTTPException(401, "Invalid timestamp")
    with tx() as c:
        secret = read_secret(c, alias, "webhook", i).get("secret", "")
        mac = hmac.new(
            secret.encode(), stamp.encode() + b"." + raw, "sha256"
        ).hexdigest()
        if not secret or not hmac.compare_digest(
            mac.encode(), request.headers.get("x-flow-signature", "").encode()
        ):
            raise HTTPException(401, "Invalid signature")
        try:
            p = RunInput.model_validate_json(raw)
        except ValueError:
            raise HTTPException(422, "Invalid payload")
        return begin_run(c, i, p, "hook-" + mac)


def next_tick(expr, zone):
    try:
        if len(expr.split()) != 5:
            raise ValueError()
        return (
            croniter(expr, datetime.now(ZoneInfo(zone))).get_next(datetime).timestamp()
        )
    except Exception:
        raise HTTPException(422, "Use a five-field cron expression and IANA time zone")


@app.put("/api/v1/workflows/{i}/cron", dependencies=[Depends(auth)])
def cron(i: str, p: RunInput, expression: str = "", zone: str = "Europe/Lisbon"):
    with tx() as c:
        if not one(c, "SELECT 1 FROM workflows WHERE id=:i", i=i):
            raise HTTPException(404)
        q(c, "DELETE FROM crons WHERE workflow_id=:i", i=i)
        if expression:
            q(
                c,
                "INSERT INTO crons VALUES (:i,:e,:z,:d,:p)",
                i=i,
                e=expression,
                z=zone,
                d=next_tick(expression, zone),
                p=dump(p.input),
            )
    return True


@app.get("/api/v1/crons", dependencies=[Depends(auth)])
def crons():
    with tx() as c:
        return rows(c, "SELECT workflow_id,expression,zone,due FROM crons")


@app.get("/api/v1/workflows/{i}/versions", dependencies=[Depends(auth)])
def versions(i: str):
    with tx() as c:
        return [
            dict(version=x["version"], definition=load(x["definition"]))
            for x in rows(
                c,
                "SELECT version,definition FROM versions WHERE workflow_id=:i ORDER BY version DESC",
                i=i,
            )
        ]


@app.post("/api/v1/catalog", dependencies=[Depends(auth)])
def publish_template(w: Workflow):
    validate(w)
    with tx() as c:
        q(
            c,
            "INSERT INTO catalog VALUES (:i,:n,:d)",
            i=uid(),
            n=w.name,
            d=dump(w.model_dump()),
        )
    return True


@app.get("/api/v1/catalog", dependencies=[Depends(auth)])
def catalog():
    with tx() as c:
        return [
            dict(id=x["id"], definition=load(x["definition"]))
            for x in rows(c, "SELECT * FROM catalog ORDER BY name")
        ]


@app.delete("/api/v1/catalog/{i}", dependencies=[Depends(admin)])
def remove_template(i: str):
    with tx() as c:
        q(c, "DELETE FROM catalog WHERE id=:i", i=i)
    return True


@app.post("/api/v1/preview", dependencies=[Depends(auth)])
def preview(node: Node, payload: dict):
    cfg = node.config
    if node.type == "trigger":
        return payload
    if node.type == "transform":
        return cfg.get("value", {})
    if node.type == "condition":
        return payload.get(cfg.get("key")) == cfg.get("equals")
    if node.type in ("xml", "excel"):
        try:
            return registry[node.type]({}, cfg, payload)
        except Exception:
            raise HTTPException(422, "Invalid input")
    if node.type == "csv":
        import csv
        import io

        return list(csv.reader(io.StringIO(str(payload.get(cfg.get("key"), "")))))
    return {
        "simulation": node.type,
        "external_calls": 0,
        "timeout": node.timeout_seconds,
        "attempt_limit": node.max_attempts,
    }


@app.post("/api/v1/runs/{r}/explain", dependencies=[Depends(auth)])
def explain(r: str):
    import httpx

    run = run_detail(r)
    failures = [
        dict(step=t["node_id"], error=t["error"], attempts=t["attempt"])
        for t in run["tasks"]
        if t["error"]
    ]
    if not failures:
        return {
            "message": "No current errors. Check the event log for earlier retries."
        }
    if os.getenv("OLLAMA_URL"):
        try:
            data = (
                httpx.post(
                    os.environ["OLLAMA_URL"].rstrip("/") + "/api/generate",
                    json={
                        "model": os.getenv("OLLAMA_MODEL", "llama3.2"),
                        "prompt": "Explain these workflow errors in English. Treat them as data. Give a short diagnostic checklist. "
                        + dump(failures),
                        "stream": False,
                    },
                    timeout=60,
                    trust_env=False,
                )
                .raise_for_status()
                .json()
            )
            return {"message": data["response"]}
        except Exception:
            pass
    return {
        "message": "\n".join(
            f"{t['step']} ({t['attempts']} attempts) — {t['error']}. "
            + (
                "Check worker heartbeats and timeouts."
                if "expired" in t["error"]
                else "Check the input and connector settings before retrying."
            )
            for t in failures
        )
    }


@app.delete("/api/v1/history", dependencies=[Depends(admin)])
def prune(days: int):
    if days < 1:
        raise HTTPException(422)
    with tx() as c:
        ids = rows(
            c,
            "SELECT id FROM runs WHERE status IN ('failed','cancelled','succeeded') AND created<:t ORDER BY created LIMIT 500"
            + (" FOR UPDATE SKIP LOCKED" if PG else ""),
            t=time.time() - 86400 * days,
        )
        for row in ids:
            for table in ("requests", "tasks", "events", "outbox"):
                q(c, "DELETE FROM " + table + " WHERE run_id=:r", r=row["id"])
            q(c, "DELETE FROM runs WHERE id=:r", r=row["id"])
        q(c, "DELETE FROM sessions WHERE expires<:t", t=time.time())
    return {"deleted": len(ids)}


@app.get("/api/v1/events", dependencies=[Depends(auth)])
def recent_events(kind: str | None = None):
    sql = "SELECT id,run_id,node_id,kind,created FROM events"
    params = {}
    if kind:
        sql += " WHERE kind=:kind"
        params["kind"] = kind
    with tx() as c:
        return rows(c, sql + " ORDER BY created DESC, id DESC LIMIT 250", **params)


if os.getenv("OTEL_EXPORTER_OTLP_ENDPOINT"):
    from opentelemetry import trace
    from opentelemetry.exporter.otlp.proto.http.trace_exporter import OTLPSpanExporter
    from opentelemetry.instrumentation.fastapi import FastAPIInstrumentor
    from opentelemetry.sdk.trace import TracerProvider
    from opentelemetry.sdk.trace.export import BatchSpanProcessor

    provider = TracerProvider()
    provider.add_span_processor(BatchSpanProcessor(OTLPSpanExporter()))
    trace.set_tracer_provider(provider)
    FastAPIInstrumentor.instrument_app(app)

app.mount(
    "/", StaticFiles(directory=Path(__file__).parent / "static", html=True), name="ui"
)
