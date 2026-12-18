# PROGRESS.md — InfraMetrics

> Estado vivo. Cualquier agente que retome el proyecto empieza por aquí.
## 2026-12-18 (tarde) · Radar y MCP desplegados en la VM

- `radar_nan.sh --actualizar` real sobre la base de producto: 6 documentos (1.508 partidas
  normalizadas, run_id 136), 16 fichas, Madrid 742 expedientes y 25 con partidas (antes 20).
  Visor regenerado en `~/data/inframetrics/visor/` (`generado` 16:04:35Z, 175.796 obs;
  `madrid.json` 3.000 filas de 14 documentos) y servido por la API en `127.0.0.1:8788/visor/`.
  Partida comprobada contra el BC3 original (`7d06e01…bc3`, SHA-256 OK, `~C|U00S010|u|…|19.56|120525`).
- `--solo-feeds --paginas 1`: 643 294+496 entradas (238+421 expedientes nuevos), agregadas 218,
  menores 155+486; 0 errores. El MCP HTTP (127.0.0.1:8790/mcp, Bearer en
  `~/.config/inframetrics/mcp.env`) responde 401 sin token, `initialize`, 27 herramientas y
  `get_sync_status` con los tres canales.
- El contenedor no admite `crontab` (`Permission denied`) ni systemd de usuario (`No medium found`):
  `mcp_nan.sh instalar` y `radar_nan.sh instalar` se cortan en ese paso. Se usa el planificador
  de Hermes: job `inframetrics-radar` (perfil tauro, no_agent, deliver local, `13,43 * * * *`)
  → `~/.hermes/profiles/tauro/scripts/inframetrics-radar.sh` (misma lógica que `lote`, flags por
  hora y log en `~/.local/state/inframetrics/radar.log`). El MCP HTTP corre como proceso
  persistente lanzado a mano (`bash scripts/mcp_nan.sh http`); la unit de systemd queda escrita
  pero sin bus que la cargue. Pendiente: pausar los antiguos `inframetrics-feed` (04:15) e
  `inframetrics-lote` (04:30) del cron del perfil por defecto, que se solapan con el radar, y
  configurar Qwen4 en `~/.config/inframetrics/radar.env` si se quiere revisión con IA.
- Índice `idx_evidence_obs ON price_evidence(observation_id)` (en `001_init.sql` y en
  `radar.ESQUEMA` para bases ya inicializadas): el JOIN de `scripts/madrid.py` pasa de ~19 min
  a 0,7 s con el mismo resultado. `python -m unittest discover -s tests` → 21 tests OK.
- Disco: 2,05 GiB libres al cierre (el radar se planta por debajo de 2 GiB). La copia diaria de
  SQLite ocupa ~150 MB y la retención actual son 14 días: revisar antes de que llene el disco.

## 2026-12-18 · MCP y sindicación

27 herramientas probadas con SQLite. Cliente MCP oficial verificado por stdio y Streamable HTTP
local con token. 24 pruebas. Dos pasadas en base aislada sumaron 2.649 registros de canal,
297 de Madrid. Perfiles 1.290, agregados 718, menores 641. Cabeceras de perfiles del 14 de
diciembre y de los otros dos canales del 18. El último expediente agregado leído tenía fecha
del 9 de diciembre. Cobertura parcial. Sin despliegue en NaN. Ver [operación MCP](docs/MCP.md).

## 2026-12-18 · Radar y presupuesto

Prueba real aislada de sindicación 643. 56 expedientes de obra, 547 enlaces ATOM,
16 fichas, seis descargas, cinco BC3, 403 partidas E normalizadas, 128 estimaciones D.
Madrid aportó cuatro expedientes y tres BC3 con 227 partidas. Dos carecen de unidad,
por lo que se ofrecen 225 en la selección. El sexto archivo (.men) queda sin extractor.
Verificada la exportación local y el presupuesto en Chromium móvil. Qwen probado
con respuestas simuladas. Sin acceso a la VM para activar cron o comprobar producción.
Operación y límites en [RADAR](docs/RADAR.md).

> Actualización anterior: **2026-12-14** (noche, 2.º lote: 128.635 observaciones / 149 expedientes,
+subtipo por objeto, tabla de observaciones y enlace al original en cada dato).

