import os

from fastapi.testclient import TestClient

from api.main import app

client = TestClient(
    app, headers={"Authorization": "Bearer " + os.environ["FLOWFORGE_TOKEN"]}
)


worker = TestClient(
    app, headers={"Authorization": "Bearer " + os.environ["WORKER_TOKEN"]}
)


def make(nodes, edges=[]):
    r = client.post(
        "/api/v1/workflows", json={"name": "test", "nodes": nodes, "edges": edges}
    )
    assert r.status_code == 201, r.text
    return client.post(
        "/api/v1/workflows/" + r.json()["id"] + "/execute", json={}
    ).json()["id"]


def claim():
    return worker.post("/internal/claim").json()


def complete(t, output=None):
    return worker.post(
        "/internal/result/" + t["run_id"] + "/" + t["node"]["id"],
        json={"lease_token": t["lease_token"], "success": True, "output": output},
    )


def test_branch_and_fencing():
    r = make(
        [
            {"id": "a", "type": "condition"},
            {"id": "b", "type": "transform"},
            {"id": "c", "type": "transform"},
        ],
        [
            {"source": "a", "target": "b", "condition": True},
            {"source": "a", "target": "c", "condition": False},
        ],
    )
    t = claim()
    assert t["node"]["id"] == "a"
    assert complete(t, True).status_code == 200
    assert complete(t, True).status_code == 409
    t = claim()
    assert t["node"]["id"] == "b"
    complete(t)
    d = client.get("/api/v1/runs/" + r).json()
    assert d["status"] == "succeeded"
    assert {x["node_id"]: x["status"] for x in d["tasks"]}["c"] == "skipped"


def test_cycle():
    r = client.post(
        "/api/v1/workflows",
        json={
            "name": "cycle",
            "nodes": [{"id": "a", "type": "trigger"}],
            "edges": [{"source": "a", "target": "a"}],
        },
    )
    assert r.status_code == 422


def test_cancel():
    r = make([{"id": "a", "type": "trigger"}])
    t = claim()
    client.post("/api/v1/runs/" + r + "/cancel")
    assert complete(t).status_code == 409
    assert client.get("/api/v1/runs/" + r).json()["status"] == "cancelled"


def test_auth():
    assert TestClient(app).get("/api/v1/workflows").status_code == 401


def test_idempotent_submission():
    path = "/api/v1/workflows"
    i = client.post(
        path, json={"name": "test", "nodes": [{"id": "start", "type": "trigger"}]}
    ).json()["id"]

    def submit(v):
        return client.post(
            path + "/" + i + "/execute",
            headers={"Idempotency-Key": "key"},
            json={"input": {"v": v}},
        )

    r = submit(1).json()["id"]
    assert submit(1).json()["id"] == r
    assert submit(2).status_code == 409
    complete(claim())


def test_approval_and_retry():
    r = make(
        [
            {"id": "gate", "type": "approval"},
            {"id": "work", "type": "fail", "max_attempts": 1},
        ],
        [{"source": "gate", "target": "work", "condition": True}],
    )
    path = "/api/v1/runs/" + r
    assert claim() is None
    for status in (200, 409):
        assert client.post(path + "/decision/gate?approve=true").status_code == status
    t = claim()
    worker.post(
        "/internal/result/" + r + "/work",
        json={"lease_token": t["lease_token"], "success": False},
    )
    assert client.post(path + "/retry").status_code == 200
    t = claim()
    assert t["node"]["id"] == "work"
    complete(t)
    assert client.get(path).json()["status"] == "succeeded"


def test_schedule(monkeypatch):
    from api import main

    path = "/api/v1/workflows"
    i = client.post(
        path, json={"name": "scheduled", "nodes": [{"id": "start", "type": "trigger"}]}
    ).json()["id"]
    path += "/" + i + "/schedule?seconds="
    assert client.put(path + "1", json={}).status_code == 422
    client.put(path + "10", json={})
    with main.tx() as c:
        main.q(c, "UPDATE schedules SET due=0")
    main.tick()
    complete(claim())
    client.put(path + "0", json={})
    assert not client.get("/api/v1/overview").json()["schedules"]


def test_viewer(monkeypatch):

    from api import security

    monkeypatch.setattr(security, "VIEW", "viewer")
    viewer = TestClient(app, headers={"Authorization": "Bearer viewer"})
    assert viewer.get("/metrics").status_code == 200
    assert viewer.post("/internal/claim").status_code == 403


def test_outbox(monkeypatch):
    from api import engine, main

    monkeypatch.setattr(engine, "BROKER", "test")
    monkeypatch.setattr(main, "BROKER", "test")
    r = make([{"id": "a", "type": "trigger"}])
    assert claim() is None
    ref = {"run": r, "node": "a"}
    t = worker.post("/internal/claim", json=ref).json()
    assert worker.post("/internal/claim", json=ref).json() is None
    complete(t)
    assert client.get("/api/v1/overview").json()["pending"] == 0


def test_rotating_session():
    info = {"username": "reader", "password": "fixture-password"}
    assert client.put("/api/v1/accounts", json={**info, "role": "viewer"}).is_success
    guest = TestClient(app)
    session = guest.post("/api/v1/login", json=info).json()
    headers = {"Authorization": "Bearer " + session["access"]}
    assert guest.get("/api/v1/overview", headers=headers).is_success
    assert (
        guest.put(
            "/api/v1/accounts", headers=headers, json={**info, "role": "admin"}
        ).status_code
        == 403
    )
    assert guest.post("/api/v1/refresh", json=session).is_success
    assert guest.post("/api/v1/refresh", json=session).status_code == 401
    client.delete("/api/v1/accounts/reader")
    assert guest.get("/api/v1/overview", headers=headers).status_code == 401


