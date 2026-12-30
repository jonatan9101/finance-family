# Especificación técnica

## Aplicación de finanzas familiares con extracción IA y RAG híbrido

**Versión:** 2.0\
**Stack:** Next.js, TypeScript, Python, FastAPI, Supabase, PostgreSQL,
pgvector\
**Ejecución:** local reproducible y despliegue posterior configurable

## 1. Objetivo técnico

Implementar la especificación funcional y el modelo DDD mediante un
monolito modular con Arquitectura Hexagonal. El sistema debe importar
conversaciones y comprobantes, extraer candidatos financieros, permitir
revisión humana e implementar RAG híbrido con proveedor externo de LLM y
embeddings.

## 2. Arquitectura

### 2.1 Tecnologías

  Componente                Tecnología
  ------------------------- --------------------------------
  Frontend                  Next.js + TypeScript
  Backend                   Python 3.12 + FastAPI
  Base de datos             Supabase PostgreSQL
  Auth                      Supabase Auth
  Archivos                  Supabase Storage
  Vector store              pgvector
  Búsqueda textual          PostgreSQL Full Text Search
  OCR                       Tesseract OCR (idioma español) + `PdfAndOcrTextExtractor` (`pypdf>=5.0.0`, pure Python)
  Mensajería pasiva         Telegram Bot API Oficial vía `httpx` Long Polling ($0 USD/mes, modo solo lectura)
  LLM                       API externa mediante adaptador
  Embeddings                API externa mediante adaptador
  Validación de contratos   Pydantic
  Pruebas backend           pytest
  Entorno local             Docker + Supabase CLI

La selección final de proveedor y modelos se registrará en un ADR. No se
fijan nombres comerciales como dependencia del dominio.

### 2.2 Principios

-   Hexagonal / Ports & Adapters.
-   Monolito modular.
-   DDD táctico.
-   Inyección explícita de dependencias.
-   SQL explícito donde facilite claridad y control.
-   YAGNI, KISS, DRY.
-   Sin agentes autónomos ni microservicios en MVP.

## 3. Módulos backend

-   `households`: hogar, membresías y autorización.
-   `imports`: lotes y coordinación de importación.
-   `sources`: mensajes, archivos y trazabilidad.
-   `financial_entries`: candidatos y movimientos aprobados.
-   `extraction`: reglas y extracción asistida por LLM.
-   `ocr`: adaptador Tesseract.
-   `knowledge`: chunking, embeddings e indexación.
-   `retrieval`: búsqueda híbrida.
-   `assistant`: router, contexto y generación.
-   `reporting`: consultas SQL y exportaciones.

## 4. Estructura de código

``` text
backend/
  app/
    domain/
      household/
      import_batch/
      financial_entry/
      shared/
    application/
      ports/
        repositories/
        file_storage.py
        conversation_parser.py
        image_text_extractor.py
        financial_extractor.py
        llm_provider.py
        embedding_provider.py
        retriever.py
      use_cases/
        imports/
        financial_entries/
        indexing/
        questions/
    infrastructure/
      persistence/
      storage/
      whatsapp/
      ocr/
      ai/
        llm/
        embeddings/
        retrieval/
      configuration/
    api/
      imports/
      financial_entries/
      questions/
      dependencies/
    bootstrap.py
  tests/
    unit/
    integration/
    rag/
    fixtures/
web/
  app/
  features/
    imports/
    review/
    movements/
    dashboard/
    assistant/
  components/
  lib/
supabase/
  config.toml
  migrations/
  seed.sql
docs/
  architecture/
  adr/
  evaluation/
AGENTS.md
TASK.json
```

No crear módulos vacíos. Las clases y archivos se agregan cuando exista
una responsabilidad concreta.

## 5. Puertos y adaptadores

### Puertos de aplicación

-   `HouseholdRepository`
-   `ImportBatchRepository`
-   `SourceItemRepository`
-   `FinancialEntryRepository`
-   `FileStorage`
-   `ConversationParser`
-   `ImageTextExtractor`
-   `MessagingSyncCursorRepository`
-   `MessagingUpdateSourcePort` *(ISP, lectura de polling exclusiva para el worker)*
-   `MessagingOutboundPort` *(ISP, descarga de adjuntos y confirmación única para casos de uso)*
-   `FinancialExtractor` *(ubicado en `backend/app/application/ports/financial_extractor.py`)*
-   `DocumentChunker` y `ExtractAndIndexSourceService` *(servicios puros en `backend/app/application/services/`)*
-   `LLMProvider`
-   `EmbeddingProvider`
-   `VectorRepository`
-   `TextRetriever`
-   `FinancialQueryRepository`

### Adaptadores