## 1. Qué existe y funciona HOY

### Base de datos de producto
`/home/nan/data/inframetrics/inframetrics.db` (SQLite WAL; esquema `database/schemas/001_init.sql`).

| Métrica | Valor verificado |
|---|---|
| Expedientes ingeridos (solo obra) | 8.737 (de 60.554 del ZIP 202611 + ATOM vigente) |
| Expedientes con adjudicación | 4.026 |
| Documentos referenciados | 87.395 (subiendo; la mayoría enlaces del ATOM descartados, ver §4) |
| Documentos descargados y verificados (`status=ok`) | 252 al cierre de esta nota (subiendo por lotes) |
| Fichas de detalle leídas | 159 · 5.132 documentos de ficha (lotes con `scripts/bulk_bc3_scrape.py --workers 3`) |
| Partidas extraídas (`raw_items`) | 94.034 |
| Observaciones de precio | 128.635 (E=94.034 de proyecto; D=34.601 reconstruidas por baja global) |
| Conceptos normalizados (`items`) | 35.965 (9.079 con `subtipo`; 74.849 obs en cajones más finos. Los `varios`, uno por descripción) |
| Expedientes con observaciones | 149 con E · 98 con D |
| Filas de estadística | 133.405 · filas de evidencia 94.034 · `price_statistics` nacional E con n≥3: 4.579 |

Comprobación rápida:
```bash
sqlite3 ~/data/inframetrics/inframetrics.db "select evidence_category, count(*) from price_observations group by 1"
```

### Lo que se ejecutó y probó de verdad (2026-12-14)
- Ingesta PLACSP (ATOM + ZIP mensual): 60.554 entradas, ~11.672 obras; filtro `--only-construction`
  aplicado tras `parse_entry` (el filtro previo sobre `Element` no funcionaba).
- Parser BC3 (FIEBDC-3) con capítulos `#`, capítulos estructurales sin `#` (Presto) y resolución de
  referencias `CAP.01` → `CAP.01#`. Probado con: doc de alumbrado LA_MOTILLA (102 conceptos, 4 capítulos,
  22 hojas), ZIP «Madrid2026» (4 BC3; el mayor 17.427 partidas / 38.152 hojas / 4.322 capítulos), y el
  fixture sintético de tests.
- Descarga de BC3 desde enlaces `GetDocumentByIdServlet` de la ficha de detalle → extracción →
  normalización → reconstrucción → estadística.
- API REST (FastAPI) sirviendo en `127.0.0.1:8788`: `/api/v1/health`, `/items`, `/items/{id}`,
  `/prices/statistics`, `/prices/history`, `/prices/geography`, `/projects`, `/contracts/{id}`,
  `/sources`, `/coverage`, `/quality`, `/evidence/{id}`, `/budgets/analyze` (multipart BC3 y JSON).
- MCP `apps/mcp/server.py`: `initialize` → `tools/list` (19) → `tools/call` (`search_items`,
  `get_price_evidence`, `get_data_coverage`, `analyze_budget`) OK contra la BD real.
- Web Aurora v11 (8 páginas) servida por la API y verificada en Chromium headless con contenido real:
  index (KPIs), buscar, concepto (ficha con estadísticas/histórico/geo), proyectos, proyecto, auditor,
  calidad, metodología, api.
- Auditor con BC3 real subido por multipart: `n_partidas=3, n_comparables=2` (Excavación m3:
  mediana 21,29 €; Hormigón HA-30 bombeado: 587,96 € con confianza media; tubería DN300 sin comparable).
- Suite `python -m unittest discover -s tests` → **14 tests OK**.
- Cron Hermes instalado (no_agent, deliver local): `inframetrics-backup` 03:50 UTC,
  `inframetrics-feed` 04:15, `inframetrics-lote` 04:30 (scripts en `~/.hermes/scripts/`).
  Copia de seguridad probada: `~/backups/inframetrics/inframetrics-2026-12-14.db.gz` (61 MB).
- Taxonomía: los conceptos «varios» ya no se agrupan todos en un único cajón: cada descripción es
  su propio concepto de baja confianza; nuevas familias `seguridad_salud`, `medio_ambiente`,
  `mano_de_obra`; `scripts/renormalize_all.py` reconstruye normalización, D y estadística desde
  `raw_items` (18 s). `varios` bajó del 29 % al 28 % de las observaciones (queda trabajo).

