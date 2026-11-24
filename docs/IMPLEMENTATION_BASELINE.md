# IMPLEMENTATION_BASELINE.md

**Proyecto:** MVP de Gestión Financiera Familiar con IA y RAG  
**Fecha:** 2026-11-21  
**Autor / Tech Lead:** Antigravity (Senior Software Developer & Architect)  
**Estado:** Baseline Establecido — Fase de Contextualización Completada  

---

## 1. Arquitectura Identificada

El sistema se estructura como un **Monolito Modular** guiado por **Diseño Guiado por el Dominio (DDD táctico)** y **Arquitectura Hexagonal (Puertos y Adaptadores)**.

### Capas Arquitectónicas
1. **Dominio (`backend/app/domain`)**:
   - Totalmente independiente de frameworks, bases de datos o servicios externos.
   - Prohibido importar SDKs de IA, pgvector, FastAPI o Supabase.
   - Contiene Aggregate Roots (`Household`, `ImportBatch`, `FinancialEntry`), Value Objects (`Money`, `CurrencyCode`, `TransactionDate`, `Category`, `SourceReference`), entidades auxiliares (`SourceItem`, `DocumentChunk`), Enums y Domain Services / Policies (`FinancialCandidateValidator`, `ApprovalPolicy`, `CategoryResolver`, `DuplicateDetectionPolicy`).
2. **Aplicación (`backend/app/application`)**:
   - Casos de uso orquestadores explícitos (`CreateImportUseCase`, `ProcessImportUseCase`, `ExtractFinancialInformationUseCase`, `ApproveFinancialEntryUseCase`, `DiscardFinancialEntryUseCase`, `AnswerQuestionUseCase`, etc.).
   - Define los Puertos (interfaces/protocols) para persistencia, almacenamiento de archivos, OCR, proveedores de LLM y Embeddings, y motores de búsqueda (`HouseholdRepository`, `ImportBatchRepository`, `FinancialEntryRepository`, `FileStorage`, `ConversationParser`, `ImageTextExtractor`, `FinancialExtractor`, `LLMProvider`, `EmbeddingProvider`, `VectorRepository`, `TextRetriever`, etc.).
3. **Infraestructura (`backend/app/infrastructure`)**:
   - Implementa los puertos definidos por la capa de aplicación.
   - Adaptadores concretos: `PostgresHouseholdRepository`, `PostgresImportBatchRepository`, `PostgresFinancialEntryRepository`, `PostgresSourceItemRepository`, `WhatsAppTxtParser`, `TesseractImageTextExtractor`, `SupabaseStorageAdapter`, `ExternalLLMAdapter`, `ExternalEmbeddingAdapter`, `PgVectorRepository`, `PostgresFullTextRetriever`.
   - Modos mock/stub para ejecuciones sin credenciales externas.
   - Composición explícita de dependencias en `bootstrap.py`.
4. **API / Presentación (`backend/app/api`)**:
   - Endpoints REST FastAPI con Pydantic para validación de contratos de entrada/salida.
   - Manejo centralizado de excepciones y mapeo a códigos HTTP apropiados.
   - Dependencias de seguridad para autenticación (Supabase Auth) y autorización estricta por `household_id`.
5. **Frontend Web (`web`)**:
   - Aplicación Next.js con TypeScript, Tailwind CSS y componentes accesibles (WCAG 2.2 AA).
   - Separación estricta entre UI, estado y llamadas a la API REST.

---

## 2. Stack Tecnológico Confirmado

- **Frontend:** Next.js 15+ / React 19 + TypeScript + Tailwind CSS.
- **Backend:** Python 3.12 (CPython 3.12.14 instalado y verificado) + FastAPI + Pydantic v2 + Uvicorn + Pytest.
- **Gestión de dependencias Python:** `uv` (v0.12.5 verificado localmente) y `pip` virtual environment.
- **Base de Datos & Auth & Storage:** Supabase Local (PostgreSQL 15+ con pgvector, Supabase Auth, Supabase Storage).
- **Búsqueda Semántica & Textual:** pgvector (vector similarity search) + PostgreSQL Full Text Search (`tsvector`, `tsquery` en español).
- **OCR:** Tesseract OCR con paquete `spa` (con adaptador desacoplado y fallback mock para entornos donde el binario local no esté provisionado).
- **IA & Embeddings:** Proveedores externos (OpenAI / Gemini / compatibles) detrás de puertos `LLMProvider` y `EmbeddingProvider`, con implementación Mock determinística para testing local y desarrollo sin secretos.
- **Entorno Local:** Docker Desktop (v29.5.2) + Supabase CLI (v2.101.0 instalado vía Scoop).