-   `SupabaseStorageAdapter`
-   `PostgresHouseholdRepository`
-   `PostgresImportBatchRepository`
-   `PostgresSourceItemRepository`
-   `PostgresFinancialEntryRepository`
-   `WhatsAppTxtParser`
-   `TesseractImageTextExtractor` *(solo imágenes, SRP)* y `PdfAndOcrTextExtractor` *(compositor PDF `pypdf` + fallback OCR embebido + delegación imágenes)*
-   `TelegramBotApiAdapter` *(Long Polling `allowed_updates=["message"]`, streaming `<= 10 MB`, validación de magic bytes)*, `MockMessagingGateway`, `TelegramPollingWorker` *(gestionado por FastAPI `lifespan` + `Database.try_advisory_lock()`)* y `SecretRedactingLogFilter`
-   `SqlMessagingSyncCursorRepository` *(cursor monótono `GREATEST`/`MAX`)*
-   `ExternalLLMAdapter`
-   `ExternalEmbeddingAdapter` *(con reintentos acotados ante HTTP `429`/`503`)*
-   `PgVectorRepository`
-   `PostgresFullTextRetriever`

El `bootstrap.py` compone las implementaciones concretas. Los casos de
uso dependen de puertos.

## 6. Importación y extracción

### 6.1 WhatsApp

El parser: - procesa TXT exportado voluntariamente; - reconoce fecha,
hora y remitente; - soporta mensajes multilínea y Unicode; - identifica
referencias a adjuntos; - crea SourceItems estables; - conserva el
original.

El TXT puede mencionar un archivo multimedia sin contener sus bytes. El
usuario debe aportar los adjuntos para procesarlos.

### 6.2 Imágenes

Pipeline: 1. Validar MIME real, extensión, tamaño y dimensiones. 2.
Guardar original en Storage privado. 3. Corregir orientación y aplicar
preprocesamiento moderado. 4. Ejecutar Tesseract con `spa`. 5. Persistir
texto OCR y estado. 6. Enviar texto al extractor financiero. 7. Indexar
texto para RAG.

### 6.3 Extracción híbrida

Usar reglas para patrones evidentes y LLM API para interpretación
contextual. La salida del LLM debe cumplir un JSON Schema/Pydantic
con: - movement_type; - amount; - currency; - transaction_date; -
description; - category_suggestion; - evidence_text; - event_status; -
confidence; - needs_review.

Las reglas de dominio validan el resultado. Una intención futura,
pregunta o cifra sin evidencia suficiente no se convierte en gasto
aprobado.

## 7. RAG híbrido

### 7.1 Indexación

1.  Normalizar SourceItem.
2.  Generar DocumentChunks.
3.  Calcular hash de contenido.
4.  Consultar si ya existe versión equivalente.
5.  Solicitar embeddings al proveedor externo.
6.  Persistir vector, modelo, versión y dimensión.
7.  Mantener índice Full Text Search.
8.  Marcar indexación completada.

La indexación debe ser idempotente y permitir reconstrucción al cambiar
modelo.

### 7.2 Chunking

-   Un mensaje de chat es unidad mínima.
-   Se pueden agrupar mensajes consecutivos para conservar contexto.
-   Cada chunk conserva source_item_id, hogar, fecha, remitente y tipo.
-   Texto OCR se fragmenta por bloques lógicos.
-   Tamaño y solapamiento se determinan mediante experimentación.
-   No se indexan datos que el usuario no haya autorizado.

### 7.3 Recuperación

La búsqueda combina: - similitud vectorial pgvector; - PostgreSQL Full
Text Search; - filtros de household_id; - filtros opcionales por fechas,
remitente y tipo de fuente; - fusión de rankings.

El valor de K, pesos de fusión y umbrales deben configurarse y
evaluarse, no asumirse óptimos.

### 7.4 Consulta y generación

`AnswerQuestionUseCase`: 1. valida identidad y hogar; 2. clasifica
pregunta como SQL, RAG o híbrida; 3. ejecuta consultas tipadas o
recuperación; 4. construye contexto limitado; 5. llama al LLM API; 6.
valida formato y referencias; 7. devuelve respuesta y fuentes.

El LLM no ejecuta SQL arbitrario ni operaciones de escritura. Las
consultas financieras usan repositorios SQL con parámetros y filtros
autorizados.

### 7.5 Protección contra prompt injection

-   Mensajes, documentos y OCR son datos no confiables.
-   El prompt separa instrucciones de sistema y evidencia.
-   La evidencia se delimita explícitamente como contenido citado.
-   El LLM no puede alterar household_id, permisos o herramientas
    habilitadas.
-   No se habilita ejecución arbitraria de código o SQL.
-   Se prueban instrucciones maliciosas incluidas dentro de mensajes
    importados.

## 8. Proveedor externo de IA

### 8.1 Puertos

``` python
from typing import Protocol

class LLMProvider(Protocol):
    async def generate(self, prompt: str, *, response_schema: dict | None = None) -> str:
        ...

class EmbeddingProvider(Protocol):
    async def embed(self, texts: list[str]) -> list[list[float]]:
        ...
```

Los contratos reales deben incluir metadatos de uso, errores tipados y
cancelación/timeout cuando aplique.

### 8.2 Requisitos

-   API keys solo en backend.
-   Timeout configurable.
-   Reintentos limitados con backoff para errores transitorios.
-   Manejo explícito de rate limits.
-   Validación de salida.
-   Registro de proveedor, modelo, latencia y consumo disponible.
-   Límites de tokens y tamaño de lote.
-   Redacción de datos sensibles en logs.
-   Configuración por entorno.
-   Adaptador simulado para pruebas sin consumo de API.

