# Connecting a workflow

Save the workflow first. Under Settings choose the workflow, a provider and an alias. Enter the credential as a JSON object. Set the step's credential field to that alias. The vault encrypts the object with Fernet and restricts retrieval to that provider and workflow. An editor of the workflow can exercise those permissions. Templates keep alias names and ordinary configuration. Never paste passwords into step configuration, input or HTTP URLs.

| Provider | Credential fields | Operation |
| --- | --- | --- |
| github | repo, token | Read the first five issues from owner/repository |
| gitlab | project, token | Read the first five issues |
| jira | tenant, issue, email, token | Fetch summary and status from Jira Cloud |
| drive | file, token | Fetch Google Drive file metadata |
| s3 | access_key, secret_key, region, bucket, key | Read one JSON object up to 64 KiB |
| postgres | dsn, query | Bind input id to one %s placeholder, read up to 25 rows |
| mysql | host, username, password, database, query | Same input convention, TLS connection |
| mongodb | uri, database, collection | Look up a string _id from input id |
| telegram | token, chat | Send the configured text |
| email | host, sender, recipient, username, password | SMTP over TLS on port 465, configured subject and text |
| openai, claude | model, token | Submit the configured prompt |
| ollama | model | Submit the configured prompt to OLLAMA_URL |
| webhook | secret | Verify signed submissions |

Use read-only database accounts. Queries and destinations are controlled by the administrator. Remote services may require OAuth or app-specific passwords. Gmail and Outlook have no built-in OAuth flow. Discord and Slack use DISCORD_WEBHOOK_URL and SLACK_WEBHOOK_URL from the worker environment. The HTTP step accepts GET or POST to explicitly allowed HTTPS hosts in HTTP_ALLOWED_HOSTS. Redirects are disabled. The host allowlist does not prevent DNS rebinding.

CSV and XML read an input string by key. Excel takes a two-dimensional array under the configured key and returns an XLSX file encoded as base64. JSON decodes an earlier string or HTTP body by source node ID. Connect the upstream node with an edge. Step previews simulate external actions without delivering them.

For local draft generation, set OLLAMA_URL to http://host.docker.internal:11434 on Docker Desktop and install the model selected by OLLAMA_MODEL. Drafts are validated and opened for review. Explain failure sends step identifiers, errors and attempts to the configured endpoint. Without Ollama, it returns a local diagnostic.

## Signed triggers

POST the following body to /hooks/{workflow_id}/{alias}. Sign the exact bytes that will be sent. The server accepts a five-minute clock difference and deduplicates identical signed requests.

```python
import hashlib, hmac, os, time
import httpx

body = b'{"input":{"approved":true}}'
stamp = str(int(time.time()))
signature = hmac.new(os.environ["HOOK_SECRET"].encode(), stamp.encode() + b"." + body, hashlib.sha256).hexdigest()
response = httpx.post(os.environ["HOOK_URL"], content=body, headers={
    "X-Flow-Timestamp": stamp,
    "X-Flow-Signature": signature,
    "Content-Type": "application/json",
})
response.raise_for_status()
```

For ordinary API clients use the URL copied from Workflows with a bearer token, the same JSON envelope and a unique Idempotency-Key header per logical submission. This is a FlowForge signature scheme. Provider-specific webhook formats require an adapter.

## Extending the registry

Add a function in api/providers.py and register it at import time. The SDK is an in-process Python registry for trusted code. Return JSON-serializable data under 100 KB. Set timeouts below the worker's ten-second internal HTTP limit. The registry rejects duplicate names.

```python
@connector("ticket_link")
def ticket_link(secret, config, payload):
    number = int(payload["id"])
    return {"link": secret["base_url"].rstrip("/") + "/" + str(number)}
```

Add the provider name to studio/workspace.tsx, rebuild Studio, and add tests for invalid input, denied access and timeout handling. A new provider requires a credential unless explicitly registered as a local operation in the dispatch route.
