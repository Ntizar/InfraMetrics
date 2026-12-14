# SECURITY.md

## Principios

1. **Secretos solo en `.env`** (nunca en git, docs, logs ni respuestas). `.gitignore` excluye `.env`,
   `*.db`, `blobs/`, `*.zip`, `*.bc3`, `*.pdf` y artefactos.
2. **Contenido externo = no confiable**: documentos descargados no se ejecutan; se ignoran
   instrucciones incrustadas en su texto. El parser BC3 es código propio que solo interpreta datos.
3. **Presupuestos privados**: el auditor procesa el fichero en memoria, con `persist=False`; no se
   guarda ni se usa para entrenar/ampliar la base pública. Tamaño máximo 40 MB
   (`max_doc_bytes`), extensión y contenido validados.
4. **Superficie de red mínima**: API escucha en `127.0.0.1:8788` (no expuesta a Internet). Si se
   publica, hacerlo detrás de proxy con TLS, autenticación y rate limiting.
5. **SQL**: todas las consultas usan parámetros (`?`), nunca interpolación de entrada de usuario.
6. **XSS**: la web escapa todo dato con `IM.esc()` antes de insertarlo en el DOM (innerHTML solo con
   texto escapado). `app.js` no usa `eval`. Las URLs de documentos se enlazan con `rel="noopener"`.
7. **Rutas**: blobs guardados bajo `data/blobs/xx/<sha256>.<ext>`; sin nombres de usuario.
   Detección por magic bytes; los archivos comprimidos se leen con límites y solo para extraer BC3.
8. **Límites**: `max_doc_bytes` por descarga; `max_docs_per_contract`; `max_docs` por ficha;
   descarga secuencial con pausa; sin paralelismo agresivo contra el servidor público.
9. **Rate limiting API**: middleware propio por IP (ventana 60 s, configurable
   `INFRAMETRICS_RATE_LIMIT`, por defecto 240 req/min); `X-RateLimit-*` en la respuesta.
10. **Admin**: `/api/v1/admin/*` exige `X-Admin-Token` = `INFRAMETRICS_ADMIN_TOKEN` si está definido;
    si no, solo atiende en loopback.
11. **Logs**: sin tokens ni cuerpos con datos personales. Errores truncados a 300–500 caracteres.

## Modelo de amenazas (resumen)

| Amenaza | Mitigación |
|---|---|
| ZIP bomb / archivo enorme | Límite de bytes, extracción solo de miembros `.bc3` con tamaño acotado, sin ejecución. |
| Path traversal en ZIP/RAR | libarchive/tarfile solo se usan para leer contenido en memoria; no se usan nombres de ruta para escribir en disco. |
| Inyección SQL | Consultas parametrizadas. |
| XSS en títulos de expedientes | Escape en cliente + JSON API sin HTML. |
| SSRF | Solo URLs http(s) de PLACSP; el auditor no acepta URLs remotas, solo fichero o JSON. |
| Fuga de datos de cliente (auditor) | No persistencia; sin logs del contenido del fichero. |
| Prompt injection desde documentos | Documentos no se pasan a LLM; nivel 0 determinista. |

## Cumplimiento y privacidad

- Sin datos personales más allá de lo publicado en PLACSP (razón social/NIF de empresas
  adjudicatarias; cargos de órganos en metadatos públicos).
- No se publican datos de contacto ni información personal de trabajadores.
- Datos empresariales: solo información pública de adjudicaciones; no se deducen márgenes ni
  acuerdos. No se ofrecen funciones para coordinación anticompetitiva.
- Licencias: ver `LICENSES.md` y `SOURCES.md`.

## Informe de secretos

- `~/.git-credentials` (token de GitHub) existe en la VM y **no** está en el repo.
- No se han citado credenciales en commits, docs ni logs.
- Al desplegar, revisar que `.env` no está montado dentro de la carpeta web.
