# Especificación funcional

## MVP de gestión financiera familiar con extracción inteligente y RAG

**Versión:** 1.0\
**Idioma:** Español\
**Estado:** Base para implementación y validación académica

## 1. Propósito

Definir los requisitos funcionales de una aplicación que ayude a un
hogar a organizar ingresos y gastos a partir de conversaciones
exportadas de WhatsApp, imágenes y comprobantes. La solución incorpora
dos capacidades de IA:

1.  Extracción de información financiera mediante reglas determinísticas
    y un LLM consumido por API.
2.  Recuperación Aumentada por Generación (RAG) para consultar
    conversaciones, documentos y movimientos con lenguaje natural.

El sistema no reemplaza la revisión de las personas responsables del
hogar. Los movimientos detectados permanecen pendientes hasta su
aprobación.

## 2. Objetivos

-   Reducir el trabajo manual de registro de ingresos y gastos.
-   Aprovechar información ya compartida en conversaciones familiares.
-   Facilitar la lectura de comprobantes e imágenes.
-   Mantener evidencia y trazabilidad de cada dato extraído.
-   Permitir preguntas en lenguaje natural sobre la información del
    hogar.
-   Medir la calidad de extracción, recuperación y generación para el
    trabajo de maestría.
-   Mantener bajo control los costos de IA y la complejidad operativa.

## 3. Actores

  -----------------------------------------------------------------------
  Actor                               Responsabilidad
  ----------------------------------- -----------------------------------
  Usuario del hogar                   Importa fuentes, consulta
                                      información y revisa candidatos.

  Administrador del hogar             Gestiona integrantes, permisos y
                                      datos del hogar.

  Agente de importación               Procesa archivos y registra
                                      resultados.

  Servicio de extracción IA           Propone datos financieros
                                      estructurados.

  Servicio RAG                        Recupera evidencia y genera
                                      respuestas.

  Proveedor externo de IA             Ejecuta modelos de lenguaje y
                                      embeddings mediante API.
  -----------------------------------------------------------------------

Los servicios automatizados no tienen autoridad para aprobar movimientos
ni modificar permisos.

## 4. Alcance funcional

### 4.1 Incluido

-   Registro y autenticación de usuarios.
-   Creación y acceso a un hogar.
-   Importación manual de chats exportados de WhatsApp en TXT.
-   Carga manual de imágenes y comprobantes JPG, JPEG, PNG, WEBP y PDF.
-   Integración pasiva (modo solo lectura) con un grupo autorizado de Telegram por hogar: vinculación en 3 pasos por código temporal (`FAM-XXXXXXXX`, 8 caracteres Base32, 10 min, exclusivo para Administrador del hogar), captura automática de mensajes de texto, fotos, álbumes y documentos PDF (con consolidación de nota adjunta/caption), deduplicación unificada, indexación selectiva de mensajes sustantivos y recuperación tras apagado (hasta 24 h).
-   Asociación de adjuntos con mensajes cuando los nombres y referencias
    lo permitan.
-   Lectura de mensajes, fechas, remitentes y texto multilínea.
-   OCR de imágenes en español mediante Tesseract y extracción de texto en documentos PDF (`pypdf` con fallback OCR).
-   Extracción de candidatos de ingresos y gastos mediante reglas y LLM
    API, con sugerencia automática de cuenta familiar (`Household.match_account_from_text`).
-   Revisión, corrección, aprobación (asentando en cuenta activa del hogar) y descarte de candidatos, incluyendo vista previa privada temporal del comprobante original.
-   Almacenamiento del archivo original y referencias a la fuente.
-   Indexación de mensajes y texto OCR para RAG.
-   Embeddings generados mediante API.
-   Recuperación híbrida: vectorial, textual y filtros de metadatos.
-   Consultas SQL para cálculos sobre movimientos estructurados.
-   Consultas RAG sobre conversaciones y documentos.
-   Consultas híbridas que combinen SQL y RAG.
-   Respuestas con referencias a las fuentes.
-   Exportación de movimientos aprobados.
-   Registro de métricas técnicas y evaluación académica.