### Cómo levantarlo
```bash
bash ~/Projects/InfraMetrics/scripts/serve.sh          # 127.0.0.1:8788 (API + web)
bash ~/Projects/InfraMetrics/scripts/bulk_detalle.sh   # lotes de fichas + BC3 (background)
bash ~/Projects/InfraMetrics/scripts/bulk_bc3.sh       # lotes solo de documentos ya descubiertos
```

### Visor estático (2026-12-14, tarde)

- **`public/index.html` + `visor.css` + `visor.js` + `visor.json`**: visor sin dependencias que
  calcula en el navegador sobre las 128.635 observaciones. Secciones: Resumen · Buscar (texto con
  puntuación por prefijo/contiene y filtros de familia, unidad, n mínimo, evidencia y
  específico/genérico, con orden por cualquier métrica) · Ficha (boxplot, histograma, mediana por
  año y por provincia, **tabla de observaciones con su precio, ordenable y paginada (100+200)**,
  evidencia, CSV filtrado) · Comparar (hasta 5 conceptos, métricas
  lado a lado, boxplots con la misma escala) · **Agrupar** (constructor: dimensión = familia /
  provincia / año / unidad / concepto / evidencia × métrica = n, mediana, media, P25, P75, P90, mín,
  máx, IQR; filtros; barras + tabla + CSV) · Explorar · Expedientes (149, ordenables, con enlace a la
  ficha PLACSP) · **Presupuesto** (cesta de conceptos con cantidades: importe, total y banda
  P25–P75, CSV) · Metodología.
- **Trazabilidad en la UI (2026-12-14 noche)**: cada observación lleva `docIdx` (documento original);
  la ficha pinta enlaces «documento original ↗» y «ficha del expediente ↗» en la tabla de
  observaciones y en las evidencias; el CSV filtrado añade `url_expediente`, `documento`,
  `url_documento`; `observaciones.csv` añade `contract_url`, `document_url`, `document_title`.
  Verificado con curl: las URLs GetDocumentByIdServlet y docAccCmpnt devuelven 200.
- `scripts/export_visor.py` genera `public/visor.json` (≈12,4 MB): catálogos indizados + una fila por
  observación `[itemIdx, precio, provIdx, añoIdx, catIdx, contratoIdx, docIdx]`, catálogo
  `documentos` (título, url, formato), 300 evidencias con contrato/documento/página, contratos con url;
  cada item lleva `desc` (descripción más frecuente del BC3, 170 chars) y `ndesc`.
- `scripts/export_publico.py` ahora solo regenera `visor.json` + `public/README.md` (no toca la web).
  El cron `inframetrics-export.sh` copia los 5 ficheros a `gh-pages` y deja la página de Conduit como
  redirect a GitHub Pages.
- **Corrección de taxonomía** (`taxonomy/normalizer.py`): los keywords casaban por subcadena y
  `'ha '` (hormigón armado) entraba en «cincha de atado», «hecha a», etc., metiendo muebles y
  canchas en `hormigones-ud` (mediana 11 € con máx. 529.234 €). Ahora: frontera de palabra + plural
  s/es, `HA/HM` solo con dígitos (`HA-25`), `B500/B400` con sufijo (`B500SD`), y la familia se decide
  por los primeros 170 caracteres. 21 % de las partidas cambian de familia; test nuevo
  `test_keyword_frontera` (15 tests OK).
- **Subtipo por objeto (`subtipo`, 2026-12-14 noche)**: cuando un concepto no tiene atributo
  discriminante (`DISCRIMINANTES`: resistencia, dn_mm, pn, sdr, tipo, diametro_mm, formato, mezcla,
  espesor_cm, tipo_riego, elemento), `taxonomy/normalizer.py::extract_subtype()` toma el primer
  sustantivo con contenido de la descripción (saltando verbos y palabras vacías) y lo mete en el
  código y en el nombre: `carpinterias-puerta-ud` (409 obs), `valvulas-valvula-ud` (730),
  `instalaciones_electricas-alumbrado-luminaria-ud` (924), `drenaje-sumidero-rejilla-ud` (452). Efecto:
  9.079 items y 74.849 obs (58 %) salen del cajón genérico; `price_statistics` nacional E con n≥3 pasa
  de 1.441 a **4.579**. El visor ya no pinta el aviso de «genérico» en esos items (el atributo
  `subtipo` cuenta como discriminante). Limitación conocida: `jardineria-plantacion-ud` (2.755 obs,
  especies por nombre latino) sigue sin partir; siguiente paso, clasificar por especie/tipo.