No enviar archivos completos cuando baste con texto relevante.
Documentar qué contenido sale del entorno local y las condiciones de
retención del proveedor.

## 9. Persistencia

Tablas funcionales: - households - household_members (con `role` `admin`/`member` y RLS endurecido vía `is_household_admin()` + `household_has_any_members()` `SECURITY DEFINER` en migración `20261229000001_telegram_group_sync.sql`) - accounts - messaging_channels (encapsulado dentro de `Household`, `provider IN ('telegram')`, `read_only = TRUE`, `UNIQUE (household_id, provider)`, `UNIQUE` parcial `(provider, external_chat_id)` activo/pausado y RLS) - messaging_sync_cursors (cursor monótono técnico, RLS cerrado a clientes) - import_batches (incluyendo índice único parcial `idx_import_batches_telegram_daily`) - source_items (incluyendo `external_message_id` único parcial y `media_group_id` indexado) - financial_entries

Tablas RAG: - document_chunks - document_embeddings

Tablas opcionales solo si se justifican: - ai_processing_records -
assistant_queries - evaluation_runs

Campos RAG mínimos: - document_chunks: id, household_id, source_item_id,
content, chunk_index, metadata JSONB, content_hash, created_at. -
document_embeddings: id, chunk_id, embedding VECTOR(N), model_name,
model_version, created_at.

N debe coincidir con la dimensión del modelo seleccionado. Crear índice
vectorial compatible con la versión de pgvector y el tamaño de datos
esperado. No elegir HNSW/IVFFlat sin considerar volumen y pruebas; para
conjuntos pequeños puede bastar búsqueda exacta.

Las funciones de búsqueda deben recibir el household_id autorizado y
filtrar antes de entregar resultados.

## 10. Seguridad

-   Supabase Auth con validación HS256 estricta (`PyJWT`): `X-User-Id` y `"user-default"` restringidos exclusivamente a `APP_ENV in ("development", "test")`; en `APP_ENV=production` se exige `SUPABASE_JWT_SECRET` (fail-fast al arrancar) y nunca se aceptan tokens `Bearer` sin firma.
-   CORS explícito vía `CORS_ALLOWED_ORIGINS` (sin wildcard `*` junto a credenciales).
-   RLS para datos expuestos (incluyendo políticas separadas de `household_members` y `messaging_channels` respaldadas por `is_household_admin()` y `household_has_any_members()`).
-   Bucket Storage privado (`SupabaseStorageAdapter` con URLs firmadas `<= 300s` y `Cache-Control: no-store`; `LocalStorageAdapter` endurecido con `Path.resolve().is_relative_to()` + prefijo `{household_id}/` y endpoint autenticado `/evidence-file` en dev/test).
-   Privacidad en logs: `httpx`/`httpcore` en `WARNING`, `SecretRedactingLogFilter` global redactando tokens Telegram (`bot***REDACTED***`) y `Bearer`, y prohibición de loguear cuerpos de chats u OCR.
-   Extracción IA endurecida: pre-calificación financiera determinística (0 llamadas LLM en dígitos no financieros), `system_instruction` + `<untrusted_source_text>` escapado y grounding determinístico del monto propuesto.
-   Validación de autorización en cada caso de uso.
-   Si se utiliza service role, no asumir que RLS protege la operación:
    comprobar explícitamente el hogar.
-   Nunca confiar en household_id recibido del cliente sin verificar
    membresía.
-   URL firmada de corta duración para archivos.
-   Validación de archivos y límites de carga.
-   API keys en secretos del servidor.
-   No incluir datos sensibles en telemetría o logs.
-   Política de retención y borrado de originales, chunks y embeddings.
-   Aislamiento probado entre hogares en SQL y RAG.

## 11. API REST

La especificación completa y vigente de rutas HTTP, headers de
autenticación, DTOs de request/response, enums compartidos y códigos de
error se mantiene en una única fuente de verdad:

-   [`docs/specs/contracts.md`](./contracts.md)

Todo cambio en `backend/app/api/**` o en los clientes de `web/lib/**`
debe actualizar `docs/specs/contracts.md` en el mismo commit para evitar
desincronización entre backend y frontend.

La respuesta de `/api/ai/questions` incluirá: - answer; - query_type; -
sources; - financial_references; - evidence_sufficient; - model_metadata
no sensible.

## 12. Procesamiento asíncrono

Para MVP se permite FastAPI BackgroundTasks, con estado persistido y
recuperación controlada. No introducir Redis/Celery/RabbitMQ
inicialmente.

La implementación debe considerar que BackgroundTasks no es una cola
durable: ante reinicio abrupto puede ser necesario recuperar lotes
Processing mediante un reconciliador al iniciar o mediante una acción de
reintento. Para producción con mayor volumen, sustituir por worker
persistente/cola.

Separar estado de importación, OCR, extracción e indexación. Reintentos
idempotentes.

## 13. AGENTS.md obligatorio

