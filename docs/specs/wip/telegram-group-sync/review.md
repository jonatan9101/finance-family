# Informe de Revisión QA y Arquitectura — `telegram-group-sync`

> Revisión ejecutada con la skill `/feature.review` (`.agents/skills/feature.review/SKILL.md`).
> **Resultado global:** `Se recomienda ajustar` — **5 Altas, 5 Medias, 6 Bajas (16 hallazgos únicos)**.
> **Modo de ejecución:** solo lectura sobre código y base de datos local temporal; **no se modificó código ni `tasks.json`**.

---

**Resumen general del commit**

- **Objeto de revisión:** feature `telegram-group-sync` (13 tareas WIP `task-001`…`task-013` marcadas `completed` en `docs/specs/wip/telegram-group-sync/tasks.json`), implementación **sin commitear** en working tree sobre rama local `main`, commit base `857aa48`. `PR_LINK = N/A — revisión sobre rama local`.
- **Contaminación de alcance en el diff:** el working tree mezcla `INFRA-001` previo (`TASK.json` raíz añade `INFRA-001` `completed` de `integration-agent`, migración no trackeada `supabase/migrations/20261219000001_parity_rls_and_storage.sql` y parte de cambios Supabase Auth/Storage/RLS) y tooling untracked `.agents/skills/*`. Estos elementos no se juzgan como defectos de la feature salvo interacción directa, pero deben separarse al commitear.
- **Método en dos rondas determinísticas:**
  - *Ronda 1 (subagentes QA reales, solo lectura):* `qa-critical` y `qa-pragmatic` en paralelo, y `qa-conciliador` sobre ambos reportes. La primera pasada larga de Crítico/Pragmático se truncó por el límite de salida de herramienta (~2.800 caracteres), por lo que se re-ejecutaron con formato compacto obligatorio y sus reportes llegaron **íntegros**, seguidos del Conciliador completo. Veredicto unánime en Ronda 1: **`Se recomienda ajustar`**.
    - *Crítico:* 6 bloques Alta (cliente API ignorado, atomicidad+Capa 1 Telegram, clasificación errores worker+extractor, recibos parciales/409) y Medias (API 500, grounding, OCR bloqueante, OCR fallido/extensión, carrera UI).
    - *Pragmático:* 3 Altas (cliente API, pérdida Telegram, bloqueo infinito por 401/JSON/config); bajó a Media recibos parciales, moneda inválida LLM, OCR bloqueante; y a Baja grounding/placeholder, carrera UI y mapeo HTTP de importación.
    - *Conciliador:* propuso 5A/6M/6B, pero **duplicó recibos como A5 y M1** y escribió 3 rutas inexactas.
  - *Ronda 2 (verificación cruzada propia con sondas reales y lectura línea a línea):* se ejecutaron sondas reproducibles contra SQLite real, repositorios SQL reales, `TelegramPollingWorker`, `ImportReceiptUseCase`, `HybridFinancialExtractor` y `RuleBasedExtractor` (con directorios temporales auto-limpiados), se verificó preexistencia con `git show HEAD:...` y se corrigió la conciliación:
    - Se **fusionó A5+M1 en una sola Alta (A5)** tras probar que un fallo transitorio del LLM deja **0 candidatos** y bloquea para siempre el reintento del archivo con HTTP 409.
    - Se corrigieron las 3 rutas del Conciliador (`use_cases/households/manage_household_members_use_case.py`, `application/use_cases/questions/query_router.py`, `web/features/imports/TelegramChannelCard.tsx`).
    - Se descartaron falsos positivos verificados (ver más abajo) y se etiquetó cada hallazgo como **introducido por la feature**, **preexistente en superficie afectada** o **mixto**.
    - Resultado final conciliado y verificado: **5 Altas, 5 Medias, 6 Bajas (16 hallazgos únicos)**.

- **Verificación ejecutada y resultados reales:**

  | Comando | Resultado | Observación |
  | --- | --- | --- |
  | `backend\.venv\Scripts\python.exe -m pytest backend/tests/ -q` | **199 passed in 11.53s** | Warning cosmético de `pytest-asyncio` por `asyncio_default_fixture_loop_scope` sin fijar. |
  | `pytest backend/tests/integration/test_supabase_local_integration.py -v --tb=short` | **7 passed** | Contra Supabase Local real, RLS bajo rol `authenticated` (`SET LOCAL ROLE authenticated` + `request.jwt.claim.sub`), `pgvector` y FTS operativos. Salvedad menor: el fixture re-aplica manualmente `20261229` sobre la BD local además de la migración en disco. |
  | `npm run typecheck --prefix web` | **exit 0** | Pasa **solo localmente** porque existe `web/lib/api.ts` en disco pero ignorado por Git. |
  | `npm run build --prefix web` | **exit 0 (solo local)** | Falla en cualquier clon limpio por ausencia de `web/lib/api.ts` en Git (ver Alta 1). |
  | Revisión de `.github/workflows/` | Solo `docs-sync-check.yml` | No hay job de `pytest` ni de `npm run build` en checkout limpio. |

- **Sincronización documental:** los documentos obligatorios de `AGENTS.md` §13 (`docs/ddd-definition/domain-model.md`, `docs/specs/functional.md`, `docs/specs/contracts.md`, `docs/specs/technical.md`, `AGENTS.md`, `README.md`, `docs/local/local_deploy.md` y ADRs nuevos en `docs/adr/`) **sí están presentes y modificados** en el working tree. Las desviaciones son de correspondencia código↔texto y de evidencia de cierre:
  - `tasks.json:368-395` (`task-010`) declara `web/lib/api.ts` en `files_modified` y evidencia de actualización estando no trackeado.
  - `contracts.md:133` / `technical.md:185` limitan `evidence-file` a almacenamiento local, pero el endpoint está expuesto siempre.
  - `technical.md:316-320` promete orden de pre-calificación antes de reglas, rechazo de placeholders y lista cerrada de indicadores que el código no cumple del todo.
  - `technical.md:334` afirma backoff exponencial con jitter que `external_llm.py:89` no tiene (usa `1.5 * (attempt + 1)` lineal).
  - `contracts.md:116-117` no lista los códigos de error que realmente pueden salir de `/imports/*` (hoy caen en 500 no documentado).

**Lo que está bien**

