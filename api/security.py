"""Authentication and authorization for one FlowForge workspace."""

import hashlib
import hmac
import json
import logging
import os
import secrets
import threading
import time
from collections import deque
from pathlib import Path
from typing import Literal

import jwt
import pyotp
from cryptography.fernet import Fernet
from fastapi import APIRouter, Depends, HTTPException, Request, Response
from fastapi.exceptions import RequestValidationError
from fastapi.responses import JSONResponse
from pydantic import BaseModel, Field

from .database import PG, one, q, rows, tx, uid

router = APIRouter()
COOKIE = "flowforge_session"
ADMIN = os.environ["FLOWFORGE_TOKEN"]
WORKER = os.environ["WORKER_TOKEN"]
VIEW = os.getenv("VIEWER_TOKEN", "")
METRICS = os.getenv("METRICS_TOKEN", "")
configured = [ADMIN, WORKER] + [value for value in (VIEW, METRICS) if value]
if len(set(configured)) != len(configured) or any(
    len(value) < 24 for value in configured
):
    raise RuntimeError(
        "Set distinct service tokens of at least 24 characters. Run setup_local.py for new installations."
    )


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


def hashed(value):
    return hashlib.sha256(value.encode()).hexdigest()


def matches(value, expected):
    return bool(expected) and secrets.compare_digest(value.encode(), expected.encode())


def valid_origin(request):
    origin = request.headers.get("origin")
    scheme = "https" if request.url.scheme in ("https", "wss") else "http"
    return not origin or origin == scheme + "://" + request.headers.get("host", "")


def identify(value, browser=False):
    if not value:
        return None
    now = time.time()
    if browser:
        with tx() as c:
            return one(
                c,
                "SELECT id,username,role FROM access_sessions WHERE digest=:d AND expires>:t AND channel='browser'",
                d=hashed(value),
                t=now,
            )
    if matches(value, ADMIN):
        return dict(username="@owner", role="admin")
    if matches(value, VIEW):
        return dict(username="@viewer", role="viewer")
    if value.startswith("ff_"):
        with tx() as c:
            item = one(
                c,
                "SELECT id,permission,workflow_id FROM api_keys WHERE digest=:d AND expires>:t",
                d=hashed(value),
                t=now,
            )
        return (
            dict(
                username="@key/" + item["id"],
                role=item["permission"],
                scope=item["workflow_id"],
            )
            if item
            else None
        )
    try:
        payload = jwt.decode(
            value,
            SIGN,
            algorithms=["HS256"],
            options={"require": ["exp", "sub", "sid"]},
        )
    except jwt.InvalidTokenError:
        return None
    with tx() as c:
        return one(
            c,
            "SELECT id,username,role FROM access_sessions WHERE id=:i AND username=:u AND expires>:t AND channel='api'",
            i=payload["sid"],
            u=payload["sub"],
            t=now,
        )


def auth(request: Request):
    path = request.url.path
    header = request.headers.get("authorization", "")
    value = header.removeprefix("Bearer ") if header.startswith("Bearer ") else ""
    if path.startswith("/internal/"):
        if not matches(value, WORKER):
            raise HTTPException(403, "Worker access required")
        request.state.actor = "@worker"
        return "worker"
    if path == "/metrics" and matches(value, METRICS):
        return "metrics"
    user = (
        identify(value) if header else identify(request.cookies.get(COOKIE, ""), True)
    )
    if not user:
        raise HTTPException(401, "Sign in required")
    request.state.actor = user["username"]
    request.state.session = user.get("id")
    level = user["role"]
    if level == "viewer" and (
        (
            request.method != "GET"
            and not (
                request.method == "POST" and path.startswith("/api/v1/security/factor/")
            )
            and not (
                request.method == "DELETE"
                and path.startswith("/api/v1/security/sessions/")
            )
        )
        or path.endswith("/versions")
        or path.endswith("/catalog")
        or path.startswith("/api/v1/workflows/")
    ):
        raise HTTPException(403, "Viewer access is limited to operational data")
    if level == "runner" and not (
        request.method == "POST"
        and path.endswith("/execute")
        and request.path_params.get("i") == user.get("scope")
    ):
        raise HTTPException(403, "Execution-only key")
    return level


def admin(level=Depends(auth)):
    if level != "admin":
        raise HTTPException(403, "Administrator access required")


