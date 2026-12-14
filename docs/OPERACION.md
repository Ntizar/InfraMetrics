# Manual operativo — InfraMetrics

Cómo levantar, operar, recuperar y automatizar InfraMetrics. Pensado para que otra persona (o agente)
pueda mantenerlo sin contexto previo.

## 1. Dónde vive todo

| Cosa | Ruta |
|---|---|
| Código | `/home/nan/Projects/InfraMetrics` (repo `Ntizar/InfraMetrics`, rama `main`) |
| Venv | `/home/nan/.local/share/infra-venv` (Python 3.12) |
| Base de datos | `/home/nan/data/inframetrics/inframetrics.db` (SQLite WAL) |
| Blobs | `/home/nan/data/inframetrics/blobs/` (dedupe SHA-256, purgados tras extraer) |
| Logs de lotes | `/home/nan/.hermes/cache/scratch/im/bulk_detalle.log`, `bulk_bc3.log`, `api.log` |
| Config | `config/inframetrics.json` |
| Assets Aurora | `apps/web/vendor/` (copiados de `~/Projects/Aurora/`) |

## 2. Arrancar / parar

```bash
# API + web (127.0.0.1:8788)
bash ~/Projects/InfraMetrics/scripts/serve.sh
# comprobar
curl -s http://127.0.0.1:8788/api/v1/health
# parar
kill $(ss -ltnp | grep ':8788 ' | grep -o 'pid=[0-9]*' | cut -d= -f2)
```

## 3. Ingesta y pipeline

```bash
PY=~/.local/share/infra-venv/bin/python
cd ~/Projects/InfraMetrics
# a) nuevo feed vigente (ATOM)
curl -sL -A "Mozilla/5.0 ... Chrome/125" -o /tmp/atom.xml \
  https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom
$PY scripts/ingest_placsp.py /tmp/atom.xml --only-construction && rm /tmp/atom.xml
# b) mes histórico (ZIP; ~180 MB; borrar tras ingerir)
$PY scripts/ingest_placsp.py /ruta/licitacionesPerfilesContratanteCompleto3_YYYYMM.zip --only-construction
# c) lotes BC3 (fichas + descargas + extracción + normalización + estadística)
bash scripts/bulk_detalle.sh
```

`run_pipeline.py` acepta: `--detalle-limit N`, `--download-limit N`, `--doc-types a,b`, `--purge`,
`--skip-download`, `--skip-stats`, `--limit-extract N`, `--contract <id>`.

### Candado contra ejecuciones simultáneas
Los lotes no deben correr dos veces a la vez (ambos escriben). Antes de lanzar:
```bash
pgrep -af "run_pipeline.py|bulk_" | head
```
Si hace falta, usar `flock -n /tmp/inframetrics.lock -c '...'`.

## 4. Copia de seguridad y restauración

```bash
mkdir -p ~/backups/inframetrics
sqlite3 ~/data/inframetrics/inframetrics.db ".backup '/home/nan/backups/inframetrics/inframetrics-$(date +%F).db'"
gzip -f /home/nan/backups/inframetrics/inframetrics-$(date +%F).db
# restaurar
gunzip -c copia.db.gz > ~/data/inframetrics/inframetrics.db
```
(Si no hay `sqlite3` CLI, usar `python -c "import sqlite3; s=sqlite3.connect('origen'); d=sqlite3.connect('destino'); s.backup(d)"`.)

## 5. Recuperación si desaparece la VM

1. Clonar el repo: `git clone https://github.com/Ntizar/InfraMetrics.git`.
2. Crear venv con Python 3.12 e instalar: `fastapi uvicorn python-multipart requests beautifulsoup4
   httpx libarchive-c pymupdf openpyxl` (ver `scripts/_install_deps.py`).
3. Restaurar la BD desde la última copia en `~/backups/inframetrics/` (o re-ingerir: los datos son
   reconstruibles desde PLACSP; el histórico documental llevará tiempo).
4. `bash scripts/serve.sh` y comprobar `/api/v1/health`.
5. Instalar cron (§6) y relanzar los lotes.

## 6. Automatización (cron)

Instalar en el crontab del usuario `nan` (horas valle, secuencial):

```cron
# InfraMetrics — feed vigente cada día a las 04:10
10 4 * * * cd /home/nan/Projects/InfraMetrics && curl -sL -A "Mozilla/5.0 Chrome/125" -o /tmp/im_atom.xml https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom && /home/nan/.local/share/infra-venv/bin/python scripts/ingest_placsp.py /tmp/im_atom.xml --only-construction >> /home/nan/.hermes/cache/scratch/im/cron.log 2>&1; rm -f /tmp/im_atom.xml
# InfraMetrics — lote BC3 diario 04:40-07:00 (20 fichas + descargas)
40 4 * * * cd /home/nan/Projects/InfraMetrics && timeout 8000 /home/nan/.local/share/infra-venv/bin/python scripts/run_pipeline.py --detalle-limit 150 --download-limit 40 --doc-types presupuesto_bc3,proyecto,mediciones,cuadro_precios --purge --limit-extract 80 >> /home/nan/.hermes/cache/scratch/im/cron.log 2>&1
# Backup diario 03:30
30 3 * * * sqlite3 /home/nan/data/inframetrics/inframetrics.db ".backup '/home/nan/backups/inframetrics/inframetrics-$(date +\%F).db'" && find /home/nan/backups/inframetrics -name '*.db' -mtime +14 -delete
```

Usar **intérpretes absolutos** en cron. No lanzar el lote cron mientras el lote manual esté vivo
(añadir `flock -n /tmp/inframetrics.lock` delante si se quiere garantizar exclusión).

## 7. MCP en Hermes