---

## 3. Módulos y Responsabilidades

| Módulo | Responsabilidad |
|---|---|
| `households` | Gestión del Aggregate Root `Household`, membresías, invitaciones y aislamiento multi-inquilino. |
| `imports` | Aggregate Root `ImportBatch`, trazabilidad de lotes, estados y ciclo de vida de importación. |
| `sources` | Almacenamiento seguro de archivos originales, parsing de WhatsApp TXT (`SourceItem`), trazabilidad de mensajes y comprobantes. |
| `ocr` | Adaptador para Tesseract OCR en español (`spa`), preprocesamiento de imágenes y normalización de texto. |
| `financial_entries` | Aggregate Root `FinancialEntry`, estados `Pending`, `Approved`, `Discarded`, validación de importes positivos con `Decimal`, auditoría de revisión humana. |
| `extraction` | Servicio de extracción financiera híbrida (reglas regex determinísticas + LLM estructurado con Pydantic) y validación contra invariantes de dominio. |
| `knowledge` | Fragmentación reproducible (`DocumentChunk`), hashing, generación de embeddings vectoriales y sincronización de índices. |
| `retrieval` | Búsqueda vectorial con pgvector, búsqueda textual FTS en Postgres y fusión híbrida de ranking con filtrado estricto por `household_id`. |
| `assistant` | Clasificador de consultas (`QueryRouter`: SQL, RAG o Híbrida), constructor de contexto seguro contra prompt injection y generador de respuestas con citas y referencias verificables. |
| `reporting` | Consultas agregadas directas en SQL sobre movimientos aprobados (`FinancialQueryRepository`) y exportación a formato CSV. |

---

## 4. Estado Inicial del Repositorio

- **Archivos preexistentes en raíz:**
  - `README.md` (paquete documental básico).
  - `AGENTS.md` (reglas operativas y convenciones).
  - `TASK.json` (tablero oficial de 23 tareas con estados y dependencias).
  - `docs/specs/functional.md` (especificación funcional v1.0).
  - `docs/ddd-definition/domain-model.md` (especificación DDD táctico v1.0).
  - `docs/specs/technical.md` (especificación técnica v2.0).
  - `docs/local/local_deploy.md` (especificación de despliegue local).
- **Directorios requeridos a crear:**
  - `backend/` (código fuente Python, tests, fixtures, requirements).
  - `web/` (código fuente Next.js, app router, componentes, hooks).
  - `supabase/` (config.toml, migraciones SQL con pgvector y storage, seed.sql).
  - `docs/architecture/`, `docs/adr/`, `docs/evaluation/`.

---

## 5. Tareas Existentes y Grafo de Dependencias

El plan de trabajo en `TASK.json` cuenta con 23 tareas estructuradas en el siguiente grafo de dependencias:

