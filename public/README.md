# public/ — snapshot estático

Generado el 2026-12-14 18:16:39 UTC por `scripts/export_publico.py`.

- `index.html`: web estática autocontenida (datos incrustados, sin API ni dependencias).
- `datos.json`: el dataset en JSON (resumen, conceptos, familias, proyectos, cobertura, calidad, metodología).

Para regenerar:
```bash
cd ~/Projects/InfraMetrics && python scripts/export_publico.py
```

Publicación: rama `gh-pages` (GitHub Pages) o cualquier hosting estático.
En la VM solo hacen falta temporales: el script no necesita blobs ni documentos descargados.
