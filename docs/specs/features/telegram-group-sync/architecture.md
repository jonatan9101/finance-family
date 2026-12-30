# Definición Arquitectónica — Integración de grupo de Telegram

## Feature: `telegram-group-sync`

**Versión:** 1.0\
**Estilo arquitectónico:** Monolito modular + Arquitectura Hexagonal (Ports & Adapters) + DDD táctico\
**Fecha:** 2026-12-28

> Documento conciliado a partir del debate entre las perspectivas Pragmática y Crítica, alineado con `AGENTS.md`, `docs/ddd-definition/domain-model.md` y `docs/specs/wip/telegram-group-sync/technical.md`.

---

## 1. Contexto y encaje en la arquitectura actual

La integración pasiva con Telegram se incorpora al monolito modular existente sin crear microservicios, colas externas ni contenedores Docker adicionales. Participan los cuatro Bounded Contexts del sistema respetando estrictamente sus límites:

1. **Household Management (`Household` Aggregate Root):** incorpora roles de membresía (`HouseholdRole`: `admin` y `member`, protegidos vía `ManageHouseholdMembersUseCase` e invariante de último `ADMIN`) y encapsula la entidad local `MessagingChannel` (`backend/app/domain/household/messaging_channel.py`). Al igual que `Account`, ninguna capa externa muta ni persiste `MessagingChannel` por fuera del Aggregate Root `Household`.
2. **Import & Source Processing (`ImportBatch` Aggregate Root + `SourceItem`):** agrupa los mensajes y comprobantes recibidos desde Telegram en un único `ImportBatch` diario contenedor por hogar (`source_type = telegram_text`, `original_filename = "Grupo de Telegram · YYYY-MM-DD"`, sin `chat_id` técnico y con índice `UNIQUE` parcial, actualizado vía `record_streamed_item(succeeded, warning, occurred_at)`), mientras cada `SourceItem` preserva `external_message_id`, `media_group_id`, `content_hash` (`SHA-256`), `storage_path`, `sender` y su `source_type` exacto (`telegram_text`, `telegram_image`, `telegram_document`).
3. **Financial Management (`FinancialEntry` Aggregate Root):** permanece intacto en sus invariantes contables (`Decimal > 0`, estado inicial `Pending`, aprobación humana obligatoria con cuenta activa validada vía `Household`); solo enriquece `SourceReference` con `source_type` y `sender` para trazabilidad en revisión.
4. **Knowledge Retrieval (aplicación/infraestructura):** `DocumentChunker` y `ExtractAndIndexSourceService` residen en `backend/app/application/services/` para compartir de forma limpia (DRY y DIP) extracción financiera, sugerencia de cuenta e indexación selectiva de mensajes sustantivos (`RF-08`) y comprobantes de Telegram en `document_chunks` y `document_embeddings` (`pgvector` + FTS español), manteniendo el aislamiento estricto por `household_id`.

Todas las dependencias apuntan estrictamente hacia `domain` y `application`. Los casos de uso (`ManageHouseholdMembersUseCase`, `ManageTelegramChannelUseCase`, `HandleTelegramChannelEventUseCase`, `IngestTelegramMessageUseCase`, `GetMovementEvidenceUrlUseCase`) interactúan únicamente con dominio, servicios de aplicación y puertos estrechos (ISP: `MessagingOutboundPort`, `FinancialExtractor`, `ImageTextExtractor`, `FileStorage`, repositorios), mientras `TelegramPollingWorker` consume `MessagingUpdateSourcePort` y `Database.try_advisory_lock()`, todo ensamblado explícitamente en `backend/app/bootstrap.py`.

---

## 2. Vista de componentes (Arquitectura Hexagonal)

