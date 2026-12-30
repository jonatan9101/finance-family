# Especificación técnica — {{FEATURE_TITLE}}

## Feature: `{{FEATURE_SLUG}}`

**Versión:** 0.1 (Borrador)\
**Stack:** Next.js, TypeScript, Python 3.12, FastAPI, Supabase, PostgreSQL, pgvector\
**Estado:** En definición (`wip`)\
**Fecha:** {{DATE}}

> Plantilla basada en `docs/specs/technical.md`. Completar mediante
> `/feature.technical` a partir de `functional.md`.

## 1. Objetivo técnico

Describir cómo se implementa `functional.md` dentro del monolito modular con
Arquitectura Hexagonal y DDD táctico, sin introducir servicios o abstracciones
innecesarias.

## 2. Impacto en arquitectura y módulos

### 2.1 Tecnologías y dependencias

| Componente | Tecnología / Adaptador | Cambio requerido |
| --- | --- | --- |
| Backend | Python 3.12 + FastAPI | [Nuevo / Modificado / Sin cambios] |
| Frontend | Next.js + TypeScript | [Nuevo / Modificado / Sin cambios] |
| Persistencia | Supabase PostgreSQL / SQLite tests | [Migración / Repositorio / Sin cambios] |
| Auth / Storage / IA | [Especificar] | [Detalle] |

### 2.2 Módulos impactados

-   `backend/app/domain/...`: [Impacto en agregados, entidades, VOs o políticas]
-   `backend/app/application/...`: [Puertos y casos de uso]
-   `backend/app/infrastructure/...`: [Adaptadores concretos]
-   `backend/app/api/...`: [Routers, DTOs Pydantic y dependencias]
-   `backend/app/bootstrap.py`: [Composición explícita]
-   `web/...`: [Vistas en `web/features/`, clientes en `web/lib/`, tipos]
-   `supabase/migrations/...`: [Migraciones incrementales si aplican]

## 3. Diseño de dominio (DDD táctico)

-   **Bounded Context:** [Household Management | Financial Management | Import & Source Processing | Knowledge Retrieval]
-   **Aggregate Roots afectados:** [`Household` | `ImportBatch` | `FinancialEntry` | Justificación si se propone cambio]
-   **Invariantes nuevas o reforzadas:**
    -   [Invariante 1]
    -   [Invariante 2]
-   **Pureza del dominio:** confirmar que `backend/app/domain/` no importa FastAPI, SDKs externos, Tesseract, Supabase ni pgvector.

## 4. Puertos y adaptadores

### Puertos de aplicación (nuevos o modificados)
-   `[NombrePuerto]`: responsabilidad y firma esperada.

### Adaptadores de infraestructura
-   `[NombreAdaptador]`: implementación concreta y configuración en `bootstrap.py`.

## 5. Contratos de API REST y DTOs

> Recordatorio: al implementar, estos cambios deben reflejarse en `docs/specs/contracts.md`.

| Método | Ruta | Status OK | Request DTO | Response DTO | Errores HTTP |
| --- | --- | --- | --- | --- | --- |
| `[GET/POST/...]` | `/api/...` | `200` | `[DTO]` | `[DTO]` | `400`, `401`, `403`, `404`, `422` |

### Validaciones Pydantic y códigos de error
-   [Reglas de validación y mapeo de excepciones de dominio/aplicación]

## 6. Persistencia y migraciones

-   **Cambios de esquema:** tablas, columnas, constraints e índices justificados.
-   **Migraciones:** archivo nuevo en `supabase/migrations/` + compatibilidad idempotente en SQLite local si aplica.
-   **Aislamiento multi-tenant:** todas las consultas filtran explícitamente por `household_id` y RLS cuando corresponda.

## 7. IA, RAG y procesamiento asíncrono (si aplica)

-   **Uso de LLM / Embeddings:** justificar si aplica; salidas validadas con Pydantic, timeouts, rate limits y mocks determinísticos.
-   **Protección contra prompt injection y anti-alucinación:** medidas concretas.
-   **Procesamiento asíncrono / idempotencia:** estrategia ante reintentos y duplicados.

## 8. Seguridad y privacidad

-   Validación de identidad y pertenencia al hogar en cada caso de uso.
-   RLS / autorización explícita en backend.
-   Sin secretos en frontend (`NEXT_PUBLIC_*`) ni datos sensibles en logs.
-   Política de URLs firmadas / almacenamiento privado si hay archivos.

## 9. Configuración de entorno

Variables de entorno nuevas (si existen), con valores seguros de ejemplo en `.env.example`:

```env
# Sin nuevas variables por defecto
```

## 10. Estrategia de pruebas

### Unitarias (`backend/tests/unit/`)
-   [Invariantes de dominio y casos de uso con fakes/mocks]

### Integración (`backend/tests/integration/`)
-   [Repositorios, API, validación de contratos, autorización 403/404]

### Seguridad / RAG / E2E (`backend/tests/security/`, `backend/tests/e2e/`)
-   [Aislamiento multi-tenant, casos negativos, flujo punta a punta]

### Frontend (`web/`)
-   `npm run typecheck --prefix web`
-   `npm run build --prefix web` (o pruebas de UI según corresponda)

## 11. Decisiones técnicas y compromisos (Debate Pragmático vs. Crítico)

| Tema | Postura Pragmática | Postura Crítica | Decisión Conciliada |
| --- | --- | --- | --- |
| [Decisión 1] | [Resumen] | [Resumen] | [Acuerdo y justificación] |

## 12. Definition of Done técnica de la feature

-   [ ] Todas las tareas de `tasks.json` en estado `completed` con evidencia.
-   [ ] Pruebas unitarias, integración, seguridad/E2E y typecheck frontend pasando.
-   [ ] Archivos para agentes y contratos actualizados ante cualquier ajuste (`AGENTS.md`, `README.md`, `docs/specs/contracts.md`) junto con los documentos maestros impactados (`domain-model.md`, `functional.md`, `technical.md`).
-   [ ] Revisión `/feature.review` aprobada sin bloqueantes.
