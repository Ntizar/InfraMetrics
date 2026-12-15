# ROADMAP.md

Fases de la especificación, con estado real a 2026-12-14.

| Fase | Objetivo | Estado |
|---|---|---|
| 0 — Diagnóstico | Entorno, credenciales, fuentes, arquitectura, repo | ✅ Hecho (SQLite, PLACSP verificado, repo `Ntizar/InfraMetrics` privado con push) |
| 1 — Viabilidad real | Muestra de proyectos, formatos, extracción, baja, precisión | ✅ Parcial: BC3 real de varios formatos (Presto 8.71/16.01), capítulos y hojas; adjudicaciones enlazadas; baja global calculada (etiquetada D); sin métricas de precisión aún |
| 2 — Producto mínimo | 100 proyectos, miles de obs, taxonomía, buscador, fichas, API, MCP, automatización | 🟡 En curso: 85 expedientes con observaciones (35.525 obs), 1.156 conceptos, buscador/fichas/API/MCP/web operativos; automatización por lotes lista, cron pendiente |
| 3 — Escalado | 1.000 proyectos, 100k+ obs, autonómicas, histórico 2018, normalización avanzada, observatorio empresas y organismos, comparador territorial, indicadores | ⏳ No iniciado (diseño de tablas ya previsto) |
| 4 — Producto profesional | Auditor (✅ hecho), BC3 I/E, informes, alertas, auth, planes | 🟡 Auditor y export JSON operativos; planes/permisos pendientes |
| 5 — Infraestructura nacional | 10.000 proyectos, 1M obs, multisectorial, series robustas, comercial | ⏳ Aspiracional |

## Próximos hitos concretos

1. **Cerrar Fase 2** (semanas): ≥100 expedientes con BC3 propio procesado; cron diario de feed y
   cola BC3; backup diario; reducir `varios` por debajo del 15 % de observaciones.
2. **Precios contractuales reales**: parser de ofertas/adjudicaciones con precios unitarios (XLSX/PDF)
   y certificaciones → categorías B y A; subir C cuando haya evidencia de baja uniforme.
3. **Histórico 2018–2025**: backfill por ZIP mensuales con ficha de detalle.
4. **Indicadores** €/km, €/m², €/hab-eq: extraer denominadores.
5. **Observatorios**: empresas (UTE), organismos, materiales/mano de obra/maquinaria (básicos BC3).
6. **Internacional y otras fuentes**: TED, autonómicas, INE índices de costes.
7. **Despliegue** con TLS y auth (sujeto a autorización de David) y planes de permisos.

Metas numéricas son aspiraciones; no se simulan ni se declaran alcanzadas sin datos.
