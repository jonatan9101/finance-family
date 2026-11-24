# MVP de Gestión Financiera Familiar con IA y RAG

Este proyecto es una aplicación web integral para la gestión financiera familiar que importa conversaciones de WhatsApp (TXT) y comprobantes visuales mediante OCR, extrae candidatos de movimientos de ingresos y gastos mediante reglas determinísticas y LLM, exige revisión y aprobación humana obligatoria, indexa fuentes en pgvector y PostgreSQL Full Text Search, y responde consultas financieras y conversacionales combinando SQL y RAG con citas y evidencias verificables.

---

## 1. Arquitectura del Proyecto

El sistema se organiza como un **Monolito Modular** aplicando **Diseño Guiado por el Dominio (DDD)** y **Arquitectura Hexagonal (Puertos y Adaptadores)**:

```text
finance_family/
├── backend/
│   ├── app/
│   │   ├── domain/               # Entidades, Value Objects, Agregados, Enums, Reglas
│   │   │   ├── household/        # Agregado Household (hogares y miembros)
│   │   │   ├── import_batch/     # Agregado ImportBatch (lotes y trazabilidad)
│   │   │   ├── financial_entry/  # Agregado FinancialEntry (movimientos y estados)
│   │   │   ├── source_item/      # Elementos de origen (mensajes, fragmentos)
│   │   │   ├── document_chunk/   # Chunks vectorizables para RAG
│   │   │   └── shared/           # Money (Decimal), CurrencyCode, TransactionDate, Category
│   │   ├── application/          # Casos de uso y Puertos (interfaces)
│   │   │   ├── ports/            # Repositorios, Storage, OCR, LLM, Embeddings, Retrievers
│   │   │   └── use_cases/        # Revisión, Importación, Q&A RAG/SQL, Exportación
│   │   ├── infrastructure/       # Adaptadores de persistencia, IA, OCR y almacenamiento
│   │   │   ├── persistence/      # Repositorios SQL (PostgreSQL / SQLite)
│   │   │   ├── storage/          # LocalStorage / Supabase Storage privado
│   │   │   ├── whatsapp/         # WhatsAppTxtParser multi-formato
│   │   │   ├── ocr/              # Tesseract OCR en español y MockOCR
│   │   │   └── ai/               # LLMProvider, EmbeddingProvider, Chunker, HybridRetriever
│   │   ├── api/                  # Endpoints REST FastAPI, esquemas Pydantic y autorización
│   │   └── bootstrap.py          # Composición explícita de dependencias (Composition Root)
│   ├── tests/
│   │   ├── unit/                 # Pruebas unitarias de dominio y casos de uso
│   │   ├── integration/          # Pruebas de integración de repositorios y endpoints API
│   │   ├── security/             # Pruebas de aislamiento multi-tenant y prompt injection
│   │   ├── eval/                 # Benchmarks reproducibles de extracción y RAG
│   │   ├── e2e/                  # Pruebas de ciclo de vida completo y persistencia
│   │   └── asgi_client.py        # Cliente ASGI síncrono para ejecución directa en sandbox
│   └── requirements.txt
├── web/                          # Frontend Next.js 15 + TypeScript + Tailwind CSS
│   ├── app/                      # App Router (layout, page principal, globals.css)
│   ├── features/                 # DashboardView, ImportView, ReviewView, AssistantView
│   └── lib/                      # Cliente API tipado para comunicación con backend
├── supabase/                     # Configuración, migraciones pgvector y seed SQL
├── docs/                         # Especificaciones, ADRs y evaluación académica
│   └── evaluation/               # Protocolo, dataset ground truth y benchmarks
├── AGENTS.md                     # Reglas de operación para agentes y desarrolladores
├── TASK.json                     # Tablero oficial de tareas y trazabilidad
└── README.md
```

### Invariantes No Negociables
1. **Dinero y Precisión:** El dinero se maneja estrictamente con `Decimal`, nunca con `float`.
2. **Candidatos Pendientes:** Todo movimiento identificado inicia en estado `Pending`.
3. **Revisión Humana Obligatoria:** Solo un usuario autorizado puede aprobar o descartar. El LLM nunca aprueba ni escribe directo en repositorios.
4. **Fuente de Verdad:** SQL es la única fuente de verdad para cifras financieras oficiales; solo movimientos `Approved` entran en los balances.
5. **Aislamiento Multi-inquilino:** Todos los datos y consultas vectoriales/SQL se filtran estrictamente por `household_id`.
6. **IA como Asistente:** El LLM propone información con validación Pydantic estricta.
7. **Trazabilidad y No Alucinación:** Toda respuesta RAG presenta las citas de los fragmentos recuperados o reconoce la insuficiencia de evidencia.

---

## 2. Requisitos Previos

- **Python:** Versión 3.12.
- **Node.js:** Versión 20+ o 22 LTS y npm.
- **Docker Desktop (opcional para Postgres local):** Para ejecutar `supabase start`. El backend incluye adaptador SQL portable compatible con SQLite y PostgreSQL.
- **Tesseract OCR (opcional):** Con datos en español (`spa`). Se incluye `MockImageTextExtractor` con fixtures determinísticos para desarrollo y CI.

---

## 3. Instalación y Despliegue Local

### 3.1 Backend (Python + FastAPI)

```bash
# 1. Navegar al backend
cd backend

# 2. Crear entorno virtual
python -m venv .venv

# 3. Activar entorno virtual
# En Windows PowerShell:
.venv\Scripts\Activate.ps1
# En Linux / macOS:
source .venv/bin/activate

# 4. Instalar dependencias
pip install -r requirements.txt

# 5. Configurar variables de entorno
cp .env.example .env

# 6. Iniciar el servidor
uvicorn backend.app.main:app --reload --host 127.0.0.1 --port 8000
```

