---
name: feature.build
description: >-
  Actúa como Senior Developer para implementar tareas de docs/specs/wip/<slug>/tasks.json,
  marcando cada tarea como in_progress o completed. Acepta un parámetro opcional
  task-### para ejecutar una tarea específica; si no se especifica, ejecuta todas
  las tareas pendientes respetando dependencias. Úsala cuando el usuario invoque
  /feature.build.
---

# `/feature.build` — Implementación de Tareas (Senior Developer)

Ejecuta como **Senior Developer** la implementación de una tarea puntual
(`task-###`) o de todas las tareas pendientes definidas en
`docs/specs/wip/<feature-slug>/tasks.json`, actualizando su estado y evidencia
de forma rigurosa.

## Parámetros soportados

- `<feature-slug>` (opcional si solo existe una feature activa en `docs/specs/wip/`).
- `task-###` (opcional, ej. `task-003`):
  - **Si se recibe `task-###`:** ejecuta exclusivamente esa tarea (verificando antes que todas sus `dependencies` estén en estado `completed`).
  - **Si NO se recibe `task-###`:** ejecuta todas las tareas en estado `pending` (o `in_progress` retomables) en orden topológico respetando `dependencies`.

## Reglas no negociables de ejecución

1. **Lectura obligatoria previa:** antes de tocar código, leer:
   - `AGENTS.md`
   - `docs/ddd-definition/domain-model.md`
   - `docs/specs/wip/<feature-slug>/functional.md`
   - `docs/specs/wip/<feature-slug>/technical.md`
   - `docs/specs/wip/<feature-slug>/architecture.md`
   - `docs/specs/wip/<feature-slug>/tasks.json`
2. **Transición de estado atómica en `tasks.json`:**
   - **Antes** de modificar código para una tarea, actualizar su `"status"` a `"in_progress"`, `"owner_agent": "senior-developer"` y `"updated_at"` (ISO-8601 UTC) en `docs/specs/wip/<feature-slug>/tasks.json`.
   - **Nunca** marcar una tarea como `"completed"` si sus pruebas no se ejecutaron o fallaron. Si existe un bloqueo, mantener `"in_progress"` y documentar el motivo exacto en `"notes"`.
3. **Disciplina arquitectónica y de calidad:**
   - Respetar estrictamente Arquitectura Hexagonal, DDD táctico (`Money` con `Decimal`, `Account` solo vía `Household`, pureza de `domain/`), aislamiento por `household_id`, seguridad, reglas de IA/RAG y UX sin jerga técnica.
   - Escribir o actualizar pruebas correspondientes (unitarias, integración, seguridad/RAG/E2E y `npm run typecheck --prefix web` si se tocó `web/`).
   - **Actualización obligatoria de archivos para agentes y documentación raíz en todo ajuste** (`AGENTS.md §13` y `.githooks/pre-commit`):
     - Revisar y actualizar obligatoriamente: `AGENTS.md`, `README.md` y `docs/specs/contracts.md` en todo ajuste que impacte reglas operativas, uso/ejecución o contratos.
     - Sincronizar además según la capa tocada:
       - `backend/app/domain/**` -> `docs/ddd-definition/domain-model.md`
       - `backend/app/application/**` o `web/features/**` -> `docs/specs/functional.md`
       - `backend/app/api/**` o `web/lib/**` -> `docs/specs/contracts.md`
       - `backend/app/infrastructure/**`, `bootstrap.py` o `supabase/migrations/**` -> `docs/specs/technical.md`

## Procedimiento paso a paso

1. **Resolver objetivo:** identificar `<feature-slug>` y la cola de tareas a ejecutar (una sola `task-###` o todas las pendientes ordenadas por dependencias).
2. **Validar dependencias:** si se solicitó un `task-###` cuyas dependencias aún están `pending` o `in_progress`, detenerse e informar qué tareas previas faltan.
3. **Por cada tarea en la cola:**
   1. Marcar la tarea `"in_progress"` en `docs/specs/wip/<feature-slug>/tasks.json`.
   2. Implementar estrictamente el alcance de la tarea conforme a `technical.md` y `architecture.md`.
   3. Añadir/actualizar pruebas relevantes y ejecutar los comandos de verificación definidos en la tarea (más la suite relacionada de `pytest` y/o `npm run typecheck --prefix web`).
   4. Actualizar los archivos obligatorios para agentes (`AGENTS.md`, `README.md`, `docs/specs/contracts.md`) y sincronizar la documentación maestra impactada (`AGENTS.md §13`).
   5. Si todas las verificaciones pasan, actualizar `tasks.json` de forma atómica:
      - `"status": "completed"`
      - `"files_modified": [...]`
      - `"verification": [...]` (comandos ejecutados y resultado)
      - `"evidence": [...]` (resumen verificable)
      - `"updated_at": "<ISO-8601 UTC>"`
      - Actualizar también el campo raíz `"updated_at"` de `tasks.json`.
   6. Informar brevemente el progreso al usuario antes de pasar a la siguiente tarea.
4. **Reporte final (Protocolo `AGENTS.md §12`):**
   - Tareas ejecutadas y estado final en `tasks.json` (ej. `4/4 completed`).
   - Archivos modificados (con enlaces clicables).
   - Pruebas ejecutadas y resultados.
   - Riesgos o bloqueos restantes.
   - Si todas las tareas quedaron `completed`, recomendar el siguiente paso: `/feature.review <feature-slug>`.