- **Pureza DDD y Hexagonal verificada:** 0 imports de FastAPI, `httpx`, SDKs, `infrastructure` o `application` en `backend/app/domain/`; 0 imports de `infrastructure` en `backend/app/application/`. `Money` exige `Decimal` y rechaza `float` (`backend/app/domain/shared/money.py:23,78`). `FinancialEntry.create_candidate` siempre inicia `Pending` (`hybrid_extractor.py:252-254`).
- **Aggregate Roots y encapsulación:** `Household` es el único punto de mutación de cuentas (`household.py:324`), miembros/roles y canales (`messaging_channels.append` solo en `household.py:188`); **no existe `MessagingChannelRepository`** (`AGENTS.md` §5 cumplido). `MessagingChannel` mantiene `read_only=True` protegido (`messaging_channel.py:30,44-46`) y transiciones de estado en métodos de entidad (`messaging_channel.py:51-136`), con `AdminRoleRequiredException` → HTTP 403 para no administradores. Los handlers de `main.py` no colisionan (`InvariantViolationException`→400 en `:61-65`, `ChannelAlreadyLinkedException`→409 en `:69-72`, clases hermanas bajo `DomainException`).
- **DIP, ISP y DRY:** puerto `FinancialExtractor` en `application/ports/financial_extractor.py:6-11`; puertos de mensajería segregados (`MessagingUpdateSourcePort` para el worker en `telegram_polling_worker.py:88-109` y puerto de salida aparte); `DocumentChunker` y `ExtractAndIndexSourceService` en `application/services/`; composición explícita en `bootstrap.py`. Uso de `file_storage.supports_direct_signed_urls` (`get_movement_evidence_url.py:82`) evita `isinstance` en aplicación. El refactor de `ImportWhatsAppUseCase` hacia `ExtractAndIndexSourceService` preserva el comportamiento previo y elimina duplicación. Escapado de `%`, `_`, `\` con `ESCAPE '\'` en búsqueda por substring de CUS (`technical.md:36` cumplido).
- **Seguridad, autenticación, RLS y almacenamiento:** JWT fija `algorithms=["HS256"]` (`dependencies.py:56`), `verify_aud=False` y `require=["sub","exp"]` según `contracts.md`; `validate_auth_startup_config()` se ejecuta en `lifespan` (`main.py:33`) y falla el arranque fuera de `development`/`test` sin `SUPABASE_JWT_SECRET`. `X-User-Id` solo en dev/test según spec; CORS explícito sin wildcard. RLS nuevo (`20261229`) usa `is_household_admin()` y `household_has_any_members()` `SECURITY DEFINER` y está probado bajo rol `authenticated` real; migraciones previas no fueron editadas. Storage privado, URL firmada TTL ≤300s (`get_movement_evidence_url.py:19,80`), anti path-traversal con `resolve()`/`is_relative_to` y prefijo `{household_id}/` verificado (sin IDOR cross-hogar en `evidence-url` ni `evidence-file`). `ReviewView` carga rutas relativas con `fetchAuthenticatedEvidenceBlob` anteponiendo `API_BASE_URL` (`ReviewView.tsx:81`) y el backend envía `Cache-Control: no-store` (`movements.py:192,228`).
- **Bot Telegram, pairing y resiliencia base (happy path):** `last_update_id` persiste `update.update_id` sin `+1` y el `+1` solo se aplica al construir `offset` de `getUpdates`; advisory lock en `Database.try_advisory_lock()` (`database.py:141`) con worker secundario inactivo tal como exige `technical.md:352`; logs del worker imprimen solo `exc.__class__.__name__` y `update_id`, sin contenido de chat (`telegram_polling_worker.py:167-178,213-218`). Canal pausado se descarta en memoria vía `channel.is_listening()` sin persistir ni llamar IA (`technical.md:307`). Adaptador `send_message` real no lanza (`technical.md:158` respetado). Dedup feliz por `external_message_id` + `SHA-256` + `Comprobante No.`/`CUS` funciona en happy path y `save_file` ocurre tras superar las 3 capas. Lote diario `source_type = TELEGRAM_TEXT` para texto y adjuntos está explícitamente diseñado en `technical.md:109,461`. Migración a supergrupo (`migrate_to_chat_id`) cubierta.
- **UX y lenguaje ubicuo visible:** etiquetas naturales sin jerga técnica (`AnswerQuestionUseCase` mapea `"Grupo de Telegram"`, `"Comprobante de Telegram"`, etc., `technical.md:344` cumplido; `ReviewView.tsx:418` usa `formatSourceTypeLabel`). `TelegramChannelCard.tsx` oculta acciones de administración a `can_manage=false` (`:235,288`), informa *"Solo el administrador del hogar..."*, tiene confirmación inline de desvinculación, cuenta atrás de 10 minutos y estados `loading`/`error`.

**Hallazgos / acciones de mejora**

## Prioridad Alta — bloqueantes antes de piloto real o entrega

### A1. Cliente HTTP `@/lib/api` nunca versionado y silenciosamente ignorado por `.gitignore` (`task-010` `completed` con evidencia no reproducible)

- **Prioridad:** Alta
- **Ubicación:** `.gitignore:14` (`lib/`); `web/lib/api.ts` (archivo local no trackeado); `docs/specs/wip/telegram-group-sync/tasks.json:368-395` (`task-010`, incluye `"web/lib/api.ts"` en `:389` y evidencia `"Updated web/lib/api.ts..."` en `:395`); consumidores `web/app/page.tsx:8`, `web/features/assistant/AssistantView.tsx:4`, `web/features/dashboard/DashboardView.tsx:4`, `web/features/imports/ImportView.tsx:4`, `web/features/imports/TelegramChannelCard.tsx:8`, `web/features/review/ReviewView.tsx:4`; `web/tsconfig.json` (`"paths": {"@/*": ["./*"]}`).
- **Problema que resuelve:**
  - `git check-ignore -v web/lib/api.ts` devuelve `.gitignore:14:lib/` (regla de Python sin anclar a raíz).
  - `git log --all -- web/lib/` está vacío: nunca se trackeó en ninguna rama, ni siquiera en el commit inicial `8a24113`.
  - Los 6 componentes `.tsx` versionados importan `@/lib/api` y `tsconfig.json` lo resuelve a `web/lib/api.ts`, por lo que `npm ci && npm run typecheck && npm run build` **falla en cualquier clon limpio**; local pasa solo porque tu disco tiene el archivo (426 líneas).
  - **Origen:** la ausencia en Git ya existía en `HEAD` (`web/app/page.tsx` no está modificado y ya importaba `@/lib/api`), pero la feature añade métodos y tipos al archivo invisible y **certifica falsamente `task-010` como `completed`** con ese archivo en `files_modified`. `.githooks/pre-commit` además espera cambios en `web/lib/` hacia `contracts.md`.
- **Por qué mejora el diseño o la mantenibilidad:** garantiza reproducibilidad de la arquitectura frontend↔backend (`contracts.md` materializado en cliente versionado), evita trabajar sobre un contrato compartido inexistente en el repositorio y alinea la evidencia de `tasks.json` con el contenido real de Git.
- **Cómo podría implementarse:**
  - Cambiar en `.gitignore` `lib/` y `lib64/` por rutas ancladas `/lib/` y `/lib64/` (o añadir `!/web/lib/` y `!/web/lib/**` después de la regla), verificar que `git check-ignore -v web/lib/api.ts` ya no produce salida y ejecutar `git add web/lib/api.ts`.
  - Añadir `.github/workflows/ci.yml` que en checkout limpio ejecute `pytest backend/tests/` y `npm ci`, `npm run typecheck`, `npm run build` en `web/`.
  - Auditar con `git ls-files` los `files_modified` de las 13 tareas antes de commitear.

### A2. Ingesta de Telegram no atómica + dedup Capa 1: un reintento transitorio pierde permanentemente mensajes y borra adjuntos sin borrar su registro

- **Prioridad:** Alta
- **Ubicación:** `backend/app/application/use_cases/channels/ingest_telegram_message_use_case.py:138-145` (Capa 1 `duplicate_skipped`), `:323-340` y `:357-363` (adjuntos; `SourceItem` guardado en `:330` antes de `process_items` en `:332`, `delete_file` en `:360`), `:390-403` (texto: `PROCESSED` en `:390`, `save` en `:393` antes de `process_items` en `:395`); `backend/app/application/services/extract_and_index_source_service.py:59-84` (`financial_entry_repo.save` en `:68` antes de `embedding_provider.embed` en `:77`, e `embed` de `all_chunks` único al final en `:77`); `backend/app/domain/source_item/source_item.py:28,49-55` (`mark_processed`/`mark_failed` ignorados); `backend/app/infrastructure/messaging/telegram_polling_worker.py:163-172`.
- **Problema que resuelve:**
  - El caso de uso marca `SourceItem` `PROCESSED` por constructor antes de extraer/indexar y persiste la fila. Cuando `process_items` lanza un error transitorio (`429` LLM o fallo de embeddings), el worker no avanza `last_update_id` en el primer intento (`worker.py:166-172`). En el reintento, Capa 1 (`:138`) encuentra `external_message_id` y devuelve `duplicate_skipped` (`:145`) sin reprocesar; entonces `worker.py:163` **sí avanza el cursor**.
  - **Reproducido en vivo (sondas E2E con SQLite y repos SQL reales):**
    - *Escenario A (texto):* msg `101` falla con `LLMRateLimitException` 1 vez y msg `102` viene detrás. Intento 1 lanza `LLMRateLimitException` y cursor queda `None`. Intento 2 avanza cursor a `102` con `processed_count=2`; `SourceItem` 101 queda `processed` con **0 candidatos y 0 chunks**, `LLM calls total = 1` (jamás reintentó LLM para 101) y lote diario `(telegram_text, total_items=1, processed_items=1, status='completed')` omitiendo 101.
    - *Escenario B (embeddings tras candidato):* msg `103` recibo por regla con `embed` fallando 1 vez, seguido de `104`. Reintento avanza cursor a `104`; candidato de 103 queda en `financial_entries` (`Pending`) con **0 chunks** (y 1 chunk para 104); lote `completed` omite 103.
    - *Escenario P1 (adjunto):* embeddings fallan 1 vez tras guardar fila y archivo. Tras intento 1 hay **1 fila `source_items`** con `storage_path` y **0 archivos en disco** (`delete_file` en `:360`). En el reintento `poll_once` avanza cursor a `200` (`duplicate_skipped`), `embedding calls total = 1`: **el comprobante original queda perdido para siempre**.
  - En WhatsApp refactorizado, `process_items` guarda candidatos de todos los ítems en el bucle (`:68`) y embebe `all_chunks` una sola vez al final (`:77`): un fallo de embeddings deja candidatos guardados sin indexación vectorial.
  - **Origen:** introducido por la feature en Telegram y amplificado en la extracción compartida del servicio. Viola `technical.md:357,459` y `functional.md:61,179-185,202,267,286`.
