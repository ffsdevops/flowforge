import os
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

c = httpx.Client(
    base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000") + "/api/v1/",
    headers={
        "Authorization": "Bearer "
        + os.getenv("FLOWFORGE_TOKEN", "local-development-only")
    },
    trust_env=False,
)
i = (
    c.post(
        "workflows",
        json={
            "name": "XML intake",
            "nodes": [{"id": "parse", "type": "xml", "config": {"key": "xml"}}],
        },
    )
    .raise_for_status()
    .json()["id"]
)


def submit(_):
    return (
        c.post(
            "workflows/" + i + "/execute",
            headers={"Idempotency-Key": "smoke"},
            json={"input": {"xml": "<root><order>21</order></root>"}},
        )
        .raise_for_status()
        .json()["id"]
    )


with ThreadPoolExecutor(5) as pool:
    ids = set(pool.map(submit, range(10)))
assert len(ids) == 1
for _ in range(60):
    run = c.get("runs/" + next(iter(ids))).raise_for_status().json()
    if run["status"] == "succeeded":
        break
    time.sleep(0.2)
assert run["tasks"][0]["output"] == [{"tag": "order", "text": "21"}], run
print("Concurrent submissions and provider invocation passed")
