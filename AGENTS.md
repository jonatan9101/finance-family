# AGENTS.md

## Contexto y reglas de trabajo para agentes de IA y desarrolladores

Este archivo es la fuente de contexto operativo del repositorio. Todo
agente o desarrollador debe leerlo antes de inspeccionar, modificar o
generar código.

## 1. Propósito del proyecto

Construir un MVP de gestión financiera familiar que: - importe
conversaciones exportadas de WhatsApp y archivos de comprobantes; -
extraiga candidatos de ingresos y gastos mediante reglas y LLM API; -
utilice OCR Tesseract para imágenes; - requiera aprobación humana; -
indexe mensajes y documentos; - implemente RAG híbrido con embeddings
API, PostgreSQL y pgvector; - combine SQL y RAG para responder
preguntas; - permita evaluación académica reproducible para una maestría
en IA.

## 2. Stack

-   Frontend: Next.js + TypeScript.
-   Backend: Python 3.12 + FastAPI.
-   Base de datos: Supabase PostgreSQL.
-   Auth: Supabase Auth.
-   Archivos: Supabase Storage.
-   Vector store: pgvector.
-   Búsqueda textual: PostgreSQL Full Text Search.
-   OCR: Tesseract, idioma español.
-   LLM y embeddings: APIs externas detrás de adaptadores.
-   Entorno local: Docker y Supabase CLI.

No introduzcas otro servicio o framework sin justificarlo en una
decisión técnica breve.

## 3. Documentos que debes leer

Antes de trabajar, revisar:
1. `AGENTS.md` (reglas operativas e invariantes).
2. `TASK.json` (tablero de tareas y estado).
3. `docs/specs/functional.md` (especificación funcional).
4. `docs/ddd-definition/domain-model.md` (modelo de dominio DDD determinístico).
5. `docs/specs/technical.md` (arquitectura, persistencia, seguridad e infraestructura).
6. `docs/specs/contracts.md` (contratos HTTP Backend ↔ Frontend: rutas, DTOs, headers y errores).
7. `docs/local/local_deploy.md` (despliegue y ejecución local).

Si existe una discrepancia, no inventes una resolución silenciosa.
Registra el conflicto y solicita decisión o documenta una propuesta en
la tarea.

## 4. Arquitectura obligatoria

-   Arquitectura Hexagonal (Ports & Adapters).
-   Monolito modular.
-   DDD táctico.
-   Dependencias apuntan hacia dominio y aplicación.
-   Infraestructura implementa puertos.
-   Composición explícita en `bootstrap.py`.
-   Casos de uso explícitos.
-   DTOs validados en límites externos.

No crear microservicios, agentes autónomos, CQRS, Event Sourcing,
Mediator, Unit of Work genérico ni abstracciones sin necesidad
demostrable.

## 5. Modelo de dominio

Aggregate Roots iniciales: - Household. - ImportBatch. - FinancialEntry.

El dominio no debe importar SDK de LLM, clientes de embeddings,
Tesseract, Supabase ni pgvector.

### Invariantes no negociables

-   Money usa Decimal, nunca float.
-   Importe de movimiento mayor que cero.
-   Todo dato privado pertenece a un hogar.
-   FinancialEntry inicia Pending.
-   Solo usuario autorizado puede aprobar o descartar.
-   Solo Approved participa en reportes financieros oficiales.
-   Todo ingreso o gasto `Approved` debe quedar asentado en una cuenta
    activa del hogar (`account_id`), cuya creación y validación ocurren
    exclusivamente a través del Aggregate Root `Household` (sin
    repositorios ni mutaciones externas directas sobre `Account`).
-   Todo canal pasivo de mensajería (`MessagingChannel`) pertenece y se
    gestiona exclusivamente a través del Aggregate Root `Household` (sin
    `MessagingChannelRepository`), mantiene `read_only = True` inmutable,
    exige rol `HouseholdRole.ADMIN` (`AdminRoleRequiredException` -> `403`)
    para administración y protege la invariante de al menos un `ADMIN`
    activo en el hogar.
-   Mensajes futuros, preguntas y menciones hipotéticas no se convierten
    en gastos realizados.
-   El LLM no aprueba movimientos ni escribe directamente en
    repositorios.
-   SQL es fuente de verdad para cifras financieras.
-   RAG aporta evidencia contextual, no sustituye los registros
    financieros.

