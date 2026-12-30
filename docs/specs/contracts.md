# Contratos HTTP — Backend ↔ Frontend (`contracts.md`)

Este documento es la **única fuente de verdad** para el contrato de integración entre `backend/` (FastAPI) y `web/` (Next.js / TypeScript).

> **Regla obligatoria:** Todo cambio en `backend/app/api/**` o en los clientes HTTP de `web/lib/**` debe actualizar este archivo en el **mismo commit**.

---

## 1. Convenciones globales

- **Base URL local:** `http://127.0.0.1:8000` (configurable en frontend vía `NEXT_PUBLIC_API_URL`).
- **CORS:** Lista explícita configurable vía `CORS_ALLOWED_ORIGINS` (por defecto `http://localhost:3000,http://127.0.0.1:3000`; nunca wildcard `*` con `allow_credentials=True`). Métodos explícitos (`GET`, `POST`, `PATCH`, `DELETE`, `OPTIONS`) y headers explícitos (`Authorization`, `Content-Type`, y `X-User-Id` únicamente en `development`/`test`).
- **Cabeceras de seguridad HTTP (OWASP):** Todas las respuestas incluyen `X-Content-Type-Options: nosniff`, `X-Frame-Options: DENY`, `Referrer-Policy: no-referrer`, `Permissions-Policy` y `Content-Security-Policy` (más `Strict-Transport-Security` en producción/HTTPS). En `APP_ENV=production`, `/docs`, `/redoc` y `/openapi.json` retornan `404`.
- **Formato:** JSON (`application/json`), salvo endpoints de carga de archivos (`multipart/form-data`), descarga privada de comprobantes (`evidence-file`) y exportación CSV (`text/csv`).
- **Montos monetarios:**
  - En **request** (`CorrectMovementRequest.amount`): número o string decimal estrictamente mayor que `0` (`Decimal > 0`).
  - En **response**: string decimal con 2 decimales (ej. `"125000.00"`). Nunca asumir `float` para cálculos contables.
- **Fechas:** ISO 8601 (`YYYY-MM-DD` para `transaction_date`; timestamp ISO 8601 para `created_at`, `reviewed_at`, `linked_at`, `expires_at`).

### Headers de autenticación

Resueltos por `backend/app/api/dependencies.py` (`get_current_user_id`):

| Header | Prioridad | Descripción |
| --- | --- | --- |
| `Authorization` | 1 | `Bearer <jwt>` de Supabase Auth. Siempre valida firma HS256, expiración (`PyJWT`, `require=["sub", "exp"]`), audiencia (`aud="authenticated"` / `SUPABASE_JWT_AUDIENCE`), emisor (`SUPABASE_JWT_ISSUER` cuando configurado) y rechaza tokens con `role="anon"`. **Nunca** se aceptan tokens `Bearer` sin firma ni con secreto ausente (`401 Unauthorized`). `APP_ENV` opera *fail-closed* a `production` si se omite fuera de `pytest` (fail-fast al arrancar si falta `SUPABASE_JWT_SECRET`, PostgreSQL o Supabase Storage). |
| `X-User-Id` | 2 | Permitido **exclusivamente** cuando `APP_ENV in ("development", "test")`. En modo PostgreSQL, los identificadores no-UUID se mapean determinísticamente con `uuid.uuid5(uuid.NAMESPACE_DNS, user_id)`. En `production` siempre responde `401 Unauthorized`. |
| *(ninguno)* | Fallback dev/test | Resuelve a `"user-default"` (o `uuid5` en PostgreSQL) **exclusivamente** en `APP_ENV in ("development", "test")`. En `production` responde `401 Unauthorized`. |

### Semántica de errores HTTP

| Código | Significado en el contrato |
| --- | --- |
| `400 Bad Request` | Violación de invariante de dominio (`{"detail": "...", "error_type": "invariant_violation"}`, ej. degradar/remover último `ADMIN` o pausar un canal desconectado) o valor de enum inválido. |
| `401 Unauthorized` | Token `Bearer` inválido/expirado/sin firma, ausencia de JWT en `APP_ENV=production`, o fallo de configuración de credenciales del asistente (`POST /ai/ask`). |
| `403 Forbidden` | Usuario autenticado sin membresía en el `household_id` solicitado, o miembro estándar intentando una acción exclusiva de `ADMIN` (`AdminRoleRequiredException` en gestión de miembros, cuentas familiares o canal Telegram). |
| `404 Not Found` | Hogar, movimiento o archivo de comprobante inexistente dentro del hogar. |
| `409 Conflict` | Importación duplicada por hogar (`SHA-256` o `Comprobante No.`/`CUS`), o intento de generar código de vinculación cuando ya existe un grupo conectado (`ChannelAlreadyLinkedException`). |
| `413 Content Too Large` | Archivo o solicitud supera el límite máximo permitido (`5 MB` WhatsApp `.txt`, `10 MB` comprobantes, `2 MB` JSON). |
| `422 Unprocessable Entity` | Error de validación estructural Pydantic, query enum inválido (`status`, `movement_type`), o comprobante con firma binaria (magic bytes) inválida/ilegible. |
| `429 Too Many Requests` | Límite de tasa de la API (`Retry-After`) o límite de consultas del proveedor externo de IA excedido (mensaje amigable sin jerga técnica). |
| `502 Bad Gateway` | Error del proveedor externo de IA (mensaje amigable sin exponer trazas ni secretos). |
| `503 Service Unavailable` | Base de datos no disponible en `/ready`. |
| `504 Gateway Timeout` | Tiempo de espera agotado al consultar el asistente. |

