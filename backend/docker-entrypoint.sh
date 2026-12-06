#!/bin/sh
set -e
echo "[entrypoint] Aplicando migracoes..."
alembic upgrade head
echo "[entrypoint] Bootstrap (admin + seeds idempotentes)..."
if [ -f /data/Clientes.xlsx ]; then
  python -m app.cli bootstrap --clients /data/Clientes.xlsx
else
  python -m app.cli bootstrap
fi
echo "[entrypoint] Iniciando API..."
exec uvicorn app.main:app --host 0.0.0.0 --port 8000 --proxy-headers --forwarded-allow-ips="*" --workers 1
