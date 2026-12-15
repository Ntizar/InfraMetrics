# LIMITACIONES.md — Criterios de aceptación: estado real (2026-12-14)

Leyenda: ✅ hecho y probado · 🟡 parcial · ⛔ bloqueado o no iniciado (se declara, no se maquilla).

| Criterio de aceptación | Estado | Evidencia / motivo |
|---|---|---|
| Repositorio GitHub privado operativo | ✅ | `Ntizar/InfraMetrics`, rama `main`, commits con push |
| Código fuente completo | 🟡 | Pipeline, API, MCP, web, scripts, tests; faltan parsers PDF/OCR y conectores autonómicos/TED |
| Base de datos con observaciones reales | ✅ | 147.431 observaciones (103.879 E + 43.552 D) en 184 expedientes con BC3 real |
| Conectores funcionales | 🟡 | PLACSP ATOM/ZIP + ficha de detalle ✅; TED, autonómicas e INE ⛔ |
| Extracción de varios formatos reales | 🟡 | BC3 (varias versiones Presto, ZIP/RAR) ✅, CSV/XLSX ✅; PDF con texto ⛔; OCR ⛔ |
| Evidencia documental verificable | ✅ | `price_evidence` 103.879 filas (fragmento exacto), SHA-256, URL oficial, página/línea; `/api/v1/evidence/{id}` devuelve la cadena. El visor enlaza cada observación a la ficha PLACSP y al documento original |
| Diferencia precios originales vs contractuales | 🟡 | E (proyecto) y D (estimación por baja global) implementadas y separadas; B (oferta/contractual) y A (certificado/liquidado) ⛔ sin corpus |
| Taxonomía inicial | 🟡 | 29 familias (`families.json`), atributos técnicos, ID permanente `IM-…`; keywords con frontera de palabra desde 14-dic-2026 (`ver normalizer.py`); «varios» ~38 % de partidas sin clasificar; falta granularidad en familias sin atributos |
| Buscador funcional | ✅ | Visor estático (`public/index.html`): texto + familia + unidad + n mínimo + evidencia + específico/genérico, ordenable; API `/api/v1/items?q=` |
| Fichas de precios | ✅ | `concepto.html` con mediana, cuartiles, histórico, geografía, evidencia, export; en el visor: descripción más habitual del BC3, nº de descripciones, **composición típica (desglose BC3 ~D: materiales, mano de obra y maquinaria con precio, rendimiento y aporte)**, alternativas de la misma familia/unidad, tabla de observaciones con enlaces al original y CSV filtrado; `composiciones.json` cubre 16.653 conceptos (117.063 obs, 79%) |
| Constructor de presupuesto | ✅ | Cesta en el visor (`#/presupuesto`): concepto × cantidad con mediana E, total y banda P25–P75, **con filtro de año y provincia** (`budStats`), cantidad editable, CSV; persiste en `localStorage`. La ficha da la **composición típica** (materiales + mano de obra + maquinaria + %) y alternativas de la misma familia/unidad. Faltan capítulos automáticos, coeficientes de precio (costes indirectos) y elegir alternativa por línea |
| Precio de hora de personal | ✅ | `#/personal` en el visor: 6.446 líneas de mano de obra de 226 BC3 → escalafón de categorías (aprendiz → peón ordinario/especialista → ayudante → especialista → oficial 2ª/3ª/1ª → cuadrilla → maquinista → capataz → técnico → ingeniero técnico → ingeniero) con mediana, P25–P75, mín–máx, n y documentos; por gremio; y 766 títulos originales del BC3. Precio **básico del BC3** (€/h sin Seguridad Social ni pluses), no tabla salarial; categoría deducida del título. CSV: `datos/mano_de_obra.csv` |
| Seguridad Social y pluses | ⚠️ parcial | La vista `#/personal` añade la **cuota empresa SS 2026** (Orden PJC/297/2026 + DA 61.ª TRLGSS, AT/EP construcción 6,70 % → 37,35 % indefinido, ×1,3735; 38,55 % temporal) y avisa de los **pluses** (plus extrasalarial provincial del convenio 3,1–6,7 €/día). El BC3 no trae SS ni pluses individualizados: el factor se aplica sobre el precio básico como si fuese salario bruto |
| Precio real de venta | ✅ | `resumen.baja` en visor.json: ratio adjudicación/presupuesto de 3.952 expedientes de obra (mediana 0,9467 → baja 5,3 %; media 0,915 → 8,5 %; P25–P75 0,87–0,99) y por año. El presupuesto muestra «Venta est. €/ud» y total con la baja mediana |
| Unidades | ✅ | 15 unidades normalizadas (ud, m, m2, m3, kg, t, l, h, mes, pa, día, km, m3km, %, sin unidad): las 142 variantes del BC3 (m²/M2/m▓, Ud/UD) colapsan. Tabla «Por unidad de medida» en Explorar (conceptos, observaciones, mediana) |
| Cobertura de proyectos | ⚠️ | 189 expedientes con precios de 8.772 contratos de obra. Solo 339 de 8.433 fichas de detalle leídas (las fichas que → BC3 ≈ 47 % de las leídas). En marcha lectura masiva de fichas en segundo plano (`bulk_bc3_scrape.py --detalles`, con fallback a cualquier expediente sin ficha) |
| Estadísticas correctamente calculadas | 🟡 | `price_statistics` 143.263 filas (nacional E n≥3: 5.024); percentiles en Python; umbrales de muestra. El atributo `subtipo` (primer objeto de la descripción) saca 87.410 obs del cajón genérico, **pero** quedan cubos familia+unidad heterogéneos (p. ej. `jardineria-plantacion-ud`, 2.939 obs) y el visor avisa en ellos |
| API documentada | ✅ | OpenAPI `/api/docs`, `/api/openapi.json`; v1 completa |
| MCP probado | ✅ | JSON-RPC initialize/tools/list/tools/call (19 herramientas) contra BD real |
| Actualización automática | ✅ | Cron Hermes `inframetrics-feed` 04:15, `inframetrics-lote` 04:30, `inframetrics-backup` 03:50 (UTC); copia probada |
| Auditorías automáticas | 🟡 | `/api/v1/quality`, cuadre de presupuesto BC3, errores por fuente; faltan `quality_checks` formales y cuarentena |
| Gestión de errores | ✅ | `ingestion_errors`, `documents.error`, fuente con `recent_errors`, últimos datos válidos conservados |
| Copias de seguridad | ✅ | Diaria comprimida, probada; retención 14 días |
| Documentación | ✅ | README + 10 docs + manual operativo + CHANGELOG + `.env.example` |
| Pruebas | ✅ | 15 unittest (BC3, tabular, normalizer, queries, API) sin red |
| Procedimiento de despliegue | 🟡 | Local documentado (`scripts/serve.sh`); despliegue externo ⛔ no autorizado |
| Procedimiento de recuperación | ✅ | `docs/OPERACION.md` §5 |
| Informe de costes | ✅ | `docs/COSTES.md` (0 € de IA; 0 tokens) |
| Informe de limitaciones | ✅ | este documento |

