# SOURCES.md — Fuentes, licencias y limitaciones

## 1. PLACSP — Plataforma de Contratación del Sector Público

| Campo | Valor |
|---|---|
| Nombre | Plataforma de Contratación del Sector Público (PLACSP) |
| Organismo | Ministerio de Hacienda — Dirección General del Patrimonio del Estado |
| Sindicación ATOM | `https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3.atom` |
| Archivo mensual | `https://contrataciondelsectorpublico.gob.es/sindicacion/sindicacion_643/licitacionesPerfilesContratanteCompleto3_YYYYMM.zip` |
| Ficha pública | `https://contrataciondelestado.es/wps/poc?uri=deeplink:detalle_licitacion&idEvl=…` |
| Tipo de acceso | Sindicación XML + ficheros ZIP + HTML público |
| Cobertura | Estatal (todos los órganos adheridos; ~60.554 expedientes/mes en 2026) |
| Cobertura temporal | Desde 2018 (ZIP mensuales) — verificado 2018-06, 2025-06, 2026-11 |
| Licencia | Reutilización de información pública (Ley 37/2007, RD 1495/2011) con atribución |
| Frecuencia | ATOM en tiempo casi real; ZIP mensual |
| Estado operativo | ✅ Activa. ATOM ~6,8 MB, 200 OK con UA de navegador |
| Último OK | 2026-12-14 |
| Limitaciones | (a) `docAccCmpnt` del ATOM falla a menudo (WAF `Request Rejected` / HTTP 500 NPE) — usar la ficha. (b) La ficha exige el `idEvl` exacto (URL-encoded). (c) El servidor corta por volumen: descargar secuencialmente con pausas. (d) El `TypeCode=3` (obras) filtra ~11.672 de 60.554 expedientes/mes. |
| Prioridad | 1 |

### Qué se extrae del ATOM
`ContractFolderID`, título, estado, `ProcurementProject` (tipo, CPV, importe sin IVA, presupuesto,
valor estimado, localizaciones), `TenderingProcess` (procedimiento), `TenderingTerms`,
`TenderResult`/`TenderResultLot` (adjudicatario, importe, fecha, ofertas recibidas, lotes),
`RealizedLocation` (NUTS/provincia), enlaces `docAccCmpnt` (referencia).

### Qué se extrae de la ficha de detalle
Tabla de documentos con fecha, tipo, etiqueta y URL real `GetDocumentByIdServlet?cifrado=…&DocumentIdParam=…`.
Clasificación por nombre (`_doc_type_from_name`): presupuesto BC3, proyecto, mediciones, cuadros de
precios, pliegos (PCAP/PPT), anuncio, adjudicación, formalización, actas, informes, etc.

## 2. Fuentes investigadas y no integradas aún

| Fuente | Estado | Motivo |
|---|---|---|
| TED (Tenders Electronic Daily) | No integrada | Cobertura UE; duplicaría PLACSP para obra española. Fase posterior. |
| Plataformas autonómicas | No integradas | Requieren conectores específicos (Andalucía, Cataluña, Madrid…). Fase 3. |
| INE / Eurostat (índices de costes) | No integrada | Precios de actualización; requiere serie específica de construcción (no IPC). Fase posterior. |
| Bases de precios públicas (p. ej. Ayuntamientos) | No integradas | Revisar licencias de reutilización. |
| OpenInfraES / negocio-agua | Reutilizado el conocimiento de PLACSP | Sin dependencia rígida entre repos. |

## 3. Registro de fuentes en la BD

Tabla `sources`: `id, name, url, access_type, territorial_scope, temporal_scope, license,
update_frequency, status, last_checked_at, last_ok_at, n_contracts, n_documents, limitations,
recent_errors, priority`. Se registran `placsp`, `placsp_detalle` y las que se añadan.

`source_runs` guarda cada ejecución (inicio, fin, estado, notas). `ingestion_errors` guarda URL,
error y fecha.

## 4. Licencias y condiciones de reutilización

- **Datos públicos de PLACSP**: reutilizables con atribución a la fuente y respeto de las condiciones
  del portal (Real Decreto 1495/2011 de reutilización de información del sector público).
- **Documentos de licitación**: publicados por los órganos de contratación; pueden contener derechos
  de autor de terceros (proyectos, pliegos). InfraMetrics guarda **metadatos, enlaces oficiales y
  fragmentos de evidencia**; no redistribuye los documentos completos. Los binarios se eliminan tras
  la extracción.
- **Datos de empresas**: solo información pública de adjudicación; no se publican datos personales
  innecesarios ni se infiere información confidencial.
- **Presupuestos privados** subidos al auditor: no se persisten ni se usan para alimentar la base
  pública.

## 5. Advertencias metodológicas sobre fuentes

- Un documento accesible públicamente no implica licencia para redistribuirlo íntegramente con
  fines comerciales. Ante duda: conservar metadatos, evidencia y enlace.
- Los importes del ATOM (presupuesto de licitación, adjudicación) son valores declarados al órgano;
  pueden ser provisionales o referirse a lotes. Por eso la baja solo se calcula con alcance comparable.
- Los precios de proyecto (E) son precios de referencia del autor del proyecto, no precios de
  mercado pagados; no confundirlos con precios contractuales (A/B).
