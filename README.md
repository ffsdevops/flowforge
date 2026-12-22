# FlowForge

FlowForge runs small automation workflows across a pool of Go workers. The browser editor stores each revision in PostgreSQL. You can change a workflow while a run is waiting for approval and the pending run will still use the revision it started with.

![Purchase review in the workflow editor](docs/builder.png)

## Run locally

You need Docker with Compose v2. The browser bundle is checked in, so starting the application does not require Node, Python or Go on the host.

**Windows** — Extract the archive into a fresh directory, start Docker Desktop in Linux container mode or Rancher Desktop with **dockerd (moby)** selected and double-click **Start-FlowForge.bat**. The Windows package also includes an unsigned x64 launcher built from [launcher/main.go](launcher/main.go). Both create a local .env on first use and add missing service tokens to an existing file.

**Linux and macOS** — From a fresh checkout, generate a local configuration and start the services.

```sh
python3 setup_local.py
docker compose up -d --build --scale worker=2
```

Open [Studio](http://127.0.0.1:8000), choose **Settings**, then paste the value of FLOWFORGE_TOKEN from .env into **Workspace access** and click **Connect**. The token grants administrator access. Create a named account in Settings, sign in and open **Security** to set up an authenticator app. The placeholders in .env.example cannot start the API. Keep the ports bound to localhost.

### Upgrading an existing workspace

Back up PostgreSQL, .env and the vault key first. Keep the same project directory and Compose project name so Docker reuses the volumes. Run the updated Windows batch file or repeat the Linux commands above. Setup appends WORKER_TOKEN and METRICS_TOKEN if missing. Replace any short or shared service tokens with distinct random values of at least 24 characters. The first API start migrates the database and invalidates old sessions. Sign in again.

See [Security and recovery](SECURITY.md) for access levels, local HTTPS, scheduled backups and recovery steps.

### If the browser does not open

The first build continues after Docker reports that it has pulled the images. Compose still has to install the Python packages and compile the Go worker. An empty container list during this stage is normal.

On Windows, double-click [FlowForge-Diagnostics.bat](FlowForge-Diagnostics.bat) in the project folder. It checks the Docker engine, lists the containers and opens Studio when the API is ready. If the API is unavailable, the window stays open so you can read the logs.

After the build, check [API health](http://127.0.0.1:8000/api/v1/health). If it returns `{"status":"ok"}`, open Studio manually. Otherwise, run these commands from the directory containing compose.yaml.

```sh
docker compose ps -a
docker compose logs --tail 30 api db broker worker
```

If no containers were created, run `docker compose --progress plain up --build --scale worker=2` to see the failing build step. This command stays in the foreground. Leave the terminal open while using Studio.

## Try a purchase review

1. On Overview, open **Human approval**. The two outgoing edges of the review step represent approval and rejection.
2. Select **Save & run**. In Executions, choose **Approve**. The accepted branch finishes and the other branch is marked skipped.
3. In **Chaos lab**, choose **Recover on retry**. The probe fails on its first attempt. Open **Event log** to see it return to the queue.
4. Save a copy with **Share template**. Library also holds revision history and cron schedules. Opening an earlier revision lets you save it as a new version.

![Local run history](docs/overview.png)

## What happens if a worker disappears?

A worker acknowledges its RabbitMQ message once it owns a timed lease in PostgreSQL. If it disappears before posting the result, the scheduler releases the task when the lease expires. A late result from the old worker is rejected. This also means an external operation may happen twice. A payment API, for example, needs to honour the idempotency key before it is safe to retry.

[Repository guide](docs/files.md) · [Delivery and locking](docs/architecture.md) · [Connectors and webhooks](docs/connectors.md) · [Test results](docs/verification.md) · [Local API schema](http://127.0.0.1:8000/docs)

## Working on the code

Use Python 3.12 in a virtual environment, Go 1.23 or later and Node 22. Run these commands from the repository root.

```sh
python -m pip install -r api/requirements.txt pytest playwright
python -m pytest -q
(cd worker && go test -race ./... && go vet ./...)
(cd studio && npm ci && npm test && npm run build)
```

For fast local development, leave AMQP_URL and DATABASE_URL unset. Generate .env with setup_local.py and export the generated settings in each terminal (in Bash, `set -a && source .env && set +a` for a trusted generated file). Run `python -m uvicorn api.main:app --no-access-log` and `go run .` in worker/ in a second terminal. The API uses SQLite and direct claims. The services read process environment variables. Compose loads .env for container runs.

Use `docker compose stop` or **Stop-FlowForge.bat** to stop the core services. To inspect a startup failure run `docker compose logs --tail 80 api worker broker`. Back up both the database and vault key before changing volumes. The key lives in the vault_data volume, or .keys in direct mode.

## Deployment boundaries

Each deployment serves one trusted workspace. Separate projects need different Compose project names, host ports, secrets and volumes. Editors can run configured integrations and viewers can read execution metadata. The application does not provide a public sign-up service or isolation between customers within one instance. Keep real patient data and production credentials out of portfolio demos.

Optional monitoring starts with `docker compose -f compose.yaml -f compose.monitoring.yaml up -d`. Grafana is on port 3000 with user admin and GRAFANA_PASSWORD from .env. Prometheus is on 9090. Set OTEL_EXPORTER_OTLP_ENDPOINT to a reachable OTLP/HTTP collector to export API traces. Use the same Compose files when stopping monitoring.
