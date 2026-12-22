"""Small end-to-end burst, including submission and final status polling."""

import os
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

client = httpx.Client(
    trust_env=False,
    base_url=os.getenv("BASE_URL", "http://127.0.0.1:8000") + "/api/v1/",
    headers={
        "Authorization": "Bearer "
        + os.getenv("FLOWFORGE_TOKEN", "local-development-only")
    },
    timeout=30,
)
w = (
    client.post(
        "workflows",
        json={
            "name": "Burst",
            "nodes": [
                {"id": "start", "type": "trigger"},
                {"id": "done", "type": "transform", "config": {"value": "ok"}},
            ],
            "edges": [{"source": "start", "target": "done"}],
        },
    )
    .raise_for_status()
    .json()["id"]
)


def submit(i):
    return (
        client.post(f"workflows/{w}/execute", json={"input": {"index": i}})
        .raise_for_status()
        .json()["id"]
    )


start = time.monotonic()
with ThreadPoolExecutor(5) as pool:
    ids = set(pool.map(submit, range(25)))
assert len(ids) == 25
while time.monotonic() - start < 90:
    runs = client.get("runs").raise_for_status().json()
    if ids.issubset({r["id"] for r in runs if r["status"] == "succeeded"}):
        print("25 runs / 50 tasks completed in %.2fs" % (time.monotonic() - start))
        break
    time.sleep(0.25)
else:
    raise RuntimeError("Incomplete burst")
