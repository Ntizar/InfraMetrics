#!/usr/bin/env bash
# Descarga y extrae BC3 en lotes, purgando blobs tras extraer. Reanudable: cada lote es idempotente.
set -u
cd "$(dirname "$0")/.."
PY="$HOME/.local/share/infra-venv/bin/python"
LOG="${1:-$HOME/.hermes/cache/scratch/im/bulk_bc3.log}"
for i in $(seq 1 200); do
  PEND=$("$PY" - <<'IN'
import sys; sys.path.insert(0,'.')
from core.db import connect
con=connect()
print(con.execute("SELECT COUNT(*) FROM documents WHERE status IN ('descubierto','error') AND doc_type='presupuesto_bc3'").fetchone()[0])
IN
)
  echo "[$(date -u +%H:%M:%S)] lote $i pendientes=$PEND" >> "$LOG"
  if [ "$PEND" = "0" ]; then break; fi
  timeout 600 "$PY" scripts/run_pipeline.py --download-limit 12 --doc-types presupuesto_bc3 --purge --limit-extract 60 >> "$LOG" 2>&1
done
echo "[$(date -u +%H:%M:%S)] FIN" >> "$LOG"
