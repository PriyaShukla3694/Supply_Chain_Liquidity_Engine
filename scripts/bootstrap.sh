#!/usr/bin/env bash
set -euo pipefail

export PYTHONPATH="${PYTHONPATH:-.}"

echo "[1/6] Running Alembic migrations..."
alembic upgrade head

echo "[2/6] Loading seed data (idempotent)..."
python scripts/load_seed_data.py

echo "[3/6] Computing buyer risk scores..."
python scripts/compute_buyer_scores.py

echo "[4/6] Ingesting policy documents..."
python scripts/ingest_policies.py

echo "[5/6] Computing 30-day cash flow forecast..."
python scripts/compute_forecast.py

echo "[6/6] Ensuring initial admin user exists..."
python scripts/create_admin.py

echo "=== Database Row Count Summary ==="
python - <<'PY'
from sqlalchemy import text
from app.db.session import SessionLocal

tables = [
    "users",
    "invoices",
    "buyers",
    "risk_scores",
    "documents",
    "document_chunks",
    "forecasts",
]
db = SessionLocal()
try:
    for tbl in tables:
        cnt = db.execute(text(f"SELECT COUNT(*) FROM {tbl}")).scalar_one()
        print(f"  {tbl:<18} {cnt}")
finally:
    db.close()
PY
