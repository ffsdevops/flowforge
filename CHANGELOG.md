# Changelog

## Unreleased — 1.4.0

- Studio now exchanges a workspace token or account login for a revocable browser session. Sign in again after upgrading.
- Security lists active sessions and supports authenticator apps. Administrators can review recent activity and issue time-limited keys for monitoring or starting a single workflow.
- Workers and Prometheus use independent credentials. Run the updated launcher or setup_local.py before rebuilding.
- Alembic adopts existing workspace tables. The API, workflow engine, storage and account logic now live in separate modules.
- Optional Compose services provide local HTTPS and PostgreSQL backups. Pull requests exercise sign-in, workflow execution, backups and HTTPS.
