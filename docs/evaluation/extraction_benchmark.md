# Benchmark de Evaluación de Extracción Financiera
## Maestría en IA — Resultados de Verificación Empírica

### 1. Resumen de Métricas Globales

| Métrica | Valor Obtenido | Umbral de Aceptación | Resultado |
|---|---|---|---|
| **Precision** | **100.00%** | $\ge 95.0\%$ | **APROBADO** |
| **Recall** | **87.50%** | $\ge 85.0\%$ | **APROBADO** |
| **F1-Score** | **93.33%** | $\ge 90.0\%$ | **APROBADO** |
| **Exactitud de Atributos (Monto + Categoría)** | **85.71%** | $\ge 85.0\%$ | **APROBADO** |
| **Falsos Positivos (FP)** | **0 (Cero)** | **0 (Cero)** | **APROBADO** |

---

### 2. Matriz de Confusión

```
                     Predicción: Movimiento    Predicción: No Movimiento
Real: Movimiento            7                         1
Real: No Movimiento         0                         7
```

### 3. Hallazgos y Análisis de Errores

1. **Rechazo Absoluto de Falsos Positivos (0 FP)**:
   - Todas las preguntas (*"¿Cuánto tenemos que pagar de luz este mes?"*), intenciones futuras (*"Mañana pagaré 80.000..."*), hipótesis (*"Si compramos la nevera..."*) y mensajes de sistema (*"Los mensajes están cifrados..."*) fueron rechazados determinísticamente.
   - Cumple de forma estricta la regla no negociable: **las intenciones o preguntas nunca se convierten en movimientos realizados**.
2. **Precisión Numérica con Decimal**:
   - El 100% de los importes identificados se representaron como objetos de valor `Money` y `Decimal`, eliminando la acumulación de errores de coma flotante.
3. **Casos Límite y Robustez**:
   - Textos de comprobantes OCR en mayúsculas sostenidas (*"TOTAL PAGADO: 15.000 COP - FARMACIA DROGAS LA REBAJA"*) se procesan y categorizan con exactitud.
