#!/usr/bin/env python3
"""Exporta el snapshot del visor estático a `public/`.

La web (index.html + visor.css + visor.js) es código versionado y no se toca aquí.
Este script regenera el dataset que consume el visor:

  public/visor.json   observaciones compactas + catálogos (items, provincias, años, contratos)
  public/README.md    qué es cada fichero y cómo se regenera

Delega en `scripts/export_visor.py`.

Uso:  python scripts/export_publico.py [--out public]
"""
from __future__ import annotations

import argparse
import json
import subprocess
import sys
import time
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]


README = """# public/ — visor estático de InfraMetrics

Generado el {fecha} por `scripts/export_publico.py` (llama a `scripts/export_visor.py`).

- `index.html`: shell del visor (sin datos incrustados; carga `visor.css`, `visor.js` y `visor.json`).
- `visor.css` / `visor.js`: estilos y lógica del visor (búsqueda, ficha, comparador, constructor de
  estadísticas y gráficos, todo en el navegador).
- `visor.json`: dataset compacto — catálogos (familias, unidades, provincias, años, categorías) y una
  fila por observación: `[itemIdx, precio, provIdx, añoIdx, catIdx, contratoIdx]`. Incluye 300
  fragmentos de evidencia y los contratos con observaciones.
- `composiciones.json`: composición típica de cada concepto (desglose BC3 ~D: materiales, mano de
  obra, maquinaria, con precio básico, rendimiento y aporte) por índice de concepto; el visor la
  pide solo al abrir una ficha.
- `personal.json`: precio de la hora de personal (mano de obra de los BC3): escalafón de categorías
  (aprendiz → peón → ayudante → oficial → capataz → técnico → ingeniero), por gremio y por título del
  BC3, con mediana, P25–P75, mín–máx, n y nº de documentos; lo carga el visor al entrar en `#/personal`.
- `README.md`: este fichero.

Para regenerar:

```bash
cd ~/Projects/InfraMetrics && python scripts/export_publico.py
```

Publicación: rama `gh-pages` (GitHub Pages) — la copia la hace `~/.hermes/scripts/inframetrics-export.sh`.
El dataset tabular completo (12 CSV) está en `datos/` y `visor.json` es la versión compacta de `observaciones.csv`.
"""


def main() -> int:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--out", default=str(ROOT / "public"))
    a = ap.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=True)

    r = subprocess.run(
        [sys.executable, str(ROOT / "scripts" / "export_visor.py"), "--out", str(out / "visor.json")],
        capture_output=True, text=True)
    sys.stdout.write(r.stdout)
    sys.stderr.write(r.stderr)
    if r.returncode != 0:
        return r.returncode

    fecha = time.strftime("%Y-%m-%d %H:%M:%S UTC", time.gmtime())
    (out / "README.md").write_text(README.format(fecha=fecha), encoding="utf-8")
    size = (out / "visor.json").stat().st_size
    print(json.dumps({"visor_json_bytes": size, "visor_json_mb": round(size / 1048576, 2)}, ensure_ascii=False))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