El repositorio debe contener un archivo raíz `AGENTS.md` que
contextualice a todos los agentes de IA y desarrolladores que
contribuyan al proyecto.

Debe incluir: - propósito y alcance; - stack y comandos; - arquitectura
y límites de módulos; - lenguaje ubicuo y agregados; - invariantes
financieras; - contratos de puertos; - reglas de seguridad y
privacidad; - reglas para uso de LLM/RAG; - convenciones de código y
pruebas; - restricciones YAGNI/KISS/DRY; - flujo de trabajo basado en
TASK.json; - obligación de actualizar estado de tareas; - prohibición de
marcar completado sin pruebas/evidencia; - instrucciones para no
sobrescribir trabajo ajeno; - protocolo de cambios de esquema y
migraciones; - formato de reporte de cada agente.

Los agentes deben leer `AGENTS.md` antes de modificar el repositorio. Si
existen instrucciones más específicas en subdirectorios, deben
complementar y no contradecir las reglas raíz.

### Protocolo de agentes

Cada agente: 1. Lee AGENTS.md y TASK.json. 2. Selecciona una tarea
`pending` sin dependencias incumplidas. 3. Cambia su estado a
`in_progress`, registrando agente y fecha. 4. Implementa únicamente el
alcance asignado. 5. Ejecuta pruebas relevantes. 6. Actualiza TASK.json
a `completed` solo con evidencia. 7. Registra archivos modificados,
pruebas, decisiones y bloqueos. 8. No cambia tareas ajenas salvo
coordinación explícita.

Los estados válidos serán `pending`, `in_progress` y `completed`. Si hay
bloqueo, conservar estado `in_progress` y registrar el bloqueo; no
inventar un cuarto estado.

## 14. TASK.json obligatorio

El repositorio debe incluir `TASK.json` válido como JSON. Cada tarea
tendrá: - id estable; - title; - description; - status; - owner_agent; -
dependencies; - acceptance_criteria; - verification; - evidence; -
updated_at.

El agente actualizará el estado durante el trabajo. No se permite marcar
una tarea `completed` sin satisfacer criterios y registrar
pruebas/evidencia.

## 15. Pruebas

### Unitarias

-   invariantes de Money y FinancialEntry;
-   transiciones de estado;
-   validación de extracción;
-   reglas de fecha y evento realizado/futuro;
-   chunking determinístico;
-   fusión de resultados.

### Integración

-   Supabase local;
-   migraciones;
-   Storage;
-   parser WhatsApp;
-   Tesseract;
-   proveedor IA con mock y prueba de contrato;
-   pgvector;
-   Full Text Search;
-   autorización y aislamiento por hogar.

### End-to-end

-   importar TXT;
-   obtener candidatos;
-   aprobar;
-   consultar reportes;
-   indexar;
-   preguntar mediante RAG;
-   verificar fuentes;
-   importar imagen y ejecutar OCR;
-   reiniciar backend y comprobar persistencia.

## 16. Evaluación académica

Crear `docs/evaluation/` con dataset anonimizado, protocolo y
resultados.

### Extracción

Comparar: 1. reglas; 2. LLM; 3. reglas + LLM + validación.

Medir precision, recall, F1, exactitud de importe/fecha/tipo y falsos
positivos.

### RAG

Comparar: 1. Full Text Search; 2. vector search; 3. hybrid retrieval.

Medir Recall@K, Precision@K, MRR y, si aplica, NDCG@K. Para generación
medir faithfulness, answer relevancy y exactitud de citas. Registrar
latencia y costo.

Separar evaluación de recuperación y evaluación de generación. Incluir
revisión humana y documentar versiones, prompts, parámetros y conjunto
de pruebas.

## 17. Configuración de entorno

Backend `.env` (ejemplo, sin secretos):

``` env
APP_ENV=development
SUPABASE_URL=http://127.0.0.1:54321
SUPABASE_ANON_KEY=
SUPABASE_SERVICE_ROLE_KEY=
SUPABASE_JWT_SECRET=
DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres
LLM_PROVIDER=
LLM_API_KEY=
LLM_MODEL=
EMBEDDING_PROVIDER=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=
EMBEDDING_DIMENSION=
OCR_LANGUAGE=spa
STORAGE_BUCKET=family-finance-files
```

Frontend `.env.local`:

``` env
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
NEXT_PUBLIC_SUPABASE_ANON_KEY=
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

Nunca colocar API keys de LLM o embeddings en variables `NEXT_PUBLIC_*`.

## 18. Definition of Done

-   [ ] El repositorio tiene AGENTS.md y TASK.json.
-   [ ] Un desarrollador puede iniciar el entorno local desde README.
-   [ ] Migraciones habilitan pgvector y crean tablas/políticas.
-   [ ] Importación TXT funciona.
-   [ ] OCR de imagen funciona.
-   [ ] Extracción con LLM API valida esquemas.
-   [ ] La aprobación humana es obligatoria.
-   [ ] Indexación es idempotente.
-   [ ] Búsqueda textual y vectorial funcionan.
-   [ ] QueryRouter diferencia SQL, RAG e híbrida.
-   [ ] Respuestas muestran fuentes.
-   [ ] Aislamiento por hogar probado.
-   [ ] Manejo de fallos y rate limits probado.
-   [ ] Pruebas automatizadas pasan.
-   [ ] Evaluación académica documentada.
-   [ ] Costos y latencias medidos.

## 19. Decisiones excluidas del MVP

No implementar microservicios, agentes autónomos, entrenamiento propio,
fine-tuning, colas distribuidas, base vectorial externa, CQRS, Event
Sourcing ni ejecución libre de SQL por el LLM.

## 20. Especificaciones técnicas refinadas en implementación

### 20.1 Barrera determinística anti-alucinación y extractor de reglas
-   `HybridFinancialExtractor.extract_candidate` rechaza de forma
    determinística (sin invocar al LLM) todo texto sin dígitos (`\d`) y
    todo placeholder multimedia de WhatsApp (`<image omitted>`,
    `<media omitted>`, `<video omitted>`, `<audio omitted>`,
    `<sticker omitted>`, `<document omitted>`, `<multimedia omitido>`,
    `imagen omitida`), evitando alucinaciones y consumo innecesario de
    cuota.
-   `WhatsAppTxtParser` clasifica los placeholders multimedia en inglés
    y español como adjuntos.
-   `RuleBasedExtractor`:
    -   Distingue comprobantes bancarios formales (`pago exitoso`,
        `el pago fue exitoso`, `pagos pse`, `transferencia exitosa`,
        `comprobante no`, `valor del pago`, `total pagado`) para no
        descartarlos por signos `¿ ?` de la interfaz bancaria.
    -   Prioriza montos con prefijo o etiqueta de moneda (`$`, `COP`,
        `Total pagado:`, `Valor del pago`) sobre años calendario
        (`2000`–`2099`), NITs, CUS o códigos de negocio, soportando
        formato numérico colombiano (`4.622.596,47`).
    -   Extrae la fecha real desde el texto en español (`21 nov 2026`,
        `DD/MM/YYYY`, `YYYY-MM-DD`) con fallback a `date.today()`.
    -   Aplica límites de palabra (`\b`) en palabras cortas de
        categorización para evitar falsos positivos por subcadenas.

### 20.2 Persistencia y trazabilidad de origen (`LEFT JOIN source_items`)
-   `SqlFinancialEntryRepository.get_by_id` y `list_entries` ejecutan
    `LEFT JOIN source_items` para hidratar `SourceReference` con
    `storage_path` y texto de evidencia real (`extracted_text` /
    `original_text`), garantizando que la API distinga correctamente
    `source_type = "image"` frente a `"whatsapp_text"`.

### 20.3 Agregación SQL por categoría en `AnswerQuestionUseCase`
-   `_handle_sql_query` y `_handle_hybrid_query` calculan el desglose
    de gastos `Approved` por categoría usando `Decimal` y normalización
    Unicode `NFD` (insensible a tildes), exponiendo
    `expenses_by_category` en `sql_data` y en el contexto híbrido.

### 20.4 OCR Tesseract en Windows y modelo local `spa`
-   `TesseractImageTextExtractor` resuelve automáticamente la ruta
    estándar de Windows (`C:\Program Files\Tesseract-OCR\tesseract.exe`),
    decodifica la salida en `UTF-8` (`errors="replace"`) y pasa
    `--tessdata-dir backend/tessdata` automáticamente cuando existe
    `backend/tessdata/spa.traineddata`.

### 20.5 Integración con Google Gemini, `.env` y resiliencia HTTP
-   `bootstrap.py` carga automáticamente `backend/.env` (ignorado por
    Git) cuando `force_mock_ai=False`, manteniendo mocks determinísticos
    en pruebas automatizadas.
-   Soporte nativo para `GEMINI_API_KEY` contra el endpoint compatible
    de Google (`https://generativelanguage.googleapis.com/v1beta/openai`):
    -   LLM: `gemini-3.8-flash` / `gemini-3.5-flash-lite` con
        `response_format: {"type": "json_object"}` para salidas
        estructuradas validadas con Pydantic.
    -   Embeddings: `gemini-embedding-001` con `dimensions: 1536`.
-   `ExternalLLMAdapter` aplica reintentos acotados con espera
    progresiva ante respuestas `429` y `503`.
-   El router `/api/households/{id}/ai/ask` mapea explícitamente
    excepciones de IA a códigos HTTP semánticos (`429`, `401`, `504`,
    `502`).

### 20.6 Cuentas familiares (`accounts`) y asentamiento obligatorio
-   **Modelo DDD (Aggregate Boundary):** `Account` vive encapsulada en
    `backend/app/domain/household/account.py` como entidad local del
    Aggregate Root `Household`. No existe un `AccountRepository`
    independiente; `SqlHouseholdRepository` persiste y reconstruye el
    agregado `Household` junto con sus cuentas de forma atómica.