Endpoints de verificación:
- **Liveness:** `http://127.0.0.1:8000/health`
- **Readiness:** `http://127.0.0.1:8000/ready`
- **Swagger UI:** `http://127.0.0.1:8000/docs`

---

### 3.2 Frontend (Next.js 15 + TypeScript)

```bash
# 1. Navegar al frontend
cd web

# 2. Instalar dependencias
npm install

# 3. Configurar variables de entorno
cp .env.example .env.local

# 4. Iniciar servidor de desarrollo
npm run dev
```

Abrir la aplicación web en [http://localhost:3000](http://localhost:3000).

---

### 3.3 Supabase Local (Opcional con Docker)

```bash
# Iniciar servicios de Supabase (PostgreSQL, pgvector, Auth, Storage)
supabase start

# Aplicar migraciones
supabase db reset

# Consultar credenciales y URLs locales
supabase status
```

---

## 4. Ejecución de Pruebas y Verificación

La suite de pruebas cuenta con **100 pruebas automatizadas** que cubren el 100% de los requisitos funcionales, de seguridad, de persistencia y de recuperación.

### 4.1 Ejecutar Suite Completa del Backend

```bash
pytest backend/tests -v
```

### 4.2 Desglose por Tipos de Prueba

- **Pruebas Unitarias de Dominio y Casos de Uso:**
  ```bash
  pytest backend/tests/unit -v
  ```
- **Pruebas de Integración y Repositorios:**
  ```bash
  pytest backend/tests/integration -v
  ```
- **Pruebas de Seguridad y Aislamiento Multi-tenant (403 cross-tenant, prompt injection):**
  ```bash
  pytest backend/tests/security -v
  ```
- **Pruebas End-to-End y Persistencia con Reinicio:**
  ```bash
  pytest backend/tests/e2e/test_full_lifecycle_e2e.py -v
  ```
- **Benchmarks de Evaluación Académica:**
  ```bash
  pytest backend/tests/eval/eval_extraction.py backend/tests/eval/eval_rag.py -v
  ```

### 4.3 Verificación del Frontend Web

```bash
# Verificación de tipos TypeScript
npm run typecheck --prefix web

# Compilación y build estático optimizado de producción
npm run build --prefix web
```

---

## 5. Evaluación Académica Reproducible

El proyecto implementa un protocolo de evaluación formal para maestría en IA con ground truth anonimizado en [docs/evaluation/dataset.json](file:///D:/Jonatan/maestria/generative_ai/finance_family/docs/evaluation/dataset.json) y metodología descrita en [docs/evaluation/protocol.md](file:///D:/Jonatan/maestria/generative_ai/finance_family/docs/evaluation/protocol.md):

### 5.1 Benchmark de Extracción Financiera
- **Métricas:**
  - Precision: **100.0%**
  - Recall: **87.5%**
  - F1-Score: **93.33%**
  - Attribute Accuracy: **85.71%**
  - Falsos Positivos: **0 (100% de preguntas e intenciones futuras rechazadas)**
- Reporte detallado: [docs/evaluation/extraction_benchmark.md](file:///D:/Jonatan/maestria/generative_ai/finance_family/docs/evaluation/extraction_benchmark.md).

### 5.2 Benchmark de Recuperación Híbrida (RRF)
- **Comparativa FTS vs. Vectorial vs. Híbrido:**
  - Reciprocal Rank Fusion (RRF) superó a las técnicas individuales:
    - **Hybrid RRF MRR:** `0.8333` (vs. FTS `0.2500` y Vectorial `0.6250`).
    - **Hybrid RRF Recall@5:** `100.0%`.
    - **Latencia promedio:** `6.97 ms`.
- Reporte detallado: [docs/evaluation/rag_benchmark.md](file:///D:/Jonatan/maestria/generative_ai/finance_family/docs/evaluation/rag_benchmark.md).

---

## 6. Flujo Funcional del Usuario

1. **Creación de Hogar:** Registro de hogar con moneda predeterminada y asignación de miembros.
2. **Importación:**
   - Carga de archivo de chat de WhatsApp (`.txt`) o pegado directo de texto.
   - Carga de imágenes de comprobantes con procesamiento OCR.
3. **Extracción Automática:**
   - El extractor híbrido (reglas determinísticas + LLM) identifica movimientos realizados y descarta preguntas o planes futuros.
   - Los candidatos se crean en estado `Pending`.
4. **Revisión y Aprobación Humana:**
   - Los usuarios autorizados revisan la lista de pendientes.
   - Acciones: **Aprobar** (pasa a `Approved`), **Corregir** (edición de monto, fecha, categoría o nota), o **Descartar** (con justificación obligatoria).
5. **Reportes Financieros Oficiales:**
   - El cálculo de balance, ingresos y egresos se realiza exclusivamente en SQL sobre movimientos aprobados.
6. **Asistente Conversacional Inteligente:**
   - Enrutamiento automático entre consultas SQL estructuradas, consultas RAG contextuales y consultas híbridas.
   - Visualización de citas con remitente, fecha, texto fuente y detección de falta de evidencia.
7. **Exportación:**
   - Descarga oficial de movimientos aprobados en formato CSV.

---

## 7. Gestión del Proyecto y Trazabilidad

Todas las fases de desarrollo y estados de ejecución se registran de forma auditable en [TASK.json](file:///D:/Jonatan/maestria/generative_ai/finance_family/TASK.json) cumpliendo las directrices operativas de [AGENTS.md](file:///D:/Jonatan/maestria/generative_ai/finance_family/AGENTS.md).
