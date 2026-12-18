#!/usr/bin/env bash
set -euo pipefail
umask 077
cd "$(dirname "$0")/.."
py="${INFRA_PYTHON:-$HOME/.local/share/infra-venv/bin/python}"
config="$HOME/.config/inframetrics"
if [[ -f "$config/mcp.env" ]]; then
    set -a
    source "$config/mcp.env"
    set +a
fi
case "${1:-stdio}" in
  stdio) exec "$py" apps/mcp/server.py ;;
  http) exec "$py" -m uvicorn apps.mcp.http_server:crear --factory --host 127.0.0.1 --port 8790 --no-access-log --limit-concurrency 12 ;;
  instalar)
    "$py" -m pip install -r requirements-mcp.txt
    mkdir -p "$config" "$HOME/.config/systemd/user"
    if [[ ! -e "$config/mcp.env" ]]; then
      "$py" -c 'import secrets; print("INFRAMETRICS_MCP_TOKEN="+secrets.token_urlsafe(36))' > "$config/mcp.env"
    fi
    "$py" -c 'from core.db import init_db; init_db()'
    "$py" -c 'from apps.mcp.http_server import servidor'
    cat > "$HOME/.config/systemd/user/inframetrics-mcp.service" <<EOF
[Unit]
Description=InfraMetrics MCP local
[Service]
WorkingDirectory="$PWD"
ExecStart=/bin/bash "$PWD/scripts/mcp_nan.sh" http
Restart=on-failure
RestartSec=10
NoNewPrivileges=yes
[Install]
WantedBy=default.target
EOF
    bash scripts/radar_nan.sh instalar
    systemctl --user daemon-reload
    systemctl --user enable inframetrics-mcp.service
    systemctl --user restart inframetrics-mcp.service
    bash scripts/radar_nan.sh --solo-feeds
    ;;
  *) exit 2 ;;
esac
