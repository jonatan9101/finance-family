## Resumen del cambio

<!-- Describe brevemente qué cambia y por qué. Referencia el ID de TASK.json si aplica. -->

## Sincronización de documentación y modelos (Obligatorio — `AGENTS.md` §13)

Marca lo que aplique a este cambio:

- [ ] Cambios en dominio (`backend/app/domain/**`) → `docs/ddd-definition/domain-model.md` actualizado
- [ ] Cambios funcionales (`backend/app/application/**` o `web/features/**`) → `docs/specs/functional.md` actualizado
- [ ] Cambios en contratos HTTP (`backend/app/api/**` o `web/lib/**`) → `docs/specs/contracts.md` actualizado
- [ ] Cambios técnicos / BD (`backend/app/infrastructure/**`, `bootstrap.py`, `supabase/migrations/**`) → `docs/specs/technical.md` actualizado
- [ ] Reglas operativas / lecciones aprendidas → `AGENTS.md` actualizado
- [ ] `TASK.json` actualizado con evidencia (si corresponde a una tarea)
- [ ] No aplica (refactor interno / typo / solo docs) — justificar arriba

## Verificación

- [ ] Pruebas unitarias / integración ejecutadas y en verde
- [ ] Sin secretos, `.env`, bases de datos locales ni archivos de `uploads/`