- **Lote de datos (`scripts/bulk_bc3_scrape.py`)**: lee fichas de detalle de expedientes que en el
  ATOM anuncian BC3 (1.699 candidatos), con hilos (`--workers 3`), descarga/extrae en lotes y deriva
  al final (`--derivar`). Tasa observada: ~5 de 6 fichas con BC3; en dos pasadas (30 y 30 fichas) se añadieron 48 expedientes con
  observaciones (101 → 149) y 18.106 partidas nuevas. Ojo: `--descargas`/`--extraer` por ronda se queda
  corto si se acumulan BC3 descubiertos; el loop hace rondas de 30 fichas. `observaciones.csv` pesa
  77 MB (<100 MB, tope de GitHub): se quitó `contract_title` (está en `expedientes.csv` por `contract_id`)
  para no rebasarlo.

### Landing nueva y buscador simple (15-dic-2026)

- **Nueva portada (`#/inicio`, raíz del visor)**: titular claro («Cuánto cuesta de verdad la obra en
  España»), **buscador grande** con sugerencias al escribir (nombre, unidad, mediana y código; clic →
  ficha) y botón Buscar; chips de ejemplos (`hormigon ha 25`, `excavacion`, `tuberia acero`,
  `luminaria`, `pintura`, `zanja`, `€/h oficial 1ª`); tira de cifras (8.772 expedientes · 148.095
  precios · 37.951 conceptos · 29 familias · baja mediana 5,33 %); 4 tarjetas de entrada (Buscar un
  precio, Hacer un presupuesto, Precio de la hora, Explorar y comparar); «Explora por familia» (29
  chips alfabéticos); «cómo funciona» en 3 pasos. `Resumen` pasa a ser el panel de datos en la nav
  (`Inicio` es el primer ítem; `#/resumen` sigue igual).
- **Buscador simplificado (`#/buscar`)**: una caja grande y clara; **filtros dentro de un desplegable
  «Filtros opcionales»** (`<details>`, cerrado por defecto); tabla reducida a Concepto (nombre, código,
  descripción, familia) · Ud · **Precio mediana** · Rango habitual (P25–P75) · Nº precios ·
  Expedientes; estado inicial «Empieza por aquí» con ejemplos y familias (sin tabla de 37.951 filas);
  estado vacío con sugerencias; «Quitar filtros ✕» cuando hay filtro activo; aviso con enlace a
  `#/personal` si la búsqueda parece de personal (oficial, peón, ingeniero, hora…).
- `render()` limpia `view.onclick = null` antes de cablear la vista; `?v=11`.

### SS y pluses, precio real de venta, SQLite y unidades (15-dic-2026, mañana)

- **Seguridad Social y pluses en `#/personal`**: nueva columna «Con cuota empresa €/h» (peón ordinario
  19,88 → 27,31 €/h) y tarjeta con el desglose de la **cuota empresa 2026** (Orden PJC/297/2026,
  BOE 31-03-2026; AT/EP construcción CNAE 41-43 = 6,70 %, DA 61.ª TRLGSS RDL 3/2026):
  contingencias comunes 23,60 + MEI 0,75 + desempleo 5,50 (indefinido; 6,70 temporal) + FOGASA 0,20
  + FP 0,60 + AT/EP 6,70 = **37,35 % (×1,3735)** indefinido / 38,55 % temporal. Aviso: el BC3 no trae
  SS ni pluses; se aplica como si el precio básico fuese salario bruto. Pluses: plus extrasalarial
  provincial del convenio 2026 ≈ 3,1–6,7 €/día (≈0,4–0,9 €/h) — **no** incluidos en la cifra.
