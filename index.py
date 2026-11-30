"""Vercel entrypoint. The only writable place on Vercel is /tmp, so the demo ledger lives there."""
import os

os.environ.setdefault("DB_PATH", "/tmp/bolkhata.db")

from app.main import app  # noqa: E402,F401
