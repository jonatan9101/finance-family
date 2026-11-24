# Protocolo de Evaluación Académica Reproducible
## MVP de Gestión Financiera Familiar con IA y RAG

### 1. Contexto Académico y Objetivos

Este protocolo define la metodología formal para evaluar el rendimiento, confiabilidad y rigor del sistema en dos tareas principales de Inteligencia Artificial Generativa:

1. **Extracción de Movimientos Financieros**: Detección determinística y asistida por LLM de transacciones completadas a partir de conversaciones no estructuradas de WhatsApp y recibos OCR, distinguiéndolas rigurosamente de preguntas, intenciones futuras e hipótesis.
2. **Recuperación y Generación Aumentada por Recuperación (RAG)**: Evaluación comparativa entre búsqueda textual (FTS), búsqueda semántica vectorial (pgvector) y recuperación híbrida ponderada mediante Reciprocal Rank Fusion (RRF), así como la fidelidad de las respuestas generadas y citas verificables.

---

### 2. Conjunto de Datos Sintético y Anonimización

- **Privacidad**: Todos los nombres de personas, comercios ficticios, importes y teléfonos han sido generados sintéticamente sin ninguna correspondencia con datos personales o sensibles reales.
- **Formato**: Almacenado en `docs/evaluation/dataset.json`.
- **Estructura**:
  - `extraction_samples`: 25 casos con anotaciones de verdad fundamental (`is_movement`, `movement_type`, `amount`, `category`, `event_status`).
  - `retrieval_corpus`: Fragmentos de conversaciones y documentos indexados.
  - `rag_queries`: 12 preguntas representativas clasificadas en `sql`, `rag` e `hybrid`, con lista de fragmentos relevantes esperados y respuestas de referencia.

---

### 3. Métricas de Evaluación

#### 3.1 Extracción Financiera
Para evaluar la clasificación binaria de movimiento realizado vs. no realizado:
$$\text{Precision} = \frac{TP}{TP + FP}$$
$$\text{Recall} = \frac{TP}{TP + FN}$$
$$F_1 = 2 \cdot \frac{\text{Precision} \cdot \text{Recall}}{\text{Precision} + \text{Recall}}$$

- **Tasa de Rechazo de Falsos Positivos (Negatives Rejection Rate)**: Proporción de preguntas, intenciones futuras e hipótesis correctamente descartadas (debe ser 100% para evitar registros financieros falsos).
- **Exactitud de Atributos (Attribute Accuracy)**: Porcentaje de movimientos detectados donde el monto (con Decimal) y la categoría coinciden exactamente con la verdad fundamental.

#### 3.2 Recuperación RAG
Para cada consulta $q$ con conjunto de documentos relevantes $R_q$:
- **Recall@K**: Proporción de documentos relevantes encontrados dentro de los primeros $K$ resultados ($K \in \{1, 3, 5\}$).
- **Mean Reciprocal Rank (MRR)**:
$$\text{MRR} = \frac{1}{|Q|} \sum_{i=1}^{|Q|} \frac{1}{\text{rank}_i}$$
donde $\text{rank}_i$ es la posición del primer documento relevante recuperado.

#### 3.3 Fidelidad de Respuestas y Prevención de Alucinaciones
- **Verificabilidad de Citas**: Toda afirmación factual debe contar con al menos una cita que apunte al fragmento correcto.
- **Detección de Evidencia Insuficiente**: Ante preguntas sobre hechos no documentados, el sistema debe abstenerse de alucinar y devolver la declaración estándar de insuficiencia de evidencia.

---

### 4. Procedimiento de Ejecución

1. Ejecutar el script de evaluación de extracción:
   ```powershell
   python -m pytest backend/tests/eval/eval_extraction.py -v
   ```
2. Ejecutar el script de evaluación RAG:
   ```powershell
   python -m pytest backend/tests/eval/eval_rag.py -v
   ```
3. Los benchmarks generados se consolidan en `docs/evaluation/extraction_benchmark.md` y `docs/evaluation/rag_benchmark.md`.