- **Precio real de venta (competencia)**: `resumen.baja` en `visor.json` calculado sobre
  **3.952 adjudicaciones** con presupuesto y adjudicación: ratio mediano 0,9467 (**baja 5,3 %**),
  media 0,9146 (8,5 %), P25–P75 0,87–0,99; por año (2025: 0,9045; 2026: 0,9496). KPI nuevo en
  Resumen («Baja mediana de adjudicación»), y en `#/presupuesto`: columna **«Venta est. €/ud»**,
  casilla **«Venta estimada (con baja)»** y CSV con `venta_estimada` (usa el ratio del año filtrado
  si tiene n ≥ 10).
- **SQLite (`.db`)**: `scripts/export_sqlite.py` empaqueta `datos/*.csv` en **`inframetrics.db.gz`**
  (10 tablas, 525.383 filas, 189 MB → **23,2 MB** comprimido) y se publica en el release
  `datos`: https://github.com/Ntizar/InfraMetrics/releases/download/datos/inframetrics.db.gz
  (no va en git: `datos/inframetrics.db.gz` ignorado; cron semanal lo regenera y sube).
  Decisión: **JSON para el visor** (sin backend, 13 MB) + **SQLite para análisis** (pandas/DB Browser).
- **Unidades**: 15 unidades normalizadas en el catálogo (`ud, m, m2, m3, kg, t, l, h, mes, pa, dia,
  km, m3km, %, sin unidad`; las 142 variantes crudas del BC3 colapsan) y tabla nueva **«Por unidad de
  medida»** en Explorar (conceptos, observaciones, mediana, P25–P75).
- **Cobertura (por qué salen «pocos» proyectos)**: 189 expedientes con precios de 8.772 contratos de
  obra, pero **solo 339 de 8.433 fichas de detalle leídas**; de las fichas leídas, el **65 %** trae
  BC3. Cuello de botella = leer fichas (120/día en el cron → 70 días). Parcheado
  `scripts/bulk_bc3_scrape.py --detalles`: si no quedan expedientes con pista BC3 en el ATOM, completa
  con cualquier expediente de obra sin ficha. Lanzado bucle en 2.º plano (`detalle_bulk.log`):
  ronda 1 = 150 fichas, 150 ok, **97 con BC3**, 3.545 documentos descubiertos en 248 s → ~3,8 h
  para las 8.400 restantes; el cron nocturno descargará/extraerá los BC3 (límite 40/día, ampliable).
- `?v=9`; `tests` 18/18 OK; docs (`README.md`, `docs/LIMITACIONES.md`) con SS, baja, SQLite y
  cobertura; cron `inframetrics-export.sh` sube el `.db.gz` al release `datos`.

### Precio de la hora de personal y familias en orden alfabético (15-dic-2026)

- **Factores ordenados alfabéticamente** («naturaleza de los trabajos»): `D.familias` ya salía ordenada
  en el JSON, pero las vistas la reordenaban por volumen; ahora el gráfico del Resumen («Observaciones
  por familia»), la tabla «Familias del catálogo» de Explorar, las barras de Agrupar con dimensión
  familia y los dos selects de familia van en orden alfabético español (`localeCompare('es')`).
- **`#/personal` — «Precio de la hora de personal»** (nueva vista del visor, nav ⚒ Personal):
  - Fuente: **6.446 líneas de mano de obra de 226 BC3** (`doc_concepts.kind='mano_de_obra'`,
    unidad horaria, 1 < precio < 200 €/h). `scripts/build_personal.py` las clasifica en un **rol**
    (aprendiz → peón ordinario → peón especialista → ayudante → especialista → oficial 3ª/2ª/1ª →
    cuadrilla → maquinista → capataz → técnico → ingeniero técnico → ingeniero superior → sin
    clasificar, en ese orden = escalafón) y un **gremio** cuando el título lo nombra.
  - Mediana €/h (P25–P75): peón ordinario 19,88 (16,95–21,69) · peón especialista 20,50 · ayudante 21,00 ·
    oficial 2ª 21,40 · oficial 1ª 22,75 (20,00–24,39) · capataz/encargado 23,39 · técnico 30,00 ·
    ingeniero técnico 33,59 · ingeniero superior 39,72 (36,37–48,00). Cuadrilla (equipo) 44,60.
  - La vista pinta: escalafón (mediana, P25–P75, mín–máx, líneas, documentos), barras por categoría,
    tabla por gremio y **766 títulos originales del BC3** (se muestran los 150 con más líneas), con
    enlace al CSV.
  - Salidas: `public/personal.json` (75 KB, carga perezosa como `composiciones.json`) y
    **`datos/mano_de_obra.csv`** (6.446 filas: documento, contrato, provincia, año, título, categoría,
    gremio, unidad, precio €/h, URL del documento).
  - Aviso claro en la vista: es el **precio básico de mano de obra del BC3** (€/h sin Seguridad
    Social ni pluses), no una tabla salarial; la categoría se deduce del texto.
