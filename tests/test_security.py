import os
import secrets
import time

import pyotp
from fastapi.testclient import TestClient

from api.main import app
from api.security import COOKIE


def bearer(token):
    return TestClient(app, headers={"Authorization": "Bearer " + token})


admin = bearer(os.environ["FLOWFORGE_TOKEN"])
studio = {"X-FlowForge": "studio"}


def account(role="editor"):
    info = {"username": secrets.token_hex(6), "password": secrets.token_urlsafe(24)}
    assert admin.put("/api/v1/accounts", json={**info, "role": role}).is_success
    return info


def test_workload_tokens_are_not_interchangeable():
    worker = bearer(os.environ["WORKER_TOKEN"])
    metrics = bearer(os.environ["METRICS_TOKEN"])
    assert worker.get("/api/v1/accounts").status_code == 401
    assert worker.get("/metrics").status_code == 401
    assert metrics.get("/metrics").is_success
    assert metrics.get("/api/v1/workflows").status_code == 401
    assert admin.post("/internal/claim").status_code == 403


def test_secure_session_and_server_logout():
    c = TestClient(app, base_url="https://testserver")
    p = account()
    assert c.post("/api/v1/browser/login", json=p).status_code == 403
    r = c.post("/api/v1/browser/login", json=p, headers=studio)
    assert r.is_success and r.json() is True
    for attr in ["httponly", "samesite=strict", "secure"]:
        assert attr in r.headers["set-cookie"].lower()
    old = c.cookies[COOKIE]
    assert c.get("/api/v1/security").json()["actor"] == p["username"]
    assert (
        c.post(
            "/api/v1/browser/logout",
            headers={**studio, "Origin": "https://other.invalid"},
        ).status_code
        == 403
    )
    assert c.post("/api/v1/browser/logout", headers=studio).is_success
    c.cookies.set(COOKIE, old)
    assert c.get("/api/v1/overview").status_code == 401


def test_throttle_and_audit_redaction():
    p = account()
    c = TestClient(app)
    wrong = {**p, "password": secrets.token_hex(16)}
    for _ in range(5):
        assert c.post("/api/v1/login", json=wrong).status_code == 401
    assert c.post("/api/v1/login", json=wrong).status_code == 429
    data = admin.get("/api/v1/security")
    assert wrong["password"] not in data.text
    assert any(a["status"] == 429 for a in data.json()["audit"])


def test_second_factor_and_replay():
    p = account("viewer")
    c = TestClient(app, headers=studio, base_url="https://testserver")
    assert c.post("/api/v1/browser/login", json=p).is_success
    base = "/api/v1/security/factor/"
    secret = c.post(base + "enroll", json=p).json()["secret"]
    otp = pyotp.TOTP(secret)
    code = otp.at(int(time.time()) - 30)
    assert c.post(base + "confirm", json={**p, "code": code}).is_success
    guest = TestClient(app)
    assert guest.post("/api/v1/login", json=p).status_code == 401
    assert guest.post("/api/v1/login", json={**p, "code": code}).status_code == 401
    assert guest.post("/api/v1/login", json={**p, "code": otp.now()}).is_success


def test_scope_and_redaction():
    def flow():
        return admin.post(
            "/api/v1/workflows",
            json={
                "name": "Sample",
                "nodes": [
                    {
                        "id": "step",
                        "type": "approval",
                        "config": {"value": "hidden-setting"},
                    }
                ],
            },
        ).json()["id"]

    i = flow()
    token = admin.post(
        "/api/v1/security/keys",
        json={"days": 1, "label": "test", "permission": "runner", "workflow_id": i},
    ).json()["token"]
    runner = bearer(token)
    assert (
        runner.post("/api/v1/workflows/" + flow() + "/execute", json={}).status_code
        == 403
    )
    run = runner.post(
        "/api/v1/workflows/" + i + "/execute", json={"input": {"value": "hidden-value"}}
    ).json()["id"]
    assert runner.get("/api/v1/overview").status_code == 403
    viewer = bearer(os.environ["VIEWER_TOKEN"])
    result = viewer.get("/api/v1/runs/" + run)
    assert (
        result.is_success
        and "hidden-value" not in result.text
        and "hidden-setting" not in result.text
    )
    assert viewer.get("/api/v1/workflows/" + i).status_code == 403
    assert viewer.get("/api/v1/workflows/" + i + "/versions").status_code == 403
    admin.post("/api/v1/runs/" + run + "/cancel")
    key = next(
        k for k in admin.get("/api/v1/security").json()["keys"] if k["workflow_id"] == i
    )
    assert admin.delete("/api/v1/security/keys/" + key["id"]).is_success
    assert (
        runner.post("/api/v1/workflows/" + i + "/execute", json={}).status_code == 401
    )


def test_revoke_api_session():
    p = account()
    session = TestClient(app).post("/api/v1/login", json=p).json()
    c = bearer(session["access"])
    sid = c.get("/api/v1/security").json()["current"]
    assert admin.delete("/api/v1/security/sessions/" + sid).is_success
    assert c.get("/api/v1/security").status_code == 401
    assert TestClient(app).post("/api/v1/refresh", json=session).status_code == 401


def test_upgrade_preserves_existing_workflow(tmp_path):
    from sqlalchemy import create_engine

    from api.database import migrate

    with create_engine(
        "sqlite:///" + str(tmp_path / "legacy.db")
    ).begin() as connection:
        connection.exec_driver_sql(
            "CREATE TABLE workflows (id TEXT PRIMARY KEY, name TEXT NOT NULL, definition TEXT NOT NULL, version INTEGER NOT NULL)"
        )
        connection.exec_driver_sql(
            "INSERT INTO workflows VALUES ('legacy','sample','{}',1)"
        )
        migrate(connection)
        migrate(connection)
        assert (
            connection.exec_driver_sql(
                "SELECT name FROM workflows WHERE id='legacy'"
            ).scalar()
            == "sample"
        )