- **Por qué mejora el diseño o la mantenibilidad:** restaura la idempotencia real y la garantía de que errores transitorios no avanzan el marcador ni pierden datos. Evita estados internos mentirosos (`SourceItem` `PROCESSED` sin candidato y sin archivo) y hace que la deduplicación proteja contra duplicados en vez de descartar reintentos legítimos.
- **Cómo podría implementarse:**
  - Usar el ciclo de vida real de `SourceItem`: persistir en `PENDING`/`PROCESSING` y llamar `source_item.mark_processed()` **solo** cuando extracción, guardado de candidatos e indexación terminen OK; en fallo llamar `source_item.mark_failed()` y persistir (o hacer rollback transaccional completo de `source_items` y `financial_entries` por ítem).
  - Hacer Capa 1 **reanudable**: si `find_by_external_message_id` devuelve un ítem en `PENDING`/`FAILED` (o inconsistente), reprocesarlo de forma idempotente en vez de `duplicate_skipped`. Dedup/upsert de candidato por `source_item_id` (o borrado controlado de candidatos de ese `source_item_id` dentro de la misma transacción) y ejecución de `save(candidate)` + `embed`/`save_embeddings` en una sola transacción por ítem (o compensación borrando candidatos insertados si `embed` falla).
  - En el `except` de adjuntos (`:357-363`) no dejar fila apuntando a archivo borrado: o compensar borrando también fila `source_items` y candidatos parciales en la misma unidad de trabajo, o **conservar** archivo y fila marcada `FAILED` y reutilizarlos en el reintento.
  - Registrar `record_streamed_item`/`batch_repo.save` solo tras éxito efectivo y usar `mark_completed_with_warnings` (`import_batch.py:73`) cuando hubo ítems fallidos. Añadir tests que inyecten fallo transitorio 1 vez y luego éxito.

### A3. Worker trata errores no transitorios de IA/configuración como transitorios: backoff infinito que congela el bot entero (y agota la ventana de 24 h de Telegram)

- **Prioridad:** Alta
- **Ubicación:** `backend/app/infrastructure/messaging/telegram_polling_worker.py:40-71` (`_TRANSIENT_EXCEPTIONS` incluye `LLMException` genérico y `EmbeddingException` padre; `_is_transient_error` devuelve `True` en `:66-67`), `telegram_polling_worker.py:165-172` y `:205-222` (`run_loop` reintenta indefinidamente el mismo lote con backoff hasta 60 s); `backend/app/infrastructure/ai/llm/external_llm.py:85-86` (401 lanza `LLMAuthenticationException` subclase de `LLMException`) y `:101-105` (JSON inválido lanza `LLMValidationException`, también subclase de `LLMException`); `backend/app/infrastructure/ai/extraction/hybrid_extractor.py:203-204` (`except Exception: return None` sin log).
- **Problema que resuelve:**
  - **Matriz ejecutada sobre `_is_transient_error` real:**
    - `LLMAuthenticationException` (401 API key inválida, `external_llm.py:86`) → `True` (transitorio).
    - `LLMValidationException` (LLM devolvió texto no-JSON, **determinista** con `temperature=0.0`, `external_llm.py:105`) → `True` (transitorio).
    - `LLMException` genérico HTTP 400/404 (`external_llm.py:95`) → `True` (transitorio).
    - `EmbeddingDimensionMismatchException` (dimensión distinta a `VECTOR(1536)`, **error de configuración**) → `True` (transitorio por heredar de `EmbeddingException`).
  - Cualquiera de estas condiciones hace `raise` en `worker.py:172` sin avanzar cursor y entra en bucle infinito en `run_loop` (`:205-222`) procesando **0 mensajes posteriores** de todos los hogares mientras dure el fallo.
  - Telegram Bot API solo retiene updates ~24 horas: una API key inválida durante un fin de semana deja congelado el bot y **pierde los mensajes que superen 24 h** aunque la política diga "no avanzar cursor". Viola directamente `functional.md:185` (*"reintentos acotados y manejo explícito de errores sin detener indefinidamente la escucha"*).
  - Si el adaptador devolviera contenido no-JSON sin lanzar antes, `hybrid_extractor.py:203-204` atrapa `Exception` y devuelve `None` **sin `logger.warning`**, indistinguible de "no es gasto".
  - **Origen:** clasificación introducida por la feature en el worker (jerarquía de excepciones preexistente).
- **Por qué mejora el diseño o la mantenibilidad:** separa fallos transitorios reales (`429`/`503` agotados, timeouts, red) de fallos de credenciales, dimensión vectorial o contrato de salida del LLM, que no se curan reintentando idéntico input. Protege la disponibilidad del canal pasivo y hace observable la falla.
- **Cómo podría implementarse:**
  - Reordenar y tipar `_is_transient_error` evaluando subclases específicas primero: `LLMAuthenticationException` → `False` (no transitorio); `LLMValidationException` → `False`; `EmbeddingDimensionMismatchException` → `False`; `LLMRateLimitException`/`LLMTimeoutException` → `True`; `LLMException` solo transitorio para red/5xx recuperables (separar 4xx de cliente en subtipo propio).
  - Política explícita por categoría en vez del saco único de poison: errores de validación LLM aíslan el update con `SourceItem` `FAILED`/warning y avance controlado; errores sistémicos (`LLMAuthenticationException`/`EmbeddingDimensionMismatchException`) detienen el worker con salud degradada visible en health y alerta clara (o backoff con número máximo de fallos consecutivos), documentado en `technical.md`.
  - En `hybrid_extractor.py:203-204` loguear `logger.warning` con `source_item.id` y `type(exc).__name__` (sin texto crudo) o propagar excepción tipada de extracción inválida; nunca `except Exception` sin log (`AGENTS.md` §8).
  - Crear tests unitarios específicos de `_is_transient_error` (hoy **0** referencias en `backend/tests`).

### A4. Salida del LLM con moneda, fecha o categoría inválida cae en validación de dominio fuera del `try`: el worker la clasifica como poison y avanza cursor perdiendo el mensaje financiero