```mermaid
flowchart LR
    subgraph Inbound["Adaptadores de Entrada"]
        WEB["Frontend Next.js (ImportView y ReviewView)"]
        API["FastAPI Routers (households, channels, movements, auth JWT)"]
        POLL["TelegramPollingWorker (FastAPI lifespan + Database.try_advisory_lock)"]
    end

    subgraph Core["Núcleo de Aplicación y Dominio"]
        UC_MEM["ManageHouseholdMembersUseCase"]
        UC_MNG["ManageTelegramChannelUseCase"]
        UC_EVT["HandleTelegramChannelEventUseCase"]
        UC_ING["IngestTelegramMessageUseCase"]
        UC_EVID["GetMovementEvidenceUrlUseCase"]
        SVC_PIPE["ExtractAndIndexSourceService y DocumentChunker (application/services)"]
        PORTS["Puertos ISP (MessagingUpdateSourcePort, MessagingOutboundPort, FinancialExtractor, ImageTextExtractor, FileStorage, Repos)"]
        DOM_HH["Household Aggregate Root (Account, MessagingChannel, HouseholdRole)"]
        DOM_IMP["ImportBatch y SourceItem"]
        DOM_FIN["FinancialEntry y SourceReference"]
    end

    subgraph Outbound["Adaptadores de Salida"]
        TG_API["TelegramBotApiAdapter (httpx Long Polling + magic bytes)"]
        PG["Supabase PostgreSQL (psycopg v3 + RLS + pgvector + FTS)"]
        STG["SupabaseStorageAdapter (bucket privado + URL firmada 300s)"]
        OCR["PdfAndOcrTextExtractor (pypdf + TesseractImageTextExtractor)"]
        AI["HybridFinancialExtractor (LLMProvider + EmbeddingProvider)"]
    end

    WEB --> API
    API --> UC_MEM
    API --> UC_MNG
    API --> UC_EVID
    POLL --> UC_EVT
    POLL --> UC_ING

    UC_MEM --> DOM_HH
    UC_MEM --> PORTS
    UC_MNG --> DOM_HH
    UC_MNG --> PORTS
    UC_EVT --> DOM_HH
    UC_EVT --> PORTS
    UC_ING --> DOM_HH
    UC_ING --> DOM_IMP
    UC_ING --> SVC_PIPE
    UC_ING --> PORTS
    SVC_PIPE --> DOM_HH
    SVC_PIPE --> DOM_FIN
    SVC_PIPE --> PORTS
    UC_EVID --> DOM_HH
    UC_EVID --> DOM_FIN
    UC_EVID --> PORTS

    TG_API -. implementa .-> PORTS
    PG -. implementa .-> PORTS
    STG -. implementa .-> PORTS
    OCR -. implementa .-> PORTS
    AI -. implementa .-> PORTS
```

---

## 3. Diagramas de secuencia de los flujos principales

### 3.1 Vinculación segura en 3 pasos y rechazo silencioso de doble vinculación

```mermaid
sequenceDiagram
    actor Admin as Administrador del hogar
    participant Web as Frontend (TelegramChannelCard)
    participant API as FastAPI (/channels/telegram)
    participant ManageUC as ManageTelegramChannelUseCase
    participant Household as Household Aggregate Root
    participant Repo as SqlHouseholdRepository
    participant Poller as TelegramPollingWorker
    participant EventUC as HandleTelegramChannelEventUseCase
    participant Gateway as TelegramBotApiAdapter

    Admin->>Web: Pulsa "Conectar Grupo de Telegram"
    Web->>API: POST /api/households/{id}/channels/telegram/pairing-code
    API->>ManageUC: generate_pairing_code(household_id, user_id)
    ManageUC->>Repo: get_by_id(household_id)
    Repo-->>ManageUC: Household
    ManageUC->>Household: verificar is_admin(user_id) y request_messaging_pairing(code_hash, ttl=10m)
    Household-->>ManageUC: MessagingChannel en PendingPairing
    ManageUC->>Repo: save(Household)
    ManageUC-->>API: code texto plano "FAM-7K9P2M" y expires_at
    API-->>Web: HTTP 201 JSON (guía en 3 pasos)

    Admin->>Gateway: Envía "/vincular FAM-7K9P2M" en grupo familiar
    Poller->>Gateway: get_updates(offset=last_update_id+1, timeout=30)
    Gateway-->>Poller: IncomingMessagingUpdate (chat_type="group")
    Poller->>EventUC: handle_event(update)
    EventUC->>Repo: get_by_messaging_chat("telegram", chat_id)
    alt Grupo ya vinculado a otro hogar
        Repo-->>EventUC: Otro Household existente
        EventUC-->>Poller: Descarte en silencio absoluto (sin respuesta en Telegram)
    else Grupo libre y código válido no expirado
        EventUC->>Repo: get_by_pairing_code_hash("telegram", sha256(code))
        Repo-->>EventUC: Household propietario
        EventUC->>Household: complete_messaging_pairing(chat_id, chat_title, now)
        Household-->>EventUC: MessagingChannel en Active (hash limpiado)
        EventUC->>Repo: complete_messaging_pairing_atomic(Household, "telegram", sha256(code))
        Repo-->>EventUC: Confirmado (rowcount == 1)
        EventUC->>Gateway: send_message(chat_id, confirmación única breve solo lectura)
        EventUC-->>Poller: Vinculación completada y persistir last_update_id=update_id
    end
```