---

## 2. Enums compartidos

Alineados con `backend/app/domain/shared/enums.py`:

- `HouseholdStatus`: `"active" | "inactive"`
- `HouseholdRole`: `"admin" | "member"`
- `MessagingProvider`: `"telegram"`
- `MessagingChannelStatus`: `"disconnected" | "pending_pairing" | "active" | "paused"`
- `AccountType`: `"savings" | "checking" | "cash" | "credit_card" | "digital_wallet"`
- `AccountStatus`: `"active" | "inactive"`
- `ImportStatus`: `"pending" | "processing" | "completed" | "completed_with_warnings" | "failed"`
- `SourceType`: `"whatsapp_text" | "image" | "document" | "telegram_text" | "telegram_image" | "telegram_document"`
- `MovementType`: `"income" | "expense"`
- `ReviewStatus`: `"pending" | "approved" | "discarded"`
- `QueryType`: `"sql" | "rag" | "hybrid"`

---

## 3. Endpoints

### 3.1 Salud (`Health`)

| Método | Ruta | Status OK | Response |
| --- | --- | --- | --- |
| `GET` | `/health` | `200` | `{"status": "ok", "service": "finance_family_backend"}` |
| `GET` | `/ready` | `200` / `503` | `200`: `{"status": "ready", "database": "connected", "engine"?: "postgresql" \| "sqlite"}` / `503`: `{"status": "not_ready", "database": "disconnected", "engine"?: "..."}` *(en `production` omite `"engine"` para evitar fingerprinting; nunca expone credenciales ni `DATABASE_URL`)* |

---

### 3.2 Hogares, Miembros y Cuentas (`/api/households`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households` | `201` | `CreateHouseholdRequest` | `HouseholdResponse` | `400`, `401`, `422` |
| `GET` | `/api/households` | `200` | — | `HouseholdResponse[]` | `401` |
| `GET` | `/api/households/{household_id}` | `200` | — | `HouseholdResponse` | `401`, `403`, `404` |
| `POST` | `/api/households/{household_id}/members` | `200` | `AddMemberRequest` *(requiere rol `admin`)* | `HouseholdResponse` | `400`, `401`, `403`, `404` |
| `GET` | `/api/households/{household_id}/accounts` | `200` | — | `AccountResponse[]` | `401`, `403`, `404` |
| `POST` | `/api/households/{household_id}/accounts` | `201` | `CreateAccountRequest` *(requiere rol `admin`)* | `AccountResponse` | `400`, `401`, `403`, `404`, `422`, `429` |
| `DELETE` | `/api/households/{household_id}/accounts/{account_id}` | `200` | — *(requiere rol `admin`)* | `AccountResponse` | `400`, `401`, `403`, `404`, `429` |

**DTOs principales:**
- `CreateHouseholdRequest`: `{ name: string (2..100), default_currency?: string (len=3, default "COP") }`
- `AddMemberRequest`: `{ user_id: string (1..128), role?: "admin" | "member" | null (default null: asigna "member" a altas nuevas y preserva el rol actual si el usuario ya pertenece al hogar) }`
- `CreateAccountRequest`: `{ name: string (2..100), account_type?: AccountType (default "savings", max 32), currency?: string (len=3), institution?: string (max 100), last4?: string (regex ^[0-9]{4}$) }`
- `AccountResponse`: `{ id, household_id, name, account_type, currency, institution?, last4?, status, created_at }`
- `HouseholdResponse`: `{ id, name, status, default_currency, members: string[], current_user_role: "admin" | "member", accounts: AccountResponse[], created_at }`

---

### 3.3 Canal Pasivo de Telegram (`/api/households/{household_id}/channels/telegram`)