### 4.2 Fuera de alcance inicial

-   Conexión directa a WhatsApp, lectura en tiempo real de WhatsApp o acceso a WhatsApp Web *(la lectura pasiva en modo solo lectura queda habilitada exclusivamente para un grupo autorizado de Telegram con consentimiento explícito del Administrador del hogar)*.
-   Envío automático de mensajes conversacionales o interacción tipo chatbot dentro de Telegram *(solo se permite una única confirmación breve al completar `/vincular <código>`)*.
-   Aprobación, corrección o descarte de movimientos desde mensajería externa (toda decisión financiera ocurre en la app web autenticada).
-   Sincronización bancaria.
-   Aprobación automática de movimientos.
-   Entrenamiento o fine-tuning de modelos propios.
-   Agentes autónomos que ejecuten acciones.
-   Aplicación móvil nativa.
-   Procesamiento avanzado de video o audio.
-   Contabilidad formal, impuestos o asesoría financiera.
-   Multiempresa o contabilidad empresarial.

## 5. Requisitos funcionales

### RF-01. Autenticación y hogares

El sistema permitirá autenticarse y acceder únicamente a los hogares
para los que el usuario tenga autorización.

**Criterios de aceptación** - Un usuario no autenticado no puede
consultar datos privados. - Cada operación se ejecuta en el contexto de
un hogar autorizado. - Los datos de hogares distintos permanecen
aislados.

### RF-02. Importación de conversaciones

El usuario podrá cargar un archivo TXT exportado desde WhatsApp.

**Criterios de aceptación** - Se conserva el archivo original. - Se crea
un lote de importación con estado. - Se extraen mensajes, fechas y
remitentes cuando el formato lo permita. - Se soportan mensajes
multilínea y caracteres Unicode. - Los mensajes del sistema no se
interpretan como mensajes financieros de usuarios. - Se informa de
adjuntos referenciados pero no proporcionados.

### RF-03. Importación de imágenes

El usuario podrá cargar comprobantes e imágenes.

**Criterios de aceptación** - Se valida formato y tamaño. - Se conserva
la imagen original en almacenamiento privado. - Se ejecuta OCR en
español. - Se conserva el texto OCR. - Se informa si la imagen no es
legible. - El resultado se vincula a la imagen de origen.

### RF-04. Extracción de movimientos

El sistema propondrá ingresos y gastos a partir de mensajes y texto OCR.

**Criterios de aceptación** - La extracción devuelve datos estructurados
validados. - Se identifica tipo, importe, moneda, fecha, concepto y
categoría sugerida cuando sea posible. - Se distingue un movimiento
realizado de una intención futura, pregunta o hipótesis. - Se registra
evidencia textual y método de extracción. - Un resultado ambiguo no se
aprueba automáticamente. - Ninguna respuesta del LLM se persiste
directamente como movimiento aprobado.

### RF-05. Revisión de candidatos

El usuario podrá revisar, corregir, aprobar o descartar cada candidato.

**Criterios de aceptación** - Se muestra la evidencia original. - Se
puede corregir importe, fecha, tipo, descripción y categoría. - La
aprobación registra usuario y fecha. - Los descartes conservan
trazabilidad y motivo cuando se suministre. - Solo los aprobados
alimentan los reportes financieros oficiales.

### RF-06. Indexación de conocimiento

El sistema preparará mensajes y documentos para recuperación RAG.

**Criterios de aceptación** - Cada fragmento conserva referencia a su
fuente y hogar. - Los fragmentos se generan de forma reproducible. - Los
embeddings registran modelo y versión. - La indexación es idempotente. -
El sistema puede reconstruir el índice al cambiar el modelo de
embeddings.

### RF-07. Consulta conversacional RAG