### 3.2 Captura pasiva de comprobante/álbum con caption, RAG y revisión con `evidence-url`

```mermaid
sequenceDiagram
    actor Member as Integrante en Telegram
    participant Poller as TelegramPollingWorker
    participant IngestUC as IngestTelegramMessageUseCase
    participant Gateway as TelegramBotApiAdapter
    participant OCR as PdfAndOcrTextExtractor (pypdf + Tesseract)
    participant Storage as SupabaseStorageAdapter
    participant Pipe as ExtractAndIndexSourceService
    participant DB as Repositorios PostgreSQL
    actor Reviewer as Usuario del hogar (Web)
    participant API as FastAPI (/movements)

    Member->>Gateway: Envía foto/álbum/PDF con caption financiero
    Poller->>Gateway: get_updates(offset=last_update_id+1, timeout=30)
    Gateway-->>Poller: Lote de updates (pre-scan de media_group_id)
    Poller->>IngestUC: ingest_message(update, shared_caption)
    IngestUC->>DB: Resolver Household activo por chat_id y validar Capa 1 (external_message_id)
    IngestUC->>Gateway: download_file(file_id, max_bytes=10MB)
    Gateway-->>IngestUC: Bytes validados por magic bytes
    IngestUC->>DB: Validar Capa 2 (duplicado binario SHA-256 por household_id)
    IngestUC->>OCR: extract_text(bytes, filename) en memoria
    OCR-->>IngestUC: Texto OCR o PDF
    IngestUC->>IngestUC: Consolidar evidencia "[texto archivo + caption]"
    IngestUC->>DB: Validar Capa 3 (duplicado Comprobante No. / CUS en household_id)
    IngestUC->>Storage: save_file(household_id, bytes, mime) solo tras superar las 3 capas
    Storage-->>IngestUC: storage_path privado
    IngestUC->>DB: Obtener/actualizar ImportBatch diario y persistir SourceItem
    IngestUC->>Pipe: Extraer candidato (event_status="completed"), match_account_from_text e indexar RAG
    Pipe->>DB: Guardar FinancialEntry (Pending) y embeddings (pgvector + FTS)
    Note over Gateway,Member: Silencio absoluto en el grupo de Telegram

    Reviewer->>API: GET /api/households/{id}/movements/{entry_id}/evidence-url
    API->>DB: Validar membresía, pertenencia de entry_id y prefijo "{household_id}/"
    API->>Storage: get_signed_url(storage_path, ttl=300)
    Storage-->>API: URL firmada temporal
    API-->>Reviewer: HTTP 200 (Cache-Control: no-store) para vista previa antes de aprobar
```

---