-   **Esquema de base de datos:**
    -   Nueva tabla `accounts (id, household_id, name, account_type,
        currency, institution, last4, status, created_at, updated_at)`
        con índice por `household_id` y restricción de unicidad lógica
        en el agregado.
    -   Columna `account_id` en `financial_entries` (FK a `accounts.id`)
        migrada de forma idempotente en SQLite (`ALTER TABLE` seguro) y
        en migración SQL de Supabase (`supabase/migrations/`).
-   **Detección automática de cuenta en ingestión:**
    `Household.match_account_from_text(text)` identifica la cuenta
    activa sugerida priorizando (1) los últimos 4 dígitos en la sección
    de origen (`Producto origen`, `¿De dónde salió?`, `Cuenta origen`,
    patrones `[*+•xX]{1,4}\s*(\d{4})`) para evitar falsas coincidencias
    con cuentas destino, y (2) coincidencias por nombre o entidad de
    cuenta en mensajes de WhatsApp. Tanto `ImportReceiptUseCase` como
    `ImportWhatsAppUseCase` invocan este método para pre-asignar
    `candidate.account_id` manteniendo el movimiento en estado `Pending`.
-   **Validación en casos de uso:**
    -   `ApproveFinancialEntryUseCase` exige una cuenta activa validada
        vía `household.require_active_account(account_id)` antes de
        invocar `entry.approve(user_id, account_id=...)`.
    -   `CorrectFinancialEntryUseCase` permite asignar/cambiar
        `account_id` validando vía `household.require_active_account`.
-   **API REST:**
    -   `GET /api/households/{id}/accounts` y
        `POST /api/households/{id}/accounts` (creación vía
        `household.add_account(...)`).
    -   `POST /api/households/{id}/movements/{entry_id}/approve` acepta
        `account_id` opcional en el body (si la entrada no tiene uno,
        puede tomarlo del body o fallar con `400` si falta).
    -   `GET /api/households/{id}/reports/summary` incluye el desglose
        de saldo oficial por cuenta (`balance_by_account`).

### 20.7 Deduplicación e idempotencia en ingestión
-   `SourceItemRepository` expone `find_by_content_hash(household_id,
    content_hash)` (indexado por `idx_source_items_hh_hash`) y
    `find_by_extracted_substring(household_id, token)`.
-   `ImportReceiptUseCase` valida en doble capa antes de persistir:
    1. Hash binario `SHA-256` exacto de `file_bytes` en el hogar.
    2. Identificador único de comprobante (`Comprobante No.` o `CUS`)
       extraído del OCR.
    Ante duplicado lanza `DuplicateImportApplicationException`, mapeado
    a **HTTP `409 Conflict`** tanto en `POST /api/households/{id}/imports/receipt`
    como en `POST /api/households/{id}/imports/whatsapp`.
-   `ImportWhatsAppUseCase` filtra mensajes duplicados por
    `content_hash` dentro del hogar antes de persistir, extraer
    candidatos o generar embeddings.

### 20.8 Integración real con Supabase Local (PostgreSQL, pgvector, FTS español, RLS, Storage privado y JWT)
-   **Migración de paridad y RLS (`supabase/migrations/20261219000001_parity_rls_and_storage.sql`):**
    -   Añade en `public.source_items` las columnas `line_number INT`,
        `is_system_message BOOLEAN NOT NULL DEFAULT FALSE`,
        `attachment_name TEXT` y el índice `idx_source_items_hh_hash(household_id, content_hash)`.
    -   Agrega las políticas RLS faltantes sobre `public.accounts`
        (`public.is_household_member(household_id)`), `public.household_members`
        (`user_id = auth.uid() OR public.is_household_member(household_id)`) y
        `storage.objects` (restringiendo el bucket privado
        `family-finance-files` al prefijo `{household_id}/...` validado por
        `public.storage_object_household_allowed(name)`).
    -   Habilita `image/webp` en `storage.buckets` (`family-finance-files`) y
        en `FileValidationRule` (`backend/app/application/ports/file_storage.py`).
-   **Persistencia dual PostgreSQL (`psycopg` v3) / SQLite:**
    -   `Database` detecta esquemas `postgresql://` / `postgres://`, adapta
        placeholders (`?` → `%s`), gestiona conexiones/transacciones con
        `psycopg` (`row_factory=dict_row`) sin fugas y mantiene SQLite
        (`:memory:`) para pruebas unitarias rápidas.
    -   `bootstrap.py` conecta automáticamente `DATABASE_URL` en ejecución
        normal (`force_mock_ai=False`) y conserva SQLite cuando se pasa
        `db_path` explícito o `force_mock_ai=True`.
    -   Todos los repositorios (`SqlHouseholdRepository`,
        `SqlImportBatchRepository`, `SqlSourceItemRepository`,
        `SqlFinancialEntryRepository`) soportan tipos nativos PostgreSQL
        (`UUID`, `NUMERIC`/`Decimal`, `DATE`, `TIMESTAMPTZ`, `BOOLEAN`),
        usan `ON CONFLICT (household_id, user_id) DO NOTHING`, `ILIKE`
        para deduplicación OCR y preservan `LEFT JOIN source_items`.
    -   `GET /ready` ejecuta `container.db.ping()` (`SELECT 1`) y reporta
        `engine` (`postgresql` o `sqlite`) sin exponer credenciales ni
        `DATABASE_URL`.