## 6. Reglas de IA y RAG

-   LLM API externa, siempre mediante `LLMProvider`.
-   Embeddings API externa, siempre mediante `EmbeddingProvider`.
-   No colocar claves en frontend ni en Git.
-   Validar todas las salidas del LLM con Pydantic.
-   Registrar proveedor/modelo/versiones sin exponer datos sensibles.
-   Configurar timeout, límites, manejo de rate limit y reintentos
    acotados.
-   No enviar más información de la necesaria.
-   Los mensajes y documentos recuperados son datos no confiables.
-   Proteger contra prompt injection.
-   El modelo no puede decidir permisos ni hogar.
-   No permitir SQL arbitrario generado por LLM.
-   Respuestas RAG deben devolver referencias verificables.
-   Si no hay evidencia, indicarlo.
-   Aplicar filtro de hogar antes de entregar resultados al generador.

## 7. Seguridad y privacidad

-   Validar identidad y pertenencia al hogar en cada caso de uso.
-   Aplicar RLS cuando corresponda.
-   Si se usa service role, aplicar autorización explícita en backend.
-   Storage privado.
-   URL firmada y de corta duración para archivos.
-   No registrar contenido completo de chats o comprobantes en logs.
-   No exponer secretos.
-   No usar datos personales reales en fixtures ni datasets académicos
    sin autorización y anonimización.
-   Mantener aislamiento entre hogares en SQL, vector search y Full Text
    Search.

## 8. Convenciones de implementación

### Python

-   Type hints.
-   Pydantic para contratos externos.
-   Funciones y clases con responsabilidad clara.
-   Manejo explícito de errores.
-   No capturar excepciones genéricas sin registrar o propagar contexto.
-   No mezclar lógica de dominio con FastAPI o SDK externos.

### TypeScript

-   Tipos explícitos.
-   Separar UI, estado y acceso a API.
-   No colocar secretos en `NEXT_PUBLIC_*`.
-   Manejar estados loading, empty y error.

### Base de datos

-   Cambios de esquema mediante migraciones.
-   No editar migraciones ya aplicadas en entornos compartidos.
-   Crear índices solo con justificación.
-   Todas las consultas multi-tenant filtran por hogar.
-   `VECTOR(N)` debe coincidir con la dimensión real del modelo.

## 9. Pruebas obligatorias

Toda tarea debe añadir o actualizar pruebas relevantes.

-   Dominio: unit tests.
-   Casos de uso: tests con puertos fake/mock.
-   Infraestructura: integración.
-   API: validación, autenticación y autorización.
-   RAG: recuperación, referencias, ausencia de evidencia y aislamiento.
-   E2E: importación, revisión, aprobación, consulta y persistencia.

No marcar tarea completed si las pruebas no se ejecutaron o si fallan.
Si una prueba no puede ejecutarse, documentar el motivo y dejar la tarea
in_progress.

## 10. Uso obligatorio de TASK.json

`TASK.json` es el tablero de ejecución del proyecto.

Estados válidos: - `pending` - `in_progress` - `completed`

Procedimiento: 1. Leer dependencias de la tarea. 2. Elegir tarea pending
cuyas dependencias estén completed. 3. Antes de editar código, cambiar a
in_progress. 4. Registrar `owner_agent` y `updated_at`. 5. Implementar
solo el alcance de esa tarea. 6. Ejecutar los comandos de verificación.
7. Registrar archivos modificados, pruebas y evidencia. 8. Cambiar a
completed solo si todos los criterios se cumplen. 9. Si hay bloqueo,
mantener in_progress y describirlo en `evidence` o `notes`. 10. No
alterar el estado de tareas asignadas a otro agente sin coordinación.

Actualizar TASK.json de forma atómica y conservar JSON válido. No
eliminar tareas ni cambiar IDs estables.

## 11. Coordinación entre agentes

-   No asumir que otro agente terminó una tarea sin revisar evidencia.
-   No sobrescribir cambios no relacionados.
-   Antes de modificar una interfaz/puerto compartido, revisar
    consumidores y tareas dependientes.
-   Comunicar cambios incompatibles.
-   Mantener commits pequeños si el flujo de Git está habilitado.
-   Un agente puede proponer una tarea nueva, pero debe documentar
    motivo y dependencias.

