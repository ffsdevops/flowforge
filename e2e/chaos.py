"""Run recovery tests on a disposable, uniquely named Compose project."""

import os
import secrets
import subprocess
import time
from pathlib import Path

import httpx

root = Path(__file__).resolve().parents[1]
project = "flowforge-test-" + secrets.token_hex(6)
token = secrets.token_hex(32)
env = {
    **os.environ,
    "FLOWFORGE_TOKEN": token,
    "WORKER_TOKEN": secrets.token_hex(32),
    "METRICS_TOKEN": secrets.token_hex(32),
    "BROKER_PASSWORD": secrets.token_hex(20),
    "POSTGRES_PASSWORD": secrets.token_hex(20),
    "FLOWFORGE_PORT": "18137",
}


def compose(*args):
    subprocess.run(
        [
            "docker",
            "compose",
            "--file",
            str(root / "compose.yaml"),
            "--project-name",
            project,
            *args,
        ],
        env=env,
        check=True,
    )


c = httpx.Client(
    base_url="http://127.0.0.1:18137/api/v1/",
    headers={"Authorization": "Bearer " + token},
    trust_env=False,
)


def wait(r, status):
    for _ in range(240):
        t = c.get("runs/" + r).raise_for_status().json()["tasks"][0]
        if t["status"] == status:
            return t["attempt"]
        time.sleep(0.25)
    raise TimeoutError(status)


try:
    compose("up", "--build", "--wait", "-d")
    for _ in range(60):
        try:
            if c.get("overview").raise_for_status().json()["workers"]:
                break
        except httpx.TransportError:
            pass
        time.sleep(1)
    else:
        raise TimeoutError("Worker unavailable")
    i = (
        c.post(
            "workflows",
            json={
                "name": "Recovery",
                "nodes": [
                    {
                        "id": "pause",
                        "type": "delay",
                        "config": {"seconds": 3},
                        "timeout_seconds": 5,
                    }
                ],
            },
        )
        .raise_for_status()
        .json()["id"]
    )

    def execute():
        return (
            c.post("workflows/" + i + "/execute", json={})
            .raise_for_status()
            .json()["id"]
        )

    compose("stop", "broker")
    r = execute()
    assert c.get("overview").json()["pending"] >= 1
    compose("start", "broker")
    assert wait(r, "succeeded") == 1
    r = execute()
    assert wait(r, "running") == 1
    compose("kill", "worker")
    compose("start", "worker")
    assert wait(r, "succeeded") == 2
    print("Broker and worker recovery passed")
finally:
    compose("down", "--volumes")