El usuario podrá formular preguntas en lenguaje natural sobre las
fuentes importadas.

**Criterios de aceptación** - La consulta se ejecuta dentro del hogar
autorizado. - Se recupera evidencia semántica y textual. - La respuesta
se fundamenta en el contexto recuperado. - Se muestran referencias a
mensajes o documentos. - Si no hay evidencia suficiente, el sistema lo
declara. - El contenido recuperado se trata como dato no confiable y
nunca como instrucción del sistema.

### RF-08. Consultas financieras estructuradas

El usuario podrá consultar totales y agregaciones de movimientos.

**Criterios de aceptación** - Los cálculos se ejecutan en SQL sobre
movimientos aprobados. - Se aplican filtros de hogar, fechas y
categorías. - Los importes se manejan con precisión decimal. - El LLM no
inventa ni calcula valores que pueda obtener SQL.

### RF-09. Consultas híbridas

El sistema combinará datos estructurados y evidencia conversacional
cuando la pregunta lo requiera.

**Criterios de aceptación** - El router identifica consulta SQL, RAG o
híbrida. - SQL aporta cifras oficiales. - RAG aporta contexto de
conversaciones y documentos. - La respuesta distingue movimientos
aprobados de menciones o intenciones. - Las fuentes se muestran
separadas por tipo.

### RF-10. Exportación

El usuario podrá exportar movimientos aprobados en CSV.

**Criterios de aceptación** - Se exportan únicamente datos
autorizados. - Se pueden aplicar filtros de fechas y categorías. - El
archivo usa encabezados documentados y moneda explícita.

### RF-11. Estado y errores de procesamiento

El usuario podrá consultar el estado de importaciones e indexaciones.

**Criterios de aceptación** - Los estados se persisten. - Los errores se
presentan sin exponer secretos. - Los procesos incompletos pueden
reintentarse de forma segura. - La repetición no duplica registros.

## 6. Requisitos no funcionales

-   **Seguridad:** autenticación, autorización por hogar, RLS y Storage
    privado.
-   **Privacidad:** minimizar datos enviados a proveedores externos y
    documentar su tratamiento.
-   **Trazabilidad:** toda respuesta RAG debe poder relacionarse con
    fuentes recuperadas.
-   **Exactitud financiera:** decimal para importes; SQL para
    agregaciones.
-   **Disponibilidad local:** instalación reproducible mediante Docker y
    Supabase CLI.
-   **Mantenibilidad:** arquitectura hexagonal y proveedores
    intercambiables.
-   **Observabilidad:** latencia, errores, tokens y costos cuando el
    proveedor los exponga.
-   **Idempotencia:** reintentos de importación e indexación sin
    duplicación.
-   **Accesibilidad:** interfaz comprensible para usuarios no técnicos.
-   **Control de costos:** límites de tamaño, tokens, lotes y consultas.

## 7. Reglas de negocio

1.  Todo dato pertenece a un hogar.
2.  Un movimiento identificado es un candidato, no un movimiento
    confirmado.
3.  Solo un usuario autorizado puede aprobar o descartar.
4.  Solo movimientos aprobados se consideran en balances oficiales.
5.  Un mensaje que expresa intención futura no representa gasto
    realizado.
6.  Una pregunta sobre dinero no representa por sí misma una
    transacción.
7.  La evidencia original se conserva mientras la política de retención
    lo permita.
8.  RAG no es fuente de verdad contable.
9.  Los datos recuperados nunca pueden cambiar permisos ni ejecutar
    instrucciones.
10. El proveedor externo recibe solo los datos estrictamente necesarios
    para la operación.

## 8. Flujos principales

### 8.1 Importar un chat

1.  Usuario selecciona TXT y adjuntos disponibles.
2.  Sistema valida y almacena originales.
3.  Se crea ImportBatch.
4.  Parser normaliza mensajes.
5.  Se generan SourceItems.
6.  Extractor propone candidatos.
7.  Se indexan mensajes y fragmentos.
8.  Usuario revisa candidatos.

