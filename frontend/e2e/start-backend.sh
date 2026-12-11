#!/usr/bin/env bash
# Starts the backend for the Playwright smoke test against a throwaway database.
set -euo pipefail

ROOT="$(cd "$(dirname "$0")/../.." && pwd)"
PORT="${DASHER_E2E_PORT:-8090}"
DATA="$(mktemp -d)"
export DASHER_DB_PATH="$DATA/e2e.db"
export DASHER_FRONTEND_DIR="$ROOT/frontend/dist"
export DASHER_ENABLE_DOCS=false

# Prefer an explicit interpreter, then the project venv, then the system python.
if [ -n "${DASHER_PYTHON:-}" ]; then
  PYTHON="$DASHER_PYTHON"
elif [ -x "$ROOT/.venv/bin/python" ]; then
  PYTHON="$ROOT/.venv/bin/python"
elif command -v python3 >/dev/null 2>&1; then
  PYTHON="$(command -v python3)"
else
  echo "error: no python interpreter found (set DASHER_PYTHON)" >&2
  exit 127
fi

cd "$ROOT"
# Bootstrap the first administrator so the smoke test can sign in.
"$PYTHON" - <<'PY'
from backend.app.core.database import SessionLocal, init_database
from backend.app.security import create_user

init_database()
db = SessionLocal()
try:
    create_user(db, "e2e-admin", "E2ePassword123", "Administrator")
finally:
    db.close()
PY

exec "$PYTHON" -m uvicorn backend.app.main:app --host 127.0.0.1 --port "$PORT"
