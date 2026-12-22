import os
import secrets
import tempfile

sandbox = tempfile.TemporaryDirectory()
os.environ.update(
    DATABASE_URL=f"sqlite:///{sandbox.name}/tests.db",
    KEY_DIR=sandbox.name,
    FLOWFORGE_TOKEN=secrets.token_urlsafe(32),
    WORKER_TOKEN=secrets.token_urlsafe(32),
    METRICS_TOKEN=secrets.token_urlsafe(32),
    VIEWER_TOKEN=secrets.token_urlsafe(32),
)
os.environ.pop("AMQP_URL", None)