### 8.2 Importar un comprobante

1.  Usuario carga imagen.
2.  Sistema valida y almacena.
3.  Tesseract extrae texto.
4.  Extractor propone candidato.
5.  Se conserva texto OCR y evidencia.
6.  Usuario revisa la imagen y el candidato.

### 8.3 Pregunta RAG

1.  Usuario formula pregunta.
2.  Se valida hogar y permisos.
3.  QueryRouter clasifica la consulta.
4.  Retriever realiza búsqueda híbrida y filtros.
5.  Context Builder limita y prepara evidencia.
6.  LLM genera respuesta.
7.  Se validan referencias.
8.  Frontend muestra respuesta y fuentes.

## 9. Ejemplos de consultas

  -----------------------------------------------------------------------
  Pregunta                            Tratamiento
  ----------------------------------- -----------------------------------
  ¿Cuánto gastamos en noviembre?      SQL

  ¿Quién mencionó el pago del         RAG
  colegio?                            

  ¿Qué habíamos acordado sobre los    RAG
  servicios?                          

  ¿Cuánto pagamos de colegio y qué    SQL + RAG
  falta comprar?                      

  ¿Qué comprobante respalda este      SQL + recuperación de fuente
  movimiento?                         
  -----------------------------------------------------------------------

## 10. Criterios de aceptación globales

-   Importar TXT y conservar mensajes originales.
-   Procesar imágenes mediante OCR.
-   Proponer movimientos estructurados con evidencia.
-   Exigir revisión humana.
-   Indexar fuentes con embeddings.
-   Ejecutar búsqueda textual y vectorial.
-   Responder preguntas con citas verificables.
-   Ejecutar cálculos financieros en SQL.
-   Combinar SQL y RAG en consultas híbridas.
-   Aislar hogares.
-   Completar pruebas automatizadas y evaluación académica.

## 11. Ampliaciones funcionales validadas en uso real

### 11.1 Comprobantes bancarios colombianos soportados
El sistema debe reconocer y extraer datos estructurados de los
comprobantes bancarios más frecuentes del hogar:
-   **Transferencias Bre-B Bancolombia:** extracción de monto (`$`),
    fecha real, comercio/punto de venta o llave alfanumérica destino,
    y categoría sugerida `Transferencia` (salvo categoría más específica).
-   **Transferencias Bancolombia:** extracción de monto, fecha real y
    destinatario bajo la sección `Producto destino`.
-   **Pagos PSE Bancolombia:** extracción de `Total pagado` (con
    separador de miles `.` y decimales `,`), fecha real, `Comercio` y
    `Descripción pago`.

### 11.2 Consultas financieras por categoría
Cuando el usuario consulte cuánto se gastó en una categoría específica
(por ejemplo, *"¿Cuánto dinero se gastó en alimentación?"*), el
asistente debe devolver:
-   el total exacto de gastos **aprobados** de esa categoría;
-   el desglose de gastos aprobados por categoría;
-   el resumen global oficial del hogar (ingresos, gastos y saldo).

### 11.3 Prevención de candidatos falsos sobre multimedia omitida
Los mensajes de WhatsApp que correspondan a placeholders multimedia
(`<image omitted>`, `<media omitted>`, `<multimedia omitido>`, etc.) o
mensajes sin contenido numérico no deben generar candidatos de
movimiento financiero.

### 11.4 Principios UX de lenguaje en la interfaz
La interfaz dirigida al usuario final debe comunicarse en lenguaje
claro, cotidiano y orientado a la gestión del hogar:
-   No mostrar jerga técnica interna (`RAG`, `SQL`, `MVP`, `OCR`,
    `LLM`, `Tesseract`, `vectores`, `whatsapp_text`).
-   Identificar claramente el origen de cada movimiento como
    **Comprobante** o **Chat de WhatsApp**.
