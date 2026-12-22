"""Trusted connector registry. Only administrators can provision destinations."""

import json
import os
import re
import smtplib
import ssl
from email.message import EmailMessage
from urllib.parse import quote

import httpx

registry = {}


def connector(name):
    def register(fn):
        if name in registry:
            raise ValueError("Duplicate connector")
        registry[name] = fn
        return fn

    return register


def fetch(url, headers):
    with httpx.stream("GET", url, headers=headers, timeout=6, trust_env=False) as r:
        r.raise_for_status()
        buf = bytearray()
        for chunk in r.iter_bytes(8192):
            buf.extend(chunk)
            if len(buf) > 65536:
                raise ValueError("Response too large")
        return json.loads(buf)


@connector("github")
def github(secret, config, payload):
    repo = secret["repo"]
    if not re.fullmatch(r"[\w.-]+/[\w.-]+", repo):
        raise ValueError()
    return fetch(
        "https://api.github.com/repos/" + repo + "/issues?per_page=5",
        {"Authorization": "Bearer " + secret["token"]},
    )


@connector("gitlab")
def gitlab(secret, config, payload):
    return fetch(
        "https://gitlab.com/api/v4/projects/"
        + quote(secret["project"], safe="")
        + "/issues?per_page=5",
        {"PRIVATE-TOKEN": secret["token"]},
    )


@connector("jira")
def jira(secret, config, payload):
    tenant = secret["tenant"]
    if not re.fullmatch("[a-z0-9-]+", tenant):
        raise ValueError()
    import base64

    header = base64.b64encode(
        (secret["email"] + ":" + secret["token"]).encode()
    ).decode()
    return fetch(
        "https://"
        + tenant
        + ".atlassian.net/rest/api/3/issue/"
        + quote(secret["issue"], safe="")
        + "?fields=summary,status",
        {"Authorization": "Basic " + header},
    )


@connector("drive")
def drive(secret, config, payload):
    return fetch(
        "https://www.googleapis.com/drive/v3/files/"
        + quote(secret["file"], safe="")
        + "?fields=id,name,size,modifiedTime",
        {"Authorization": "Bearer " + secret["token"]},
    )


@connector("telegram")
def telegram(secret, config, payload):
    r = httpx.post(
        "https://api.telegram.org/bot" + secret["token"] + "/sendMessage",
        json={"chat_id": secret["chat"], "text": config["text"]},
        timeout=6,
        trust_env=False,
    )
    r.raise_for_status()
    return "delivered"


@connector("email")
def mail(secret, config, payload):
    msg = EmailMessage()
    msg["From"] = secret["sender"]
    msg["To"] = secret["recipient"]
    msg["Subject"] = config["subject"]
    msg.set_content(config["text"])
    with smtplib.SMTP_SSL(
        secret["host"], 465, timeout=6, context=ssl.create_default_context()
    ) as server:
        server.login(secret["username"], secret["password"])
        server.send_message(msg)
    return "sent"


@connector("s3")
def s3(secret, config, payload):
    import boto3
    from botocore.config import Config

    client = boto3.client(
        "s3",
        aws_access_key_id=secret["access_key"],
        aws_secret_access_key=secret["secret_key"],
        region_name=secret["region"],
        config=Config(connect_timeout=3, read_timeout=4, retries={"max_attempts": 0}),
    )
    obj = client.get_object(
        Bucket=secret["bucket"], Key=secret["key"], Range="bytes=0-65536"
    )
    data = obj["Body"].read()
    if len(data) > 65536:
        raise ValueError()
    return json.loads(data)


@connector("postgres")
def lookup(secret, config, payload):
    import psycopg

    with psycopg.connect(
        secret["dsn"],
        connect_timeout=3,
        options="-c default_transaction_read_only=on -c statement_timeout=3000",
    ) as db:
        return json.loads(
            json.dumps(
                db.execute(secret["query"], (payload["id"],)).fetchmany(25), default=str
            )
        )


@connector("xml")
def xml(secret, config, payload):
    from defusedxml.ElementTree import fromstring

    raw = payload[config["key"]]
    if len(raw) > 65536:
        raise ValueError()
    root = fromstring(raw)
    return [{"tag": n.tag, "text": n.text} for n in list(root)[:100]]


@connector("excel")
def excel(secret, config, payload):
    import base64
    import io

    from openpyxl import Workbook

    rows = payload[config["key"]]
    if not isinstance(rows, list) or len(rows) > 100:
        raise ValueError()
    book = Workbook()
    sheet = book.active
    for row in rows:
        if not isinstance(row, list) or len(row) > 20:
            raise ValueError()
        sheet.append(
            [
                "'" + str(v) if str(v).startswith(("=", "+", "-", "@")) else v
                for v in row
            ]
        )
    output = io.BytesIO()
    book.save(output)
    if len(output.getvalue()) > 65536:
        raise ValueError()
    return {"xlsx_base64": base64.b64encode(output.getvalue()).decode()}


@connector("openai")
@connector("claude")
@connector("ollama")
def ai(secret, config, payload):
    provider = secret["provider"]
    prompt = config["prompt"]
    if provider == "ollama":
        return (
            httpx.post(
                os.environ["OLLAMA_URL"].rstrip("/") + "/api/generate",
                json={"model": secret["model"], "prompt": prompt, "stream": False},
                timeout=7,
                trust_env=False,
            )
            .raise_for_status()
            .json()["response"]
        )
    data = {
        "model": secret["model"],
        "messages": [{"role": "user", "content": prompt}],
        "max_tokens": 300,
    }
    if provider == "openai":
        return (
            httpx.post(
                "https://api.openai.com/v1/chat/completions",
                headers={"Authorization": "Bearer " + secret["token"]},
                json=data,
                timeout=7,
                trust_env=False,
            )
            .raise_for_status()
            .json()["choices"][0]["message"]["content"]
        )
    return (
        httpx.post(
            "https://api.anthropic.com/v1/messages",
            headers={"x-api-key": secret["token"], "anthropic-version": "2023-06-01"},
            json=data,
            timeout=7,
            trust_env=False,
        )
        .raise_for_status()
        .json()["content"][0]["text"]
    )


@connector("mysql")
def mysql(secret, config, payload):
    import pymysql

    with pymysql.connect(
        host=secret["host"],
        user=secret["username"],
        password=secret["password"],
        database=secret["database"],
        connect_timeout=3,
        read_timeout=4,
        ssl=ssl.create_default_context(),
    ) as db:
        with db.cursor() as cur:
            cur.execute("START TRANSACTION READ ONLY")
            cur.execute(secret["query"], (str(payload["id"]),))
            return json.loads(json.dumps(cur.fetchmany(25), default=str))


@connector("mongodb")
def mongo(secret, config, payload):
    from pymongo import MongoClient

    with MongoClient(secret["uri"], timeoutMS=5000) as db:
        return json.loads(
            json.dumps(
                db[secret["database"]][secret["collection"]].find_one(
                    {"_id": str(payload["id"])}
                ),
                default=str,
            )
        )
