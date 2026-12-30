# Definición Arquitectónica — {{FEATURE_TITLE}}

## Feature: `{{FEATURE_SLUG}}`

**Versión:** 0.1 (Borrador)\
**Estilo arquitectónico:** Monolito modular + Arquitectura Hexagonal (Ports & Adapters) + DDD táctico\
**Fecha:** {{DATE}}

> Documento generado y refinado en `/feature.technical` (por el subagente
> Conciliador tras debatir las perspectivas Pragmática y Crítica).

## 1. Contexto y encaje en la arquitectura actual

Explicar qué Bounded Contexts participan, cómo se respetan los límites de
agregado (`Household`, `ImportBatch`, `FinancialEntry`) y por qué la dirección
de dependencias apunta siempre hacia `domain` y `application`.

## 2. Vista de componentes (Arquitectura Hexagonal)

```mermaid
flowchart LR
    subgraph Inbound["Adaptadores de Entrada"]
        WEB["Frontend Next.js (web/features)"]
        API["FastAPI Router (backend/app/api)"]
    end

    subgraph Core["Núcleo (Aplicación y Dominio)"]
        UC["Caso de Uso (backend/app/application/use_cases)"]
        PORTS["Puertos (backend/app/application/ports)"]
        DOM["Dominio DDD (backend/app/domain)"]
    end

    subgraph Outbound["Adaptadores de Salida"]
        REPO["Repositorio SQL (backend/app/infrastructure/persistence)"]
        EXT["Servicios Externos / Auth / Storage / IA"]
    end

    WEB --> API
    API --> UC
    UC --> DOM
    UC --> PORTS
    REPO -. implementan .-> PORTS
    EXT -. implementan .-> PORTS
```

## 3. Diagrama de secuencia del flujo principal

```mermaid
sequenceDiagram
    actor User as Usuario del hogar
    participant Web as Frontend (Next.js)
    participant API as FastAPI Endpoint
    participant UC as UseCase
    participant Domain as Aggregate Root
    participant Repo as Repository

    User->>Web: Inicia acción de la feature
    Web->>API: HTTP Request (con token/header)
    API->>UC: execute(RequestDTO)
    UC->>Repo: Obtener agregado con filtro household_id
    Repo-->>UC: Aggregate Root
    UC->>Domain: Ejecutar regla de negocio / validar invariantes
    Domain-->>UC: Estado válido actualizado
    UC->>Repo: save(Aggregate Root)
    Repo-->>UC: Confirmación
    UC-->>API: ResponseDTO
    API-->>Web: HTTP 200/201 JSON
    Web-->>User: Feedback en lenguaje natural
```

## 4. Modelo de dominio y/o persistencia

```mermaid
erDiagram
    HOUSEHOLDS ||--o{ FEATURE_ENTITIES : "pertenece a (household_id)"
    HOUSEHOLDS {
        uuid id PK
        string name
        string status
    }
    FEATURE_ENTITIES {
        uuid id PK
        uuid household_id FK
        string status
        timestamp created_at
    }
```

> Reemplazar `FEATURE_ENTITIES` con las entidades/tablas reales o usar
> `classDiagram` / `stateDiagram-v2` si la feature no introduce tablas nuevas.

## 5. Flujo de estados (si aplica)

```mermaid
stateDiagram-v2
    [*] --> Pending
    Pending --> Completed: Validación exitosa
    Pending --> Failed: Error controlado
```

## 6. Reglas y restricciones arquitectónicas verificables

1.  **Dirección de dependencias:** `domain` no importa `application`, `infrastructure` ni `api`.
2.  **Límites de Aggregate Root:** toda mutación sobre entidades locales pasa exclusivamente por su Aggregate Root.
3.  **Composición explícita:** todas las dependencias concretas se ensamblan en `backend/app/bootstrap.py`.
4.  **Aislamiento multi-tenant:** ninguna consulta o comando opera sin `household_id` validado contra el usuario autenticado.
5.  **Sin sobreingeniería:** no introducir microservicios, CQRS, Event Sourcing, Mediator ni colas distribuidas salvo ADR explícito.

## 7. Riesgos arquitectónicos y mitigaciones

| Riesgo | Impacto | Mitigación diseñada |
| --- | --- | --- |
| [Riesgo 1] | Alto / Medio / Bajo | [Control concreto] |
| [Riesgo 2] | Alto / Medio / Bajo | [Control concreto] |