Roles sugeridos, no obligatorios: - `domain-agent`: dominio, invariantes
y casos de uso. - `ingestion-agent`: WhatsApp, archivos y OCR. -
`rag-agent`: chunking, embeddings y recuperación. - `api-agent`:
endpoints y seguridad. - `frontend-agent`: interfaz. - `qa-agent`:
pruebas y evaluación. - `integration-agent`: composición y ejecución
E2E.

## 12. Protocolo de reporte

Al finalizar una tarea, informar: - ID y título. - Estado final. -
Archivos modificados. - Decisiones relevantes. - Pruebas ejecutadas y
resultado. - Evidencia (comandos, test names o referencias). - Riesgos o
bloqueos restantes.

## 13. Definition of Done del agente

Una tarea o ajuste solo puede declararse completed si:
- cumple todos sus criterios de aceptación;
- mantiene arquitectura e invariantes;
- incluye pruebas apropiadas y las pruebas relevantes pasan;
- **actualiza obligatoriamente la documentación correspondiente en el mismo commit (verificado automáticamente por `.githooks/pre-commit` y `.github/workflows/docs-sync-check.yml`):**

| Si el commit modifica... | Documento obligatorio en el mismo commit |
| --- | --- |
| `backend/app/domain/**` | `docs/ddd-definition/domain-model.md` |
| `backend/app/application/**` o `web/features/**` | `docs/specs/functional.md` |
| `backend/app/api/**` o `web/lib/**` | `docs/specs/contracts.md` |
| `backend/app/infrastructure/**`, `backend/app/bootstrap.py` o `supabase/migrations/**` | `docs/specs/technical.md` |
| Reglas operativas nuevas, lecciones aprendidas o flujos de agentes | `AGENTS.md` |
| Cambios en arquitectura visible, instalación, comandos o capacidades | `README.md` |
| Todo ajuste funcional/técnico que afecte agentes o contratos | `AGENTS.md`, `README.md` y `docs/specs/contracts.md` |

- migraciones y `TASK.json` están actualizados con evidencia suficiente;
- no introduce secretos ni datos sensibles.

> **Excepción controlada:** Solo para refactors internos sin cambio de comportamiento, formato o typos se puede omitir la verificación usando `SKIP_DOCS_CHECK=1` localmente o `[skip-docs]` en el mensaje del commit / etiqueta `skip-docs-check` en el PR.

## 14. Reglas operativas aprendidas en campo (No negociables)

Todo agente o desarrollador debe respetar las siguientes reglas
derivadas de incidentes y validaciones reales en el proyecto:

### Extracción financiera y anti-alucinación
-   Nunca invocar al LLM sobre mensajes que no contengan dígitos (`\d`)
    ni sobre placeholders multimedia de WhatsApp (`<image omitted>`,
    `<media omitted>`, `<video omitted>`, `<audio omitted>`,
    `<sticker omitted>`, `<multimedia omitido>`, `imagen omitida`).
-   No descartar comprobantes bancarios formales por signos `¿ ?`
    propios de la interfaz del banco (ej. `"¿A quién le llegó la plata?"`,
    `"¿De dónde salió?"`).
-   Priorizar montos con prefijo/etiqueta de moneda (`$`, `COP`,
    `Total pagado:`, `Valor del pago`) sobre años (`2026`), NITs, CUS o
    códigos de negocio, respetando formato colombiano de miles (`.`) y
    decimales (`,`).
-   Extraer la fecha real escrita en el comprobante (`21 nov 2026`,
    `DD/MM/YYYY`, `YYYY-MM-DD`); si no existe, usar la fecha actual,
    nunca una fecha fija quemada en código.
-   Usar límites de palabra (`\b`) en palabras cortas de categorización,
    detección de preguntas (`costo`/`costó`) y enrutamiento de consultas
    (`chat`, `grupo`, `telegram`) para evitar falsos positivos por
    subcadenas (ej. `"exitoso"`, `"costoso"`, `"gasolina"`, `"aguacates"`,
    `"chatarrería"`).
-   Rechazar placeholders multimedia de forma incondicional (incluso si
    aparecen dígitos junto a ellos) y verificar grounding numérico por
    rangos de caracteres sin solapamiento para que montos con separador de
    miles (`$45.000`, `1.500`) nunca validen sub-fragmentos (`45`, `1`).
