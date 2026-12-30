---
name: feature.start
description: >-
  Inicia una nueva feature creando la estructura de documentación en
  docs/specs/wip/<feature-slug>/ con functional.md, technical.md,
  architecture.md y tasks.json a partir de las plantillas del proyecto.
  Úsala cuando el usuario invoque /feature.start o quiera iniciar una nueva
  iteración de feature.
---

# `/feature.start` — Inicio de Feature

Crea la estructura inicial de una nueva feature dentro de `docs/specs/wip/<feature-slug>/`
asegurando también la existencia de `docs/specs/wip/` y `docs/specs/features/`.

## Parámetros esperados

- `<feature-slug>` (obligatorio): nombre de la feature en `kebab-case`, por
  ejemplo `authenticate-users`.
- `--title` (opcional): título legible de la feature.

Si el usuario no especificó el nombre de la feature, pregúntalo antes de crear
archivos (sugiriendo un slug en `kebab-case`).

## Procedimiento paso a paso

1. **Verificar contexto:** confirma que el slug deseado no exista todavía en
   `docs/specs/wip/` ni en `docs/specs/features/`.
2. **Ejecutar el script de scaffold** (en Windows usar `backend\.venv\Scripts\python.exe` si existe; en macOS/Linux usar `python3`):
   ```powershell
   backend\.venv\Scripts\python.exe .agents/skills/feature-specs/scripts/scaffold_feature.py <feature-slug> --title "<Título Legible>"
   ```
   El script creará automáticamente:
   - `docs/specs/wip/<feature-slug>/functional.md` (plantilla basada en `docs/specs/functional.md`)
   - `docs/specs/wip/<feature-slug>/technical.md` (plantilla basada en `docs/specs/technical.md`)
   - `docs/specs/wip/<feature-slug>/architecture.md` (plantilla de arquitectura + Mermaid)
   - `docs/specs/wip/<feature-slug>/tasks.json` (tablero de tareas con estados `pending` / `in_progress` / `completed`)
3. **Verificar creación:** comprueba que el comando terminó con código `0` y
   que los 4 archivos existen en `docs/specs/wip/<feature-slug>/`.
4. **Reportar al usuario:** muestra enlaces clicables a los 4 archivos creados
   e indica el siguiente paso recomendado:
   - Ejecutar `/feature.functional <feature-slug>` para definir la especificación funcional en 2 iteraciones.
