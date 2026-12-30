# ADR-0001: Integración pasiva de Telegram vía Bot API Long Polling y extracción PDF con `pypdf`

- **Estado:** Aceptado
- **Fecha:** 2026-12-28
- **Feature:** `telegram-group-sync`

## 1. Contexto

El hogar necesita capturar de forma automática y pasiva (solo lectura) mensajes de texto, fotografías de comprobantes, álbumes y documentos PDF enviados al grupo familiar de Telegram, con dos restricciones clave:

1. **Costo operativo de $0 USD/mes** en entorno local (Docker + Supabase Local) sin requerir dominios públicos, túneles pagos ni contenedores adicionales.
2. **Soporte nativo de comprobantes PDF** sin introducir binarios pesados del sistema operativo (como Poppler/`pdf2image`) ni violar el Principio de Responsabilidad Única (SRP) en `TesseractImageTextExtractor`.

## 2. Decisiones

### 2.1 Transporte de Telegram: Bot API Oficial con Long Polling (`getUpdates`)

- Se adopta la **Telegram Bot API Oficial** (`https://api.telegram.org`) vía `httpx.AsyncClient` (dependencia ya existente) mediante **Long Polling** (`getUpdates`, `timeout=30`, `allowed_updates=["message"]`).
- El worker asíncrono (`TelegramPollingWorker`) se gestiona en el ciclo `lifespan` de FastAPI con exclusión mutua encapsulada en `Database.try_advisory_lock("finance_family_telegram_poller")` (`pg_try_advisory_lock` en PostgreSQL; `threading.Lock` + `--workers 1` en SQLite).
- El cursor `last_update_id` se persiste de forma monótona (`GREATEST`/`MAX`) en `messaging_sync_cursors`, permitiendo recuperación automática e idempotente de mensajes retenidos por Telegram hasta por 24 horas tras un apagado local.
- **Requisito operativo obligatorio:** el bot debe configurarse en `@BotFather` con `/setprivacy -> Disable` para recibir mensajes ordinarios en grupos.
- **Modo solo lectura:** el asistente emite únicamente una confirmación breve al completar `/vincular <código>` y guarda silencio absoluto ante el resto de eventos.

**Alternativas descartadas:**
- *Webhooks públicos / túneles:* requieren HTTPS público estable o servicios pagos y complican la ejecución local reproducible.
- *Contenedor o cola separada (Redis/Celery):* contradice `AGENTS.md §4` (monolito modular sin sobreingeniería en MVP).

### 2.2 Extracción de texto en PDF: composición SRP con `pypdf>=5.0.0`

- Se incorpora `pypdf>=5.0.0` (100% Python puro, licencia BSD, cero dependencias nativas del SO).
- Se mantiene `TesseractImageTextExtractor` dedicado exclusivamente a OCR de imágenes (SRP) y se crea el adaptador compositor **`PdfAndOcrTextExtractor`** implementando `ImageTextExtractor` (`extract_text(image_bytes: bytes, filename: str) -> OCRResult`).
- `PdfAndOcrTextExtractor` valida la firma binaria `%PDF-`, limita el procesamiento a `MAX_PDF_PAGES = 10`, extrae texto digital con `pypdf.PdfReader`, realiza fallback a `TesseractImageTextExtractor` sobre imágenes embebidas (máx. 5) en PDFs escaneados, y delega imágenes ordinarias (`JPEG`, `PNG`, `WEBP`) directamente al extractor OCR inyectado.

**Alternativas descartadas:**
- *`pdf2image` + Poppler:* exige instalación manual de binarios del SO en Windows/Linux y complica la reproducibilidad académica.
- *Mezclar `pypdf` dentro de `TesseractImageTextExtractor`:* viola SRP y mezcla responsabilidades de parsing de documentos con OCR CLI.

## 3. Consecuencias

- **Positivas:** Costo $0 USD/mes, cero contenedores adicionales, recuperación automática ante apagados locales, PDFs nativos y escaneados soportados con una única dependencia pura en Python, y respeto estricto de Arquitectura Hexagonal y SRP.
- **Compromisos:** En modo SQLite local se debe ejecutar FastAPI con `--workers 1`; los usuarios deben ejecutar una sola vez `/setprivacy -> Disable` en `@BotFather`; la recuperación automática tras apagado está acotada a la ventana de retención de Telegram (24 horas).