## Bloqueos concretos y plan

1. **Precios B y A (contractuales, certificados)**: PLACSP publica ofertas y certificaciones de forma
   irregular y casi siempre en PDF sin unitarios. Plan: extraer «ofertas económicas» / «formalización»
   cuando existan, parser PDF/tabla con validación; no convertir D en B sin evidencia.
2. **PDF con texto**: los PDF de «cuadro de descomposición» tienen tablas complejas (celdas
   combinadas). `fitz` está disponible; pendiente de un extractor posicional con evaluación en un
   conjunto dorado antes de publicar ni un precio.
3. **OCR**: sin corpus escaneado prioritario; pendiente.
4. **Histórico 2018-2025**: el conector admite los ZIP mensuales; el backfill es cuestión de tiempo
   (descargar, ingerir, ficha de detalle) y de vigilar el disco (1,4 GB libres).
5. **Cobertura**: 184 expedientes con precios (Fase 2 pide 100) ✅; quedan 1.589 fichas candidatas
   con BC3 anunciado por leer.
6. **Muestras por concepto**: la mayoría de conceptos no clasificados tienen 1-3 observaciones; las
   estadísticas con n<3 o proyectos<2 se marcan como muestra insuficiente y no se usan como referencia.
7. **Benchmarks €/km, €/m², €/hab-eq**: sin denominadores extraídos con evidencia; endpoint devuelve
   vacío con explicación, no se inventan indicadores.
8. **Despliegue web externo**: API solo en `127.0.0.1:8788`; publicar requiere autorización.
9. **Cron**: no hay crontab de usuario (permiso denegado); se usa el cron de Hermes (gateway activo).
