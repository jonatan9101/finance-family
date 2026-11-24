# Contratos HTTP — Backend ↔ Frontend (`contracts.md`)

Este documento es la **única fuente de verdad** para el contrato de integración entre `backend/` (FastAPI) y `web/` (Next.js / TypeScript).

> **Regla obligatoria:** Todo cambio en `backend/app/api/**` o en los clientes HTTP de `web/lib/**` debe actualizar este archivo en el **mismo commit**.

---

## 1. Convenciones globales

- **Base URL local:** `http://127.0.0.1:8000` (configurable en frontend vía `NEXT_PUBLIC_API_URL`).
- **Formato:** JSON (`application/json`), salvo endpoints de carga de archivos (`multipart/form-data`) y exportación CSV (`text/csv`).
- **Montos monetarios:**
  - En **request** (`CorrectMovementRequest.amount`): número o string decimal estrictamente mayor que `0` (`Decimal > 0`).
  - En **response**: string decimal con 2 decimales (ej. `"125000.00"`). Nunca asumir `float` para cálculos contables.
- **Fechas:** ISO 8601 (`YYYY-MM-DD` para `transaction_date`; timestamp ISO 8601 para `created_at`, `reviewed_at`).

### Headers de autenticación

Resueltos por `backend/app/api/dependencies.py` (`get_current_user_id`):

| Header | Prioridad | Descripción |
| --- | --- | --- |
| `X-User-Id` | 1 | Identificador explícito del usuario autenticado (desarrollo local / pruebas). |
| `Authorization` | 2 | `Bearer <token>` (Supabase Auth o token local). |
| *(ninguno)* | Fallback local | Resuelve a `"user-default"` solo en desarrollo local. |

### Semántica de errores HTTP

| Código | Significado en el contrato |
| --- | --- |
| `400 Bad Request` | Violación de invariante de dominio (`{"detail": "...", "error_type": "invariant_violation"}`) o valor de enum inválido. |
| `401 Unauthorized` | Credencial/API Key del proveedor LLM inválida (`POST /ai/ask`). |
| `403 Forbidden` | Usuario autenticado pero sin membresía en el `household_id` solicitado. |
| `404 Not Found` | Hogar o movimiento inexistente. |
| `409 Conflict` | Importación duplicada por hogar (hash binario `SHA-256` o número único de comprobante / `CUS`). |
| `422 Unprocessable Entity` | Error de validación estructural Pydantic. |
| `429 Too Many Requests` | Límite de cuota/velocidad del proveedor LLM excedido. |
| `502 Bad Gateway` | Error del proveedor externo LLM. |
| `503 Service Unavailable` | Base de datos no disponible en `/ready`. |
| `504 Gateway Timeout` | Tiempo de espera agotado al consultar el proveedor LLM. |

---

## 2. Enums compartidos

Alineados con `backend/app/domain/shared/enums.py`:

- `HouseholdStatus`: `"active" | "inactive"`
- `AccountType`: `"savings" | "checking" | "cash" | "credit_card" | "digital_wallet"`
- `AccountStatus`: `"active" | "inactive"`
- `ImportStatus`: `"pending" | "processing" | "completed" | "completed_with_warnings" | "failed"`
- `SourceType`: `"whatsapp_text" | "image" | "document"`
- `MovementType`: `"income" | "expense"`
- `ReviewStatus`: `"pending" | "approved" | "discarded"`
- `QueryType`: `"sql" | "rag" | "hybrid"`

---

## 3. Endpoints

### 3.1 Salud (`Health`)

| Método | Ruta | Status OK | Response |
| --- | --- | --- | --- |
| `GET` | `/health` | `200` | `{"status": "ok", "service": "finance_family_backend"}` |
| `GET` | `/ready` | `200` / `503` | `{"status": "ready", "database": "connected"}` |

---

### 3.2 Hogares y Cuentas (`/api/households`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households` | `201` | `CreateHouseholdRequest` | `HouseholdResponse` | `400`, `422` |
| `GET` | `/api/households` | `200` | — | `HouseholdResponse[]` | — |
| `GET` | `/api/households/{household_id}` | `200` | — | `HouseholdResponse` | `403`, `404` |
| `POST` | `/api/households/{household_id}/members` | `200` | `AddMemberRequest` | `HouseholdResponse` | `400`, `403`, `404` |
| `GET` | `/api/households/{household_id}/accounts` | `200` | — | `AccountResponse[]` | `403`, `404` |
| `POST` | `/api/households/{household_id}/accounts` | `201` | `CreateAccountRequest` | `AccountResponse` | `400`, `403`, `404` |
| `DELETE` | `/api/households/{household_id}/accounts/{account_id}` | `200` | — | `AccountResponse` | `400`, `403`, `404` |

**DTOs principales:**
- `CreateHouseholdRequest`: `{ name: string (2..100), default_currency?: string (len=3, default "COP") }`
- `AddMemberRequest`: `{ user_id: string (min 1) }`
- `CreateAccountRequest`: `{ name: string (2..100), account_type?: AccountType (default "savings"), currency?: string (len=3), institution?: string (max 100), last4?: string (max 4) }`
- `AccountResponse`: `{ id, household_id, name, account_type, currency, institution?, last4?, status, created_at }`
- `HouseholdResponse`: `{ id, name, status, default_currency, members: string[], accounts: AccountResponse[], created_at }`

