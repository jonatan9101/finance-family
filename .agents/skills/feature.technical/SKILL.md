---
name: feature.technical
description: >-
  Como Tech Leader y Architect, define technical.md, architecture.md (con
  diagramas Mermaid) y tasks.json en docs/specs/wip/<slug>/ utilizando 3
  subagentes: Pragmático, Crítico y Conciliador (encargado de generar la
  documentación). Úsala cuando el usuario invoque /feature.technical.
---

# `/feature.technical` — Especificación Técnica y Arquitectura (Tech Leader & Architect)

Genera `technical.md` (siguiendo la plantilla `docs/specs/technical.md`),
`architecture.md` (con definición arquitectónica y diagramas Mermaid) y
`tasks.json` (desglose ejecutable `task-001`, `task-002`, ...) para una feature
en `docs/specs/wip/<feature-slug>/`, orquestando **3 subagentes especializados**.

## Precondiciones

1. Identificar `<feature-slug>` en `docs/specs/wip/`.
2. Verificar que `docs/specs/wip/<feature-slug>/functional.md` esté redactado (si sigue en plantilla vacía, advertir y sugerir `/feature.functional <feature-slug>` primero).
3. Consultar los documentos base del proyecto:
   - `AGENTS.md`
   - `docs/ddd-definition/domain-model.md`
   - `docs/specs/technical.md`
   - `docs/specs/contracts.md`
   - `docs/specs/wip/<feature-slug>/functional.md`

## Arquitectura de los 3 subagentes

Define los 3 subagentes con `define_subagent`:

1. **`tech-pragmatic` (Agente Pragmático)** — `EnableWriteTools: false`
   - **Rol:** Tech Leader Pragmático (KISS / YAGNI / time-to-value).
   - **Objetivo:** Proponer el diseño técnico más simple, limpio y reutilizable dentro del monolito modular actual (`backend/app/`, `web/`, `supabase/migrations/`), evitando sobreingeniería (sin microservicios, CQRS, Event Sourcing ni dependencias innecesarias) y definiendo un plan de tareas incremental y ejecutable.

2. **`tech-critical` (Agente Crítico)** — `EnableWriteTools: false`
   - **Rol:** Principal Architect Crítico (riesgos, DDD y seguridad).
   - **Objetivo:** Cuestionar supuestos y detectar brechas en:
     - Cumplimiento estricto de DDD táctico y límites de Aggregate Roots (`Household`, `ImportBatch`, `FinancialEntry`).
     - Pureza del dominio (cero SDKs externos, FastAPI, Supabase o pgvector en `backend/app/domain/`) y pureza Hexagonal exhaustiva (verificar vía búsqueda que `backend/app/application/` no importe desde `backend/app/infrastructure/`, delegando a `application/ports` o `application/services`).
     - Cohesión SOLID (SRP / DRY): evitar God Use Cases (> 1 Bounded Context o > ~6 colaboradores) y evitar duplicar pipelines ya existentes en otros casos de uso (extraer servicio interno en `application/services/`).
     - Máquina de estados de agregados y regla UX: validar toda nueva operación sobre un agregado contra sus transiciones vigentes en código y `domain-model.md`, y asegurar que ningún campo expuesto en API (`original_filename`, errores, estados) filtre IDs técnicos o jerga a la UI.
     - Aislamiento multi-tenant (`household_id`), RLS, autorización RBAC (incluyendo rutas adyacentes como gestión de miembros), secretos y privacidad.
     - Reglas de IA/RAG (anti-alucinación, prompt injection, literales exactos de Pydantic, timeouts, rate limits) si la feature toca IA.
     - Idempotencia, aritmética de cursores/offsets, orden de efectos secundarios (sin archivos huérfanos), migraciones (PostgreSQL + compatibilidad SQLite en tests), contratos HTTP (`contracts.md`) y casos de prueba negativos.

3. **`tech-conciliator` (Agente Conciliador — Autor de la documentación)** — `EnableWriteTools: true`
   - **Rol:** Tech Leader & Software Architect Conciliador.
   - **Objetivo:** Sintetizar las propuestas del Pragmático y las observaciones del Crítico, resolver trade-offs explícitamente y **escribir los 3 archivos finales** en `docs/specs/wip/<feature-slug>/`:
     1. `technical.md` (siguiendo la estructura de `docs/specs/technical.md` y `.agents/skills/feature-specs/resources/technical.template.md`, incluyendo la tabla de decisiones Pragmático vs. Crítico vs. Conciliado).
     2. `architecture.md` (definición arquitectónica + diagramas **Mermaid** válidos: `flowchart`, `sequenceDiagram`, `erDiagram` / `classDiagram` / `stateDiagram-v2`, siempre con comillas en labels que tengan paréntesis o corchetes y sin etiquetas HTML).
     3. `tasks.json` (lista ordenada de tareas con IDs `task-001`, `task-002`, ..., todas en `"status": "pending"`, con `title`, `description`, `layer`, `dependencies`, `acceptance_criteria`, `verification`, `files_modified: []`, `evidence: []`, `notes: ""`, `updated_at`).