# The deployment uses one API process. Reserve a slot before checking a password.
class Attempts:
    def __init__(self):
        self.lock = threading.Lock()
        self.events = deque()

    def reserve(self, ip, subject):
        now = time.monotonic()
        with self.lock:
            while self.events and self.events[0][0] < now - 300:
                self.events.popleft()
            failures = sum(1 for _, _, u in self.events if u == subject)
            if (
                failures >= 5
                or sum(1 for _, addr, _ in self.events if addr == ip) >= 30
                or len(self.events) >= 500
            ):
                raise HTTPException(
                    429,
                    "Too many attempts. Try again later.",
                    headers={"Retry-After": "300"},
                )
            self.events.append((now, ip, subject))

    def clear(self, subject):
        with self.lock:
            self.events = deque(e for e in self.events if e[2] != subject)


attempts = Attempts()


def client_ip(request):
    return request.client.host if request.client else "unknown"


def audit(actor, action, target, status):
    with tx() as c:
        q(
            c,
            "INSERT INTO audit_log VALUES(:i,:t,:u,:a,:target,:status)",
            i=uid(),
            t=time.time(),
            u=actor,
            a=action,
            target=target,
            status=status,
        )
    logging.getLogger("uvicorn.error").info(
        json.dumps(
            {"action": action, "status": status, "actor": actor, "target": target}
        )
    )


def install_security(app):
    app.include_router(router)

    @app.exception_handler(RequestValidationError)
    async def validation(request, error):
        return JSONResponse(
            status_code=422,
            content={
                "detail": [
                    {"field": list(e["loc"]), "error": e["type"]}
                    for e in error.errors()
                ]
            },
        )

    @app.middleware("http")
    async def protect(request, call_next):
        from starlette.concurrency import run_in_threadpool

        path = request.url.path
        write = request.method not in ("GET", "HEAD", "OPTIONS")
        if (
            request.headers.get("content-length", "0").isdigit()
            and int(request.headers.get("content-length", "0")) > 2097152
        ):
            return JSONResponse(
                status_code=413, content={"detail": "Request too large"}
            )
        if write and not path.startswith("/hooks/"):
            if not valid_origin(request) or (
                (request.cookies.get(COOKIE) or path.startswith("/api/v1/browser/"))
                and "authorization" not in request.headers
                and request.headers.get("x-flowforge") != "studio"
            ):
                return JSONResponse(
                    status_code=403,
                    content={"detail": "Invalid origin or missing Studio header"},
                )
        response = await call_next(request)
        response.headers["X-Content-Type-Options"] = "nosniff"
        response.headers["X-Frame-Options"] = "DENY"
        response.headers["Referrer-Policy"] = "no-referrer"
        if path.startswith("/api/"):
            response.headers["Cache-Control"] = "no-store"
        route = request.scope.get("route")
        if route and (
            (write and not path.startswith("/internal/"))
            or response.status_code in (401, 403, 429)
        ):
            target = next(
                (
                    str(request.path_params[k])[:80]
                    for k in ("i", "r", "user", "sid", "alias")
                    if k in request.path_params
                ),
                "",
            )
            try:
                await run_in_threadpool(
                    audit,
                    getattr(request.state, "actor", "anonymous"),
                    request.method + " " + route.path,
                    target,
                    response.status_code,
                )
            except Exception:
                logging.error("Audit storage unavailable")
        return response


class Login(BaseModel):
    username: str = Field(pattern=r"^[A-Za-z0-9._-]{2,64}$")
    password: str = Field(min_length=12, max_length=256)


class Account(Login):
    role: Literal["admin", "editor", "viewer"]


def digest(password, salt):
    return hashlib.scrypt(
        password.encode(), salt=salt.encode(), n=2**14, r=8, p=1
    ).hex()


@router.put("/api/v1/accounts", dependencies=[Depends(admin)])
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
        q(c, "DELETE FROM access_sessions WHERE username=:u", u=p.username)
        q(c, "DELETE FROM factors WHERE username=:u", u=p.username)
    return True


@router.get("/api/v1/accounts", dependencies=[Depends(admin)])
def accounts():
    with tx() as c:
        return rows(c, "SELECT username,access_role FROM accounts ORDER BY username")


@router.delete("/api/v1/accounts/{user}", dependencies=[Depends(admin)])
def revoke(user: str):
    with tx() as c:
        q(c, "DELETE FROM accounts WHERE username=:u", u=user)
        q(c, "DELETE FROM access_sessions WHERE username=:u", u=user)
        q(c, "DELETE FROM factors WHERE username=:u", u=user)
    return True