```mermaid
flowchart TD
    SETUP01["SETUP-001: Estructura & Contexto"] --> SETUP02["SETUP-002: Supabase local & migraciones"]
    SETUP01 --> DOMAIN01["DOMAIN-001: Value Objects & enums"]
    SETUP01 --> AI01["AI-001: Puerto y adaptador LLM"]
    SETUP01 --> AI02["AI-002: Puerto y adaptador Embeddings"]
    
    DOMAIN01 --> DOMAIN02["DOMAIN-002: Aggregate Household"]
    DOMAIN01 --> DOMAIN03["DOMAIN-003: Aggregate ImportBatch"]
    DOMAIN01 --> DOMAIN04["DOMAIN-004: Aggregate FinancialEntry"]
    
    SETUP01 --> INGEST01["INGEST-001: Parser WhatsApp TXT"]
    DOMAIN03 --> INGEST01
    
    SETUP02 --> INGEST02["INGEST-002: Carga segura de archivos"]
    INGEST02 --> INGEST03["INGEST-003: OCR Tesseract"]
    
    SETUP02 --> DATA01["DATA-001: Repositorios PostgreSQL"]
    DOMAIN02 --> DATA01
    DOMAIN03 --> DATA01
    DOMAIN04 --> DATA01
    
    INGEST01 --> EXTRACT01["EXTRACT-001: Extracción híbrida"]
    INGEST03 --> EXTRACT01
    AI01 --> EXTRACT01
    DOMAIN04 --> EXTRACT01
    
    DATA01 --> REVIEW01["REVIEW-001: Revisión y aprobación"]
    EXTRACT01 --> REVIEW01
    
    INGEST01 --> RAG01["RAG-001: Chunking & DocumentChunk"]
    INGEST03 --> RAG01
    
    SETUP02 --> RAG02["RAG-002: Persistencia pgvector"]
    AI02 --> RAG02
    RAG01 --> RAG02
    
    SETUP02 --> RAG03["RAG-003: Búsqueda textual PostgreSQL"]
    RAG01 --> RAG03
    
    RAG02 --> RAG04["RAG-004: Recuperación híbrida"]
    RAG03 --> RAG04
    
    AI01 --> RAG05["RAG-005: Query Router & AnswerQuestion"]
    RAG04 --> RAG05
    DATA01 --> RAG05
    
    INGEST01 --> API01["API-001: API importaciones y movimientos"]
    REVIEW01 --> API01
    
    RAG05 --> API02["API-002: API preguntas IA"]
    
    SETUP02 --> WEB01["WEB-001: Frontend base & Auth"]
    API01 --> WEB02["WEB-002: UI importación & revisión"]
    WEB01 --> WEB02
    
    API02 --> WEB03["WEB-003: Asistente conversacional"]
    WEB01 --> WEB03
    
    INGEST01 --> EVAL01["EVAL-001: Dataset anonimizado"]
    RAG01 --> EVAL01
    
    EXTRACT01 --> EVAL02["EVAL-002: Evaluación extracción"]
    EVAL01 --> EVAL02
    
    RAG05 --> EVAL03["EVAL-003: Evaluación RAG"]
    EVAL01 --> EVAL03
    
    API01 --> QA01["QA-001: Pruebas aislamiento & seguridad"]
    API02 --> QA01
    RAG04 --> QA01
    
    WEB02 --> QA02["QA-002: Pruebas E2E & persistencia"]
    WEB03 --> QA02
    EVAL02 --> QA02
    EVAL03 --> QA02
    
    SETUP02 --> DOC01["DOC-001: Documentación & guía"]
    QA02 --> DOC01
```

---

## 6. Contradicciones, Ambigüedades y Decisiones Técnicas

1. **Gestión de Versión de Python:**
   - La especificación indica Python 3.12. En el entorno local se verificó la existencia de Python 3.12.14 en `C:\Users\jonatan.espinosa\AppData\Roaming\uv\python\cpython-3.12-windows-x86_64-none\python.exe` y la herramienta `uv`.
   - **Decisión:** Utilizaremos `uv` con Python 3.12 explícito para crear el entorno virtual `.venv` en `backend/` y gestionar paquetes de manera determinística y aislada.
2. **Tesseract OCR en Entorno Local:**
   - En Windows, el binario `tesseract` no está en el `PATH` global de sistema y la instalación por Scoop/Winget puede requerir permisos de administrador o bypass de sandbox.
   - **Decisión:** Implementar el adaptador `TesseractImageTextExtractor` con detección dinámica de ruta (configurable vía `TESSERACT_CMD` en `.env`), pero proporcionar un mock robusto y determinístico en los tests y fallbacks para garantizar que la suite de pruebas y la ejecución local funcionen íntegramente de extremo a extremo sin bloqueos.
3. **Supabase Local & Docker:**
   - Docker Desktop está instalado pero no estaba en ejecución en segundo plano. La ejecución de comandos de Supabase CLI requiere Docker en ejecución y permisos de socket/pipe.
   - **Decisión:** Prepararemos todas las migraciones SQL (`001_initial_schema.sql`, `002_pgvector_and_rag.sql`, `003_storage_and_rls.sql`), el archivo de configuración `supabase/config.toml` y el seed `seed.sql`. Se configurará SQLite / PostgreSQL local para las pruebas unitarias y de integración de repositorios mediante SQLite/Postgres mocks y conexión directa cuando Supabase esté activo.
4. **Modo Mock para IA & Embeddings:**
   - No se deben exigir API keys de producción para compilar, levantar y pasar las pruebas automáticas.
   - **Decisión:** Diseñar adaptadores `MockLLMAdapter` y `MockEmbeddingAdapter` completamente funcionales que emulan extracción determinística y embeddings vectoriales fijos de dimensión 1536 (o configurable), conmutables mediante variables de entorno `LLM_PROVIDER=mock` y `EMBEDDING_PROVIDER=mock`.

---

## 7. Estrategia de Implementación

