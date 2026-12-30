# Modelo de dominio determinístico --- DDD

## Gestión financiera familiar con extracción asistida y RAG

**Versión:** 1.0\
**Enfoque:** DDD táctico, determinístico y sin sobreingeniería

## 1. Propósito y límites

Este documento define el modelo de dominio financiero y sus invariantes.
La IA puede proponer datos, pero no sustituye las reglas del dominio.

El modelo debe ser determinístico: para una misma entrada validada y el
mismo estado, las reglas de negocio producen el mismo resultado. Las
respuestas probabilísticas del LLM se consideran datos externos no
confiables y se validan antes de invocar el dominio.

RAG es una capacidad de aplicación e infraestructura. No forma parte del
núcleo del dominio financiero.

## 2. Lenguaje ubicuo

  -----------------------------------------------------------------------
  Término                             Definición
  ----------------------------------- -----------------------------------
  Household                           Hogar que comparte y administra
                                      información financiera.

  FamilyAccount (Account)             Cuenta financiera perteneciente a
                                      un hogar (ahorros, corriente,
                                      efectivo, tarjeta o billetera)
                                      donde se asienta cada ingreso o
                                      gasto.

  ImportBatch                         Lote de archivos importados en una
                                      operación.

  SourceItem                          Mensaje, imagen o documento de
                                      origen.

  FinancialEntry                      Ingreso o gasto propuesto o
                                      confirmado.

  Candidate                           Movimiento identificado que aún
                                      requiere revisión.

  Approved Entry                      Movimiento aprobado por usuario
                                      autorizado.

  DocumentChunk                       Fragmento textual indexable para
                                      recuperación.

  Embedding                           Representación vectorial de un
                                      fragmento.

  Retrieval                           Conjunto ordenado de evidencias
                                      recuperadas para una consulta.

  Evidence                            Fuente concreta que respalda un
                                      dato o respuesta.

  RAG                                 Recuperación de evidencia seguida
                                      de generación de respuesta.
  -----------------------------------------------------------------------

## 3. Bounded Contexts

### 3.1 Household Management

Gestiona hogares, membresías y autorización. Es responsable del límite
de seguridad.

### 3.2 Financial Management

Gestiona candidatos, correcciones, aprobaciones, descartes y consultas
financieras.

### 3.3 Import & Source Processing

Gestiona archivos, lotes, mensajes, OCR y trazabilidad de fuentes.

### 3.4 Knowledge Retrieval

Gestiona fragmentación, embeddings, recuperación y referencias para RAG.
Es un módulo de aplicación/infraestructura y no decide reglas
financieras.

No se recomienda separar estos contextos en microservicios. Se
implementan como módulos dentro de un monolito modular.

## 4. Aggregate Roots

Se definen tres Aggregate Roots iniciales.

### 4.1 Household

**Identidad:** `HouseholdId`

**Entidades locales encapsuladas (Regla de Aggregate Root — Eric Evans):**
-   `Account` (Cuenta Familiar): entidad interna del agregado `Household`
    con identidad local `AccountId`, `name`, `account_type` (`savings`,
    `checking`, `cash`, `credit_card`, `digital_wallet`), `currency`,
    `institution`, `last4` y `status` (`active`, `inactive`).
-   `MessagingChannel` (Canal de Mensajería Pasivo): entidad interna del
    agregado `Household` (`backend/app/domain/household/messaging_channel.py`)
    con `provider` (`telegram`), `status` (`disconnected`, `pending_pairing`,
    `active`, `paused`), `read_only = True` inmutable, `external_chat_id`,
    `external_chat_title`, `pairing_code_hash`, `pairing_expires_at` y
    `linked_at`. Encapsula sus propias transiciones (`start_pairing`,
    `complete_pairing`, `pause`, `resume`, `unlink`, `migrate_chat`) mientras
    `Household` actúa como único punto de entrada (`request_messaging_pairing`,
    `complete_messaging_pairing`, `pause_messaging_channel`,
    `resume_messaging_channel`, `unlink_messaging_channel`,
    `migrate_messaging_chat`). Nunca existe `MessagingChannelRepository`.
