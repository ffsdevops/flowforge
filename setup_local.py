"""Generate local secrets without overwriting an existing installation."""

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
    with path.open("x") as f:
        path.chmod(0o600)
        f.write(config)
except FileExistsError:
    print("Existing .env preserved.")
else:
    print("Created .env. Use FLOWFORGE_TOKEN in Studio settings.")