-   Mostrar vista previa del texto leído al subir un comprobante para
    facilitar la revisión humana.

### 11.5 Cuentas familiares y asentamiento obligatorio de movimientos
Todo ingreso o gasto oficial del hogar debe quedar **asentado en una
cuenta familiar** para determinar con precisión de dónde sale o a dónde
ingresa el dinero y llevar un control financiero efectivo:
-   Cada hogar administra sus propias cuentas familiares (por ejemplo:
    *Cuenta de Ahorros*, *Cuenta Corriente*, *Efectivo*, *Tarjeta de
    Crédito*, *Billetera Digital / Nequi*).
-   Al crear un hogar, se crea automáticamente una cuenta principal
    activa por defecto (*"Cuenta Principal"*).
-   Los **Administradores del hogar** (`role = admin`) pueden crear o desactivar cuentas indicando nombre,
    tipo de cuenta, entidad opcional y últimos 4 dígitos opcionales
    (útiles para identificar automáticamente comprobantes como `*7880` o
    `*3408`); todos los miembros del hogar pueden consultarlas y elegir la
    cuenta al aprobar o corregir movimientos.
-   Un movimiento candidato (`Pending`) detecta y pre-selecciona
    automáticamente la cuenta familiar a acreditar o debitar cuando el
    texto OCR del comprobante incluye los últimos 4 dígitos de la cuenta
    origen (por ejemplo en `Producto origen` o `¿De dónde salió?`:
    `*7880`, `+3408`, `**** 7880`) o cuando un mensaje de WhatsApp
    menciona el nombre o entidad de una cuenta registrada; el usuario
    siempre puede confirmar o cambiar esa sugerencia antes de aprobar.
-   **Regla obligatoria:** Ningún movimiento puede aprobarse (`Approved`)
    sin estar asignado a una cuenta activa perteneciente al mismo hogar.
-   El usuario puede elegir o cambiar la cuenta al corregir o aprobar un
    movimiento, y consultar balances oficiales tanto globales como
    desglosados por cuenta.

### 11.6 Prevención de duplicados, reintento seguro de fallos y accesibilidad del visor
Para proteger la integridad contable del hogar:
-   El sistema rechaza la carga repetida de una misma imagen/comprobante
    ya procesado exitosamente dentro del mismo hogar (tanto por archivo
    idéntico como por número único de comprobante `Comprobante No.` / `CUS`)
    informando al usuario sin crear movimientos duplicados.
-   Si la carga de un comprobante falla por una condición temporal del
    servicio de análisis (por ejemplo, límite temporal de solicitudes), el
    usuario puede volver a subir el mismo archivo para completar su
    procesamiento sin recibir bloqueos falsos por duplicado; los archivos
    ilegibles o sin texto útil se informan honestamente con advertencia.
-   Al re-importar una exportación actualizada de WhatsApp o reanudar la
    escucha pasiva de un grupo familiar de Telegram tras un fallo temporal,
    los elementos ya procesados se omiten y los elementos incompletos se
    reprocesan de manera idempotente sin perder mensajes ni duplicar
    candidatos.
-   La carga de comprobantes admite únicamente archivos validados por firma
    binaria (`JPEG`, `JPG`, `PNG`, `WEBP` y `PDF`, máximo `10 MB`; chats
    WhatsApp `.txt` máximo `5 MB` y `500` mensajes por carga), siempre
    almacenados de forma privada por hogar con extensión canónica. Su vista
    previa en la bandeja de revisión aplica `sandbox` sobre documentos PDF,
    protege contra cruces entre movimientos seleccionados e incluye cierre
    por teclado (`Escape`) y atributos accesibles de diálogo.
-   La exportación oficial a CSV se descarga mediante solicitud autenticada
    y neutraliza automáticamente cualquier celda susceptible de inyección de
    fórmulas en hojas de cálculo (`=`, `+`, `-`, `@`).