- **Prioridad:** Alta
- **Ubicación:** `backend/app/infrastructure/ai/extraction/schemas.py:14-17` (`currency`, `transaction_date`, `category_suggestion` sin validadores de formato/dominio); `backend/app/infrastructure/ai/extraction/hybrid_extractor.py:189` (`llm.generate` fuera de `try`) y `:237-242` (`Money` `:237`, `TransactionDate` `:241` y `Category` `:242` fuera de `try`); `backend/app/domain/shared/exceptions.py:6-21` (`InvalidCurrencyException`, `InvalidTransactionDateException`, `InvalidCategoryException` heredan `DomainException`, no `ValueError`); `backend/app/infrastructure/messaging/telegram_polling_worker.py:51-71` (caen al `return False` de `:71`) y `:173-180` (`_advance_cursor` en `:179` y `processed_count += 1` en `:180`); `backend/app/application/use_cases/channels/ingest_telegram_message_use_case.py:390-393` (`SourceItem` ya `PROCESSED`).
- **Problema que resuelve:**
  - `RawExtractionSchema` acepta `"currency": "GBP"`, `"transaction_date": "ayer"` y `"category_suggestion": "X"` (1 carácter; `Category` exige 2-100) porque Pydantic solo chequea `str`. Luego los Value Objects lanzan excepciones de dominio fuera del `try`.
  - **Sondas reales:** `currency="GBP"` → `InvalidCurrencyException`; `transaction_date="ayer"` → `InvalidTransactionDateException`; `category_suggestion="X"` → `InvalidCategoryException` (todas con `llm_calls=1`).
  - Sonda `poll_once` real con `update_id=300` y `currency="GBP"`: log `Permanent error (poison pill) on Telegram update_id=300 (InvalidCurrencyException); advancing cursor`, cursor avanza a `300` en el primer intento, `SourceItem` queda `processed` con **0 candidatos** y sin lote diario actualizado.
  - Un desliz de formato del modelo de IA destruye silenciosamente un mensaje financiero válido del usuario y lo cuenta como `processed_count`. Contradice `technical.md:324` y la definición de poison pill de `technical.md:358` (archivo corrupto del remitente, no error de formato del modelo).
  - **Origen:** mixto — construcción de VOs fuera de `try` era preexistente en `HybridFinancialExtractor`, pero la feature activó este camino en ingesta pasiva automática con avance de cursor y afirmó validación Pydantic estricta.
- **Por qué mejora el diseño o la mantenibilidad:** una salida inválida del LLM debe degradarse de forma determinista (fallback seguro o ítem marcado explícitamente para revisión/reintento controlado), nunca destruir el `SourceItem` ni reportarse como éxito. Pydantic valida en el límite externo del LLM y protege al dominio.
- **Cómo podría implementarse:**
  - En `RawExtractionSchema` añadir validadores Pydantic: `currency` normalizada `strip().upper()` con regex `^[A-Z]{3}$` (o moneda del hogar como fallback), `transaction_date` validada como fecha ISO `YYYY-MM-DD` real (rechazando `"ayer"`) o `None`, y `category_suggestion` `min_length=2, max_length=100` (o fallback `"Otros Gastos"`/`"Sin Categoría"`).
  - En `HybridFinancialExtractor`, envolver también `_build_domain_candidate` en manejo explícito de `DomainException`/`ValidationError` (warning seguro con IDs y clase de error, sin texto crudo) y devolver una señal tipada que distinga "extracción fallida por validación LLM" de "no hay movimiento".
  - En ingesta/worker, cuando un mensaje con señal financiera falla por validación LLM, **no** dejar `SourceItem` `PROCESSED` ni contarlo como éxito: persistir `source_item.mark_failed()` (`source_item.py:54`) + warning visible en lote y política de reproceso explícita (reintento acotado por `update_id` o reproceso manual). Reservar `worker.py:173-180` para poison pills reales del medio y no sumar `processed_count` a poison.

### A5. `ImportReceiptUseCase` guarda `SourceItem`/archivo antes de extraer y nunca compensa: un fallo transitorio del LLM deja 0 candidatos y bloquea el reintento del archivo para siempre con 409 (y un mensaje falso)

- **Prioridad:** Alta
- **Ubicación:** `backend/app/application/use_cases/imports/import_receipt_use_case.py:92-98` (dedup `content_hash` en `source_items` sin mirar éxito del lote ni candidatos), `:101` (`ocr_result.is_success` ignorado), `:116-138` (`save_file` y primer `batch_repo.save` fuera del `try`), `:140-166` (`try` en `:140`; `SourceItem` guardado en `:153` sin `processing_status` —queda `PENDING`— antes de `process_items` en `:156`; `mark_completed` en `:165`, `save` en `:166`), `:178-181` (`except` → `batch.mark_failed(str(e))` sin compensar ni llamar `source_item.mark_failed()`); `backend/app/domain/import_batch/import_batch.py:86-95` (`mark_failed` lanza desde estado terminal; `reset_for_retry()` existe pero sin uso en aplicación); `backend/app/api/routers/imports.py:84-85` (409).
- **Problema que resuelve (todos reproducidos con repos SQL reales):**
  - *Fallo transitorio del LLM (`LLMRateLimitException` 1 vez sobre recibo sin regla formal):*
    - Intento 1 → lanza `LLMRateLimitException`, BD con `import_batches = ('failed', '429 Too Many Requests (simulado)')`, **`financial_entries = 0` candidatos** y `source_items = 1`.
    - Intento 2 tras recuperarse el LLM (mismo archivo) → lanza `DuplicateImportApplicationException` (`HTTP 409`) con mensaje *"Esta imagen ya fue cargada anteriormente en este hogar. No se registró ningún movimiento duplicado."* — mensaje **falso** (hay **0 movimientos** registrados), `extractor.calls` queda en **1** y `entries finales = 0`. **El recibo jamás puede importarse tras un solo 429.**
  - *Fallo de embeddings tras crear candidato:* queda 1 candidato `Pending` y `SourceItem` y archivo, pero lote `failed` y reintento bloqueado en 409.
  - *Fallo en `batch_repo.save` posterior a `mark_completed` (`:165-166`):* `mark_failed` sobre lote `completed` lanza `InvariantViolationException` (`import_batch.py:86-90`), **enmascara la excepción original** (probado `True`), deja lote `'processing'` en BD y devuelve HTTP 400 (`main.py:61-65`).
  - *Falso éxito de OCR:* `ocr_result.is_success=False` (Tesseract fallido en imagen) devuelve `status='completed'`, `candidate_created=False`, `message="Comprobante procesado exitosamente."` (probado).
  - **Origen:** `ImportReceiptUseCase` es preexistente, pero fue modificado por la feature sin corregir atomicidad y dejó `reset_for_retry` sin uso.
- **Por qué mejora el diseño o la mantenibilidad:** un lote `failed` debe ser reintentable (`ImportBatch` ya tiene `reset_for_retry()`), y la deduplicación debe impedir duplicados reales, no impedir registrar un movimiento que nunca se extrajo. `SourceItem` debe transicionar con sus métodos de dominio (`mark_processed`/`mark_failed`).
- **Cómo podría implementarse:**
  - Transacción/compensación por lote: incluir `save_file` y primer `batch_repo.save` en el bloque protegido (con `delete_file` compensatorio si falla antes de `source_items`), y ante fallo revertir/borrar candidatos y filas `source_items` y archivo de Storage, o permitir reintento explícito.
  - Red de seguridad de deduplicación: bloquear por `SHA-256`/CUS solo cuando el lote previo asociado haya terminado exitosamente; si el lote previo está `failed`, reactivarlo con `batch.reset_for_retry()` (`import_batch.py:95`) y reprocesar reutilizando archivo/OCR ya guardados, llamando `source_item.mark_processed()` al terminar. Así jamás se emite 409 falso con 0 movimientos.
  - `except`: llamar `mark_failed` solo si el lote está en `PENDING`/`PROCESSING` (con guarda defensiva) para no enmascarar el error original, y usar `raise` a secas en vez de `raise e`. Sanitizar `error_summary` (código + mensaje seguro corto, nunca `str(e)` con `content` del LLM).
  - Rechazar `ocr_result.is_success == False` con error controlado 422/400 antes de guardar `SourceItem`. Tests de `LLMRateLimitException` seguido de reintento exitoso del mismo archivo y fallo en `save` final.

---

## Prioridad Media — afectan contrato, disponibilidad, evidencia o revisión humana

### M1. Endpoints `/imports/*` no mapean errores de proveedor IA (`429`/`401`/`504`/`502`) ni `DomainException` genéricas: devuelven 500 crudos y persisten `content` del LLM en `error_summary`

