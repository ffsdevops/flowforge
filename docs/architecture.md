# Execution model

The API owns the state machine. RabbitMQ carries a run ID and node ID. A message contains neither the workflow input nor a provider credential.

```mermaid
flowchart TD
  Studio --> API
  API --> PostgreSQL
  PostgreSQL --> Publisher
  Publisher --> RabbitMQ
  RabbitMQ --> Worker
  Worker -->|Claim and submit result| API
  Scheduler --> PostgreSQL
```

## Starting and claiming work

A submission stores its input and a snapshot of the current definition. A scoped transaction lock serializes submissions sharing an idempotency key. A second request with a different input and the same key returns HTTP 409.

The transaction that marks a task ready also adds a row to the outbox. The publisher removes it after RabbitMQ confirms delivery. A crash between those operations can cause a duplicate. PostgreSQL serializes state changes per run. A targeted claim waits for that run and checks readiness again. In direct mode a worker can skip locked runs. SQLite uses an immediate write transaction.

The Go worker acknowledges the broker message after acquiring a lease. Pure transforms and HTTP calls run in Go. For registered providers the worker submits its lease to the internal dispatch endpoint, which looks up a workflow-scoped credential and calls the provider on the API host. This keeps those credentials out of the queue. An API timeout may leave a provider request in flight.

## Failures and approvals

The scheduler checks expired leases every second. Failed attempts use exponential backoff with jitter. Exhausted tasks appear in flow.dead. Manual retry reopens failed and skipped tasks while keeping successful outputs. Cancellation prevents later result commits but cannot reverse an external operation. HTTP requests include a stable run and node key. Three consecutive network or server failures open a per-process host circuit for twenty seconds.

Approval steps wait without occupying a worker. Approval and rejection produce boolean outputs, so the same edge logic handles automatic decisions. Interval and cron schedules are independent and can overlap. Missed intervals coalesce on restart. Cron uses an IANA zone.

## Operations

Run one API process per deployment. Scaling the scheduler and publisher requires coordinating ownership. Workers send heartbeats every five seconds. The console marks one offline after sixteen seconds and refreshes over WebSocket every two seconds. Statistics cover the latest 100 runs. Analytics flags durations above three times the median when there are five or more completed samples.

Alembic runs inside the startup transaction. Revision 001 adopts existing tables. Revision 002 adds access records and removes legacy refresh sessions. DELETE /api/v1/history?days=30 is an administrator action that removes at most 500 old terminal runs and their task, event and idempotency records per call. Export records first if they must be retained. No scheduled deletion is enabled.

Administrator-created accounts use scrypt, access tokens expire after fifteen minutes and refresh tokens rotate on use. Resetting an account revokes its sessions. The static bootstrap token is independent of accounts. Login throttling runs in the API process. The optional Compose proxy terminates local TLS. See [Security](../SECURITY.md) for session lifetimes and recovery. Use a separate deployment per trust boundary.