Seguiremos rigurosamente el protocolo de `AGENTS.md` y `TASK.json`:
1. **Fase 1: Setup y Dominio Fundamental:**
   - `SETUP-001`: Estructura de carpetas (`backend`, `web`, `supabase`, `docs`), README y configuración base.
   - `DOMAIN-001`: Value Objects (`Money`, `CurrencyCode`, `TransactionDate`, etc.) y Enums con pruebas unitarias exhaustivas con pytest.
   - `DOMAIN-002`: Aggregate `Household` e invariantes de aislamiento.
   - `DOMAIN-003`: Aggregate `ImportBatch` y máquina de estados.
   - `DOMAIN-004`: Aggregate `FinancialEntry`, regla de importes positivos con Decimal y estados `Pending`, `Approved`, `Discarded`.
2. **Fase 2: Infraestructura Base, Ingestión y Mocks de IA:**
   - `SETUP-002`: Migraciones completas de Supabase (SQL puro con pgvector, RLS, Storage y FTS).
   - `AI-001`: Puerto y adaptadores LLM (`MockLLMAdapter` y `ExternalLLMAdapter` para OpenAI/Gemini).
   - `AI-002`: Puerto y adaptadores Embeddings (`MockEmbeddingAdapter` y `ExternalEmbeddingAdapter`).
   - `INGEST-001`: Parser de WhatsApp TXT para mensajes individuales, multilínea, timestamps y remitentes.
   - `INGEST-002`: Puerto y adaptador de almacenamiento privado de comprobantes.
   - `INGEST-003`: Adaptador Tesseract OCR en español con soporte de fallback.
3. **Fase 3: Datos, Extracción y Revisión:**
   - `DATA-001`: Implementación de repositorios PostgreSQL con SQLAlchemy / asyncpg / SQL directo y filtros por hogar.
   - `EXTRACT-001`: Extractor financiero híbrido (reglas determinísticas + LLM estructurado) validado con esquemas Pydantic y reglas de dominio.
   - `REVIEW-001`: Casos de uso de corrección, aprobación y descarte con autorización.
4. **Fase 4: RAG Híbrido y Consultas:**
   - `RAG-001`: Fragmentación determinística (`DocumentChunk`) y trazabilidad de origen.
   - `RAG-002`: Persistencia y búsqueda vectorial con pgvector.
   - `RAG-003`: Búsqueda textual PostgreSQL Full Text Search con ponderación en español.
   - `RAG-004`: Fusión híbrida de recuperación (RRF o weighted ranking).
   - `RAG-005`: Enrutador de consultas (`QueryRouter`) y generación de respuestas con citas verificables.
5. **Fase 5: API REST y Backend Bootstrap:**
   - `API-001`: Endpoints de importación, procesamiento y movimientos.
   - `API-002`: Endpoints del asistente inteligente y consultas híbridas.
   - Autenticación, autorización por hogar, middlewares y health check.
6. **Fase 6: Frontend Web (Next.js & TypeScript):**
   - `WEB-001`: Base Next.js, diseño minimalista, sistema de diseño, Tailwind CSS, navegación accesible (WCAG 2.2 AA).
   - `WEB-002`: Vistas de importación guiada y pantalla de revisión humana de candidatos pendientes.
   - `WEB-003`: Interfaz del asistente conversacional con visualización interactiva de fuentes y citas.
7. **Fase 7: Evaluación Académica, QA y Cierre:**
   - `EVAL-001`, `EVAL-002`, `EVAL-003`: Datasets sintéticos anonimizados, scripts de evaluación de métricas (Precision, Recall, F1, MRR, latencia).
   - `QA-001`, `QA-002`: Pruebas de seguridad multi-inquilino, inyección de prompts, persistencia y ciclo E2E completo.
   - `DOC-001`: Manual completo de despliegue, README actualizado y reporte final.

---

## 8. Riesgos y Bloqueos Conocidos

- **Docker Desktop & Supabase local:** Requiere que Docker Engine esté iniciado si se ejecuta `supabase start`. Se proveerán las migraciones SQL idénticas y un entorno SQLite compatible o cliente async para pruebas automatizadas completas sin depender de que el usuario tenga Docker levantado en este instante.
- **Conectividad a APIs de IA externas:** Para evitar costos o fallos por falta de llaves, el sistema opera por defecto en modo `APP_ENV=development` con `LLM_PROVIDER=mock` y `EMBEDDING_PROVIDER=mock`, permitiendo ejecutar el 100% de la funcionalidad y pruebas localmente.

El baseline queda establecido para dar inicio inmediato a la ejecución del plan de trabajo en `TASK.json`.
