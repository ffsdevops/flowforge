# Contributing

Start from main and use a short branch name that describes the change. Include a regression test for behavior changes. Keep commits focused and explain user-visible changes in English.

Follow the setup in the [README](README.md). Run `make test` after installing the dependencies. Rebuild the checked-in browser assets with `cd studio && npm run build` when changing Studio. Run browser checks against a disposable workspace as described in [verification](docs/verification.md).

Add a numbered Alembic revision for schema changes. Test an empty database and an upgrade with existing workflows. Describe any required configuration changes, migration risks and recovery steps in the pull request.

CI checks Python coverage, Ruff, Bandit, Go, the Windows build and the browser flow. CodeQL runs on pull requests. The Security workflow also runs Gitleaks, gosec and Trivy on its weekly schedule or on demand. Coverage XML is available as a CI artifact. Codecov upload on main requires CODECOV_ENABLED set to true and a CODECOV_TOKEN repository secret.

Use generated test credentials. Follow [the reporting instructions](SECURITY.md) for sensitive findings.