-   Mantener soporte y extracción de destinatario real para comprobantes
    colombianos: **Transferencias Bre-B Bancolombia**, **Transferencias
    Bancolombia** y **Pagos PSE Bancolombia**.

### Persistencia, SQL y RAG
-   `SqlFinancialEntryRepository` debe hacer `LEFT JOIN source_items` en
    consultas de lectura para preservar `storage_path`, `source_type`
    (`image` vs `whatsapp_text`) y la evidencia original.
-   Las consultas SQL e híbridas en `AnswerQuestionUseCase` deben
    incluir desglose por categoría calculado en `Decimal` únicamente
    sobre movimientos `Approved`.
-   La ingestión debe impedir duplicados contables por hogar:
    comprobantes/imágenes se validan por hash binario `SHA-256` y por
    número único de comprobante (`Comprobante No.` / `CUS`) devolviendo
    HTTP `409 Conflict`; chats de WhatsApp omiten mensajes ya importados
    por `content_hash`.
-   La integración con Supabase Local usa `psycopg` v3 cuando
    `DATABASE_URL` inicia con `postgresql://` o `postgres://`, ejecuta
    RAG nativo vía `match_document_chunks(...)` (`VECTOR(1536)`) y
    `text_search_document_chunks(...)` (`fts_spanish` con índice `GIN`),
    activa `SupabaseStorageAdapter` real contra el bucket privado
    `family-finance-files` (incluyendo `image/webp`) cuando `SUPABASE_URL`
    y `SUPABASE_SERVICE_ROLE_KEY` están configurados, y valida
    `Authorization: Bearer <jwt>` con `SUPABASE_JWT_SECRET` (`PyJWT`)
    normalizando `X-User-Id` no-UUID mediante
    `uuid.uuid5(uuid.NAMESPACE_DNS, user_id)` en modo PostgreSQL.
-   `GET /ready` debe probar la conexión real (`SELECT 1`) y reportar el
    motor (`postgresql` o `sqlite`) sin exponer credenciales ni
    `DATABASE_URL`.

### Sincronización obligatoria de documentación (Imperativo)
-   Ningún commit o ajuste de código se considera terminado si no
    actualiza en el mismo commit los archivos obligatorios para agentes
    (`AGENTS.md`, `README.md`, `docs/specs/contracts.md`) y la
    especificación correspondiente (`docs/specs/functional.md`,
    `docs/ddd-definition/domain-model.md`, `docs/specs/technical.md`).
-   Las iteraciones de nuevas features se gestionan con la skill del
    proyecto en `.agents/skills/feature-specs/` y sus comandos
    `/feature.start`, `/feature.functional`, `/feature.technical`,
    `/feature.build`, `/feature.review` y `/feature.finish` sobre
    `docs/specs/wip/<feature-slug>/` y `docs/specs/features/<feature-slug>/`.
-   Activar el hook local en cada clon del repo con:
    `git config core.hooksPath .githooks`.

### OCR, Gemini y entorno local
-   `TesseractImageTextExtractor` debe detectar la instalación estándar
    de Windows, decodificar en `UTF-8` y usar `backend/tessdata/spa.traineddata`
    vía `--tessdata-dir` cuando exista localmente (sin requerir permisos
    de administrador en `Program Files`).
-   `bootstrap.py` debe cargar `backend/.env` automáticamente en
    ejecución normal (manteniendo `.env` en `.gitignore` y los mocks
    determinísticos cuando `force_mock_ai=True` en pruebas).
-   Los adaptadores externos de IA deben soportar `GEMINI_API_KEY` vía
    endpoint compatible de Google (`gemini-3.8-flash` /
    `gemini-3.5-flash-lite` y `gemini-embedding-001` en 1536
    dimensiones), con reintentos acotados ante `429`/`503` y mapeo
    explícito a códigos HTTP en la API (`429`, `401`, `504`, `502`).