- **Prioridad:** Media
- **Ubicación:** `backend/app/api/routers/imports.py:43-55` y `:78-90` (solo mapea 409/404/403); `backend/app/main.py:61-72` (sin handler para `DomainException` base); `backend/app/domain/shared/exceptions.py:11-21` (`InvalidCurrencyException` etc. no heredan `InvariantViolationException` → caen a 500); `backend/app/api/routers/ai.py:65-85` (ya implementa el mapeo 429/401/504/502 sin reutilizar); `backend/app/application/use_cases/imports/import_receipt_use_case.py:179` (`str(e)` a `error_summary`); `backend/app/infrastructure/ai/llm/external_llm.py:105` (`LLMValidationException` incluye `content` íntegro) y `:95` (`response.text`); `docs/specs/contracts.md:39-42,116-117`.
- **Problema que resuelve:** un fallo por cuota (`LLMRateLimitException`), timeout (`LLMTimeoutException`), clave inválida (`LLMAuthenticationException`) o proveedor (`LLMException`/`EmbeddingException`) devuelve **HTTP 500** genérico en vez de `429`/`401`/`504`/`502` con mensaje amigable sin jerga, contraviniendo `AGENTS.md` §14 (`429`, `401`, `504`, `502`). Además `external_llm.py:105` incluye `content` completo del LLM (puede contener PII del chat/comprobante), y `import_receipt_use_case.py:179` lo guarda en `import_batches.error_summary` expuesto en `ImportBatchResponse.error_summary` y en logs de 500 no controlados.
- **Por qué mejora el diseño o la mantenibilidad:** unifica contrato HTTP y mensajes naturales (DRY reutilizando patrón de `ai.py`) y protege privacidad (`AGENTS.md` §7) evitando persistir salidas crudas del modelo.
- **Cómo podría implementarse:** extraer el helper de mapeo de `routers/ai.py:65-85` a una utilidad compartida en capa API y usarla en `routers/imports.py` (`LLMRateLimitException`→429, `LLMAuthenticationException`→401/502 según contrato unificado, `LLMTimeoutException`→504, `LLMException`/`LLMValidationException`/`EmbeddingException`→502). Handler para `DomainException` no mapeada → 400/422. Guardar en `error_summary` solo código estable + mensaje seguro en español, y en `external_llm.py:105` no incluir `content` íntegro. Actualizar `contracts.md:116-117`.

### M2. OCR y parsing PDF síncronos se ejecutan directamente en el event loop async: bloquean toda la API FastAPI durante segundos por imagen

- **Prioridad:** Media
- **Ubicación:** `backend/app/application/use_cases/channels/ingest_telegram_message_use_case.py:261` (`self.ocr_extractor.extract_text(...)` síncrono dentro de `async def execute`); `backend/app/application/use_cases/imports/import_receipt_use_case.py:101`; `backend/app/infrastructure/ocr/pdf_and_ocr_extractor.py` (hasta 10 páginas PDF + hasta 5 OCR de imágenes embebidas + Tesseract subprocess).
- **Problema que resuelve:** `TelegramPollingWorker` corre como tarea `asyncio` en el `lifespan` de FastAPI. Cada foto/PDF ejecuta Tesseract (`subprocess`) y `pypdf` bloqueando el event loop sin `asyncio.to_thread`: durante segundos se congelan endpoints HTTP (`/movements`, `/ai/ask`, `/channels/telegram`, `/ready`). Afecta la coexistencia de importación manual y escucha pasiva prometida en `functional.md`. **Origen:** introducido en ingesta Telegram; preexistente en ruta async de recibos.
- **Por qué mejora el diseño o la mantenibilidad:** respeta concurrencia async de FastAPI sin romper hexagonal (el puerto `ImageTextExtractor` sigue síncrono; solo se mueve su llamada a un hilo del executor estándar).
- **Cómo podría implementarse:** `ocr_result = await asyncio.to_thread(self.ocr_extractor.extract_text, file_bytes, filename)` en ambos casos de uso (o `ThreadPoolExecutor(max_workers=1)` inyectado desde `bootstrap.py` para serializar Tesseract y limitar CPU/RAM). Test concurrente comprobando que `asyncio.sleep` progresa mientras un OCR fake bloquea en thread.

### M3. Falsos éxitos de OCR y extensión de archivo controlada por el remitente: adjuntos sin texto quedan `PROCESSED`/`completed` sin aviso y evidencia con `Content-Type` incorrecto

- **Prioridad:** Media
- **Ubicación:** `backend/app/application/use_cases/channels/ingest_telegram_message_use_case.py:260` (`filename = update.attachment_file_name or downloaded.file_name`), `:261-263` (solo rechaza `not ocr_result.is_success` si `downloaded.mime_type == "application/pdf"`); `backend/app/infrastructure/ocr/pdf_and_ocr_extractor.py:43` (validación por nombre `.pdf`), `:88-89` y `:114-115` (`except Exception:` sin log), `:142-152` (devuelve `is_success=True` con `text=""`); `backend/app/application/use_cases/financial_entries/get_movement_evidence_url.py:21-33` (`derive_mime_type_from_path` por extensión); `backend/app/api/routers/movements.py:224-229`.
- **Problema que resuelve:**
  1. Sonda en vivo: imagen con OCR `is_success=False` y caption vacío → `SourceItem` `processed` con `text_len=0` y lote `(1, 1, 'completed', None)` (falso éxito sin candidato ni aviso).
  2. PDF sin texto extraíble cae en `pdf_and_ocr_extractor.py:142-152` (`is_success=True, text=""`) → mismo falso `processed`/`completed`.
  3. PDF real (magic `%PDF-`, `downloaded.mime_type='application/pdf'`) llamado `"foto.png"`: `:260` prioriza nombre del usuario, guarda `.png` y `derive_mime_type_from_path` sirve `image/png` en `/evidence-file` → `<img>` intenta renderizar PDF y la vista previa falla.
  4. PNG llamado `"recibo.pdf"`: `pdf_and_ocr_extractor.py:43` falla, pero `:262` mira `downloaded.mime_type` (`image/png`) y lo guarda `.pdf` vacío como `PROCESSED`.
  - `except Exception:` de `:88-89` y `:114-115` pierden páginas/imágenes en silencio violando `AGENTS.md` §8. **Origen:** introducido por la feature.
- **Por qué mejora el diseño o la mantenibilidad:** alinea formato en Storage, MIME servido y capacidad de extracción, y comunica honestamente al usuario cuándo un comprobante no pudo leerse en lugar de simular éxito.
- **Cómo podría implementarse:** nombre de almacenamiento canónico derivado del MIME por magic bytes (`.jpg`, `.png`, `.webp`, `.pdf`) y decisión PDF en `PdfAndOcrTextExtractor` solo por magic bytes. Tratar `not ocr_result.is_success` igual para imagen y PDF marcando ítem fallido / warning (`mark_completed_with_warnings`) conservando evidencia privada pero sin marcarla `processed` limpia. Devolver `is_success=False` cuando no haya texto útil y loguear `warning` con contexto en catches de páginas.

### M4. Grounding acepta sub-montos de miles (`45` por `$45.000`), admite placeholders multimedia con dígitos y ejecuta reglas antes de la pre-calificación completa

- **Prioridad:** Media
- **Ubicación:** `backend/app/infrastructure/ai/extraction/hybrid_extractor.py:89-135` (regex `\b(\d+(?:[.,]\d{1,2})?)\b` en `:127` parte `45.000` en `45`, `0`), `:138-144` (`abs(val - proposed_amount) <= Decimal("0.01")`), `:155` (placeholder solo rechazado si no hay `\d`), `:167-184` (`self.rules.extract` en `:167` y candidato directo `:173-180` antes de `has_financial_signal` en `:183`); `backend/app/infrastructure/whatsapp/whatsapp_parser.py:100-118` (crea `SourceItem` para `<image omitted>`) y `backend/app/application/use_cases/imports/import_whatsapp_use_case.py:136-141`.
- **Problema que resuelve (sondas ejecutadas):**
  - `extract_grounded_numbers("Mercado $45.000")` → contiene `45` y `0`; `is_amount_grounded(Decimal("45"), "Mercado $45.000")` = **`True`** (LLM puede proponer `45` por `$45.000`, 1000x menos, y pasa Guardrail 3 `:210`). `is_amount_grounded(1, "Mercado 1.500")` = `True` y `is_amount_grounded(1.5, "Mercado 1.500")` = `False`.
  - `"<image omitted> 45.000 en recibo del mercado"` → **1 llamada al LLM** y candidato **`45000.00`** (viola `AGENTS.md` §14 y `technical.md:317` de rechazo incondicional de placeholders; línea `:155` preexistente, pero spec de esta iteración la reafirma).
  - `RuleBasedExtractor` corre antes que `has_financial_signal`, contradiciendo el orden exigido en `technical.md:316`.
  - **Mitigación real:** candidatos quedan `Pending` con aprobación humana obligatoria (por eso Media y no Alta).
