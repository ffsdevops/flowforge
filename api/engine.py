"""DAG validation, scheduling transitions and lease recovery."""

import os
import time

from fastapi import HTTPException
from pydantic import BaseModel, Field

from .database import dump, load, lock_run, one, q, rows, uid
from .providers import registry

BROKER = os.getenv("AMQP_URL")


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