### Integración pasiva de Telegram, PDF y Seguridad endurecida
-   **Telegram Bot API Long Polling ($0/mes, solo lectura):** los puertos
    se segregan por ISP (`MessagingUpdateSourcePort` para el worker y
    `MessagingOutboundPort` para casos de uso). El poller coordina
    exclusión mutua mediante `Database.try_advisory_lock()`, persiste
    `last_update_id = update.update_id` (sin `+ 1`; el `+ 1` se aplica
    exclusivamente en el `offset` de `getUpdates`), clasifica errores en 3
    categorías (`transitorios` -> backoff sin avanzar cursor; `configuración`
    como 401/dimensión vectorial -> no transitorios, preservan cursor y
    detienen el bucle tras `max_config_failures` sin congelar infinitamente;
    `poison/validación por ítem` -> marcan `SourceItem` `FAILED` + warning
    en lote diario y avanzan cursor) y solo envía una única confirmación
    breve al completar `/vincular <código>` en chats `group`/`supergroup`.
-   **Atomicidad, reintentos y deduplicación 3 capas sin huérfanos:**
    `SourceItem` persiste en `PENDING` y solo transita a `PROCESSED` cuando
    extracción e indexación terminan completas (`ExtractAndIndexSourceService`
    ejecuta extracción y embeddings antes de escribir en BD, con upsert
    idempotente por `source_item_id` y `chunk.id` determinístico `uuid5`).
    La Capa 1 de Telegram (`external_message_id`) y la carga manual de
    comprobantes (`ImportBatch.reset_for_retry()`) son reanudables cuando
    un intento previo quedó `FAILED`, evitando perder mensajes o bloquear
    reintentos con `409` falsos. El OCR/PDF se ejecuta con `asyncio.to_thread`
    sin bloquear el event loop y almacena extensiones canónicas según magic
    bytes.
-   **Pureza Hexagonal y DRY:** `FinancialExtractor` y `ai_exceptions.py`
    viven en `application/ports/`, `DocumentChunker` y
    `ExtractAndIndexSourceService` viven en `application/services/` (cero
    imports de `infrastructure/` en `application/`).
    `GetMovementEvidenceUrlUseCase` decide entre URL firmada y
    `/evidence-file` consultando `file_storage.supports_direct_signed_urls`
    (deshabilitando `/evidence-file` cuando hay URLs firmadas directas y
    enviando `X-Content-Type-Options: nosniff` en modo local).
-   **Seguridad Auth/RLS/Logs/IA y Hardening OWASP:** `APP_ENV` opera
    *fail-closed* a `"production"` cuando no está definida fuera de
    `pytest`; `X-User-Id` y `"user-default"` quedan restringidos a
    `APP_ENV in ("development", "test")`; nunca se aceptan tokens
    `Bearer` sin firma ni JWTs con audiencia distinta a `authenticated` o
    `role="anon"`; producción exige PostgreSQL + Supabase Storage en
    arranque (sin fallback silencioso a SQLite/local), oculta `/docs` y
    omite `"engine"` en `/ready`. CORS usa `CORS_ALLOWED_ORIGINS`,
    métodos y headers explícitos; `SecurityHeadersMiddleware` y
    `web/next.config.js` emiten cabeceras OWASP (`nosniff`, `DENY`, CSP,
    HSTS) y topes de tamaño de cuerpo (`413`); `SlidingWindowRateLimiter`
    acota endpoints costosos (`429` + `Retry-After`). La carga manual de
    comprobantes valida magic bytes y extensión canónica mediante
    `media_validation.py` (`10 MB` recibos; `5 MB` / `500` mensajes
    WhatsApp); `ManageHouseholdAccountsUseCase` exige rol `ADMIN` (`403`)
    para crear/desactivar cuentas; `ExportMovementsCsvUseCase` neutraliza
    CSV Formula Injection; `AnswerQuestionUseCase` y `QueryRouter`
    escapan delimitadores de prompt; `ExternalLLMAdapter` aplica
    `max_tokens`; todas las funciones `SECURITY DEFINER`/RPC de Supabase
    fijan `SET search_path = public` y revocan `SELECT (pairing_code_hash)`
    para clientes; `SecretRedactingLogFilter` redacta tokens, API keys,
    contraseñas en URIs y tracebacks (`exc_info`).

### UX en Frontend (`web/`)
-   No exponer jerga técnica de arquitectura (`RAG`, `SQL`, `MVP`, `OCR`,
    `LLM`, `Tesseract`, `vectores`, `whatsapp_text`, `polling`, `webhook`,
    `SHA-256`, `offset`, `bot token`) en la interfaz visible al usuario
    final; utilizar siempre lenguaje claro, natural y orientado a la
    gestión del hogar.