-   **RAG nativo en PostgreSQL (`pgvector` + FTS español):**
    -   En modo PostgreSQL, `SqlVectorRepository` persiste
        `public.document_chunks.metadata` como `JSONB` y
        `public.document_embeddings.embedding` como `VECTOR(1536)` (de forma
        idempotente), y consulta similitud coseno mediante
        `public.match_document_chunks(...)` filtrando por `household_id` en SQL.
    -   `SqlTextRetriever` consulta `public.text_search_document_chunks(...)`
        apoyado en la columna generada `fts_spanish` e índice `GIN`
        (`idx_document_chunks_fts`), aislando por `household_id` en SQL.
-   **Supabase Storage privado real (`SupabaseStorageAdapter`):**
    -   Implementado con `httpx` contra la REST API de Supabase Storage
        (`/storage/v1/object/{bucket}/{household_id}/...` y
        `/storage/v1/object/sign/{bucket}/{path}`) para `save_file`,
        `get_file`, `get_signed_url` y `delete_file`, con validación de
        MIME/tamaño y protección contra path traversal.
    -   Activado automáticamente en `bootstrap.py` cuando `SUPABASE_URL` y
        `SUPABASE_SERVICE_ROLE_KEY` están configurados (`LocalStorageAdapter`
        queda únicamente como fallback en pruebas/entornos sin credenciales).
-   **Auth JWT de Supabase y compatibilidad UUIDv5:**
    -   `backend/app/api/dependencies.py` valida firmas HS256 con `PyJWT`
        sobre `Authorization: Bearer <jwt>` cuando `SUPABASE_JWT_SECRET`
        está configurado, extrayendo `sub` (UUID) y devolviendo `401` ante
        tokens inválidos o expirados.
    -   En modo PostgreSQL, los identificadores locales no-UUID enviados
        en `X-User-Id` (ej. `user-default`, `user-family-admin`) o en
        `POST /api/households/{id}/members` se normalizan determinísticamente
        con `uuid.uuid5(uuid.NAMESPACE_DNS, user_id)` para compatibilidad
        directa con `household_members.user_id UUID` y `auth.uid()`.

### 20.9 Escucha pasiva de Telegram, atomicidad de ingesta y endurecimiento IA/OCR
-   **Atomicidad e idempotencia reanudable (`ExtractAndIndexSourceService`, `IngestTelegramMessageUseCase`, `ImportReceiptUseCase`):**
    -   `SourceItem` se persiste inicialmente en `ProcessingStatus.PENDING` y transita a `PROCESSED` únicamente tras completar extracción e indexación (`mark_failed()` en caso de error, conservando el objeto referenciado en Storage sin punteros huérfanos).
    -   `ExtractAndIndexSourceService.process_items` ejecuta todas las llamadas externas (`extractor.extract_candidate` y `embedding_provider.embed`) antes de escribir en `financial_entries` y `document_chunks`/`document_embeddings`, aplicando upsert idempotente por `source_item_id` y `chunk.id` determinístico (`uuid5`).
    -   La Capa 1 de Telegram (`external_message_id`) reanuda ítems previos no `PROCESSED`, y `ImportReceiptUseCase` reactiva lotes previos `FAILED` mediante `ImportBatch.reset_for_retry()`, rechazando `ocr_result.is_success == False` con HTTP `422` y sanitizando `error_summary`.
-   **Taxonomía de errores en `TelegramPollingWorker` y API:**
    -   `_is_transient_error` evalúa subtipos específicos primero: `LLMRateLimitException`, `LLMTimeoutException`, `TransientMessagingError` y errores 5xx/red son transitorios (no avanzan `last_update_id`, aplican backoff exponencial con jitter); `LLMAuthenticationException` y `EmbeddingDimensionMismatchException` son errores de configuración no transitorios (`_is_configuration_error`, preservan `last_update_id` y detienen `run_loop` limpiamente tras `max_config_failures`); `LLMValidationException`, `LLMClientErrorException`, `DomainException` y medios corruptos aíslan el ítem (`FAILED` + advertencia en lote diario) y avanzan `last_update_id = update.update_id`.
    -   `ExternalLLMAdapter` y `ExternalEmbeddingAdapter` comparten backoff exponencial con jitter ante `429`/`503`, sin incluir texto crudo del modelo en excepciones, y `backend/app/api/error_handlers.py` unifica el mapeo HTTP `429`/`401`/`504`/`502` en `/ai/ask` e `/imports/*`.
