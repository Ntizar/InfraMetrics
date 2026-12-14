# LIMITACIONES.md — Criterios de aceptación: estado real (2026-12-14)

Leyenda: ✅ hecho y probado · 🟡 parcial · ⛔ bloqueado o no iniciado (se declara, no se maquilla).

| Criterio de aceptación | Estado | Evidencia / motivo |
|---|---|---|
| Repositorio GitHub privado operativo | ✅ | `Ntizar/InfraMetrics`, rama `main`, commits con push |
| Código fuente completo | 🟡 | Pipeline, API, MCP, web, scripts, tests; faltan parsers PDF/OCR y conectores autonómicos/TED |
| Base de datos con observaciones reales | ✅ | 128.635 observaciones (94.034 E + 34.601 D) en 149 expedientes con BC3 real |
| Conectores funcionales | 🟡 | PLACSP ATOM/ZIP + ficha de detalle ✅; TED, autonómicas e INE ⛔ |
| Extracción de varios formatos reales | 🟡 | BC3 (varias versiones Presto, ZIP/RAR) ✅, CSV/XLSX ✅; PDF con texto ⛔; OCR ⛔ |
| Evidencia documental verificable | ✅ | `price_evidence` 94.034 filas (fragmento exacto), SHA-256, URL oficial, página/línea; `/api/v1/evidence/{id}` devuelve la cadena. El visor enlaza cada observación a la ficha PLACSP y al documento original |
| Diferencia precios originales vs contractuales | 🟡 | E (proyecto) y D (estimación por baja global) implementadas y separadas; B (oferta/contractual) y A (certificado/liquidado) ⛔ sin corpus |
| Taxonomía inicial | 🟡 | 29 familias (`families.json`), atributos técnicos, ID permanente `IM-…`; keywords con frontera de palabra desde 14-dic-2026 (`ver normalizer.py`); «varios» ~38 % de partidas sin clasificar; falta granularidad en familias sin atributos |
| Buscador funcional | ✅ | Visor estático (`public/index.html`): texto + familia + unidad + n mínimo + evidencia + específico/genérico, ordenable; API `/api/v1/items?q=` |
| Fichas de precios | ✅ | `concepto.html` con mediana, cuartiles, histórico, geografía, evidencia, export |
| Estadísticas correctamente calculadas | 🟡 | `price_statistics` 135.448 filas (nacional E n≥3: 4.555); percentiles en Python; umbrales de muestra. El atributo `subtipo` (primer objeto de la descripción) saca 73.830 obs del cajón genérico, **pero** quedan cubos familia+unidad heterogéneos (p. ej. `jardineria-plantacion-ud`, 2.755 obs) y el visor avisa en ellos |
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
5. **Cobertura**: 87 expedientes con precios (Fase 2 pide 100). No se declara alcanzada; los lotes
   siguen en marcha.
6. **Muestras por concepto**: la mayoría de conceptos no clasificados tienen 1-3 observaciones; las
   estadísticas con n<3 o proyectos<2 se marcan como muestra insuficiente y no se usan como referencia.
7. **Benchmarks €/km, €/m², €/hab-eq**: sin denominadores extraídos con evidencia; endpoint devuelve
   vacío con explicación, no se inventan indicadores.
8. **Despliegue web externo**: API solo en `127.0.0.1:8788`; publicar requiere autorización.
9. **Cron**: no hay crontab de usuario (permiso denegado); se usa el cron de Hermes (gateway activo).
