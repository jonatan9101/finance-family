---
name: feature.finish
description: >-
  Valida que una feature en docs/specs/wip/<slug>/ tenga el 100% de sus tareas
  en estado completed y mueve su carpeta completa a docs/specs/features/<slug>/.
  Úsala cuando el usuario invoque /feature.finish.
---

# `/feature.finish` — Cierre y Promoción de Feature (`wip` -> `features`)

Valida que la feature en `docs/specs/wip/<feature-slug>/` esté **100% finalizada**
(todas las tareas en `tasks.json` con estado `completed` y evidencia verificable)
y promueve la carpeta completa a `docs/specs/features/<feature-slug>/`.

## Regla estricta de cierre

> **Invariante:** Si existe **al menos una tarea** en `tasks.json` cuyo estado
> no sea `completed` (por ejemplo `pending` o `in_progress`), o si `tasks.json`
> no tiene tareas o falta evidencia, **la feature NO está finalizada** y **NO
> debe moverse** a `docs/specs/features/`.

## Procedimiento paso a paso

1. **Identificar `<feature-slug>`** en `docs/specs/wip/`.
   - Si no se pasó y solo hay una feature en `docs/specs/wip/`, usarla.
   - Si hay varias, preguntar cuál se desea finalizar.
2. **Validar requisitos de cierre (modo dry-run)** (usar `backend\.venv\Scripts\python.exe` en Windows o `python3` en macOS/Linux):
   ```powershell
   backend\.venv\Scripts\python.exe .agents/skills/feature-specs/scripts/check_feature_ready.py <feature-slug>
   ```
   Este script verifica automáticamente:
   - Existencia y contenido no vacío de los 4 archivos obligatorios: `functional.md`, `technical.md`, `architecture.md`, `tasks.json`.
   - Presencia de al menos un diagrama Mermaid en `architecture.md`.
   - JSON válido en `tasks.json`, IDs `task-###` únicos y no vacíos.
   - **100% de las tareas en estado `completed`** con lista `evidence` no vacía.
   - Que no exista conflicto de nombre en `docs/specs/features/<feature-slug>/`.
3. **Si la validación falla:**
   - **Detener el cierre** (no mover archivos).
   - Listar exactamente qué tareas siguen pendientes/en progreso o qué archivo falta.
   - Recomendar ejecutar `/feature.build <feature-slug>` (o `/feature.build <feature-slug> task-###`) para completar lo faltante.
4. **Verificación obligatoria de archivos para agentes y DoD del proyecto:**
   - Comprobar con `git status` / `git diff` que todo ajuste de la feature haya actualizado los archivos obligatorios para agentes y contratos: `AGENTS.md`, `README.md` y `docs/specs/contracts.md`, además de los documentos maestros exigidos por `AGENTS.md §13` (`docs/ddd-definition/domain-model.md`, `docs/specs/functional.md`, `docs/specs/technical.md`).
   - Confirmar que `/feature.review <feature-slug>` haya concluido con `Está bien así` (sin hallazgos de prioridad `Alta` abiertos).
5. **Ejecutar traslado oficial (`wip` -> `features`):**
   ```powershell
   backend\.venv\Scripts\python.exe .agents/skills/feature-specs/scripts/check_feature_ready.py <feature-slug> --move
   ```
   Esto marca `"status": "completed"` y `"completed_at"` en `tasks.json` y mueve
   `docs/specs/wip/<feature-slug>/` a `docs/specs/features/<feature-slug>/`.
6. **Reportar al usuario:**
   - Confirmar el traslado exitoso con enlaces clicables a los 4 documentos en `docs/specs/features/<feature-slug>/`.
   - Incluir el conteo final de tareas completadas (`N/N completed`).
