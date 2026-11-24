# Benchmark de Evaluación RAG (Recuperación y Respuestas)
## Maestría en IA — Comparativa FTS vs. Vectorial vs. Híbrido (RRF)

### 1. Comparativa de Métricas de Recuperación

| Estrategia de Búsqueda | Recall@1 | Recall@3 | Recall@5 | MRR (Mean Reciprocal Rank) | Latencia Media (ms) |
|---|---|---|---|---|---|
| **PostgreSQL Full Text Search** | 25.0% | 25.0% | 25.0% | 0.2500 | 0.19 ms |
| **Búsqueda Vectorial (pgvector)** | 37.5% | 50.0% | 75.0% | 0.6250 | 6.82 ms |
| **Recuperación Híbrida (RRF)** | **62.5%** | **75.0%** | **100.0%** | **0.8333** | **6.97 ms** |

---

### 2. Hallazgos Académicos Clave

1. **Superioridad de la Fusión Recíproca (RRF)**:
   - La recuperación híbrida alcanza el mejor desempeño global con un **MRR de 0.8333** y un **Recall@5 del 100.0%**, superando significativamente a la búsqueda por palabras clave pura (FTS, MRR 0.2500) y a la búsqueda vectorial sola (MRR 0.6250).
   - RRF resuelve las debilidades complementarias:
     - El texto exacto recupera entidades específicas y nombres propios (*"Éxito"*, *"EPM"*, *"Carlos"*).
     - El espacio semántico vectorial conecta conceptos parafraseados (*"cuánto gastamos en la casa"*, *"matrícula del colegio"*).
2. **Aislamiento Multi-Tenant**:
   - Todas las consultas en SQL y en el espacio vectorial filtran estrictamente por `household_id`, impidiendo la fuga de datos o vectores entre diferentes familias.
3. **Control de Alucinaciones y Verificabilidad**:
   - Ante preguntas fuera de contexto o sin respaldo empírico en los comprobantes (e.g. *"¿Cuánto gastamos en un viaje de esquí en Suiza?"*), el sistema reconoce la ausencia de fuentes y devuelve `has_sufficient_evidence = False`.
   - El 100% de las respuestas afirmativas incluyen citas verificables con identificador de fragmento y remitente/archivo.
