# Measuring workflow completion

Run `k6 run load/submit.js` against a disposable workspace. The script creates a workflow once and starts a fresh execution on each iteration. It uses three virtual users for 30 seconds by default.

For a different workload, export FLOWFORGE_TOKEN from the test environment and set the target explicitly.

```sh
k6 run -e BASE_URL=http://127.0.0.1:8000 -e USERS=5 -e DURATION=60s load/submit.js
```

An accepted request has HTTP status 202. A completed iteration also needs a successful run within 40 polls, spaced 250 ms apart. A fast submission can still leave a backlog. Compare the completed checks with the outbox and worker graphs before changing concurrency.

The HTTP duration percentile covers individual requests. Iteration duration includes the polling delay. Compare like-for-like workloads with the [recorded run](../docs/verification.md).