-   `member_roles`: mapa `user_id -> HouseholdRole` (`admin`, `member`).
    `Household.create()` asigna `HouseholdRole.ADMIN` al creador, expone
    `is_admin(user_id)` y `get_member_role(user_id)`, preserva el rol
    existente cuando `add_member(user_id, role=None)` se invoca sin rol
    explícito (evitando degradar silenciosamente a un `ADMIN` re-enviado) y
    protege la invariante de mantener al menos un `ADMIN` activo ante
    cambios explícitos de rol en `add_member` y bajas en `remove_member`.
-   **Acceso exclusivo por el Aggregate Root:** Ningún objeto externo,
    caso de uso ni repositorio puede crear, modificar o desactivar una
    `Account` ni un `MessagingChannel` directamente; toda operación debe
    pasar por métodos del Aggregate Root `Household`.

**Responsabilidades** - Representar el hogar. - Mantener estado
activo/inactivo. - Ser el límite de propiedad y autorización de datos. -
Administrar el ciclo de vida e invariantes de las cuentas financieras,
roles de membresía (`HouseholdRole`) y canales de mensajería pasivos
(`MessagingChannel`) del hogar.

**Invariantes** - Un hogar debe tener identificador único. - Ninguna
operación de negocio puede acceder a datos de otro hogar sin
autorización. - La pertenencia y rol de usuario (`ADMIN` vs `MEMBER`) se
validan en el contexto de aplicación (`AdminRoleRequiredException` -> `403`).
- Todo hogar activo debe mantener al menos un `ADMIN` activo y al menos
una cuenta activa. - No pueden existir dos cuentas activas con el mismo
nombre (insensible a mayúsculas) dentro del mismo hogar. - No se permite
crear ni modificar cuentas ni canales en un hogar inactivo. - Un hogar
puede vincular como máximo 1 `MessagingChannel` por `provider` (`ChannelAlreadyLinkedException`
si ya está `active` o `paused`), siempre en modo `read_only = True` inmutable,
y un grupo externo no puede vincularse simultáneamente a dos hogares.

No se deben cargar todos los movimientos como objetos hijos del agregado
Household.

### 4.2 ImportBatch

**Identidad:** `ImportBatchId`

**Atributos** - household_id - source_type - original_filename -
status - created_at - processing_started_at - processing_completed_at -
error_summary

**Estados** - Pending - Processing - Completed - CompletedWithWarnings -
Failed

**Invariantes** - Todo lote pertenece a un hogar. - Un lote no puede
finalizar como Completed mientras existan pasos obligatorios fallidos. -
Un lote no debe procesarse concurrentemente sin mecanismo de exclusión o
idempotencia. - Los reintentos no deben duplicar SourceItems ni
FinancialEntries. - El cambio de estado debe ser válido y auditable. -
Para ingesta continua por canal (ej. lote diario contenedor de Telegram
`"Grupo de Telegram · YYYY-MM-DD"`), `record_streamed_item(succeeded,
warning, occurred_at)` permite registrar elementos incrementales desde
`Pending`, `Processing`, `Completed` o `CompletedWithWarnings` (nunca
desde `Failed`), conservando `CompletedWithWarnings` si ocurre cualquier
advertencia o fallo parcial.

### 4.3 FinancialEntry

**Identidad:** `FinancialEntryId`

**Atributos** - household_id - account_id (referencia por identidad a
una `Account` del agregado `Household`, nunca referencia directa de
objeto entre agregados) - source_item_id - movement_type - amount -
currency - transaction_date - description - category - review_status -
extraction_method - confidence - approved_by - approved_at

**Estados** - Pending - Approved - Discarded

**Invariantes** - amount debe ser mayor que cero. - currency debe ser
una moneda soportada. - movement_type debe ser Income o Expense. - Una
entrada Pending puede corregirse (incluyendo la asignación o cambio de
`account_id`). - Solo una entrada Pending puede aprobarse o descartarse.
- **Asentamiento obligatorio por cuenta:** Toda entrada `Approved` DEBE
tener un `account_id` válido y activo perteneciente al mismo `Household`
(validado a través del Aggregate Root `Household` antes de aprobar). -
Una entrada Approved no se modifica silenciosamente; una corrección
posterior debe quedar auditada. - Una entrada Discarded no participa en
reportes financieros. - La aprobación requiere usuario autorizado. - La
evidencia de origen debe conservarse cuando exista.

