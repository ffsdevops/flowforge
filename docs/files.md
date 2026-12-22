# Repository guide

For a first read, follow a task from the API through the worker and back to the event log. The source links below are grouped by responsibility.

## Getting started

| File | Purpose |
| --- | --- |
| [README.md](../README.md) | Installation, first run and deployment boundaries. |
| [.env.example](../.env.example) | Configuration template with disposable test defaults. |
| [SECURITY.md](../SECURITY.md) | Access and recovery guide. |
| [compose.secure.yaml](../compose.secure.yaml) | Optional local HTTPS and backups. |
| [ops/Caddyfile](../ops/Caddyfile) | Routes localhost HTTPS to the API. |
| [ops/backup.sh](../ops/backup.sh) | Creates and checks PostgreSQL archives. |
| [setup_local.py](../setup_local.py) | Creates a local configuration without replacing an existing one. |
| [Start-FlowForge.bat](../Start-FlowForge.bat) | Builds the stack on Windows and opens Studio when the API responds. |
| [FlowForge-Diagnostics.bat](../FlowForge-Diagnostics.bat) | Checks Docker and API health, then opens Studio or shows recent logs. |
| [Stop-FlowForge.bat](../Stop-FlowForge.bat) | Stops the application and optional monitoring services. |
| [launcher/main.go](../launcher/main.go) | Source for the Windows launcher and its startup checks. |
| [Makefile](../Makefile) | Shortcuts for tests, service status, logs and monitoring. |
| [compose.yaml](../compose.yaml) | Defines PostgreSQL, RabbitMQ, the API and worker services. |
| [compose.monitoring.yaml](../compose.monitoring.yaml) | Adds Prometheus and Grafana to the core stack. |

## Engine and API

| File | Purpose |
| --- | --- |
| [api/engine.py](../api/engine.py) | Validates graphs and reconciles task states. |
| [api/database.py](../api/database.py) | Owns database transactions, locks and migrations. |
| [api/security.py](../api/security.py) | Manages account access, sessions, API keys, throttling and audit records. |
| [api/migrations/env.py](../api/migrations/env.py) | Runs Alembic on the application connection. |
| [api/migrations/versions/001_baseline.py](../api/migrations/versions/001_baseline.py) | Adopts existing workflow tables. |
| [api/migrations/versions/002_access.py](../api/migrations/versions/002_access.py) | Adds session, key, factor and audit tables. |
| [api/main.py](../api/main.py) | Schedules work and handles API requests. |
| [api/providers.py](../api/providers.py) | Registers integrations that use credentials on the API host. |
| [api/migration.sql](../api/migration.sql) | Adds account, vault, schedule and catalog tables and query indexes. |
| [api/requirements.txt](../api/requirements.txt) | Python packages needed by the API. |
| [api/Dockerfile](../api/Dockerfile) | Builds the non-root Python service image. |
| [worker/main.go](../worker/main.go) | Claims tasks, executes steps and submits results using a lease. |
| [worker/broker.go](../worker/broker.go) | Consumes RabbitMQ deliveries and reports worker heartbeats. |
| [worker/connectors.go](../worker/connectors.go) | Handles outbound requests, circuit breaking, chat notifications and CSV input. |
| [worker/go.mod](../worker/go.mod) | Defines the worker module and AMQP client dependency. |
| [worker/go.sum](../worker/go.sum) | Checksums for the Go module dependencies. |
| [worker/Dockerfile](../worker/Dockerfile) | Compiles the Go worker and installs it in the runtime image. |

## Browser editor

| File | Purpose |
| --- | --- |
| [studio/studio.tsx](../studio/studio.tsx) | Navigation, workflow editing, execution controls and event filters. |
| [studio/security.tsx](../studio/security.tsx) | Session controls, authenticator setup, API keys and audit history. |
| [studio/workspace.tsx](../studio/workspace.tsx) | Account management, credential forms, shared templates and analytics. |
| [studio/theme.css](../studio/theme.css) | Layout, typography and visual states for the editor and dashboard. |
| [studio/package.json](../studio/package.json) | Frontend dependencies, type checking and build commands. |
| [studio/package-lock.json](../studio/package-lock.json) | Exact dependency versions used by npm ci. |
| [api/static/index.html](../api/static/index.html) | Loads the compiled Studio application. |
| [api/static/studio.js](../api/static/studio.js) | Generated browser bundle. Edit the TypeScript sources to change it. |
| [api/static/studio.css](../api/static/studio.css) | Generated styles for Studio and React Flow. |
| [api/static/classic.html](../api/static/classic.html) | Earlier JSON-based workflow console. |