class PasswordLogin(Login):
    code: str = Field(default="", max_length=6)


def verify_factor(c, name, code, required=False):
    row = one(
        c,
        "SELECT * FROM factors WHERE username=:u" + (" FOR UPDATE" if PG else ""),
        u=name,
    )
    if not required and (not row or not row["active"]):
        return
    if not row or not code.isascii() or not code.isdigit():
        raise HTTPException(401, "Authenticator code required")
    otp = pyotp.TOTP(cipher.decrypt(row["secret"].encode()).decode())
    current = int(time.time()) // 30
    for step in (current, current - 1):
        if step > row["last_step"] and matches(code, otp.at(step * 30)):
            q(
                c,
                "UPDATE factors SET last_step=:s,active=1 WHERE username=:u",
                s=step,
                u=name,
            )
            return
    raise HTTPException(401, "Invalid or reused code")


def issue(c, username, role, channel, source):
    sid = uid()
    raw = secrets.token_urlsafe(36)
    now = time.time()
    q(
        c,
        "INSERT INTO access_sessions VALUES (:i,:d,:u,:r,:t,:e,:src,:ch)",
        i=sid,
        d=hashed(raw),
        u=username,
        r=role,
        t=now,
        e=now + (28800 if channel == "browser" else 86400),
        src=source,
        ch=channel,
    )
    if channel == "browser":
        return raw
    return dict(
        access=jwt.encode(
            dict(sub=username, sid=sid, exp=int(now) + 900), SIGN, algorithm="HS256"
        ),
        refresh=raw,
    )


def authenticate(request, p, channel):
    request.state.actor = p.username
    attempts.reserve(client_ip(request), p.username)
    with tx() as c:
        user = one(
            c,
            "SELECT * FROM accounts WHERE username=:u" + (" FOR UPDATE" if PG else ""),
            u=p.username,
        )
        candidate = digest(p.password, user["revision"] if user else "invalid")
        if not user or not matches(candidate, user["digest"]):
            raise HTTPException(401, "Invalid login")
        verify_factor(c, p.username, p.code)
        result = issue(c, p.username, user["access_role"], channel, client_ip(request))
    attempts.clear(p.username)
    return result


@router.post("/api/v1/login")
def login(request: Request, p: PasswordLogin):
    return authenticate(request, p, "api")


@router.post("/api/v1/refresh")
def rotate(p: dict[str, str]):
    with tx() as c:
        row = one(
            c,
            "DELETE FROM access_sessions WHERE digest=:d AND expires>:t AND channel='api' RETURNING username,role,source",
            d=hashed(p.get("refresh", "")),
            t=time.time(),
        )
        if not row:
            raise HTTPException(401, "Expired session")
        return issue(c, row["username"], row["role"], "api", row["source"])


def cookie(request, response, raw):
    old = request.cookies.get(COOKIE)
    if old:
        with tx() as c:
            q(
                c,
                "DELETE FROM access_sessions WHERE digest=:d AND channel='browser'",
                d=hashed(old),
            )
    response.set_cookie(
        COOKIE,
        raw,
        httponly=True,
        samesite="strict",
        secure=request.url.scheme == "https"
        or request.url.hostname not in ("127.0.0.1", "localhost", "::1"),
        max_age=28800,
    )
    return True


@router.post("/api/v1/browser/login")
def browser_login(request: Request, response: Response, p: PasswordLogin):
    return cookie(request, response, authenticate(request, p, "browser"))


@router.post("/api/v1/browser/connect")
def connect(request: Request, response: Response, p: dict[str, str]):
    attempts.reserve(client_ip(request), "@bootstrap")
    token = p.get("token", "")
    if not (matches(token, ADMIN) or matches(token, VIEW)):
        raise HTTPException(401, "Invalid workspace token")
    user = identify(token)
    request.state.actor = user["username"]
    with tx() as c:
        raw = issue(c, user["username"], user["role"], "browser", client_ip(request))
    attempts.clear("@bootstrap")
    return cookie(request, response, raw)


@router.post("/api/v1/browser/logout")
def logout(request: Request, response: Response):
    raw = request.cookies.get(COOKIE, "")
    with tx() as c:
        row = one(
            c,
            "DELETE FROM access_sessions WHERE digest=:d AND channel='browser' RETURNING username",
            d=hashed(raw),
        )
        if row:
            request.state.actor = row["username"]
    response.delete_cookie(COOKIE)
    return True