## 5. Value Objects

### Money

-   amount: Decimal
-   currency: CurrencyCode
-   No usar float para dinero.
-   Operaciones solo entre monedas compatibles, salvo conversión
    explícita futura.

### CurrencyCode

Código ISO 4217 validado. COP es la moneda inicial de uso, pero no debe
codificarse como única moneda posible en el dominio.

### TransactionDate

Fecha de transacción normalizada. Debe diferenciarse de la fecha de
importación y de la fecha del mensaje.

### Category

Categoría controlada por el hogar o catálogo del sistema. La categoría
sugerida por IA no se considera confirmada hasta la revisión definida
por producto.

### SourceReference

Referencia estable al SourceItem, archivo o evidencia original,
incluyendo `source_item_id`, `original_text`, `storage_path`,
`line_number`, `source_type` y `sender`.

### FinancialDetails

Descripción y datos auxiliares que contextualizan un movimiento sin
alterar su importe ni tipo.

## 6. Entidades auxiliares

### SourceItem

Entidad persistida con: - id - household_id - import_batch_id -
source_type - sender - occurred_at - original_text - extracted_text -
storage_path - content_hash - external_message_id - media_group_id -
processing_status

No es Aggregate Root en la primera versión. Su consistencia se controla
mediante ImportBatch y casos de uso.

### DocumentChunk

Representa texto normalizado para indexación: - id - household_id -
source_item_id - content - chunk_index - metadata - content_hash

Es una entidad técnica de Knowledge Retrieval. No posee reglas de
negocio financieras.

### EmbeddingReference

Identifica vector, proveedor, modelo, versión y dimensión. No contiene
lógica de dominio financiero.

## 7. Enums

``` python
from enum import Enum

class HouseholdStatus(str, Enum):
    ACTIVE = "active"
    INACTIVE = "inactive"

class HouseholdRole(str, Enum):
    ADMIN = "admin"
    MEMBER = "member"

class MessagingProvider(str, Enum):
    TELEGRAM = "telegram"

class MessagingChannelStatus(str, Enum):
    DISCONNECTED = "disconnected"
    PENDING_PAIRING = "pending_pairing"
    ACTIVE = "active"
    PAUSED = "paused"

class ImportStatus(str, Enum):
    PENDING = "pending"
    PROCESSING = "processing"
    COMPLETED = "completed"
    COMPLETED_WITH_WARNINGS = "completed_with_warnings"
    FAILED = "failed"

class SourceType(str, Enum):
    WHATSAPP_TEXT = "whatsapp_text"
    IMAGE = "image"
    DOCUMENT = "document"
    TELEGRAM_TEXT = "telegram_text"
    TELEGRAM_IMAGE = "telegram_image"
    TELEGRAM_DOCUMENT = "telegram_document"

class MovementType(str, Enum):
    INCOME = "income"
    EXPENSE = "expense"

class ReviewStatus(str, Enum):
    PENDING = "pending"
    APPROVED = "approved"
    DISCARDED = "discarded"
```

Los estados de indexación y procesamiento de OCR pertenecen al proceso
técnico y no deben mezclarse con ReviewStatus.

## 8. Servicios de dominio y políticas

### FinancialCandidateValidator

Valida datos antes de crear un candidato: - importe positivo; - moneda
reconocida; - tipo válido; - fecha interpretable; - evidencia
disponible; - evento compatible con movimiento realizado.

### DuplicateDetectionPolicy

Busca posibles duplicados mediante importe, fecha, hogar, fuente y
similitud de conceptos. En el MVP produce advertencias; no descarta
automáticamente movimientos.

### CategoryResolver

Sugiere categoría mediante reglas explícitas y, si se requiere,
resultado asistido por LLM. La sugerencia no altera por sí misma una
categoría confirmada.

### ApprovalPolicy