## Tests and operational checks

| File | Purpose |
| --- | --- |
| [tests/conftest.py](../tests/conftest.py) | Isolates database and credentials during tests. |
| [tests/test_security.py](../tests/test_security.py) | Covers permissions, revocation, redaction and upgrades. |
| [tests/test_engine.py](../tests/test_engine.py) | API regression tests for scheduling, permissions, concurrency and recovery. |
| [worker/main_test.go](../worker/main_test.go) | Unit tests for task execution and outgoing HTTP requests. |
| [e2e/browser.py](../e2e/browser.py) | Exercises the browser UI and captures the README screenshots. |
| [e2e/benchmark.py](../e2e/benchmark.py) | Measures a burst of 25 two-step workflow runs. |
| [e2e/smoke.py](../e2e/smoke.py) | Checks concurrent duplicate submissions and XML processing. |
| [e2e/chaos.py](../e2e/chaos.py) | Tests broker and worker interruptions in a disposable Compose project. |
| [load/README.md](../load/README.md) | How to run the load sample and interpret polling latency. |
| [load/submit.js](../load/submit.js) | k6 workload for submission and completion checks. |
| [monitoring/prometheus.yml](../monitoring/prometheus.yml) | Scrape target, interval and bearer token file. |
| [monitoring/panels/flow.json](../monitoring/panels/flow.json) | Grafana charts for tasks, workers and pending messages. |
| [monitoring/provisioning/datasources/local.yml](../monitoring/provisioning/datasources/local.yml) | Connects Grafana to the local Prometheus service. |
| [monitoring/provisioning/dashboards/local.yml](../monitoring/provisioning/dashboards/local.yml) | Loads dashboard definitions from the mounted directory. |

## Examples and reference

| File | Purpose |
| --- | --- |
| [examples/README.md](../examples/README.md) | Input examples and expected routing outcomes. |
| [examples/order-approval.json](../examples/order-approval.json) | Importable workflow that routes an order by approval status. |
| [docs/architecture.md](../docs/architecture.md) | Delivery guarantees, database locking and recovery decisions. |
| [docs/connectors.md](../docs/connectors.md) | Provider configuration, signed triggers and extension examples. |
| [docs/verification.md](../docs/verification.md) | Test environment, measured results and outstanding checks. |
| [docs/k6-run.txt](../docs/k6-run.txt) | Original k6 summary from the documented load sample. |
| [docs/builder.png](../docs/builder.png) | Purchase review graph shown in the README. |
| [docs/overview.png](../docs/overview.png) | Execution dashboard screenshot shown in the README. |
| [docs/files.md](../docs/files.md) | This guide to the repository. |

## Repository maintenance

| File | Purpose |
| --- | --- |
| [CONTRIBUTING.md](../CONTRIBUTING.md) | Local checks and pull request guidance. |
| [CHANGELOG.md](../CHANGELOG.md) | Upgrade notes and release history. |
| [.github/dependabot.yml](../.github/dependabot.yml) | Monthly dependency update schedule. |
| [.github/workflows/security.yml](../.github/workflows/security.yml) | CodeQL and scheduled security checks. |
| [.github/workflows/ci.yml](../.github/workflows/ci.yml) | Runs Python, Go, launcher and browser checks on pushes and pull requests. |
| [.github/workflows/recovery.yml](../.github/workflows/recovery.yml) | Runs the isolated recovery test on demand. |
| [.github/workflows/release.yml](../.github/workflows/release.yml) | Packages the Windows executable and source tree on version tags. |
| [.gitattributes](../.gitattributes) | Line-ending rules and generated-file markers. |
| [.gitignore](../.gitignore) | Excludes local credentials, caches, data files and build output. |
| [.dockerignore](../.dockerignore) | Excludes private and generated files from root build contexts. |
| [api/.dockerignore](../api/.dockerignore) | Excludes local secrets and caches from the API build context. |