-   **OCR asíncrono, extensiones canónicas y anti-alucinación:**
    -   Las llamadas a `ImageTextExtractor.extract_text` se ejecutan mediante `asyncio.to_thread` para no bloquear el event loop de FastAPI, y los adjuntos de Telegram se almacenan con extensión canónica derivada de magic bytes (`.jpg`, `.png`, `.webp`, `.pdf`).
    -   `HybridFinancialExtractor` rechaza incondicionalmente placeholders multimedia (incluso con dígitos), ejecuta `has_financial_signal` antes de `RuleBasedExtractor` y `LLMProvider`, valida/normaliza moneda, fecha y categoría en `RawExtractionSchema`, y verifica grounding numérico por spans sin solapamiento (`$45.000` nunca valida `45`). `RuleBasedExtractor` y `QueryRouter` aplican límites de palabra `\b`.
    -   `GET /movements/{entry_id}/evidence-file` queda deshabilitado (`404`) cuando `file_storage.supports_direct_signed_urls` es `True` y envía `X-Content-Type-Options: nosniff` en modo local.

### 20.10 Endurecimiento de Ciberseguridad OWASP (Web, API y LLM Top 10)
-   **Fail-Closed Auth & Producción (`dependencies.py`, `main.py`):** `get_app_env()` resuelve *fail-closed* a `"production"` cuando `APP_ENV` no está definida fuera de `pytest`; `validate_production_infrastructure_config()` exige PostgreSQL (`DATABASE_URL`), `SUPABASE_URL`, `SUPABASE_SERVICE_ROLE_KEY` y `SUPABASE_JWT_SECRET` al iniciar en producción (impidiendo fallback silencioso a SQLite o disco local). `_extract_subject_from_jwt` verifica audiencia (`aud="authenticated"` / `SUPABASE_JWT_AUDIENCE`), emisor (`SUPABASE_JWT_ISSUER`) y rechaza `role="anon"`. En producción, `/docs`, `/redoc` y `/openapi.json` retornan `404` y `/ready` omite el campo `"engine"`.
-   **Cabeceras HTTP, CORS, Body Limits y Rate Limiting (`main.py`, `rate_limit.py`, `web/next.config.js`):** `SecurityHeadersMiddleware` (middleware ASGI puro) añade `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy`, `Content-Security-Policy` y `Strict-Transport-Security`, además de rechazar solicitudes por encima del techo de tamaño (`413`) antes de parsear multipart/JSON. `CORSMiddleware` restringe métodos y headers explícitamente. `SlidingWindowRateLimiter` aplica límites por usuario/IP con `429` + `Retry-After` en endpoints costosos (`/ai/ask`, `/imports/*`, `/pairing-code`, `/exports/csv`, creación de hogares/cuentas/miembros). `web/next.config.js` añade cabeceras defensivas equivalentes y `poweredByHeader: false`.
-   **RBAC en Cuentas, Validación Binaria DRY y CSV seguro (`manage_household_accounts_use_case.py`, `media_validation.py`, `export_movements_csv_use_case.py`):** `ManageHouseholdAccountsUseCase` exige rol `HouseholdRole.ADMIN` (`403`) para crear o desactivar cuentas. `media_validation.py` centraliza la detección de magic bytes (`JPEG`/`PNG`/`WEBP`/`PDF`), canonización de nombres de archivo y límites (`10 MB` comprobantes, `5 MB` / `500` mensajes WhatsApp) compartidos por carga manual y Telegram; `TesseractImageTextExtractor` usa extensiones temporales seguras y nunca filtra `stderr` ni rutas internas al cliente. `ExportMovementsCsvUseCase` neutraliza celdas con prefijos de fórmula (`=`, `+`, `-`, `@`, `\t`, `\r`) y emite `Cache-Control: no-store` + `Content-Disposition` sanitizado.
-   **Defensa LLM/RAG (`answer_question_use_case.py`, `query_router.py`, `external_llm.py`):** `AnswerQuestionUseCase` neutraliza etiquetas delimitadoras (`</context_evidence>`, `</user_question>`, `<system>`) tanto en evidencia recuperada y remitentes como en la pregunta del usuario; `QueryRouter` aplica `ROUTER_SYSTEM_INSTRUCTION` + `<user_question>`; `ExternalLLMAdapter` limita las respuestas mediante `max_tokens` (`LLM_MAX_TOKENS`, acotado `128..4096`).
-   **RLS y Seguridad PostgreSQL (`supabase/migrations/20261230000001_owasp_security_hardening.sql`):** Fija `SET search_path = public` en `is_household_member`, `storage_object_household_allowed`, `match_document_chunks` y `text_search_document_chunks`; restringe `INSERT`/`UPDATE`/`DELETE` de `public.accounts` y `UPDATE`/`DELETE` de `public.households` a `is_household_admin()`; revoca `SELECT (pairing_code_hash)` en `public.messaging_channels` para roles `authenticated` y `anon`.
-   **Logs y Telegram endurecidos (`log_security.py`, `handle_telegram_channel_event_use_case.py`, `manage_telegram_channel_use_case.py`):** `SecretRedactingLogFilter` redacta tokens Telegram, `Bearer`, llaves Gemini (`AIza...`), OpenAI (`sk-...`), JWTs, contraseñas en URIs, headers `apikey` y excepciones/tracebacks (`exc_info`). Los códigos `/vincular` pasan a 8 caracteres Base32 (`FAM-XXXXXXXX`), `PairingRateLimiter` agrega cuota global contra fuerza bruta distribuida y `_handle_chat_migration` bloquea colisiones entre hogares.