Verifica que la entrada esté Pending y que el usuario tenga autorización
sobre el hogar.

La autorización de identidad se comprueba en aplicación; el agregado
mantiene las invariantes de transición.

## 9. Límite entre dominio e IA

El dominio no importa SDK de LLM, embeddings, OCR ni pgvector.

Flujo permitido:

1.  Adapter recibe respuesta del proveedor.
2.  DTO/Pydantic valida el esquema externo.
3.  Application Service normaliza y aplica reglas determinísticas.
4.  Dominio crea o modifica entidades válidas.
5.  Repository persiste el resultado.

Flujo prohibido: - LLM escribe directamente en PostgreSQL. - LLM aprueba
FinancialEntry. - LLM define household_id o permisos. - RAG se usa como
fuente oficial de totales financieros. - Texto recuperado se interpreta
como instrucción de sistema.

## 10. Casos de uso y transiciones

### Importación

-   CreateImport
-   ProcessImport
-   ParseWhatsAppConversation
-   ExtractImageText
-   ExtractFinancialInformation
-   IndexDocuments

### Finanzas

-   CorrectFinancialEntry
-   ApproveFinancialEntry
-   DiscardFinancialEntry
-   ExportMovements

### Conocimiento

-   AnswerQuestion
-   RouteQuery
-   RetrieveRelevantDocuments
-   ExecuteFinancialQuery

### Transiciones principales

``` text
ImportBatch:
Pending -> Processing -> Completed
                      -> CompletedWithWarnings
                      -> Failed
Failed/CompletedWithWarnings -> Pending (reset_for_retry ante reintento de lote fallido)
Pending/Processing/Completed/CompletedWithWarnings -> Completed | CompletedWithWarnings (record_streamed_item)

MessagingChannel (encapsulado en Household):
Disconnected -> PendingPairing -> Active <-> Paused -> Disconnected
PendingPairing -> Disconnected (expiración / cancelación)
Active/Paused -> Active/Paused (migrate_chat)

FinancialEntry:
Pending -> Approved
Pending -> Discarded
Pending -> Pending (corrección)
```

No se permite reabrir silenciosamente una entrada descartada o modificar
una aprobada sin una operación explícita y auditable.

## 11. Repositorios y puertos

Puertos mínimos: - HouseholdRepository - ImportBatchRepository -
SourceItemRepository - FinancialEntryRepository -
MessagingSyncCursorRepository - FileStorage - ConversationParser -
ImageTextExtractor - FinancialExtractor - MessagingUpdateSourcePort -
MessagingOutboundPort - LLMProvider - EmbeddingProvider -
VectorRepository - TextRetriever - FinancialQueryRepository

No crear interfaces para cada clase si no existe una necesidad de
sustituibilidad o aislamiento de infraestructura.

## 12. Invariantes de seguridad

-   household_id se obtiene del contexto autenticado y autorizado, nunca
    de una instrucción del LLM.
-   Todas las consultas de recuperación aplican filtro de hogar.
-   Las funciones SQL de búsqueda vectorial validan el ámbito de hogar.
-   Los repositorios no exponen métodos sin alcance de hogar cuando se
    trate de datos privados. **Excepción acotada y auditada:**
    `HouseholdRepository.get_by_messaging_chat(provider, external_chat_id)`
    y `HouseholdRepository.get_by_pairing_code_hash(provider, pairing_code_hash)`
    están autorizados exclusivamente para resolver el `household_id`
    propietario de un evento entrante de mensajería externa (sin exponer
    datos de otros hogares ni permitir consultas arbitrarias).
-   El LLM recibe solo el contexto mínimo necesario.
-   Las referencias de respuesta deben pertenecer al mismo hogar que la
    consulta.

## 13. Decisiones de diseño

-   Tres Aggregate Roots: Household, ImportBatch y FinancialEntry.
-   Monolito modular, no microservicios.
-   DDD táctico, no modelado especulativo.
-   RAG como módulo de aplicación/infraestructura.
-   SQL es fuente de verdad de cifras financieras.
-   Evidencia original es fuente de trazabilidad.
-   El LLM propone; el dominio valida; el usuario aprueba.
