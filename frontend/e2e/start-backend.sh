#!/usr/bin/env bash
# Starts the backend for the Playwright smoke test against a throwaway database.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${DASHER_E2E_PORT:-8090}"
DATA="$(mktemp -d)"
export DASHER_DB_PATH="$DATA/e2e.db"
export DASHER_FRONTEND_DIR="$ROOT/frontend/dist"
export DASHER_ENABLE_DOCS=false

cd "$ROOT"
# Bootstrap the first administrator so the smoke test can sign in.
"$ROOT/.venv/bin/python" - <<'PY'
import os

from backend.app.core.database import SessionLocal, init_database
from backend.app.security import create_user

init_database()
db = SessionLocal()
try:
    create_user(db, "e2e-admin", "E2ePassword123", "Administrator")
finally:
    db.close()
PY

exec "$ROOT/.venv/bin/python" -m uvicorn backend.app.main:app --host 127.0.0.1 --port "$PORT"