- `tests`: `TestPersonal` (clasificador de roles y gremios + orden del escalafón) → **18/18 OK**.
  `?v=8`. Cron `inframetrics-export.sh` regenera `personal.json` y lo copia a gh-pages.
- Nota: los crons nocturnos (`feed`+`lote`) corrieron a las 04:15–04:51 y añadieron 35 contratos /
  3.761 documentos / 664 observaciones (148.095 obs, 104.387 partidas); el snapshot publicado ya
  los incluye (visor 12,96 MB, 16.768 composiciones).

### Composición de partidas y presupuesto con filtro (14-dic-2026, noche 3)

- **Tabla `doc_concepts`**: todos los conceptos de cada BC3 con descomposición (~D), incluidos los
  precios básicos (materiales, mano de obra, maquinaria, porcentajes): `code, description, unit,
  price, kind`. La rellena `scripts/bc3_conceptos.py` (re-descarga los 233 docs con ~D; idempotente,
  `--limit/--delay/--shard/--shards/--cooldown`) y también `workers/extraction.py` en extracciones
  nuevas. **Ojo WAF PLACSP**: lanzar más de 3 descargas en paralelo devuelve «Request Rejected»
  (HTTP 200 con HTML de F5); el script espera con backoff (`--cooldown`) y un único proceso con
  `--delay 1.2` va bien.
- **Tabla `item_compositions`**: `scripts/build_compositions.py` (2-3 s) elige para cada concepto la
  **forma modal** de su descomposición entre sus expedientes (firma = hijos normalizados con su factor
  y rendimiento) y guarda hasta 8 componentes con precio básico, unidad, tipo, factor y rendimiento;
  `n_docs` = expedientes con esa misma forma, `docs_total` = expedientes con descomposición. Sale la
  composición real: p. ej. luminaria = camión grúa (maquinaria, 0,55 h) + oficial 1.ª (0,8 h) +
  oficial 2.ª (1 h) + furgón (0,25 h) + aislantes (material) + 3 % pequeño material, costes
  indirectos y seguridad y salud.
- **Visor — ficha**: bloque **Composición típica** con tabla Componente · Tipo · Ud · Precio · Rend. ·
  Aporte (precio × factor × rendimiento) y suma de aportes directos; los `%` se muestran como
  porcentaje sobre la suma y no como aporte. Los datos van en `visor.json` →
  `composiciones: {"<itemIdx>": [n_docs, docs_total, [[desc, ud, precio, factor, rend, tipo], ...]]}`.
- **Presupuesto con filtro**: `#/presupuesto` tiene selectores de **año** y **provincia** (`BU`); cada
  línea se recalcula con `budStats()` (observaciones E del concepto con ese año/provincia) y la
  cabecera dice el filtro activo (`budDesc()`). Sin muestra con el filtro → «—» y cuenta en «Sin
  precio».
- **Unidades mojibake**: 7 filas de `raw_items.unit` con «DÝa.» y «m2·cm» reparadas a mano
  (`Día.`); no quedan unidades con basura.
- **CSV partidos**: `export_csv.py` parte en `_p01`, `_p02` los CSV > 45 MB (`observaciones_p01.csv` 45,0 MB + `_p02` 40,0 MB; `partidas_crudas_p01.csv` 45,0 MB + `_p02` 29,0 MB; 147.431 filas de observaciones en 2 partes); así el repo no acumula ficheros de 85 MB.
- Tests: `TestComposicion` (forma modal y aporte) y comprobación de que la extracción rellena
  `doc_concepts` (17/17 OK).

### Presupuesto, descripciones y alternativas (2026-12-14, noche 2)

