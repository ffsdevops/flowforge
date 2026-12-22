"""Generate local secrets without overwriting an existing installation."""

import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parent
config = (root / ".env.example").read_text()
for placeholder in (
    "local-development-only",
    "local-worker",
    "local-metrics",
    "local-demo-password",
    "local-broker",
    "local-monitor",
):
    config = config.replace(placeholder, token_hex(24))
path = root / ".env"
try:
    flags = os.O_WRONLY | os.O_CREAT | os.O_EXCL
    with os.fdopen(os.open(path, flags, 0o600), "w") as f:
        f.write(config)
except FileExistsError:
    existing = {line.partition("=")[0].strip() for line in path.read_text().splitlines()}
    missing = [key for key in ("WORKER_TOKEN", "METRICS_TOKEN") if key not in existing]
    if missing:
        with path.open("a") as f:
            for key in missing:
                f.write(f"\n{key}={token_hex(24)}\n")
    print("Existing settings preserved. Added missing service credentials if needed.")
else:
    print("Created .env. Use FLOWFORGE_TOKEN in Studio settings.")
