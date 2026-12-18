#!/usr/bin/env bash
# Un lote por ejecución. El horario usa la hora local de la VM.
set -euo pipefail
cd "$(dirname "$0")/.."
umask 077
PY="${INFRA_PYTHON:-$HOME/.local/share/infra-venv/bin/python}"
config="$HOME/.config/inframetrics/radar.env"
if [[ -f "$config" ]]; then
  set -a
  source "$config"
  set +a
fi
args=()
if [[ -n "${NAN_API_KEY:-}" && -n "${NAN_QWEN_MODEL:-}" && -n "${NAN_BASE_URL:-}" ]]; then
  args+=(--nan)
fi
case "${1:-lote}" in
  instalar)
    test -x "$PY"
    "$PY" scripts/radar.py --estado
    mkdir -p "$HOME/.local/state/inframetrics"
    tmp=$(mktemp)
    trap 'rm -f "$tmp" "$tmp.err"' EXIT
    if ! LC_ALL=C crontab -l > "$tmp" 2>"$tmp.err"; then
      grep -q 'no crontab' "$tmp.err" || { cat "$tmp.err" >&2; exit 1; }
    fi
    sed -i '/# inframetrics-radar$/d' "$tmp"
    printf '13,43 * * * * bash "%s/scripts/radar_nan.sh" >> "$HOME/.local/state/inframetrics/radar.log" 2>&1 # inframetrics-radar\n' "$PWD" >> "$tmp"
    crontab "$tmp"
    exit 0 ;;
  lote)
    case "$(date +%H%M)" in
      0213|0313) args+=(--historico) ;;
      0513) args+=(--actualizar) ;;
    esac ;;
  *) args=("$@") ;;
esac
date -Is
exec nice -n 10 "$PY" scripts/radar.py "${args[@]}"