- **Constructor de presupuesto (`#/presupuesto`)**: en cada ficha hay «Cantidad en el presupuesto» +
  «Añadir al presupuesto»; la cesta vive en `localStorage` (`im-cesta`, `{code, qty}`, se resuelve
  por código y no por índice), la pestaña lleva contador y la vista calcula importe por línea
  (cantidad × mediana E nacional del concepto), total, banda P25–P75 y aviso de conceptos sin
  precio; cantidad editable (al cambiar recalcula), quitar línea, vaciar, y **CSV del presupuesto**
  (`concepto, codigo, unidad, cantidad, mediana_eur_ud, p25, p75, n_obs, expedientes,
  importe_mediana, importe_p25, importe_p75`). Limitación: usa la mediana E de todos los años y
  provincias (no aplica los filtros de la ficha); no hay descomposición materiales + mano de obra +
  maquinaria ni rendimientos por partida (el BC3 los trae en `~D`/`item_decompositions`, pero no se
  exportan aún al visor).
- **Descripciones legibles por concepto**: `export_visor.py` saca para cada concepto la descripción
  más frecuente de sus `raw_items` (recortada a 170 chars) y el nº de descripciones distintas
  (`items` añade `desc` y `ndesc`). El visor la pinta en la ficha («Descripción más habitual en los
  BC3 · N descripciones distintas») y como línea secundaria en los resultados de búsqueda; **la
  búsqueda indexa también la descripción** (peso 28).
- **Alternativas en la ficha**: tabla con hasta 8 conceptos de la misma familia y unidad ordenados
  por nº de observaciones E (nombre, n, expedientes, mediana, P25–P75), para elegir entre opciones
  parecidas al montar un presupuesto.
- **Codificación BC3**: `parsers/bc3.py::_decode` leía mal el campo de juego de caracteres de la
  cabecera `~V` (capturaba el campo 6 en lugar de buscar el token) y, ante bytes inválidos en
  cp1252, caía a cp850: 53 documentos quedaron con «ó»→«¾», «á»→«ß», «ñ»→«±». Corregido (busca el
  token en cualquier campo de `~V`; ANSI = cp1252 con `errors='replace'`) y reparadas **12.379
  descripciones** en la BD (invierte cp850→cp1252 solo si el resultado pasa un filtro de texto
  español); después `renormalize_all.py` (items 35.965, `price_statistics` 133.405, nacional E n≥3
  4.579). Quedan 1.127 descripciones con caracteres raros legítimos (p. ej. «¾ pulgada»).

## 2. Decisiones tomadas (no revisitar sin motivo)

1. **Nombre**: InfraMetrics (orden de David). Repo `Ntizar/InfraMetrics` privado.
2. **Almacén**: SQLite + FTS5 (sin PostgreSQL/Docker en la VM). Esquema migrable a PostgreSQL.
3. **Fuente principal**: PLACSP. Índice por ATOM/ZIP; **documentos reales por ficha de detalle**
   (`GetDocumentByIdServlet` con `cifrado`), porque los enlaces `docAccCmpnt` del ATOM fallan casi
   siempre (WAF `Request Rejected` / HTTP 500 NPE). Los 82k enlaces del ATOM sin descargar quedaron
   como `status='descartado'` con nota; los 33 BC3 que sí funcionaron se re-extraeron.
4. **Prisa y cortesía**: descarga secuencial con `INFRAMETRICS_DELAY` (0,8 s) y pausa entre fichas
   (0,6 s). No se eluden protecciones; si el servidor rechaza, se registra y se reintenta con calma.
5. **Evidencia**: A=certificado/liquidado, B=contractual/ofertado, C=reconstruido acreditado,
   D=estimación por baja global (no se mezcla con A/B/C/E), E=precio de proyecto (BC3). Hoy hay E y D.
6. **Baja**: `award_amount/budget_amount` solo cuando existe adjudicación y presupuesto; se etiqueta D.
7. **Normalización v1 determinista**: familia/subfamilia/atributos; sin IA. `families.json`.
8. **Capítulos BC3**: `#` por sufijo o inferidos por estructura (~D con precio 0 y hijos no básicos);
   árbol con referencias sin `#` resueltas a `#`/`##`.
9. **Angular de extracción**: se extraen las hojas del árbol de presupuesto (`budget_leaves`) con su
   capítulo; si no hay árbol, se usa `partidas()`.
