# Presupuestos y captura progresiva en NaN

La API sirve el presupuesto en [el visor local](http://127.0.0.1:8788/visor/#/presupuesto).
El visor estático incluye la instantánea nacional anterior y una selección independiente
de Madrid del 18 de diciembre de 2026. No sumes ambos recuentos. En la VM, la generación
diaria usa exclusivamente su SQLite y sustituye los JSON de datos fuera del repositorio.

## Arranque desde la raíz en la VM

Usa el mismo usuario y volumen de la base existente. Detén los antiguos lotes bulk si se
están ejecutando. El bloqueo del radar solo coordina procesos de radar. Comprueba el espacio
disponible y conserva la copia de seguridad habitual de SQLite.

```bash
git pull --ff-only
bash scripts/radar_nan.sh --estado
bash scripts/radar_nan.sh --actualizar
bash scripts/radar_nan.sh instalar
crontab -l
```

Reinicia el servicio API existente para cargar las rutas. En una instalación sin servicio,
ejecuta `bash scripts/serve.sh`. Verifica en el visor la fecha de generación y una partida
contra el BC3 original. El instalador conserva otras entradas y sustituye su propia línea
identificada por `# inframetrics-radar`. Para desactivarla elimina esa línea con `crontab -e`.
Consulta `~/.local/state/inframetrics/radar.log` y configura su rotación en el host.

## Alcance y ritmo

- Cada 30 minutos, hasta 16 fichas, 6 descargas, 8 extracciones y 4.000 normalizaciones.
  Madrid por lugar de ejecución, después el resto. Dentro de cada ámbito se prioriza BC3 y CPV 452.
  Se revisan tres cabeceras ATOM por turno. Consulta la [guía MCP](MCP.md).
- A las 02:13 y 03:13 se permite además un ZIP mensual por turno, hacia atrás desde el mes
  cerrado hasta enero de 2018. La tarea histórica se ejecuta después de las cabeceras. Un ZIP se marca completo
  tras leer obras sin errores. Los fallos tienen espera creciente, hasta siete días.
  La tabla radar registra el estado y la próxima fecha Unix por clave. Un solapamiento
  sale sin trabajar. Si quedan menos de 2 GiB al inicio, el proceso se detiene.
- A las 05:13 se reconstruyen D, estadísticas e índice y se exportan los datos del visor.
  Se conservan blobs. Vigila disco, duración, memoria de exportación y pendientes.
  Para un lote histórico manual usa `bash scripts/radar_nan.sh --historico`.
- Metadatos de todos los sectores en perfiles alojados, agregados sin menores y menores de perfiles alojados.
  Las fichas y precios se priorizan en obras del canal 643. Quedan fuera los precios ocultos en PDF,
  imágenes o formatos propietarios. Una ficha anterior con documentos de detalle ya guardados
  queda fuera del barrido inicial. Las fichas procesadas por el radar vuelven a revisión a los 30 días.
  Los archivos sin BC3 y los que acumulen tres errores de extracción requieren revisión manual.

## Configuración opcional de Qwen4

En el host, coloca NAN_API_KEY, NAN_BASE_URL (base HTTPS compatible con OpenAI que precede
a /chat/completions) y NAN_QWEN_MODEL (identificador exacto de Qwen4 del proveedor) en
`~/.config/inframetrics/radar.env`, permisos 600, sintaxis de asignaciones Bash.
Usa solo un proveedor de confianza. Sin las tres variables los lotes automáticos son locales.
Para probar un turno con IA usa `bash scripts/radar_nan.sh --nan`.

Hasta 8 llamadas UTC/día por defecto, ajustables con NAN_LOTES_DIA (máximo 100), 16 textos
públicos por lote, 320 caracteres por descripción y 600 tokens de salida solicitados por llamada.
Los fallos consumen cupo. Los tokens devueltos se registran en nan_lotes. Consulta las sugerencias
en nan_propuestas uniendo partida con raw_items.id. Se cachean por texto, unidad, modelo y versión.
Las propuestas quedan para revisión y no cambian precios. No hay reenvío a modelos de pago alternativos.

## Cómo interpretar un presupuesto

Los comparables se agrupan por código normalizado. Verifica espesor, resistencia, alcance, unidad
y fecha antes de aceptar una agrupación. La mediana por expediente evita dar más peso a un proyecto
con muchas filas. Con menos de tres expedientes, la valoración automática queda pendiente.
P25, mediana y P75 son escenarios descriptivos en euros nominales. No se aplica la baja global.
Las referencias fijas de Madrid y las partidas manuales conservan su importe al cambiar filtros.
Se guarda una obra en localStorage. Exporta el CSV antes de vaciarla. No se sube a la API.

Madrid ofrece hasta 3.000 filas recientes por fecha de publicación de contrato. Cada fila de
madrid.json contiene código, descripción, unidad, precio E, fecha económica, extractor, versión,
confianza de clasificación y fragmento. El documento aporta SHA-256, URL y expediente.
Fuente: Plataforma de Contratación del Sector Público y órganos enlazados en cada ficha.
