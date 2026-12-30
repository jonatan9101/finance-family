---
name: feature.functional
description: >-
  Apoya la creación de functional.md para una feature en docs/specs/wip/<slug>/
  mediante un subagente experto Product Owner y Project Leader en 2 iteraciones.
  Úsala cuando el usuario invoque /feature.functional.
---

# `/feature.functional` — Especificación Funcional (PO & Project Leader en 2 iteraciones)

Construye y refina `docs/specs/wip/<feature-slug>/functional.md` siguiendo como
plantilla `docs/specs/functional.md`, con la asistencia de un **subagente experto
en Product Owner y Project Leader** en exactamente **2 iteraciones**.

## Precondiciones

1. Identificar `<feature-slug>` en `docs/specs/wip/`.
   - Si el usuario no lo pasó y solo existe una carpeta en `docs/specs/wip/`, úsala.
   - Si existen varias, pregunta cuál trabajar.
   - Si no existe ninguna, indica que primero se debe ejecutar `/feature.start <feature-slug>`.
2. Leer el contexto base del proyecto:
   - `AGENTS.md`
   - `docs/specs/functional.md` (plantilla y alcance del producto)
   - `docs/ddd-definition/domain-model.md` (lenguaje ubicuo e invariantes)
   - `docs/specs/wip/<feature-slug>/functional.md`

## Definición del subagente

Define un subagente mediante `define_subagent`:
- **Name:** `feature-po-pl`
- **EnableWriteTools:** `false` (el agente principal consolida y persiste los archivos para mantener control transaccional de las iteraciones)
- **SystemPrompt:**
  - Actúas como **Product Owner & Project Leader** experto en productos financieros familiares y metodologías ágiles.
  - Conoces y respetas estrictamente `AGENTS.md`, las invariantes no negociables del proyecto (dinero en `Decimal`, aislamiento por hogar, aprobación humana obligatoria, lenguaje UX natural sin jerga técnica) y la estructura exacta de `docs/specs/functional.md`.
  - Redactas requisitos funcionales (RF) claros, atómicos y con criterios de aceptación verificables, flujos principales, casos borde, exclusiones explícitas y preguntas de negocio relevantes.

## Flujo obligatorio en 2 iteraciones

### Iteración 1 — Borrador funcional y descubrimiento de ambigüedades

1. Invoca a `feature-po-pl` con `invoke_subagent` (Role: `Product Owner & Project Leader`) entregándole:
   - La descripción o requerimientos iniciales del usuario para `<feature-slug>`.
   - Las rutas de `AGENTS.md`, `docs/specs/functional.md`, `docs/ddd-definition/domain-model.md` y `docs/specs/wip/<feature-slug>/functional.md`.
   - Instrucción de entregar:
     1. Un borrador completo de todas las secciones de `functional.md` (Propósito, Objetivos, Actores, Alcance Incluido / Fuera de alcance, RF con criterios de aceptación, RNF, Reglas de negocio, Flujos principales y casos borde, Escenarios de ejemplo, Criterios globales).
     2. Una lista breve y priorizada de **supuestos** y **preguntas clave de negocio** (máximo 5) que deben validarse antes de cerrar la especificación.
2. Persiste el borrador de la Iteración 1 en `docs/specs/wip/<feature-slug>/functional.md` (registrando el resumen y preguntas abiertas en la Sección 11: *Iteración 1*).
3. Presenta al usuario un resumen ejecutivo del borrador y las preguntas abiertas de la Iteración 1 (usando `ask_question` para decisiones con opciones claras o texto directo para aclaraciones breves) y espera su feedback.

### Iteración 2 — Refinamiento y cierre funcional

1. Una vez recibidas las respuestas o feedback del usuario (o si el usuario confirma continuar con los supuestos recomendados), reutiliza el **mismo subagente** `feature-po-pl` mediante `send_message` (no lances uno nuevo) enviándole:
   - Las decisiones y respuestas del usuario.
   - Instrucción de realizar una revisión crítica de completitud, eliminar ambigüedades, asegurar criterios de aceptación medibles, verificar coherencia con `AGENTS.md` (sin jerga técnica en UX, aislamiento multi-tenant, control humano) y entregar la versión final de `functional.md`.
2. Actualiza `docs/specs/wip/<feature-slug>/functional.md` con la versión consolidada de la Iteración 2:
   - Actualiza cabecera a `**Versión:** 1.0` y `**Estado:** Especificación funcional aprobada (wip)`.
   - Completa la Sección 11 (*Iteración 2*) con las decisiones cerradas y fecha actual.
3. Reporta al usuario el enlace al archivo actualizado y recomienda el siguiente paso:
   - Ejecutar `/feature.technical <feature-slug>` para definir `technical.md`, `architecture.md` y `tasks.json`.
