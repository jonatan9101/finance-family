---
name: feature-specs
description: >-
  Orquesta el ciclo de vida completo de documentación, diseño, implementación,
  revisión y cierre de nuevas features en docs/specs/wip y docs/specs/features.
  Úsala cuando el usuario quiera iniciar, especificar, construir, revisar o
  finalizar una nueva iteración/feature del proyecto.
---

# Ciclo de Vida de Features (`feature-specs`)

Esta skill estandariza el flujo de trabajo para planificar, especificar,
construir, revisar y cerrar nuevas features del proyecto **Finance Family**,
respetando `AGENTS.md`, Arquitectura Hexagonal, DDD táctico y las reglas de
sincronización de documentación del repositorio.

## Estructura de directorios

Todas las features viven bajo `docs/specs/`:

```text
docs/specs/
├── wip/                          # Features en progreso (Work In Progress)
│   └── <feature-slug>/           # Nombre en kebab-case, ej: authenticate-users
│       ├── functional.md         # Basado en docs/specs/functional.md
│       ├── technical.md          # Basado en docs/specs/technical.md
│       ├── architecture.md       # Definición arquitectónica + diagramas Mermaid
│       └── tasks.json            # Tablero de tareas (task-001, task-002, ...)
└── features/                     # Features finalizadas (100% tareas completed)
    └── <feature-slug>/
        ├── functional.md
        ├── technical.md
        ├── architecture.md
        └── tasks.json
```

### Reglas de nomenclatura y estado

- `<feature-slug>` debe ser `kebab-case` en minúsculas, solo letras `a-z`,
  dígitos `0-9` y guiones `-` (ejemplo: `authenticate-users`,
  `whatsapp-zip-import`, `budget-alerts`).
- Los estados válidos en `tasks.json` son exactamente:
  - `pending`
  - `in_progress`
  - `completed`
- Una feature **NO** se considera finalizada mientras exista al menos una tarea
  con estado distinto a `completed` o mientras `tasks.json` no contenga tareas
  definidas.

## Comandos del flujo (`/feature.*`)

Cada etapa del ciclo de vida tiene su propio slash command dedicado en
`.agents/skills/feature.<comando>/SKILL.md`:

| Orden | Comando | Rol principal | Dinámica / Subagentes | Salida principal |
| --- | --- | --- | --- | --- |
| 1 | `/feature.start` | Facilitador de proyecto | Creación determinística de estructura | `docs/specs/wip/<feature-slug>/*` |
| 2 | `/feature.functional` | Product Owner & Project Leader | 1 subagente experto en **2 iteraciones** | `functional.md` |
| 3 | `/feature.technical` | Tech Leader & Architect | 3 subagentes: **Pragmático**, **Crítico** y **Conciliador** | `technical.md`, `architecture.md`, `tasks.json` |
| 4 | `/feature.build` | Senior Developer | Ejecución de `task-###` o todas las pendientes | Código, pruebas, docs raíz y `tasks.json` actualizado |
| 5 | `/feature.review` | Software QA Analyst | 3 subagentes: **Pragmático**, **Crítico** y **Conciliador** | Veredicto de QA (DDD, arquitectura, dominio y pruebas) |
| 6 | `/feature.finish` | Release / QA Gatekeeper | Validación de 100% `completed` + traslado | Movimiento de `wip/<slug>` a `features/<slug>` |

## Plantillas y utilidades compartidas

- Plantilla funcional: [functional.template.md](./resources/functional.template.md)
- Plantilla técnica: [technical.template.md](./resources/technical.template.md)
- Plantilla de arquitectura: [architecture.template.md](./resources/architecture.template.md)
- Plantilla de tareas: [tasks.template.json](./resources/tasks.template.json)
- Script de inicialización: [scaffold_feature.py](./scripts/scaffold_feature.py)
- Script de verificación de cierre: [check_feature_ready.py](./scripts/check_feature_ready.py)

## Reglas obligatorias del proyecto

Antes de ejecutar cualquier comando `/feature.*`, siempre consultar:

1. `AGENTS.md` (invariantes de dominio, seguridad, IA/RAG, UX y DoD).
2. `docs/ddd-definition/domain-model.md` (Aggregate Roots `Household`, `ImportBatch`, `FinancialEntry` y límites de contexto).
3. `docs/specs/functional.md`, `docs/specs/technical.md` y `docs/specs/contracts.md` (documentación maestra del sistema).
4. **Actualización obligatoria de archivos para agentes y contratos en todo ajuste:**
   Todo ajuste o implementación de una feature debe revisar y mantener actualizados, en el mismo cambio/commit:
   - `AGENTS.md` (reglas operativas, convenciones, invariantes o nuevos flujos aprendidos)
   - `README.md` (arquitectura, comandos de ejecución, variables de entorno o nuevas capacidades visibles)
   - `docs/specs/contracts.md` (contratos HTTP Backend ↔ Frontend, DTOs, headers, enums y errores)
   - Además de los documentos maestros exigidos por `.githooks/pre-commit` y `AGENTS.md §13` (`docs/ddd-definition/domain-model.md`, `docs/specs/functional.md`, `docs/specs/technical.md`). Las specs por feature en `docs/specs/wip/` **complementan**, pero nunca reemplazan, la actualización de estos archivos raíz.