---

### 3.3 Importaciones (`/api/households/{household_id}/imports`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households/{household_id}/imports/whatsapp` | `201` | `multipart/form-data` (`file`) | `ImportWhatsAppApiResponse` | `403`, `404`, `409` |
| `POST` | `/api/households/{household_id}/imports/receipt` | `201` | `multipart/form-data` (`file`) | `ImportReceiptApiResponse` | `403`, `404`, `409` |
| `GET` | `/api/households/{household_id}/imports` | `200` | — | `ImportBatchResponse[]` | `403`, `404` |

**DTOs principales:**
- `ImportWhatsAppApiResponse`: `{ batch_id, total_messages, candidates_extracted, status, message }`
- `ImportReceiptApiResponse`: `{ batch_id, status, extracted_text_preview, candidate_created, candidate_id?, message }`
- `ImportBatchResponse`: `{ id, household_id, source_type, original_filename, status, total_items, processed_items, error_summary?, created_at }`

**Reglas de idempotencia y duplicados (`409 Conflict`):**
- `POST /imports/receipt` y `POST /imports/whatsapp` devuelven `409 Conflict` con `{"detail": "..."}` cuando se detecta una carga duplicada en el hogar (`DuplicateImportApplicationException`).
- En WhatsApp, los mensajes ya registrados en el hogar (`content_hash`) se omiten automáticamente para procesar solo mensajes nuevos.

---

### 3.4 Movimientos, Revisión, Reportes y Exportación (`/api/households/{household_id}`)

| Método | Ruta | Status OK | Request / Query | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `GET` | `/api/households/{household_id}/movements` | `200` | Query: `status?`, `movement_type?`, `category?` | `FinancialEntryResponse[]` | `403`, `404` |
| `POST` | `/api/households/{household_id}/movements/{entry_id}/approve` | `200` | `ApproveMovementRequest?` | `FinancialEntryResponse` | `400`, `403`, `404` |
| `POST` / `PATCH` | `/api/households/{household_id}/movements/{entry_id}/correct` | `200` | `CorrectMovementRequest` | `FinancialEntryResponse` | `400`, `403`, `404`, `422` |
| `POST` | `/api/households/{household_id}/movements/{entry_id}/discard` | `200` | `DiscardMovementRequest` | `FinancialEntryResponse` | `400`, `403`, `404`, `422` |
| `GET` | `/api/households/{household_id}/reports/summary` | `200` | Query: `start_date?`, `end_date?` (`YYYY-MM-DD`) | `FinancialSummaryResponse` | `403`, `404` |
| `GET` | `/api/households/{household_id}/exports/csv` | `200` | — | `text/csv` (`movimientos_{household_id}.csv`) | `403`, `404` |

**DTOs principales:**
- `ApproveMovementRequest`: `{ account_id?: string | null }` *(si se omite, el caso de uso requiere cuenta activa válida según invariantes del hogar)*
- `CorrectMovementRequest`: `{ amount: Decimal (>0), category: string, description: string, transaction_date: YYYY-MM-DD, currency?: string (default "COP"), account_id?: string | null }`
- `DiscardMovementRequest`: `{ reason: string (min 3) }`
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
    "transaction_date": "2026-11-23",
    "category": "Alimentación",
    "description": "string",
    "review_status": "pending | approved | discarded",
    "source_type": "image | whatsapp_text",
    "file_name": "string | null",
    "evidence_snippet": "string | null",
    "approved_by": "string | null",
    "reviewed_at": "ISO-8601 | null",
    "discard_reason": "string | null"
  }
  ```
- `FinancialSummaryResponse`: `{ household_id, total_income, total_expense, net_balance, approved_count, pending_count, discarded_count }` *(totales calculados exclusivamente sobre movimientos `approved`)*

---

### 3.5 Asistente IA (`/api/households/{household_id}/ai`)

| Método | Ruta | Status OK | Request | Response | Errores |
| --- | --- | --- | --- | --- | --- |
| `POST` | `/api/households/{household_id}/ai/ask` | `200` | `AskQuestionApiRequest` | `AskQuestionApiResponse` | `401`, `403`, `404`, `422`, `429`, `502`, `504` |

**DTOs principales:**
- `AskQuestionApiRequest`: `{ question: string (min 3), top_k?: int (1..20, default 5) }`
- `CitationApiResponse`: `{ chunk_id, source_item_id, title_or_sender, date_or_time, snippet, formatted_citation }`
- `AskQuestionApiResponse`: `{ household_id, question, query_type, answer, has_sufficient_evidence, citations: CitationApiResponse[], sql_data?: object | null }`

---

## 4. Invariantes de contrato para agentes

1. **Sin jerga interna en UI:** Los valores técnicos (`whatsapp_text`, `rag`, `sql`, `pending`) se mapean a etiquetas amigables en `web/`; nunca se muestran crudos al usuario final.
2. **Aislamiento por hogar:** Todo endpoint bajo `/api/households/{household_id}/...` valida membresía en backend antes de devolver o mutar datos.
3. **Retrocompatibilidad:** Antes de renombrar o eliminar campos de respuesta, actualizar `web/lib/**` y `web/features/**` en el mismo commit.
