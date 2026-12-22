"""Generate local secrets without overwriting an existing installation."""

import os
from pathlib import Path
from secrets import token_hex

root = Path(__file__).resolve().parent
config = (root / ".env.example").read_text()
for placeholder in (
    "local-development-only",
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
    print("Existing .env preserved.")
else:
    print("Created .env. Use FLOWFORGE_TOKEN in Studio settings.")