## Procedimiento paso a paso

1. **Fase 1 — Análisis en paralelo (Pragmático + Crítico):**
   - Lanza en paralelo `invoke_subagent` para `tech-pragmatic` (Role: `Pragmatic Tech Leader`) y `tech-critical` (Role: `Critical Software Architect`), entregando a ambos las rutas de `functional.md`, `AGENTS.md`, `domain-model.md`, `docs/specs/technical.md`, `docs/specs/contracts.md` y el código relacionado del repositorio.
   - Espera a que ambos subagentes respondan con sus propuestas y hallazgos.
2. **Fase 2 — Síntesis y generación de documentación (Conciliador):**
   - Invoca a `tech-conciliator` (Role: `Conciliator Architect`) pasándole:
     - El informe completo de `tech-pragmatic`.
     - El informe completo de `tech-critical`.
     - Las plantillas en `.agents/skills/feature-specs/resources/technical.template.md`, `architecture.template.md` y `tasks.template.json`.
     - La instrucción explícita de redactar y guardar:
       - `docs/specs/wip/<feature-slug>/technical.md`
       - `docs/specs/wip/<feature-slug>/architecture.md`
       - `docs/specs/wip/<feature-slug>/tasks.json`
   - Recordarle al conciliador incluir tareas específicas de pruebas (unitarias, integración, seguridad/E2E y typecheck frontend) y de actualización obligatoria de archivos para agentes y contratos (`AGENTS.md`, `README.md`, `docs/specs/contracts.md`) junto con los documentos maestros impactados (`AGENTS.md §13`).
3. **Fase 2.5 — Revisión adversarial post-síntesis (Compuerta Crítica obligatoria):**
   - **No omitir esta fase:** reutiliza al mismo subagente `tech-critical` mediante `send_message` (no lances uno nuevo) enviándole las rutas de los archivos recién generados (`technical.md`, `architecture.md`, `tasks.json` y `functional.md`) para auditar **el resultado final escrito por el Conciliador** contra 4 compuertas cerradas:
     1. **Contratos literales vs. código real:** cada enum, `Literal` Pydantic (ej. `event_status`), constraint `CHECK` SQL, ruta de archivo y firma de agregado mencionada en `technical.md` existe y coincide exactamente con `backend/app/` y `web/`.
     2. **Aritmética de cursores y orden de efectos secundarios:** trazar explícitamente 2 ciclos consecutivos con números concretos (éxito, fallo transitorio y poison pill) para descartar bugs off-by-one, y confirmar que todo efecto externo (`save_file`, `send_message`, avance de cursor) ocurre **después** de todas las validaciones y capas de deduplicación.
     3. **Cohesión (SRP / DRY / DIP) y trazabilidad `technical.md` → `tasks.json`:** confirmar que ningún caso de uso propuesto cruza múltiples Bounded Contexts ni duplica pipelines existentes, que `application/` no importa `infrastructure/`, y que **cada** endpoint, control RBAC/RLS, invariante y mitigación de seguridad descrita en `technical.md` está reflejada explícitamente en `acceptance_criteria` de `tasks.json`.
     4. **Alineación hacia atrás con `functional.md`:** si el diseño contra código real reveló una imprecisión operativa en `functional.md`, corregirla en el mismo paso para que no queden contradicciones entre specs.
   - Si `tech-critical` reporta hallazgos bloqueantes, aplicar las correcciones (vía `send_message` a `tech-conciliator` o edición directa) antes de avanzar a la Fase 3.
4. **Fase 3 — Validación automatizada de salidas:**
   - Verifica que `tasks.json` sea JSON válido, que todos los IDs sigan `task-###`, que todas las tareas inicien en `pending`, que las dependencias referencien IDs existentes sin ciclos, que `architecture.md` incluya diagramas Mermaid válidos (sin etiquetas HTML y con labels con paréntesis/corchetes entre comillas) y que no queden contradicciones ni remanentes obsoletos entre `functional.md`, `technical.md`, `architecture.md` y `tasks.json`.
5. **Reporte al usuario:**
   - Resume las principales decisiones conciliadas (Pragmático vs. Crítico), lista las tareas generadas en `tasks.json`, enlaza los archivos y recomienda el siguiente paso:
     - `/feature.build <feature-slug>` (todas las tareas) o `/feature.build <feature-slug> task-001` (una tarea puntual).