| Método | Ruta | Status OK | Rol requerido | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/households/{household_id}/channels/telegram` | `200` | Miembro (`member` / `admin`) | `TelegramChannelStatusResponse` | `401`, `403`, `404` |
| `POST` | `/api/households/{household_id}/channels/telegram/pairing-code` | `201` | `admin` | `TelegramPairingCodeResponse` | `400`, `401`, `403`, `404`, `409` |
| `POST` | `/api/households/{household_id}/channels/telegram/pause` | `200` | `admin` | `TelegramChannelStatusResponse` | `400`, `401`, `403`, `404` |
| `POST` | `/api/households/{household_id}/channels/telegram/resume` | `200` | `admin` | `TelegramChannelStatusResponse` | `400`, `401`, `403`, `404` |
| `DELETE` | `/api/households/{household_id}/channels/telegram` | `200` | `admin` | `TelegramChannelStatusResponse` | `400`, `401`, `403`, `404` |

**DTOs principales:**
- `TelegramChannelStatusResponse`: `{ provider: "telegram", status: MessagingChannelStatus, status_label: "Desconectado" | "Esperando conexión" | "Escuchando mensajes e imágenes" | "Pausado", chat_title?: string | null, linked_at?: ISO-8601 | null, pairing_expires_at?: ISO-8601 | null, bot_username?: string | null, can_manage: boolean }` *(nunca expone códigos de vinculación ni hashes)*
- `TelegramPairingCodeResponse`: `{ code: "FAM-XXXXXXXX", command: "/vincular FAM-XXXXXXXX", expires_at: ISO-8601, expires_in_seconds: 600, bot_username?: string | null, status: "pending_pairing" }` *(8 caracteres Base32 sin ambiguos, >39 bits de entropía; el código en texto plano se devuelve únicamente en el `201` de creación; rate-limited a 5 req / 10 min)*

---

### 3.4 Importaciones Manuales (`/api/households/{household_id}/imports`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households/{household_id}/imports/whatsapp` | `201` | `multipart/form-data` (`file`, máx `5 MB` y `500` mensajes por carga) | `ImportWhatsAppApiResponse` | `400`, `401`, `403`, `404`, `409`, `413`, `429`, `502`, `504` |
| `POST` | `/api/households/{household_id}/imports/receipt` | `201` | `multipart/form-data` (`file`, máx `10 MB`, firma binaria validada `JPG`, `JPEG`, `PNG`, `WEBP`, `PDF`) | `ImportReceiptApiResponse` | `400`, `401`, `403`, `404`, `409`, `413`, `422`, `429`, `502`, `504` |
| `GET` | `/api/households/{household_id}/imports` | `200` | Query: `limit?` (`1..500`), `offset?` (`>= 0`) | `ImportBatchResponse[]` | `401`, `403`, `404`, `422` |

**DTOs principales:**
- `ImportWhatsAppApiResponse`: `{ batch_id, total_messages, candidates_extracted, status, message }`
- `ImportReceiptApiResponse`: `{ batch_id, status, extracted_text_preview, candidate_created, candidate_id?, message }` *(si un intento previo quedó en estado `failed` por error temporal del proveedor, volver a subir el mismo archivo reactiva el lote de forma idempotente sin devolver `409`; archivos ilegibles o vacíos retornan `422`)*
- `ImportBatchResponse`: `{ id, household_id, source_type, original_filename, status, total_items, processed_items, error_summary?, created_at }` *(`error_summary` contiene únicamente mensajes sanitizados en español, nunca salidas crudas del proveedor)*

---

### 3.5 Movimientos, Revisión, Evidencias, Reportes y Exportación (`/api/households/{household_id}`)

