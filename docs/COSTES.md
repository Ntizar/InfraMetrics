# COSTES.md — Informe de costes e infraestructura (2026-12-14)

## Dinero

| Concepto | Coste |
|---|---|
| Servicios de pago contratados | 0 € (ninguno; no autorizado) |
| APIs de IA | **0 € / 0 tokens** — todo el pipeline corre en Nivel 0 determinista (sin LLM) |
| Infraestructura adicional | 0 € — VM NaN existente, 2 vCPU / 3,9 GB RAM, disco 20 GB |
| Licencias de software | 0 € — Python, FastAPI, SQLite, PyMuPDF (AGPL, uso interno), openpyxl (MIT) |

## Recursos medidos (VM NaN, 2026-12-14 ~16:45 UTC)

| Recurso | Medida |
|---|---|
| Tamaño BD SQLite | ~310 MB (`inframetrics.db`), WAL activo |
| Copia de seguridad comprimida | 61 MB gz (`~/backups/inframetrics/inframetrics-2026-12-14.db.gz`), 14 s |
| Disco libre | ~1,4 GB de 20 GB (94 % usado; el resto del disco es de otros proyectos) |
| RAM de la API (uvicorn) | ~48 MB RSS |
| Lotes | bash + Python secuenciales, sin paralelismo; ~100-300 MB de RAM pico en extracción de BC3 grandes |
| Red | descargas secuenciales a PLACSP con pausa 0,8 s (docs) y 0,6 s (fichas) |

## Rendimiento (medido)

- Ingesta ZIP mensual (186 MB, 60.554 entradas): minutos, streaming, sin cargar en memoria.
- Parseo BC3 mayor visto: 17.427 partidas / 38.152 hojas / 4.322 capítulos (ZIP «Madrid2026»).
- Renormalización completa de la taxonomía desde `raw_items` (68.075 partidas): decenas de
  segundos con `scripts/renormalize_all.py` (sin red ni descargas).
- Extracción BC3 en extracción real: 34 documentos → 48.699 `raw_items` en la primera tanda.

## Qué dispara el coste si se escala

1. **Tokens de IA**: hoy 0. Solo se usaría Nivel 1+ para clasificación documental dudosa o
   normalización semántica; el presupuesto debe fijarse antes (circuit breaker en `config`).
2. **Disco**: el histórico documental y los BC3 crecen; el diseño purga blobs tras extraer y borra
   ZIP mensuales, y conserva solo metadatos/evidencia. Con 1,4 GB libres hay que seguir vigilando.
3. **Tiempo de PLACSP**: la ficha de detalle es 1 petición por expediente; 8.694 pendientes a 20/lote
   son ~435 lotes. No se acelera a costa de saturar la fuente.
4. **PostgreSQL/PostGIS**: no disponible en la VM; sería coste de infraestructura si se decide.

## Decisión de presupuesto

- Nivel 0 por defecto (determinista). Cualquier llamada a modelo (Nivel 1) requerirá habilitar
  presupuesto y registrar tokens/coste en `ia_usage` (pendiente de implementar antes de activarlo).
- No se ha contratado ningún servicio nuevo ni se ha aumentado el gasto.
