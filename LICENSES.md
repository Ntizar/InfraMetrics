# LICENSES.md

## Código de InfraMetrics

Software propio del proyecto (© David Antizar Cobo / Ntizar), repositorio privado. Licencia a
determinar antes de su apertura o comercialización. No se ha publicado código bajo licencia de
terceros.

## Dependencias (venv `~/.local/share/infra-venv`)

| Paquete | Uso | Licencia |
|---|---|---|
| Python 3.12 | runtime | PSF |
| FastAPI / Starlette / Pydantic | API REST | MIT / BSD |
| uvicorn | servidor ASGI | BSD-3-Clause |
| python-multipart | subida de ficheros | Apache-2.0 |
| requests / httpx | cliente HTTP | Apache-2.0 / BSD |
| beautifulsoup4 | parseo HTML de fichas | MIT |
| PyMuPDF (fitz) | PDF (reservado) | AGPL-3.0 (revisar antes de uso comercial en red) |
| openpyxl | Excel (reservado) | MIT |
| libarchive-c | lectura ZIP/RAR | ISC (libarchive BSD) |
| SQLite (stdlib) | base de datos | Public Domain |

Nota: PyMuPDF es AGPL; si en el futuro se usa para extraer PDFs en un servicio en red, evaluar
alternativas (pdfplumber/pypdf — MIT/BSD) o la licencia comercial.

## Datos y documentos

- **Datos de PLACSP**: información pública; reutilización permitida con atribución (Ley 37/2007 y
  RD 1495/2011). Atribución: «Plataforma de Contratación del Sector Público — Ministerio de
  Hacienda».
- **Documentos de licitación** (proyectos, pliegos, BC3): propiedad de sus autores/oficinas técnicas
  y organismos. InfraMetrics **no redistribuye los documentos completos**: conserva metadatos,
  enlaces oficiales y fragmentos de evidencia; los binarios se eliminan tras la extracción.
- **Bases de precios** de terceros: no se incorpora ninguna base comercial; la taxonomía es propia e
  independiente.
- **Mapa provincial/CCAA**: códigos oficiales INE (reutilización permitida).

## Aurora Design System

Los ficheros `apps/web/vendor/aurora.css`, `aurora-panel.css`, `aurora.js` proceden del proyecto
Aurora de David (`~/Projects/Aurora/`), v11, y se reutilizan en su última versión publicada.