def test_secret_and_hook():
    import hashlib
    import hmac
    import time

    from api import main

    path = "/api/v1/workflows"
    i = client.post(
        path, json={"name": "hook", "nodes": [{"id": "start", "type": "trigger"}]}
    ).json()["id"]
    secret = "test-value-only"
    assert client.put(
        "/api/v1/vault",
        json={
            "alias": "test",
            "provider": "webhook",
            "scope": i,
            "value": {"secret": secret},
        },
    ).is_success
    with main.tx() as c:
        assert secret not in main.one(c, "SELECT ciphertext FROM vault")["ciphertext"]
    stamp = str(int(time.time()))
    raw = b'{"input":{"value":15}}'
    h = {
        "x-flow-timestamp": stamp,
        "x-flow-signature": hmac.new(
            secret.encode(), stamp.encode() + b"." + raw, hashlib.sha256
        ).hexdigest(),
    }
    path = "/hooks/" + i + "/test"
    assert client.post(path, content=raw + b" ", headers=h).status_code == 401
    a = client.post(path, content=raw, headers=h)
    assert (
        a.status_code == 202
        and client.post(path, content=raw, headers=h).json()["id"] == a.json()["id"]
    )
    complete(claim())
    client.delete("/api/v1/vault/test")


def test_catalog_cron_versions():
    w = {"name": "first", "nodes": [{"id": "n", "type": "trigger"}]}
    i = client.post("/api/v1/workflows", json=w).json()["id"]
    path = "/api/v1/workflows/" + i
    client.put(path, json={**w, "name": "second"})
    assert [v["version"] for v in client.get(path + "/versions").json()] == [2, 1]
    assert client.put(
        path + "/cron", params={"expression": "30 8 * * 1-5"}, json={}
    ).is_success
    assert (
        client.put(path + "/cron", params={"expression": "bad"}, json={}).status_code
        == 422
    )
    assert client.get("/api/v1/crons").json()[0]["zone"] == "Europe/Lisbon"
    client.put(path + "/cron", json={})
    assert client.post("/api/v1/catalog", json=w).is_success
    assert client.get("/api/v1/catalog").json()[0]["definition"]["name"] == "first"


def test_reclaim_expired_lease():
    from api import main

    r = make([{"id": "n", "type": "trigger"}])
    first = claim()
    with main.tx() as c:
        main.q(c, "UPDATE tasks SET lease_until=0 WHERE run_id=:r", r=r)
    main.tick()
    second = claim()
    assert complete(first).status_code == 409
    assert complete(second).is_success


def test_xml_and_excel():
    from api.providers import registry

    assert (
        registry["xml"]({}, {"key": "a"}, {"a": "<root><n>8</n></root>"})[0]["text"]
        == "8"
    )
    assert registry["excel"]({}, {"key": "a"}, {"a": [["name"], ["a"]]})[
        "xlsx_base64"
    ].startswith("UEs")


def test_provider_scope_and_lease():
    from api import main

    path = "/api/v1/workflows"
    i = client.post(
        path,
        json={
            "name": "test scope",
            "nodes": [
                {"id": "issue", "type": "github", "config": {"credential": "repo"}}
            ],
        },
    ).json()["id"]
    client.put(
        "/api/v1/vault",
        json={
            "alias": "repo",
            "provider": "github",
            "scope": i,
            "value": {"repo": "demo/fixture", "token": "test"},
        },
    )
    with main.tx() as c:
        assert main.read_secret(c, "repo", "github", i)["repo"] == "demo/fixture"
        import pytest

        with pytest.raises(main.HTTPException):
            main.read_secret(c, "repo", "github", "other")
    r = client.post(path + "/" + i + "/execute", json={}).json()["id"]
    task = claim()
    assert task["remote"] is True
    assert (
        worker.post(
            "/internal/provider/" + r + "/issue", json={"lease": "invalid"}
        ).status_code
        == 409
    )
    complete(task)
    client.delete("/api/v1/vault/repo")


def test_read_only_preview():
    v = client.post(
        "/api/v1/preview", json={"node": {"id": "n", "type": "email"}, "payload": {}}
    ).json()
    assert v["external_calls"] == 0


def test_database_claim_race():
    from concurrent.futures import ThreadPoolExecutor

    make([{"id": "unit", "type": "trigger"}])
    with ThreadPoolExecutor(5) as pool:
        tasks = [x for x in pool.map(lambda _: claim(), range(5)) if x]
    assert len(tasks) == 1
    complete(tasks[0])


def test_hook_signature_required():
    res = TestClient(app).post("/hooks/unknown/key", json={})
    assert res.status_code == 401


def test_event_kind_is_filtered_before_the_page_limit():
    from api import main

    with main.tx() as c:
        main.event(c, "older-run", "step", "archive_test")
        for _ in range(250):
            main.event(c, "busy-run", "step", "recent_test")

    recent = client.get("/api/v1/events").json()
    assert len(recent) == 250
    assert all(row["kind"] == "recent_test" for row in recent)
    matches = client.get("/api/v1/events", params={"kind": "archive_test"}).json()
    assert [row["run_id"] for row in matches] == ["older-run"]
