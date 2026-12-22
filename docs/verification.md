# Verification — 17 December 2026

The test host ran Linux x64. PostgreSQL 15.18, RabbitMQ 3.10.8, one FastAPI process and one Go worker with four slots ran directly on loopback. Compose targets PostgreSQL 16 and RabbitMQ 4.

| Check | Result |
| --- | --- |
| Python | 18 tests passed, one dependency deprecation warning |
| Go | 4 tests passed with race detection, go vet passed |
| Studio | TypeScript check and esbuild bundle passed |
| Chromium | Template sharing, approval, retries, step preview, event log, analytics and account access passed |
| Idempotency | Ten concurrent requests using one key returned the same run ID |
| Worker interruption | A replacement worker completed the interrupted step on attempt two |
| Broker outage | A submission persisted while RabbitMQ was stopped and completed on the first attempt after restart |
| Short burst | 25 two-step workflows completed in 1.04 s on the final browser test run |

## Load sample

The [k6 script](../load/submit.js) submits a one-step workflow and polls every 250 ms. Three virtual users completed 340 iterations in 30 seconds. All 680 checks passed. None of the 683 HTTP requests failed. HTTP p95 was 14.06 ms. The full iteration p95, including polling, was 275.15 ms. [Raw summary](k6-run.txt)

These measurements cover the local workload only. They do not predict maximum throughput, third-party API latency or performance over a long period.

## Repeating the checks

Use a fresh disposable checkout. The scripts insert workflows and executions. Set UPDATE_SCREENSHOTS=1 only when refreshing the README images. Run the Python and Go tests from the README first.

```sh
python setup_local.py
export FLOWFORGE_TOKEN="$(sed -n 's/^FLOWFORGE_TOKEN=//p' .env)"
docker compose up -d --wait --build
python -m playwright install chromium
python e2e/browser.py
python e2e/smoke.py
python e2e/benchmark.py
k6 run load/submit.js
python e2e/chaos.py
```

The Compose recovery script uses its own project and port 18137. It stops that project's broker, interrupts its worker and removes its disposable volumes at the end. The observed recovery results came from interrupting native processes. The Docker equivalent still needs a Docker host.

## Limits of the original run

Compose configuration passed validation with Compose v2.39.4. The Windows launcher cross-compiled for amd64. Native Windows startup, container builds, hosted Actions, Grafana, Prometheus, OTLP delivery and live provider accounts have not been verified. No messages were sent to external accounts.