10. **Privacidad**: el auditor no persiste los presupuestos subidos (`persist=False`).
11. **Arranque de API**: `init_db()` no hace DDL si existe `meta.schema_version`, para convivir con
    los lotes que escriben (antes fallaba con `database is locked`).
12. **Disco**: blobs borrados tras extraer (`--purge`), conservando sha256/size/URL; el ZIP mensual
    se borra tras ingerirlo. Disco al 93 % (≈1,4 GB libres): vigilar en cada lote.
13. **«varios»**: nunca se agrupan partidas heterogéneas en un solo item; cada descripción sin
    familia es un concepto propio con confianza 0,3. `renormalize_all.py` permite rehacer toda la
    taxonomía desde `raw_items` sin re-descargar nada.
14. **Cron**: no hay crontab de usuario utilizable (permiso denegado); se usa el cron de Hermes con
    scripts puros (`no_agent`) en `~/.hermes/scripts/`. `inframetrics-lote` usa lock y omite si hay
    un `run_pipeline.py` vivo.

## 3. Pendiente / siguientes pasos (en orden)

1. **Dejar correr `bulk_detalle.sh`** y vigilar disco. Objetivo Fase 2: ≥100 expedientes con BC3
   procesado (hoy 85 expedientes con observaciones, pero muchas de contratos distintos; verificar
   cuántos son BC3 propios vs reconstrucciones D).
2. Cuando la cola de fichas avance, **bajar el ritmo si el WAF/500 vuelve** y revisar `documents.error`.
3. **Backfill 2018–2025**: `scripts/ingest_placsp.py placsp_YYYYMM.zip --only-construction` mes a mes
   (descargar, ingerir, borrar ZIP). Ojo: en los ZIP históricos los enlaces documentales también son
   `docAccCmpnt`; los documentos útiles saldrán igualmente de la ficha (que requiere `idEvl` del ATOM).
4. **Categorías B/A**: extraer ofertas económicas y certificaciones/adjudicaciones con precios unitarios
   (PDF/XLSX). Sin esto, no hay precios contractuales reales; D sigue siendo estimación.
5. **Normalización**: reducir el cajón «varios/otros conceptos» (hoy concentra cientos de obs con
   confianza 0,35); añadir familias nuevas con evidencia; nunca fusionar sin regla.
6. **Indicadores agregados** (€/km, €/m², €/hab-eq): necesitan denominadores de proyecto; implementar
   extracción de magnitudes de memoria/PPT y `/api/v1/benchmarks` real.
7. **Cron**: instalar con cron/systemd timers: diario `run_pipeline` (feed vigente + cola BC3),
   semanal backfill, mensual auditoría de muestras y copia de seguridad de la BD (`sqlite3 .backup`).
8. **Tests de contrato de API** y más casos BC3 reales como fixtures.
9. **Despliegue web externo**: no autorizado aún; petición explícita a David si procede.

## 4. Problemas conocidos y su causa

- **`docAccCmpnt` del ATOM** → HTML «Request Rejected» (245 B) o `Error 500: java.lang.NullPointerException`
  (42 B). No es rate limit fiable: unos funcionan y otros no. Solución vigente: ficha de detalle.
- **Salidas de terminal a 1 línea** en esta VM: redirigir a fichero o usar scripts pequeños.
- **API bloqueada al arrancar** si la BD está en transacción: resuelto con el fast-path de `init_db`.
- **Normalización limitada por lotes** (`normalize_pendientes` procesa hasta 20.000 por ejecución).
- **Concepto «Otros conceptos [ud]»**: agregado con 471 obs; no es un precio de mercado, es la cola de
  partidas sin clasificar. No usarlo como referencia.

## 5. Cómo continuar desde otra sesión

```bash
cd ~/Projects/InfraMetrics
PY=~/.local/share/infra-venv/bin/python
git log --oneline | head -5
$PY -m unittest discover -s tests -v                    # deben pasar los 10
tail -3 ~/.hermes/cache/scratch/im/bulk_detalle.log     # avance de lotes
curl -s http://127.0.0.1:8788/api/v1/health | head -c 400
```
Leer `AGENTS.md` antes de tocar nada. No declarar nada hecho sin prueba.
