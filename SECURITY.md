# Security and recovery

FlowForge is designed for one trusted workspace on a developer machine. Keep the published ports on loopback. Use separate deployments for unrelated teams. Demo data should be synthetic.

## Access

- Keep FLOWFORGE_TOKEN offline after setup. It retains administrator privileges even when a named administrator enables two-step verification. To rotate it, replace it in .env, recreate the API and revoke existing @owner sessions under Security.
- Create a named account in Settings. Sign in with it and open Security to pair a TOTP app. Save the setup key in a password manager. If the device is lost, an administrator can reset the account after verifying its owner. This clears the old factor and ends the account's sessions.
- Editors can change workflows and run configured integrations. Treat them as trusted operators. Viewers can inspect operational metadata. They cannot read workflow settings, inputs, task outputs or error details.
- Use an expiring runner key for a client that starts one workflow. A viewer key grants workspace-wide operational read access. Keys appear once and are stored as digests. Revoke unused keys in Security.
- Workers can claim tasks and submit results. Protect the worker host, broker credentials and network. METRICS_TOKEN is for the Prometheus scrape endpoint. Generate distinct random tokens of at least 24 characters.

Studio uses an eight-hour HttpOnly, SameSite=Strict cookie. HTTPS sets Secure. Browser writes require the Studio header and any supplied Origin must match. Sign out to end the session on the server. API clients use a 15-minute bearer token and a single-use refresh token valid for one day. A refresh invalidates the previous pair.

Sign-in and factor changes share a five-minute window. The process limits outstanding attempts to five per subject and thirty per client address. Success clears the subject's attempts. A restart resets the counters. Use a shared limiter before running multiple API processes.

Administrators can review the latest 100 audit records and filter denied requests. Records contain the actor, route, target identifier, status and time. Treat these records and session addresses as private. Audit writes are best effort. Plan retention and monitor storage before long-running use.

## Local HTTPS

Run `docker compose -f compose.yaml -f compose.secure.yaml up -d --build` and use https://localhost:8443. The original loopback HTTP port stays available for local diagnostics. The proxy uses its own local certificate authority. Export its public certificate and verify the endpoint before trusting it in a dedicated browser profile.

```sh
docker compose -f compose.yaml -f compose.secure.yaml cp tls:/data/caddy/pki/authorities/local/root.crt ./flowforge-local.crt
curl --cacert flowforge-local.crt https://localhost:8443/api/v1/health
```

Protect the certificates volume. Never distribute its private keys.

## Backups

With the database running, create a single archive or start daily backups.

```sh
docker compose -f compose.yaml -f compose.secure.yaml run --rm backup once
docker compose -f compose.yaml -f compose.secure.yaml --profile backup up -d backup
```

Archives under backups/ contain sensitive application data. The job checks each archive's table of contents before publishing it. It keeps all copies. Set a retention policy and move encrypted copies off the host. Store the vault key from /keys/vault.key in the API container separately, along with a protected copy of .env. Losing the vault key makes saved credentials and enrolled authenticators unreadable.

Test recovery in an isolated project with an empty database, outbound integrations disabled and workers stopped. Restore the archive with pg_restore using --exit-on-error and --no-owner. Restore the matching vault key before starting the API. Clear restored sessions and API keys, check workflow versions and review pending tasks before allowing workers to resume.

## Reporting an issue

Use the repository's private vulnerability reporting option if available. Otherwise ask the maintainer for a private channel without disclosing sensitive details. Include the revision, affected component and expected behavior. Keep tokens, database dumps and personal data out of public issues.