- **Por qué mejora el diseño o la mantenibilidad:** la revisión humana vuelve a ser la segunda línea de defensa y no la única; se evita invocar al LLM en placeholders y se reduce superficie de alucinación.
- **Cómo podría implementarse:** extraer números sin solapamientos (priorizar formatos de miles/multiplicadores por rangos de texto y excluir sub-fragmentos de esos rangos; `45.000` → `45000` normalizado, nunca `45`); rechazar placeholders incondicionalmente (`if any(ph in text_lower ...): return None`); mover filtro determinístico completo (placeholder + `\d` + pre-calificación sin penalizar `¿?` de bancos) antes de `RuleBasedExtractor` y LLM.

### M5. Carrera async en visor de evidencia (`ReviewView`) puede mostrar el comprobante de A bajo los datos del movimiento B y fugar URLs `blob:`

- **Prioridad:** Media
- **Ubicación:** `web/features/review/ReviewView.tsx:39-58` (`closeEvidenceModal` y `useEffect` solo revocan URL en estado), `:60-94` (`openEvidenceModal` con `await` en `:73` y `:81` sin `AbortController` ni id de petición; `setEvidence*` incondicionales en `:74-84`; `URL.createObjectURL` en `:82`).
- **Problema que resuelve:** escenarios de carrera:
  1. Usuario abre evidencia de **A** (descarga lenta), cierra modal (`evidenceEntry=null`, aún sin URL que revocar) o abre **B**. Cuando responde A tarde, `setEvidencePreviewUrl(url_A)` corre mientras la cabecera pinta `evidenceEntry` = **B** (`:418-419`). El revisor ve **la foto del recibo de A bajo descripción/monto de B** y puede aprobar B con evidencia equivocada.
  2. Si `URL.createObjectURL(blob)` se crea tras cerrarse el modal o tras ser reemplazado por otra petición, esa `objectUrl` queda huérfana y el `useEffect` (`:52-58`) solo revoca la última URL en estado → fuga de memoria `blob:`.
  - **Origen:** introducido por la feature (bloque nuevo en `ReviewView.tsx`, confirmado en `git diff`).
- **Por qué mejora el diseño o la mantenibilidad:** garantiza correspondencia 1:1 entre movimiento seleccionado y comprobante mostrado, protegiendo el control humano (invariante del sistema) y liberando recursos del navegador.
- **Cómo podría implementarse:** `requestIdRef` (`useRef(0)`) incrementado en cada `openEvidenceModal` y `closeEvidenceModal`, comprobando vigencia tras cada `await` y revocando de inmediato cualquier `objectUrl` obsoleta; guardar `blobUrl` vigente en `blobUrlRef` para revocarla al reemplazar/cerrar/desmontar sin depender de closures.

---

## Prioridad Baja — deuda acotada, endurecimiento y consistencia

### B1. `RuleBasedExtractor` conserva indicadores no bancarios con confianza 0.92 (desviación de `technical.md:320`) y comparaciones sin `\b`

- **Prioridad:** Baja
- **Ubicación:** `backend/app/infrastructure/ai/extraction/rule_based_extractor.py:36-37` (`"total a pagar"`, `"cuenta de cobro"`, preexistentes), `:39` y `:60` (`"costo"` en `QUESTION_INDICATORS` por substring, preexistente), `:325` (`agua`/`gas` antes de `gasolina` en `:333`); `backend/app/infrastructure/ai/extraction/hybrid_extractor.py:170-180` (short-circuit `question` y `confidence >= 0.90`).
- **Problema que resuelve:**
  - La feature quitó `supermercado` y `droguería` (criterio literal cumplido), pero conserva `total a pagar`/`cuenta de cobro`: `"Total a pagar: $250.000"` y `"CUENTA DE COBRO..."` producen candidatos `250000.00` (`Otros Gastos`) y `120000.00` (`Servicios Públicos`) con `conf=0.92` y **0 LLM**, en tensión con la lista formal de `technical.md:320`.
  - Preexistente sin `\b` (viola `AGENTS.md` §14): `"Compré un almuerzo costoso por $25.000"` matchea `"costo"`, clasifica `question` (`conf=0.95`) y produce **0 candidatos y 0 LLM** (gasto real descartado); `"Pagué gasolina..."` y `"Compré aguacates..."` caen en `Servicios Públicos` (`gas`/`agua`).
- **Por qué mejora el diseño o la mantenibilidad:** reduce falsos negativos/falsos positivos de reglas y alinea código, spec y `\b`.
- **Cómo podría implementarse:** limitar `RECEIPT_INDICATORS` a marcadores bancarios formales de `technical.md:320` (o exigir señal bancaria adicional para confianza ≥0.90); regex con `\b` en `QUESTION_INDICATORS` y palabras cortas de `_resolve_category` y prioridad para `gasolina`. Tests con `costoso`, `gasolina`, `aguacates`.

### B2. Re-añadir un miembro existente por `POST /members` degrada silenciosamente a un `ADMIN` a `member`

- **Prioridad:** Baja
- **Ubicación:** `backend/app/domain/household/household.py:107-127` (`role: HouseholdRole = HouseholdRole.MEMBER` default y sobrescritura en `:126`), `backend/app/application/use_cases/households/manage_household_members_use_case.py:17,33-37`, `backend/app/api/schemas.py:13-15` (`role` default `"member"`), `backend/app/api/routers/households.py:93-102`.
- **Problema que resuelve:** en `HEAD` `add_member(user_id)` era idempotente (`set.add` sin rol). **La feature introdujo `role` default `MEMBER`**: si hay dos admins (A y B) y A reenvía `POST /members` con `user_id` de B sin `role`, la guarda de último admin (`:117-124`) no lanza y `:126` **degrada a B a `MEMBER` sin aviso** (pierde gestión de canales y RBAC admin). Baja porque requiere actor `ADMIN` y no escala privilegios desde fuera.
- **Por qué mejora el diseño o la mantenibilidad:** separa alta de miembro de cambio de rol y conserva idempotencia segura.
- **Cómo podría implementarse:** no sobrescribir rol existente en `add_member` (rechazar duplicado o no-op) y crear `change_member_role`/`ManageHouseholdMembersUseCase.change_role` explícito para cambios de rol; test de re-alta de admin sin cambio de rol.

### B3. Router de consultas usa keywords `"chat"`/`"grupo"`/`"telegram"` por substring sin `\b`

- **Prioridad:** Baja
- **Ubicación:** `backend/app/application/use_cases/questions/query_router.py:52-67` (`k in q_lower` en `:52-53` y `"grupo"`, `"telegram"`, `"chat"` añadidos en `:65-67`).
- **Problema que resuelve:** introducido por la feature (en `HEAD` la lista terminaba en `"charla"`). *"¿Cuánto gasté en la chatarrería?"* matchea `"chat"` y enruta a `HYBRID` en vez de `SQL` (`:80-84`), añadiendo recuperación RAG/LLM innecesaria (costo/latencia). Las cifras oficiales siguen viniendo de SQL.
- **Por qué mejora el diseño o la mantenibilidad:** mantiene eficiencia del router y evita falsos disparos por subcadenas.
- **Cómo podría implementarse:** regex con límites de palabra para keywords cortas (`\bchat\b`, `\bgrupo\b`, `\btelegram\b`) y test con `"chatarrería"`.

### B4. `GET /movements/{entry_id}/evidence-file` se expone también en modo Supabase y sin `X-Content-Type-Options: nosniff`