Config MCP (stdio) apuntando al venv:

```json
{
  "mcpServers": {
    "inframetrics": {
      "command": "/home/nan/.local/share/infra-venv/bin/python",
      "args": ["/home/nan/Projects/InfraMetrics/apps/mcp/server.py"],
      "env": {"INFRAMETRICS_DB": "/home/nan/data/inframetrics/inframetrics.db"}
    }
  }
}
```

Prueba sin agente:
```bash
printf '%s\n' '{"jsonrpc":"2.0","id":1,"method":"initialize","params":{}}' '{"jsonrpc":"2.0","id":2,"method":"tools/list"}' | $PY apps/mcp/server.py
```

## 8. Datos a GitHub y página pública

**Qué es:** el dataset se exporta a ficheros versionables y la web se sirve estática. La BD
(`~/data/inframetrics/inframetrics.db`) y los blobs pasan a ser temporales: lo que sobrevive a la
VM es el repo.

```bash
# 1. exportar (desde el repo, con el venv)
~/.local/share/infra-venv/bin/python scripts/export_publico.py
#    -> public/visor.json  (dataset compacto del visor)
#    -> public/README.md
~/.local/share/infra-venv/bin/python scripts/export_csv.py
#    -> datos/*.csv  (12 tablas, 717.892 filas; el dataset completo sin JOINs; los >45 MB en partes _pNN)

# 2. versionar
git add -A public/ && git commit -m "Datos: snapshot" && git push

# 3. publicar la página de Conduit (nueva versión)
~/.local/share/infra-venv/bin/python - <<'PY'
import sys
sys.path.insert(0, '/home/nan/.hermes/installs/eb669fbe6d861342/environments/ef9774f5f44c44a79097a50989da421e/workspace')
sys.path.insert(0, '/home/nan/.hermes/plugins')
import conduit_push.page_tool as page_tool
# la página de Conduit es un redirect mínimo a GitHub Pages (el visor vive en gh-pages)
url = 'https://ntizar.github.io/InfraMetrics/'
html = f'<!doctype html><meta http-equiv="refresh" content="0;url={url}"><a href="{url}">InfraMetrics →</a>'
print(page_tool.handle('conduit_page_publish', {
    'title': 'InfraMetrics · precios reales de obra',
    'description': 'Visor de precios reales de obra (PLACSP, BC3): busca conceptos y construye estadísticas.',
    'html': html,
    'note': 'Snapshot automático',
    'page_id': 'inframetrics-precios-reales-de-obra-7e4b6e',
}, session_id=None)[:300])
PY
```

Automático: `~/.hermes/scripts/inframetrics-export.sh` (domingo 06:00, `no_agent`) hace los tres
pasos. El cron se crea desde Hermes (`cronjob_manage create`, script `inframetrics-export.sh`,
`no_agent=true`, `deliver=local`, workdir del repo); si el guard de ciclo de vida no lo escanea,
se lanza a mano con `bash ~/.hermes/scripts/inframetrics-export.sh`.

La página vive en dos sitios:

- **GitHub Pages**: <https://ntizar.github.io/InfraMetrics/> (rama `gh-pages`, repo público desde
  el 14-dic-2026; Pages en repo privado requiere plan Pro). La rama `gh-pages` se regenera con:

  ```bash
  git clone -q ~/Projects/InfraMetrics /tmp/im-pages && cd /tmp/im-pages
  git checkout -q --orphan gh-pages && git rm -rqf .
  cp ~/Projects/InfraMetrics/public/{index.html,visor.css,visor.js,visor.json,README.md} .
  git add -A && git commit -m 'Pages: snapshot' && git push -f origin gh-pages
  ```

- **Conduit Pages**: `inframetrics-precios-reales-de-obra-7e4b6e` (se ve en Conduit → Pages y en
  el chat con `::page{id="…"}`). Es un redirect mínimo a GitHub Pages: el visor estático con
  `fetch('visor.json')` solo funciona servido por HTTP, no incrustado en Conduit.

 Diagnóstico rápido

```bash
# ¿La API responde? ¿Qué hay en la BD?
curl -s http://127.0.0.1:8788/api/v1/health
# ¿Por qué falla una descarga?
sqlite3 ~/data/inframetrics/inframetrics.db "select id,status,error from documents where status='error' order by id desc limit 10"
# ¿Cuántos documentos pendientes por tipo?
sqlite3 ~/data/inframetrics/inframetrics.db "select doc_type,status,count(*) from documents group by 1,2 order by 3 desc limit 20"
# ¿Disco?
df -h /
# ¿Lotes vivos?
pgrep -af "run_pipeline|bulk_detalle"
```

## 9. Problemas frecuentes

| Síntoma | Causa | Solución |
|---|---|---|
| API no arranca: `database is locked` | DDL de `init_db` con lote escribiendo | Ya mitigado (fast-path). Si persiste, arrancar API con la BD libre o comprobar `meta`. |
| Descargas devuelven HTML 245 B «Request Rejected» o 42 B `Error 500 NPE` | enlaces `docAccCmpnt` del ATOM | Usar `placsp_detalle` (ficha). No insistir agresivamente; mantener delay. |
| Extract 0 filas en un BC3 | capítulos sin `#` (Presto) o variantes | Ya corregido (capítulos estructurales + resolución de sufijos). Si aparece otro exportador, revisar `parsers/bc3.py`. |
| Disco >90 % | blobs y ZIPs | `--purge` en cada lote; borrar ZIP tras ingesta; vigilar `du -m ~/data/inframetrics`. |
| `bulk_detalle.sh` no avanza | ficha devuelve error HTTP o timeout | Mirar última línea del log y `ingestion_errors`. El bucle continúa; si todo falla, parar y revisar. |
