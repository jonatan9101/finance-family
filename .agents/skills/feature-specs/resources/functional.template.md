# Especificación funcional — {{FEATURE_TITLE}}

## Feature: `{{FEATURE_SLUG}}`

**Versión:** 0.1 (Borrador)\
**Idioma:** Español\
**Estado:** En definición (`wip`)\
**Fecha:** {{DATE}}

> Plantilla basada en `docs/specs/functional.md`. Completar cada sección antes
> de pasar a `/feature.technical`.

## 1. Propósito

Describir el problema que resuelve esta feature para el hogar, su encaje dentro
del MVP de gestión financiera familiar y qué capacidades nuevas habilita (o
mejora) manteniendo el control humano y la trazabilidad.

## 2. Objetivos

-   [Objetivo medible 1]
-   [Objetivo medible 2]
-   [Objetivo medible 3]

## 3. Actores

| Actor | Responsabilidad en esta feature |
| --- | --- |
| Usuario del hogar | [Acciones permitidas y expectativas] |
| Administrador del hogar | [Gestión de permisos/configuración si aplica] |
| Servicios automatizados / IA | [Rol acotado; recordar que nunca aprueban movimientos ni cambian permisos] |

## 4. Alcance funcional

### 4.1 Incluido

-   [Capacidad incluida 1]
-   [Capacidad incluida 2]
-   [Capacidad incluida 3]

### 4.2 Fuera de alcance de esta iteración

-   [Exclusión explícita 1]
-   [Exclusión explícita 2]

## 5. Requisitos funcionales

### RF-01. [Nombre del requisito]

Descripción clara y verificable del comportamiento esperado.

**Criterios de aceptación**
-   [Criterio verificable 1]
-   [Criterio verificable 2]
-   [Criterio verificable 3]

### RF-02. [Nombre del requisito]

Descripción clara y verificable del comportamiento esperado.

**Criterios de aceptación**
-   [Criterio verificable 1]
-   [Criterio verificable 2]

## 6. Requisitos no funcionales

-   **Seguridad y aislamiento:** autenticación, membresía de hogar, RLS y protección de datos privados.
-   **Privacidad:** minimización de datos enviados a servicios externos y ausencia de secretos en cliente/logs.
-   **Exactitud financiera / integridad:** uso de `Decimal` y validación determinística cuando aplique.
-   **Idempotencia y resiliencia:** comportamiento ante reintentos, duplicados y errores externos.
-   **UX y accesibilidad:** lenguaje natural orientado al hogar (sin jerga técnica como `RAG`, `SQL`, `OCR`, `LLM`, `MVP`, `vectores`).

## 7. Reglas de negocio e invariantes aplicables

1.  Todo dato privado pertenece a un hogar autorizado (`household_id`).
2.  [Regla de negocio específica de la feature]
3.  [Invariante de dominio que no puede violarse]

## 8. Flujos principales y casos borde

### 8.1 Flujo principal — [Nombre del flujo]

1.  [Paso 1]
2.  [Paso 2]
3.  [Paso 3]
4.  [Resultado visible para el usuario]

### 8.2 Flujos alternos y manejo de errores

-   **Caso borde 1:** [Condición] -> [Respuesta esperada del sistema]
-   **Caso borde 2:** [Condición] -> [Respuesta esperada del sistema]

## 9. Escenarios de ejemplo

| Escenario | Entrada / Acción | Resultado esperado |
| --- | --- | --- |
| Camino feliz | [Ejemplo] | [Resultado] |
| Acceso no autorizado | [Ejemplo] | [Denegación / 403] |
| Error o dato inválido | [Ejemplo] | [Mensaje claro sin jerga técnica] |

## 10. Criterios de aceptación globales de la feature

-   [ ] Todos los requisitos funcionales (RF) verificados con pruebas automatizadas.
-   [ ] Aislamiento multi-tenant por hogar validado.
-   [ ] Mensajes de interfaz claros y sin jerga técnica.
-   [ ] Documentación maestra (`docs/specs/functional.md`) sincronizada al implementar.

## 11. Registro de iteraciones funcionales

### Iteración 1 (Borrador PO / Project Leader)
-   **Fecha:** {{DATE}}
-   **Resumen:** Pendiente de ejecución de `/feature.functional`.
-   **Preguntas abiertas / supuestos:** [Listar supuestos y dudas a validar]

### Iteración 2 (Refinamiento y cierre funcional)
-   **Fecha:** Pendiente
-   **Decisiones cerradas:** [Registrar ajustes tras revisión]
