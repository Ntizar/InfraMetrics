#!/usr/bin/env bash
# Arranca la API + web de InfraMetrics en 127.0.0.1:8788 contra la BD de producto.
cd "$(dirname "$0")/.."
export INFRAMETRICS_DB="${INFRAMETRICS_DB:-$HOME/data/inframetrics/inframetrics.db}"
export INFRAMETRICS_API_PORT="${INFRAMETRICS_API_PORT:-8788}"
exec "$HOME/.local/share/infra-venv/bin/python" -m uvicorn apps.api.main:app \
  --host 127.0.0.1 --port "$INFRAMETRICS_API_PORT" --log-level info
