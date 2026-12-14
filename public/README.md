# public/ — visor estático de InfraMetrics

Generado el 2026-12-14 22:46:46 UTC por `scripts/export_publico.py` (llama a `scripts/export_visor.py`).

- `index.html`: shell del visor (sin datos incrustados; carga `visor.css`, `visor.js` y `visor.json`).
- `visor.css` / `visor.js`: estilos y lógica del visor (búsqueda, ficha, comparador, constructor de
  estadísticas y gráficos, todo en el navegador).
- `visor.json`: dataset compacto — catálogos (familias, unidades, provincias, años, categorías) y una
  fila por observación: `[itemIdx, precio, provIdx, añoIdx, catIdx, contratoIdx]`. Incluye 300
  fragmentos de evidencia y los contratos con observaciones.
- `composiciones.json`: composición típica de cada concepto (desglose BC3 ~D: materiales, mano de
  obra, maquinaria, con precio básico, rendimiento y aporte) por índice de concepto; el visor la
  pide solo al abrir una ficha.
- `README.md`: este fichero.

Para regenerar:

```bash
cd ~/Projects/InfraMetrics && python scripts/export_publico.py
```

Publicación: rama `gh-pages` (GitHub Pages) — la copia la hace `~/.hermes/scripts/inframetrics-export.sh`.
El dataset tabular completo (12 CSV) está en `datos/` y `visor.json` es la versión compacta de `observaciones.csv`.