- **Prioridad:** Baja
- **Ubicación:** `backend/app/api/routers/movements.py:210-231` (`safe_name` en `:223` solo quita `"`; cabeceras `:227-230` sin `nosniff`); `backend/app/application/use_cases/financial_entries/get_movement_evidence_url.py:97-117` (`get_evidence_file` no chequea `supports_direct_signed_urls`); `docs/specs/contracts.md:133` y `docs/specs/wip/telegram-group-sync/technical.md:185,223,387` (descrito como fallback solo con `LocalStorageAdapter` en dev/test).
- **Problema que resuelve:** endpoint disponible incondicionalmente también con `supports_direct_signed_urls=True`, sirviendo bytes inline a través del backend fuera del alcance documentado. **Sí verifica** `get_current_user_id`, membresía (`:129`), prefijo `{household_id}/` y `Cache-Control: no-store` (no hay IDOR ni fuga entre hogares).
- **Por qué mejora el diseño o la mantenibilidad:** concordancia contrato/código y menor superficie innecesaria.
- **Cómo podría implementarse:** restringir `get_evidence_file` cuando `supports_direct_signed_urls` sea `True` o actualizar `contracts.md`/`technical.md` para documentarlo como disponible; añadir `"X-Content-Type-Options": "nosniff"` y limpiar `\r`/`\n` en `safe_name`.

### B5. Tarjeta de Telegram oculta el botón de conexión con `pairing` local obsoleto (hasta 10 min) y modal sin accesibilidad de diálogo

- **Prioridad:** Baja
- **Ubicación:** `web/features/imports/TelegramChannelCard.tsx:44-46` (`loadStatus` solo limpia `pairing` en `active`/`paused`) y `:273-276` (`{!pairing ? (...botón Conectar...) : (...)}`); `web/features/review/ReviewView.tsx:411-460` (modal sin `role="dialog"`, `aria-modal`, `aria-labelledby` ni cierre con `Escape`).
- **Problema que resuelve:** si otro cliente desvincula el canal (`disconnected`) o genera un código nuevo (`pending_pairing`), `pairing` local viejo sigue vivo hasta que expira el countdown (`:70-85`), ocultando el botón "Conectar Grupo de Telegram" (`:275`) y mostrando un código ya inválido en BD. El modal nuevo de evidencia tampoco soporta cierre por teclado (`Escape`) ni semántica ARIA (patrón preexistente en otros modales, pero repetido en código nuevo). **Origen:** introducido por la feature.
- **Por qué mejora el diseño o la mantenibilidad:** UI coherente con estado real del agregado y accesibilidad básica de teclado.
- **Cómo podría implementarse:** limpiar `pairing` en transición a `disconnected` (o ofrecer "Generar nuevo código" siempre disponible junto al código vigente) y añadir `role="dialog"`, `aria-modal="true"`, `aria-labelledby` y handler `keydown` para `Escape` que invoque `closeEvidenceModal`.

### B6. Higiene de entorno, estado local de Supabase CLI, mezcla de alcances y backoff documentado inexistente

- **Prioridad:** Baja
- **Ubicación:** `backend/.venv` local en **Python 3.14.4** vs `AGENTS.md:23`, `docs/specs/technical.md:6` y `docs/IMPLEMENTATION_BASELINE.md:175` (Python 3.12 / 3.12.14); `supabase/.branches/` untracked sin regla en `.gitignore`; `supabase/migrations/20261219000001_parity_rls_and_storage.sql` y `TASK.json` raíz (`INFRA-001`) y `.agents/skills/*` mezclados en el working tree; `docs/specs/wip/telegram-group-sync/technical.md:334` vs `backend/app/infrastructure/ai/llm/external_llm.py:88-89` (`asyncio.sleep(1.5 * (attempt + 1))`, lineal sin jitter, preexistente).
- **Problema que resuelve:** suite validada en Python distinto al documentado; metadata local `.branches/` puede commitearse por error; commits mezclarían `INFRA-001` previo y skills con la feature; `technical.md` describe backoff con jitter inexistente en el adaptador LLM real.
- **Por qué mejora el diseño o la mantenibilidad:** reproducibilidad de runtime, commits atómicos trazables a tareas y docs técnicos veraces.
- **Cómo podría implementarse:** recrear `.venv` con Python 3.12 (`uv venv --python 3.12`) y re-ejecutar tests; añadir `supabase/.branches/` a `.gitignore`; separar commits `INFRA-001`, feature y skills; corregir `technical.md:334` o implementar backoff exponencial con jitter con tests; fijar `asyncio_default_fixture_loop_scope` en config de pytest.

---

**Riesgos detectados**

### Mutaciones y fallos que sobreviven a los tests actuales (199 tests en verde)

Verificado por búsqueda directa sobre `backend/tests`:

1. **Clasificador de errores del worker sin tests:** `_is_transient_error` tiene **0 referencias en tests**; `EmbeddingException` y `LLMValidationException` tampoco aparecen en ningún test. Mutar `_is_transient_error` (p. ej. devolver siempre `True` en el `return False` final o mover tuplas) sobrevive sin romper un solo test. `LLMAuthenticationException` solo se prueba por mensaje en `test_embedding_provider.py:50` y `test_llm_provider.py:76`.
2. **Reintentos transitorios en ingesta sin tests:** `LLMRateLimitException` solo se prueba a nivel adaptador/extractor (`test_llm_provider.py:70` y `test_hybrid_extractor_hardening.py:202`), **nunca** en el bucle de reintento de `TelegramPollingWorker` ni en reintento de `ImportReceiptUseCase`. Por eso A2, A4 y A5 sobreviven con la suite en verde. El E2E de Telegram (`test_telegram_group_sync_e2e.py:68`) y `test_telegram_channel_event_and_ingest.py` (solo 2 funciones happy-path) no inyectan fallos transitorios a mitad de pipeline seguidos de reintento.
3. **Ciclo de vida de `ImportBatch` no probado en integración con el caso de uso:** `reset_for_retry()` (`import_batch.py:95`) solo se ejercita aislado en `test_import_batch.py:50-85`. Ningún test verifica recuperación de un lote `failed` en `ImportReceiptUseCase`, ni llama `mark_failed` tras `mark_completed`. Borrar o ignorar `reset_for_retry` del caso de uso no rompe tests (de hecho hoy no se llama).
4. **Guardarraíles de grounding y roles:** `test_hybrid_extractor_hardening.py` no cubre sub-fragmentos de miles (`45` en `$45.000`) ni placeholders con dígitos; no existe test que impida degradar un `ADMIN` re-añadido por `add_member`. Cambiar el alcance de `evidence-file` (`supports_direct_signed_urls`) tampoco rompe tests de autorización porque el endpoint tiene membresía.
5. **Frontend sin tests automatizados:** `web/package.json` solo define `dev`, `build`, `start`, `typecheck` (sin `test` ni runner). La carrera de `ReviewView` (M5) y el `pairing` obsoleto (B5) carecen de red automatizada.

### Riesgos operativos y de privacidad residuales

- **Ventana de 24 h de Telegram y ausencia de DLQ:** Bot API retiene updates ~24 h (`functional.md:177-185`). Mientras A3 exista, un error de configuración prolongado deja escucha congelada y pierde mensajes vencidos; los poison pills reales solo dejan `logger.warning` (`worker.py:174-178`) y avanzan cursor sin guardar payload en BD para auditoría posterior.
- **`SourceItem` en estado engañoso incluso en éxito de recibo:** en `ImportReceiptUseCase` (`import_receipt_use_case.py:142-152`) se omite `processing_status` y nunca se llama `mark_processed()`, por lo que recibos exitosamente importados quedan en BD con `processing_status='pending'` aunque su lote diga `completed`.
- **Exposición de `content` crudo del LLM en errores:** `external_llm.py:105` incluye la respuesta íntegra del modelo en `LLMValidationException`; en API de importación termina persistida en `error_summary` (`import_receipt_use_case.py:179`), expuesta en `ImportBatchResponse.error_summary` y en trazas de 500 del servidor (el worker sí loguea solo el nombre de clase, lo cual está bien).
- **Archivo huérfano previo al `try` en recibo:** `save_file` (`import_receipt_use_case.py:116`) ocurre antes del primer `batch_repo.save` (`:138`, fuera del `try`); si falla ese guardado, queda un archivo en Storage privado sin fila `source_items` que lo referencie y un reintento posterior subirá otro objeto nuevo.