@router.get("/api/v1/security")
def dashboard(request: Request, level=Depends(auth)):
    actor = request.state.actor
    with tx() as c:
        sessions = rows(
            c,
            "SELECT id,username,issued,expires,source,channel FROM access_sessions WHERE expires>:t AND (username=:u OR :a=1) ORDER BY issued DESC LIMIT 100",
            t=time.time(),
            u=actor,
            a=int(level == "admin"),
        )
        mfa = one(c, "SELECT active FROM factors WHERE username=:u", u=actor)
        audits = (
            rows(c, "SELECT * FROM audit_log ORDER BY created DESC LIMIT 100")
            if level == "admin"
            else []
        )
        keys = (
            rows(
                c,
                "SELECT id,label,permission,expires,workflow_id FROM api_keys ORDER BY expires DESC",
            )
            if level == "admin"
            else []
        )
    return dict(
        actor=actor,
        role=level,
        current=request.state.session,
        sessions=sessions,
        mfa=bool(mfa and mfa["active"]),
        audit=audits,
        keys=keys,
    )


@router.delete("/api/v1/security/sessions/{sid}")
def revoke_session(sid: str, request: Request, level=Depends(auth)):
    with tx() as c:
        if not q(
            c,
            "DELETE FROM access_sessions WHERE id=:i AND (username=:u OR :a=1)",
            i=sid,
            u=request.state.actor,
            a=int(level == "admin"),
        ).rowcount:
            raise HTTPException(404, "Session not found")
    return True


class KeyRequest(BaseModel):
    label: str = Field(min_length=1, max_length=64)
    permission: Literal["viewer", "runner"]
    workflow_id: str | None = None
    days: int = Field(ge=1, le=90)


@router.post("/api/v1/security/keys", dependencies=[Depends(admin)])
def new_key(p: KeyRequest):
    raw = "ff_" + secrets.token_urlsafe(32)
    with tx() as c:
        if p.permission == "runner" and not one(
            c, "SELECT id FROM workflows WHERE id=:i", i=p.workflow_id
        ):
            raise HTTPException(422, "Choose a workflow for this key")
        q(
            c,
            "INSERT INTO api_keys VALUES(:i,:d,:l,:p,:e,:w)",
            w=p.workflow_id if p.permission == "runner" else None,
            i=uid(),
            d=hashed(raw),
            l=p.label,
            p=p.permission,
            e=time.time() + p.days * 86400,
        )
    return {"token": raw}


@router.delete("/api/v1/security/keys/{i}", dependencies=[Depends(admin)])
def delete_key(i: str):
    with tx() as c:
        q(c, "DELETE FROM api_keys WHERE id=:i", i=i)
    return True


@router.post("/api/v1/security/factor/{action}", dependencies=[Depends(auth)])
def factor(
    request: Request, action: Literal["enroll", "confirm", "disable"], p: dict[str, str]
):
    name = request.state.actor
    if name.startswith("@"):
        raise HTTPException(403, "Sign in with a named account")
    attempts.reserve(client_ip(request), name)
    with tx() as c:
        user = one(
            c,
            "SELECT * FROM accounts WHERE username=:u" + (" FOR UPDATE" if PG else ""),
            u=name,
        )
        if not user or not matches(
            digest(p.get("password", ""), user["revision"]), user["digest"]
        ):
            raise HTTPException(401, "Password required")
        if action == "enroll":
            if one(c, "SELECT 1 FROM factors WHERE username=:u AND active=1", u=name):
                raise HTTPException(409, "Already enabled")
            secret = pyotp.random_base32()
            q(
                c,
                "INSERT INTO factors VALUES(:u,:s,0,-1) ON CONFLICT(username) DO UPDATE SET secret=excluded.secret",
                u=name,
                s=cipher.encrypt(secret.encode()).decode(),
            )
            result = {"secret": secret}
        else:
            verify_factor(c, name, p.get("code", ""), True)
            if action == "disable":
                q(c, "DELETE FROM factors WHERE username=:u", u=name)
            q(
                c,
                "DELETE FROM access_sessions WHERE username=:u AND id<>:i",
                u=name,
                i=request.state.session,
            )
            result = {"enabled": action == "confirm"}
    attempts.clear(name)
    return result