## 4. Modelo de dominio y persistencia

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ HOUSEHOLD_MEMBERS : "tiene miembros y roles"
    HOUSEHOLDS ||--o{ ACCOUNTS : "encapsula cuentas"
    HOUSEHOLDS ||--o{ MESSAGING_CHANNELS : "encapsula canal 1 por proveedor"
    HOUSEHOLDS ||--o{ IMPORT_BATCHES : "agrupa lotes diarios"
    HOUSEHOLDS ||--o{ SOURCE_ITEMS : "aisla evidencias"
    HOUSEHOLDS ||--o{ FINANCIAL_ENTRIES : "aisla movimientos"
    IMPORT_BATCHES ||--o{ SOURCE_ITEMS : "contiene"
    SOURCE_ITEMS ||--o{ FINANCIAL_ENTRIES : "respalda"
    ACCOUNTS ||--o{ FINANCIAL_ENTRIES : "asienta aprobados"

    HOUSEHOLDS {
        uuid id PK
        text name
        text status
        text default_currency
        timestamptz created_at
    }
    HOUSEHOLD_MEMBERS {
        uuid household_id PK
        uuid user_id PK
        text role
        timestamptz created_at
    }
    ACCOUNTS {
        uuid id PK
        uuid household_id FK
        text name
        text account_type
        text last4
        text status
    }
    MESSAGING_CHANNELS {
        uuid id PK
        uuid household_id FK
        text provider
        text status
        boolean read_only
        text external_chat_id
        text external_chat_title
        text pairing_code_hash
        timestamptz pairing_expires_at
        timestamptz linked_at
        timestamptz updated_at
    }
    MESSAGING_SYNC_CURSORS {
        text provider PK
        bigint last_update_id
        timestamptz updated_at
    }
    IMPORT_BATCHES {
        uuid id PK
        uuid household_id FK
        text source_type
        text original_filename
        text status
        int total_items
        int processed_items
    }
    SOURCE_ITEMS {
        uuid id PK
        uuid household_id FK
        uuid import_batch_id FK
        text source_type
        text sender
        text external_message_id
        text media_group_id
        text content_hash
        text storage_path
        timestamptz occurred_at
    }
    FINANCIAL_ENTRIES {
        uuid id PK
        uuid household_id FK
        uuid account_id FK
        uuid source_item_id FK
        text movement_type
        numeric amount
        text currency
        date transaction_date
        text review_status
    }
```

---

## 5. Ciclo de vida de `MessagingChannel`

```mermaid
stateDiagram-v2
    [*] --> Disconnected
    Disconnected --> PendingPairing: Admin solicita código (TTL 10 min)
    PendingPairing --> PendingPairing: Admin regenera código (invalida anterior)
    PendingPairing --> Disconnected: Código expira o Admin cancela
    PendingPairing --> Active: /vincular válido en grupo libre (confirma 1 vez y limpia hash)
    Active --> Active: migrate_to_chat_id (actualización atómica de chat_id)
    Active --> Paused: Admin pausa escucha
    Paused --> Active: Admin reanuda escucha (solo eventos nuevos)
    Active --> Disconnected: Admin desvincula grupo (preserva historial)
    Paused --> Disconnected: Admin desvincula grupo (preserva historial)
```

---

## 6. Reglas y restricciones arquitectónicas verificables

1. **Dirección de dependencias:** `backend/app/domain/` no importa `application`, `infrastructure`, `api`, `httpx`, `pypdf`, `PyJWT` ni `psycopg`; `backend/app/application/` depende solo de `domain`, `application/services` (`DocumentChunker`, `ExtractAndIndexSourceService`) y `application/ports` (incluyendo `FinancialExtractor` reubicado en puertos).
2. **Límites de Aggregate Root (Eric Evans):** toda operación sobre `MessagingChannel` y `Account` atraviesa el Aggregate Root `Household`. No existe `MessagingChannelRepository` ni `AccountRepository` independiente.
3. **Composición explícita:** todas las implementaciones concretas (`TelegramBotApiAdapter`, `MockMessagingGateway`, `TelegramPollingWorker`, repositorios, adaptadores de Storage e IA) se instancian exclusivamente en `backend/app/bootstrap.py`.
4. **Aislamiento multi-tenant y RBAC:** toda consulta y mutación exige `household_id` validado contra el usuario autenticado (JWT obligatorio en producción) y rol `HouseholdRole.ADMIN` en administración de miembros (`ManageHouseholdMembersUseCase`) y gestión del canal Telegram; reforzado en PostgreSQL con RLS mediante `is_household_member()` e `is_household_admin()`.
5. **Solo lectura y control humano:** `MessagingChannel.read_only` es inmutable (`True`), el bot emite únicamente una confirmación breve al vincular y nunca responde mensajes ordinarios; ningún flujo automatizado crea movimientos `Approved`.
6. **Sin sobreingeniería:** transporte Long Polling en `lifespan` de FastAPI con `Database.try_advisory_lock()`, `PdfAndOcrTextExtractor` componiendo `pypdf` pure Python sobre `TesseractImageTextExtractor`, `MessagingProvider` limitado a `telegram` (YAGNI), cero contenedores Docker extra y cero colas distribuidas externas.

---

## 7. Riesgos arquitectónicos y mitigaciones

| Riesgo | Impacto | Mitigación diseñada |
| --- | --- | --- |
| **Escalación de privilegios vía RLS de `household_members` o bypass de JWT** | Crítico | Migración `20261229000001` restringe escritura en `household_members` a `is_household_admin()`; `dependencies.py` bloquea `X-User-Id` y `Bearer` sin firma en `APP_ENV=production`. |
| **Fuerza bruta o secuestro de vinculación sobre `/vincular`** | Alto | Código Base32 de 6 caracteres almacenado solo como hash `SHA-256`, TTL 10 min, consumo single-use, rate-limit 5 intentos/10 min por `chat_id`, restricción a `group`/`supergroup`, índice único parcial `(provider, external_chat_id)` y silencio absoluto ante errores. |
| **Colisión de polling en despliegues con múltiples workers (`409 Conflict`)** | Alto | Lock exclusivo encapsulado en `Database.try_advisory_lock()` (`pg_try_advisory_lock` en PostgreSQL y lock de proceso + `--workers 1` en SQLite). |
| **Bloqueo del poller por poison pills o pérdida de mensajes por off-by-one/fallos transitorios** | Alto | Separación explícita: errores transitorios mantienen el cursor y aplican backoff con jitter; éxito y poison pills persisten `last_update_id = update.update_id` (sin `+ 1`, monótono) y solo `getUpdates` usa `offset = last_update_id + 1`. |
| **Archivos huérfanos en Storage por comprobantes recomprimidos duplicados** | Medio | Orden estricto de deduplicación antes de `save_file()`: `external_message_id` -> `SHA-256` -> OCR/PDF en memoria + `Comprobante No.`/`CUS` -> `save_file()` solo tras superar las 3 capas. |
| **Exposición del `TELEGRAM_BOT_TOKEN` o contenido de chats en logs** | Alto | Loggers `httpx`/`httpcore` en nivel `WARNING`, `SecretRedactingLogFilter` global para tokens Telegram/Bearer y prohibición estricta de loguear cuerpos de mensajes u OCR. |
| **Prompt injection o alucinación financiera en flujo automático desatendido** | Alto | Pre-calificación determinística previa al LLM, `system_instruction` + delimitadores `<untrusted_source_text>` con escape, validación Pydantic y grounding obligatorio del monto sobre el texto fuente. |
| **Pérdida de caption en álbumes partidos por reinicio** | Medio | Estrategia combinada: pre-scan de lote + caché acotada en memoria (`200` entradas, TTL `120 s`) + fallback durable por índice `idx_source_items_hh_media_group` en `source_items`. |
| **Fuga de archivos o IDOR en descarga de comprobantes** | Alto | Validación de membresía y pertenencia del `entry_id` al `household_id`, prefijo `{household_id}/`, `is_relative_to()` en almacenamiento local, URLs firmadas `<= 300 s` en Supabase Storage (o endpoint `evidence-file` con auth estándar en dev/test) y `Cache-Control: no-store`. |
| **Bot sin permisos para leer mensajes ordinarios en grupos de Telegram** | Medio | Documentación destacada del paso obligatorio `@BotFather /setprivacy -> Disable` en `README.md`, `local_deploy.md` y `technical.md`. |
