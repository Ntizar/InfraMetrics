# public/ — visor estático de InfraMetrics

Generado el 2026-12-14 22:08:41 UTC por `scripts/export_publico.py` (llama a `scripts/export_visor.py`).

- `index.html`: shell del visor (sin datos incrustados; carga `visor.css`, `visor.js` y `visor.json`).
- `visor.css` / `visor.js`: estilos y lógica del visor (búsqueda, ficha, comparador, constructor de
  estadísticas y gráficos, todo en el navegador).
- `visor.json`: dataset compacto — catálogos (familias, unidades, provincias, años, categorías) y una
  fila por observación: `[itemIdx, precio, provIdx, añoIdx, catIdx, contratoIdx]`. Incluye 300
  fragmentos de evidencia y los contratos con observaciones.
- `README.md`: este fichero.

Para regenerar:

```bash
cd ~/Projects/InfraMetrics && python scripts/export_publico.py
```

Publicación: rama `gh-pages` (GitHub Pages) — la copia la hace `~/.hermes/scripts/inframetrics-export.sh`.
El dataset tabular completo (12 CSV) está en `datos/` y `visor.json` es la versión compacta de `observaciones.csv`.