| Método | Ruta | Status OK | Request / Query | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/households/{household_id}/movements` | `200` | Query: `status?` (`ReviewStatus`), `movement_type?` (`MovementType`), `category?` (max 80), `limit?` (`1..500`), `offset?` (`>= 0`) | `FinancialEntryResponse[]` | `401`, `403`, `404`, `422` |
| `GET` | `/api/households/{household_id}/movements/{entry_id}/evidence-url` | `200` | — | `EvidenceUrlResponse` + header `Cache-Control: no-store` | `401`, `403`, `404` |
| `GET` | `/api/households/{household_id}/movements/{entry_id}/evidence-file` | `200` | — *(activo únicamente cuando `file_storage.supports_direct_signed_urls == false` en dev/test; retorna `404` en modo Storage firmado)* | Bytes del comprobante (`Content-Type` derivado, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`) | `401`, `403`, `404` |
| `POST` | `/api/households/{household_id}/movements/{entry_id}/approve` | `200` | `ApproveMovementRequest?` | `FinancialEntryResponse` | `400`, `401`, `403`, `404` |
| `POST` / `PATCH` | `/api/households/{household_id}/movements/{entry_id}/correct` | `200` | `CorrectMovementRequest` | `FinancialEntryResponse` | `400`, `401`, `403`, `404`, `422` |
| `POST` | `/api/households/{household_id}/movements/{entry_id}/discard` | `200` | `DiscardMovementRequest` | `FinancialEntryResponse` | `400`, `401`, `403`, `404`, `422` |
| `GET` | `/api/households/{household_id}/reports/summary` | `200` | Query: `start_date?`, `end_date?` (`YYYY-MM-DD`) | `FinancialSummaryResponse` | `401`, `403`, `404` |
| `GET` | `/api/households/{household_id}/exports/csv` | `200` | — | `text/csv; charset=utf-8` (`Content-Disposition` sanitizado, `Cache-Control: no-store`, `X-Content-Type-Options: nosniff`, celdas protegidas contra CSV Formula Injection) | `401`, `403`, `404`, `429` |

**DTOs principales:**
- `ApproveMovementRequest`: `{ account_id?: string (max 64) | null }` *(requiere cuenta activa válida perteneciente al hogar)*
- `CorrectMovementRequest`: `{ amount: Decimal (>0, <= 999999999999.99), category: string (1..80), description: string (1..300), transaction_date: YYYY-MM-DD, currency?: string (len=3, default "COP"), account_id?: string (max 64) | null }`
- `DiscardMovementRequest`: `{ reason: string (3..500) }`
- `EvidenceUrlResponse`: `{ url: string, expires_in_seconds: int (<= 300), mime_type: string, file_name: string }`
- `FinancialEntryResponse`:
  ```json
  {
    "id": "string",
    "household_id": "string",
    "account_id": "string | null",
    "account_name": "string | null",
    "movement_type": "income | expense",
    "amount": "125000.00",
    "currency": "COP",
    "transaction_date": "2026-12-28",
    "category": "Alimentación",
    "description": "string",
    "review_status": "pending | approved | discarded",
    "source_type": "whatsapp_text | image | document | telegram_text | telegram_image | telegram_document",
    "sender": "string | null",
    "has_evidence_file": true,
    "file_name": "string | null",
    "evidence_snippet": "string | null",
    "approved_by": "string | null",
    "reviewed_at": "ISO-8601 | null",
    "discard_reason": "string | null"
  }
  ```
- `FinancialSummaryResponse`: `{ household_id, total_income, total_expense, net_balance, approved_count, pending_count, discarded_count }` *(totales calculados exclusivamente sobre movimientos `approved`)*

---

### 3.6 Asistente IA (`/api/households/{household_id}/ai`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households/{household_id}/ai/ask` | `200` | `AskQuestionApiRequest` | `AskQuestionApiResponse` | `401`, `403`, `404`, `422`, `429`, `502`, `504` |

**DTOs principales:**
- `AskQuestionApiRequest`: `{ question: string (3..1000), top_k?: int (1..20, default 5) }`
- `CitationApiResponse`: `{ chunk_id, source_item_id, title_or_sender, date_or_time, snippet, formatted_citation }` *(usa etiquetas naturales `"Grupo de Telegram"`, `"Comprobante de Telegram"`, `"Chat de WhatsApp"`, `"Comprobante cargado"`)*
- `AskQuestionApiResponse`: `{ household_id, question, query_type, answer, has_sufficient_evidence, citations: CitationApiResponse[], sql_data?: object | null }`

---

## 4. Invariantes de contrato para agentes

1. **Sin jerga interna en UI:** Los valores técnicos (`whatsapp_text`, `telegram_text`, `telegram_image`, `telegram_document`, `rag`, `sql`, `pending`) se mapean a etiquetas amigables en `web/`; nunca se muestran crudos al usuario final.
2. **Aislamiento por hogar y RBAC:** Todo endpoint bajo `/api/households/{household_id}/...` valida membresía en backend antes de devolver o mutar datos; administración de miembros, cuentas familiares (`POST`/`DELETE /accounts`) y canal Telegram exige rol `admin`. `FinancialEntryResponse.file_name` expone únicamente el nombre base del archivo (nunca la ruta interna de almacenamiento). `web/lib/api.ts` descarga exportaciones CSV con headers autenticados y nunca envía headers de identidad hacia orígenes externos distintos de `NEXT_PUBLIC_API_URL`.
3. **Retrocompatibilidad:** Antes de renombrar o eliminar campos de respuesta, actualizar `web/lib/**` y `web/features/**` en el mismo commit.