### Riesgos de entrega y gobierno del repositorio

- Tablero WIP con **13/13 `completed`** pese a criterios incumplidos (`technical.md:357,459`, `functional.md:185`, `AGENTS.md` §14 y archivo `web/lib/api.ts` no versionado en `task-010`).
- Riesgo de commit incompleto o contaminado al convivir `INFRA-001` (migración `20261219` sin commitear, con `file_size_limit` de bucket 50 MB frente a tope 10 MB en aplicación — el límite efectivo lo impone la app, conviene documentarlo), `.agents/skills/*` untracked y `supabase/.branches/`.

### Falsos positivos descartados durante Ronda 2 (no reportar)

- `model_name` NOT NULL en sonda inicial fue artefacto de un fake propio sin atributo; `ExtractAndIndexSourceService` sí pasa `self.embedding_provider.model_name` (`:82`) y adaptadores reales lo definen. Con `model_name` definido, el flujo guarda candidatos y chunks sin `IntegrityError`.
- `vector_repository.py` usa `zip(chunks, embeddings)` (`:32`, `:90`): no lanza `ValueError` por conteo distinto (si acaso omite silenciosamente chunks sobrantes — riesgo teórico menor, no reprobado en flujo real).
- Rollback de pairing por `send_message`: `TelegramBotApiAdapter.send_message` real es non-throwing (`technical.md:158` cumplido).
- Ausencia de `DELETE /members` HTTP: no la exige `contracts.md` (existe método de dominio y caso de uso con protección de último admin).
- `verify_aud=False`, `uuid5` para IDs no UUID y fallback `X-User-Id` en dev/test: especificados en `contracts.md`/`technical.md`.
- Worker secundario que retorna de `run_loop` sin lock: exigido por `technical.md:352`. `stop()` cancela limpiamente. `TELEGRAM_POLLING_ENABLED` default `false`.
- `get_updates` está fuera del `try` por update (`worker.py:134-137`), por lo que sus errores van al backoff de `run_loop` **sin** avanzar cursor (401/403 de Telegram producen reintentos con warnings pero no pérdida de cursor).
- Ruta singular `POST /imports/receipt` coincide con `contracts.md:117` (no es defecto que no sea `/receipts`).
- Handlers `main.py` 400/409 no colisionan; `AdminRoleRequiredException`→403; `EvidenceNotFoundException`→404.
- Búsqueda `find_by_extracted_substring` escapa `%`, `_`, `\` con `ESCAPE '\'`; sin vulnerabilidad de comodines SQL.
- `model_version="1"` hardcodeado y chunker por párrafos sin overlap son preexistentes idénticos en `HEAD`; refactor de WhatsApp a `ExtractAndIndexSourceService` es DRY y preserva comportamiento en flujo feliz.

---

**Conclusión final**

`Se recomienda ajustar`

La base arquitectónica y de seguridad es sólida (dominio puro, Aggregate Roots, `Decimal`, RBAC admin, RLS real bajo `authenticated`, Storage privado con URLs firmadas y anti path-traversal, `Pending` obligatorio y 199 tests + 7 integraciones Supabase en verde). Sin embargo, hay **5 defectos de prioridad Alta reproducidos empíricamente** que impiden dar por terminada la feature con honestidad:

1. Frontend no compilable desde un clon limpio con `task-010` falsamente evidenciado (`web/lib/api.ts` ignorado por `.gitignore:14`).
2. Pérdida permanente de mensajes/adjuntos en reintentos transitorios de Telegram por persistir antes de procesar y deduplicar por Capa 1 en el reintento (adjuntos borrados de Storage quedando fila `processed`).
3. Congelamiento indefinido de todo el bot por errores 401/validación/configuración tratados como transitorios, con riesgo real de perder la retención de 24 h de Telegram.
4. Avance inmediato de cursor perdiendo mensajes financieros válidos cuando el LLM devuelve moneda/fecha/categoría que pasan Pydantic y fallan en dominio.
5. Recibo imposible de reimportar tras un simple `429` transitorio del LLM: queda en `0` candidatos y el reintento devuelve 409 con mensaje falso.

Se suman **5 hallazgos Medios** y **6 Bajos**. Cerrar la iteración o ejecutar `/feature.finish` requiere corregir las Altas, añadir tests de inyección de fallos transitorios/reintentos (hoy ausentes) y sincronizar `tasks.json`, `technical.md`, `functional.md` y `contracts.md` en el mismo commit.

---

## Propuesta de tareas correctivas (NO ejecutada — requiere confirmación)

No se modificó `docs/specs/wip/telegram-group-sync/tasks.json`. Si el usuario lo confirma, se puede actualizar de forma atómica conservando IDs existentes mediante una de estas opciones:

- **Opción A (recomendada) — añadir tareas correctivas `pending` nuevas** sin borrar ni renumerar tareas existentes:

  | Nuevo ID | Prioridad | Alcance | Hallazgos cubiertos |
  | --- | --- | --- | --- |
  | `task-014` | Alta | Versionar `web/lib/api.ts` (arreglar `.gitignore`), CI en checkout limpio (`pytest` + `npm run build`), separar commits `INFRA-001`/skills y ignorar `supabase/.branches/`, auditar `files_modified` de `tasks.json`. | A1, B6 (higiene/alcance) |
  | `task-015` | Alta | Atomicidad por ítem y transiciones `SourceItem` (`mark_processed`/`mark_failed`), Capa 1 reanudable idempotente y compensación consistente Storage/BD/batch en Telegram. | A2 |
  | `task-016` | Alta | Política unificada de errores LLM↔extractor↔worker: validadores Pydantic de moneda/fecha/categoría, `try` en `_build_domain_candidate`, logs seguros en `except` y `_is_transient_error` por subtipos sin loop infinito. | A3, A4 |
  | `task-017` | Alta | Atomicidad/reintento de recibos (`reset_for_retry`, dedup condicionada a éxito, `mark_failed` protegido sin `raise e`), rechazo de `is_success=False`, mapeo HTTP 429/401/504/502 compartido y sanitización de `error_summary`. | A5, M1 |
  | `task-018` | Media | OCR async (`to_thread`/executor acotado), nombre/extensión canónica por magic bytes, `is_success=False` y texto vacío honestos con warnings en lote y logs en `pdf_and_ocr_extractor`. | M2, M3 |
  | `task-019` | Media | Grounding sin sub-fragmentos de miles, rechazo incondicional de placeholders, orden pre-calificación antes de reglas y endurecimiento `\b` en reglas. | M4, B1 |
  | `task-020` | Media | Cancelación/token de petición en visor de evidencia y revocación segura de blobs, sincronización de `pairing` y a11y `dialog`/`Escape`. | M5, B5 |
  | `task-021` | Baja | `add_member` idempotente sin degradación de rol (`change_member_role` explícito), keywords `\b` en `query_router`, alcance/`nosniff` de `evidence-file`, `.venv` Python 3.12 y alineación `technical.md` (backoff, indicadores, `evidence-file`) y `contracts.md`. | B2, B3, B4, B6 |

  (Dependencias sugeridas: `task-015` y `task-016` son paralelizables; `task-017` tras `task-016` para reutilizar taxonomía de errores; `task-021` al final para actualizar specs/contracts una sola vez. Cada tarea debe incluir sus tests de regresión y actualización documental en el mismo commit según `AGENTS.md` §13.)

- **Opción B — reabrir tareas originales afectadas** a `in_progress` (conservando `id` e historial) según su mapeo original en `tasks.json` (por ejemplo `task-010` por `web/lib/api.ts`, y las tareas de worker/extractor/ingesta/backend que corresponda tras leer su título exacto en `tasks.json`), añadiendo las nuevas restricciones de aceptación en `acceptance_criteria` y evidencia de fallos reproducidos.
