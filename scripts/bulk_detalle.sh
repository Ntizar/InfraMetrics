#!/usr/bin/env bash
# Lotes grandes: lee fichas de detalle (priorizando adjudicadas y de mayor presupuesto),
# descarga presupuestos BC3/mediciones/cuadros de precios, extrae, normaliza y purga blobs.
# Reanudable e idempotente; cada lote es una ejecución de scripts/run_pipeline.py.
set -u
cd "$(dirname "$0")/.."
PY="$HOME/.local/share/infra-venv/bin/python"
LOG="${1:-$HOME/.hermes/cache/scratch/im/bulk_detalle.log}"
for i in $(seq 1 400); do
  PEND=$("$PY" - <<'IN'
import sys; sys.path.insert(0,'.')
from core.db import connect
con=connect()
print(con.execute("""SELECT COUNT(*) FROM contracts c WHERE c.is_construction=1 AND c.url IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM documents d WHERE d.contract_id=c.id AND d.source_key='placsp_detalle')""").fetchone()[0])
IN
)
  echo "[$(date -u +%H:%M:%S)] lote $i fichas_pendientes=$PEND" >> "$LOG"
  if [ "$PEND" = "0" ]; then break; fi
  timeout 900 "$PY" scripts/run_pipeline.py --detalle-limit 20 --download-limit 30 \
    --doc-types presupuesto_bc3,proyecto,mediciones,cuadro_precios --purge --limit-extract 80 \
    >> "$LOG" 2>&1
  echo "[$(date -u +%H:%M:%S)] fin lote $i libre_disco=$(df -m / | awk 'NR==2{print $4}')MB db=$(du -sm "$HOME/data/inframetrics" 2>/dev/null | awk 'NR==1{print $1}')MB" >> "$LOG"
done
echo "[$(date -u +%H:%M:%S)] FIN" >> "$LOG"
