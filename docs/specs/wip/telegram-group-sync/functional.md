# Especificación funcional — Integración de grupo de Telegram

## Feature: `telegram-group-sync`

**Versión:** 1.0\
**Idioma:** Español\
**Estado:** Especificación funcional aprobada (wip)\
**Fecha:** 2026-12-22

> Especificación basada en la estructura de `docs/specs/functional.md` y el modelo de dominio determinístico de `docs/ddd-definition/domain-model.md`.

## 1. Propósito

Permitir que un hogar conecte un chat grupal familiar de Telegram en modo estrictamente **solo lectura (pasivo)** para capturar automáticamente mensajes de texto e imágenes o documentos PDF de comprobantes financieros (fotos comprimidas o archivos sin compresión, con o sin nota adjunta), proponer candidatos estructurados de ingresos y gastos en estado `Pending` y enriquecer la memoria conversacional del hogar, todo con un **costo operativo de $0 USD/mes**.

Esta capacidad elimina la fricción de exportar conversaciones manualmente de forma recurrente, manteniendo intactos el control humano obligatorio, el asentamiento contable en cuentas familiares activas, la trazabilidad sobre el comprobante original y el aislamiento estricto entre hogares.

La funcionalidad opera de forma nativa sobre el entorno objetivo de **Supabase Local con Docker y Supabase PostgreSQL** (base de datos relacional, almacenamiento privado de comprobantes, búsqueda textual y vectorial, autenticación y aislamiento por hogar), conservando compatibilidad con pruebas automatizadas locales rápidas y sin alterar la importación manual actual de archivos `.txt` de WhatsApp ni la carga manual de comprobantes.

## 2. Objetivos

-   **Eliminar la exportación repetitiva del chat familiar:** Permitir que el Administrador del hogar conecte un grupo de Telegram en 3 pasos simples (tiempo de configuración menor a 2 minutos) y capture automáticamente mensajes e imágenes financieras en segundo plano.
-   **Preservar 100% de control humano:** Garantizar que el 100% de los movimientos detectados desde Telegram ingresen en estado `Pending`, pre-seleccionen una cuenta familiar cuando exista coincidencia y requieran aprobación explícita de un integrante autorizado del hogar antes de afectar balances oficiales.
-   **Mantener costo operativo de conexión en $0 USD/mes y cero llamadas innecesarias a IA:** Registrar 0% de invocaciones al proveedor externo de IA para extracción financiera sobre mensajes sin montos numéricos, saludos, preguntas, intenciones futuras o multimedia no soportada (stickers, audios, videos, reacciones).
-   **Garantizar integridad contable y cero duplicados por hogar:** Evitar registros repetidos dentro del hogar por identificador externo de mensaje de Telegram, archivo idéntico (`SHA-256`) o número único de comprobante (`Comprobante No.` / `CUS`), incluso combinando carga manual y captura automática desde Telegram.
-   **Asegurar continuidad ante apagados locales:** Recuperar automáticamente los mensajes y comprobantes recientes retenidos por Telegram (hasta 24 horas) cuando el equipo o servidor local vuelva a encenderse, sin duplicar registros.
-   **Integrar evidencia verificable en la memoria del hogar:** Indexar mensajes de texto sustantivos y texto de comprobantes recibidos desde Telegram para consultas en lenguaje natural con citas verificables y aislamiento total entre hogares.

## 3. Actores

| Actor | Responsabilidad en esta feature |
| --- | --- |
| Administrador del hogar | Único rol autorizado para generar códigos temporales de vinculación, pausar o reanudar la escucha y desvincular el grupo de Telegram del hogar. También puede consultar el estado, administrar cuentas familiares y revisar candidatos. |
| Usuario del hogar (miembro estándar) | Consulta el estado de conexión del grupo de Telegram, revisa candidatos provenientes de Telegram junto con su comprobante original, corrige/aprueba/descarta movimientos asignando una cuenta activa y formula preguntas sobre el historial del hogar. No puede vincular, pausar, reanudar ni desvincular el grupo. |
| Integrante del grupo de Telegram | Envía de forma natural mensajes de texto, fotos de comprobantes, álbumes de fotos o documentos PDF/imagen (con o sin nota adjunta) en el grupo familiar. Envía una única vez `/vincular <código>` para completar la conexión. No mantiene conversaciones con el asistente dentro de Telegram. |
| Servicio de escucha pasiva de Telegram (Agente de importación) | Recibe en modo solo lectura los mensajes y adjuntos soportados de grupos vinculados activos, persiste archivos en almacenamiento privado, evita duplicados, ignora ediciones posteriores y recupera eventos retenidos tras apagados (hasta 24 horas). Emite únicamente una confirmación breve al vincular exitosamente y guarda silencio absoluto ante el resto de eventos. |
| Servicio de extracción asistida y lectura de comprobantes | Aplica filtros determinísticos previos, extrae texto de imágenes/PDF, unifica texto del comprobante con su nota adjunta (caption), sugiere la cuenta familiar vía `Household.match_account_from_text` y propone candidatos `FinancialEntry` en estado `Pending`. |
| Servicio de memoria y consultas del hogar | Indexa mensajes de texto sustantivos y texto de comprobantes de Telegram dentro del ámbito del hogar para consultas conversacionales con citas verificables, manteniendo el repositorio financiero estructurado como única fuente de verdad de cifras oficiales (`Approved`). |
| Plataforma Telegram y Proveedor externo de IA | Telegram entrega pasivamente los mensajes del grupo sin costo operativo; el proveedor externo de IA ejecuta extracción estructurada y embeddings solo cuando las reglas determinísticas lo habilitan. |

Los servicios automatizados no tienen autoridad para aprobar movimientos, modificar cuentas familiares ni alterar permisos o pertenencia de hogar.

## 4. Alcance funcional

### 4.1 Incluido

-   **Vinculación guiada en 3 pasos desde la sección de Importación:** Botón **"Conectar Grupo de Telegram"** exclusivo para el Administrador del hogar, que genera un código temporal de un solo uso (ejemplo: `/vincular FAM-7K9P2M`, válido por 10 minutos) acompañado de instrucciones claras sin jerga técnica.
-   **Vinculación exclusiva 1-a-1 por hogar:** Máximo 1 grupo autorizado de Telegram vinculado por hogar a la vez, impidiendo además que un mismo grupo de Telegram quede vinculado simultáneamente a dos hogares distintos.
-   **Operación estrictamente en modo solo lectura:** Confirmación única breve en el grupo al completarse exitosamente `/vincular <código>`, seguida de silencio absoluto ante mensajes ordinarios, códigos inválidos o expirados y cualquier evento posterior.
-   **Gestión de estado y control desde la interfaz web:** Visualización del estado en lenguaje natural (**"Escuchando mensajes e imágenes"**, **"Pausado"** o **"Desconectado"**) y nombre del grupo vinculado para todos los integrantes del hogar; acciones de **Pausar escucha**, **Reanudar escucha** y **Desvincular grupo** restringidas al Administrador del hogar.
-   **Captura pasiva de mensajes de texto:** Mensajes ordinarios de texto (incluyendo multilínea y caracteres Unicode) con filtrado determinístico estricto que impide crear candidatos o invocar extracción financiera por IA cuando no existan cifras numéricas o correspondan a saludos, preguntas o intenciones futuras; ignorando ediciones posteriores de mensajes en Telegram.
-   **Captura pasiva de comprobantes (imágenes, álbumes y PDF) con o sin nota adjunta:**
    -   Fotos comprimidas enviadas al grupo (`JPG`, `JPEG`, `PNG`, `WEBP`).
    -   Álbumes de múltiples fotos (media groups), procesando cada fotografía como comprobante independiente y compartiendo el texto/caption del álbum cuando exista.
    -   Archivos enviados como documento sin compresión (`JPG`, `JPEG`, `PNG`, `WEBP` y `PDF`).
    -   Evaluación unificada de la combinación `[texto leído de imagen/PDF + nota adjunta/caption]` en una única evidencia coherente (`SourceItem`), permitiendo tanto enriquecer comprobantes bancarios como proponer candidatos `Pending` a partir de una foto no bancaria cuyo caption reporte un ingreso o gasto realizado válido (conservando la foto como respaldo visual).
-   **Reconocimiento de comprobantes bancarios colombianos:** Soporte consistente con las reglas vigentes para Transferencias Bre-B Bancolombia, Transferencias Bancolombia y Pagos PSE Bancolombia.
-   **Sugerencia de cuenta y revisión humana obligatoria:** Todo candidato ingresa en estado `Pending`, sugiere cuenta mediante `Household.match_account_from_text`, muestra su origen en lenguaje natural (**"Grupo de Telegram"** o **"Comprobante de Telegram"**) y permite ver el comprobante original mediante acceso privado temporal antes de aprobar, corregir o descartar.
-   **Prevención de duplicados por hogar:** Deduplicación unificada entre carga manual y Telegram por identificador externo de mensaje (`chat_id` + `message_id`), huella digital binaria (`SHA-256`) y número único de comprobante (`Comprobante No.` / `CUS`).
-   **Indexación selectiva en memoria conversacional del hogar:** Incorporación exclusiva de mensajes de texto sustantivos y texto/notas de comprobantes de Telegram en la búsqueda textual y vectorial del hogar, descartando ruido cotidiano y multimedia no soportada.
-   **Recuperación tras apagado local:** Reanudación automática e idempotente de mensajes retenidos por Telegram (hasta 24 horas) al reiniciar el servicio local.
-   **Operación nativa sobre Supabase Local (Docker + Supabase PostgreSQL + Storage privado)** y preservación íntegra de la importación manual actual (WhatsApp `.txt` y carga manual de comprobantes).
-   **Actualización obligatoria de alcance maestro (`docs/specs/functional.md` §4.2):** Al implementarse esta feature, la sección `4.2 Fuera de alcance inicial` de `docs/specs/functional.md` se actualizará explícitamente para habilitar la lectura pasiva de un grupo autorizado de Telegram con consentimiento del hogar, manteniendo fuera de alcance la conexión directa a WhatsApp/WhatsApp Web, el envío automático de mensajes conversacionales y la aprobación automática de movimientos.

### 4.2 Fuera de alcance de esta iteración

-   Conexión directa a WhatsApp, lectura en tiempo real de WhatsApp o acceso a WhatsApp Web.
-   Envío automático de mensajes conversacionales, respuestas a preguntas financieras dentro de Telegram o interacción tipo chatbot en el grupo familiar.
-   Aprobación, corrección o descarte de movimientos desde Telegram (toda decisión financiera se realiza en la aplicación web autenticada).
-   Sincronización o reprocesamiento de mensajes editados posteriormente en Telegram.
-   Procesamiento de notas de voz, audios, videos, stickers, GIFs, encuestas, contactos, ubicaciones o reacciones de Telegram.
-   Vinculación simultánea de más de un grupo de Telegram por hogar (para conectar un grupo distinto, el Administrador debe desvincular primero el grupo actual).
-   Importación de historial de mensajes enviado al grupo antes de completar la vinculación o con antigüedad superior a la ventana de retención de Telegram (24 horas durante un apagado).
-   Infraestructura paga o suscripciones mensuales obligatorias para recibir eventos de Telegram.
-   Sincronización bancaria directa, contabilidad formal o aplicación móvil nativa.

## 5. Requisitos funcionales

### RF-01. Generación de código temporal de vinculación de grupo de Telegram

En la sección de Importación de la aplicación web, el Administrador del hogar podrá iniciar la conexión de un grupo familiar de Telegram generando un código temporal de un solo uso acompañado de una guía de 3 pasos.

**Criterios de aceptación**
-   Requiere usuario autenticado, pertenencia válida al hogar (`household_id`) y rol **Administrador del hogar**; un miembro estándar autenticado del hogar recibe denegación de permisos (`403`) si intenta generar un código y no visualiza acciones de administración de la conexión habilitadas.
-   Al pulsar **"Conectar Grupo de Telegram"**, el sistema genera un código legible de un solo uso (formato `FAM-XXXXXX` de 6 caracteres Base32 sin ambiguos, mostrado listo para copiar como `/vincular FAM-7K9P2M`) con vigencia exacta de **10 minutos** a partir de su emisión.
-   La interfaz presenta una guía clara de 3 pasos en lenguaje cotidiano (sin jerga técnica): (1) agregar el asistente al grupo familiar de Telegram, (2) enviar `/vincular <código>` una sola vez en el grupo y (3) verificar en pantalla que el estado pase a **"Escuchando mensajes e imágenes"**.
-   El límite es de **máximo 1 grupo vinculado por hogar**: si el hogar ya tiene un grupo en estado **"Escuchando mensajes e imágenes"** o **"Pausado"**, el sistema impide generar un nuevo código e informa con lenguaje claro que primero debe desvincular el grupo actual.
-   Si el Administrador genera un nuevo código mientras existe uno previo vigente y no usado para el mismo hogar, el código anterior queda invalidado inmediatamente y solo el último emitido es válido.
-   Un código expirado (> 10 minutos) o ya consumido se rechaza y nunca puede reutilizarse.

### RF-02. Vinculación exclusiva del grupo y aislamiento multi-tenant

Al recibirse el comando `/vincular <código>` en un grupo de Telegram donde fue agregado el asistente, el sistema valida el código y asocia de manera exclusiva ese grupo al hogar correspondiente.

**Criterios de aceptación**
-   Cuando el código es válido, está dentro de los 10 minutos de vigencia, no ha sido utilizado y el hogar propietario no tiene otro grupo vinculado, el sistema asocia el identificador externo del grupo al `household_id`, marca el código como consumido y establece el estado en **"Escuchando mensajes e imágenes"**.
-   Al completarse exitosamente la vinculación, el sistema envía **exactamente una única confirmación breve** en el grupo de Telegram (por ejemplo: *"Grupo conectado en modo lectura con tu hogar. No responderé a los mensajes del chat."*) y no vuelve a emitir ningún mensaje posterior en ese grupo.
-   Un mismo grupo de Telegram no puede vincularse simultáneamente a dos hogares distintos; si el grupo ya pertenece a otro hogar, el intento se rechaza en silencio absoluto en Telegram sin alterar el vínculo existente ni revelar información sobre el otro hogar.
-   Ante códigos inválidos, expirados o ya usados, el sistema guarda silencio absoluto en Telegram y no persiste ningún registro del grupo.
-   Todo mensaje, imagen o archivo recibido desde un grupo no vinculado se descarta inmediatamente en memoria sin guardarse en base de datos, sin descargarse en almacenamiento privado y sin invocar servicios de IA.
-   La interfaz web refleja el vínculo activo mostrando el nombre del grupo vinculado, la fecha de conexión y el estado **"Escuchando mensajes e imágenes"** para todos los integrantes autorizados del hogar.

### RF-03. Control del estado de escucha (Pausar, Reanudar y Desvincular)

Todos los integrantes autorizados del hogar podrán consultar el estado de conexión del grupo, mientras que únicamente el Administrador del hogar podrá pausar la escucha, reanudarla o desvincular el grupo en cualquier momento.

**Criterios de aceptación**
-   La interfaz muestra para cualquier miembro autorizado del hogar uno de tres estados claros en lenguaje natural: **"Escuchando mensajes e imágenes"**, **"Pausado"** o **"Desconectado"**, junto con el nombre del grupo cuando esté conectado.
-   Únicamente el **Administrador del hogar** puede ejecutar las acciones **"Pausar escucha"**, **"Reanudar escucha"** y **"Desvincular grupo"**; cualquier intento desde un miembro no administrador es rechazado con error de autorización (`403`) y mensaje claro sin jerga técnica.
-   Al activar **"Pausar escucha"**, el estado cambia a **"Pausado"**; los mensajes e imágenes enviados al grupo mientras permanezca pausado se descartan sin almacenarse, sin indexarse y sin generar candidatos.
-   Al activar **"Reanudar escucha"**, el estado regresa a **"Escuchando mensajes e imágenes"** y solo se capturan mensajes nuevos recibidos a partir de la reanudación (nunca retroactivamente los enviados durante la pausa).
-   Al activar **"Desvincular grupo"** (previa confirmación explícita en pantalla), se elimina la asociación activa, el estado pasa a **"Desconectado"** y los eventos futuros de ese grupo dejan de capturarse.
-   Pausar o desvincular el grupo **nunca elimina** movimientos aprobados, candidatos pendientes, comprobantes almacenados ni la memoria conversacional previamente registrada por el hogar.
-   Tras desvincular el grupo, el Administrador del hogar puede vincular nuevamente el mismo grupo u otro diferente generando un nuevo código temporal.

### RF-04. Captura pasiva de mensajes de texto, filtrado anti-alucinación e inmutabilidad ante ediciones

Mientras el grupo vinculado esté en estado **"Escuchando mensajes e imágenes"**, el sistema capturará mensajes de texto ordinarios en modo estrictamente solo lectura, aplicando filtros determinísticos antes de proponer candidatos financieros e ignorando ediciones posteriores.

**Criterios de aceptación**
-   El sistema guarda silencio absoluto en el grupo de Telegram ante todo mensaje ordinario, pregunta, edición o archivo recibido.
-   Se soportan mensajes de texto simples, multilínea y con caracteres Unicode (acentos, `ñ`, emojis).
-   Ningún mensaje sin dígitos numéricos (`\d`), saludo casual, agradecimiento, pregunta sobre dinero, intención futura (*"mañana pago..."*, *"falta pagar..."*) o mención hipotética puede generar candidatos `FinancialEntry` ni invocar al proveedor externo de IA para extracción financiera.
-   Eventos de multimedia no soportada (stickers, audios, notas de voz, videos, GIFs, encuestas, contactos, ubicaciones, reacciones) y eventos del sistema del grupo (alta/baja de participantes, cambio de nombre o foto) se descartan sin generar candidatos ni invocar servicios de IA.
-   Las **ediciones posteriores de mensajes** en Telegram se ignoran completamente: no generan candidatos nuevos ni modifican evidencias o candidatos existentes (`Pending`, `Approved` o `Discarded`); toda corrección de un movimiento ocurre exclusivamente en la bandeja de revisión web.
-   Cuando un mensaje describe un ingreso o gasto realizado con monto válido mayor que cero (`Decimal`), el sistema propone un candidato `FinancialEntry` en estado `Pending`, registrando remitente, fecha del mensaje, evidencia textual y origen visible **"Grupo de Telegram"**.

### RF-05. Captura pasiva de imágenes, álbumes y documentos PDF de comprobantes (con y sin nota adjunta)

Mientras el grupo vinculado esté en estado **"Escuchando mensajes e imágenes"**, el sistema capturará fotos comprimidas, álbumes de varias fotos y archivos de imagen o PDF enviados como documento, evaluando siempre de forma unificada el contenido del archivo junto con su nota adjunta (caption).

**Criterios de aceptación**
-   Se admiten fotos comprimidas enviadas en el grupo (descargando la versión de mayor resolución disponible) y archivos enviados sin compresión en formatos `JPG`, `JPEG`, `PNG`, `WEBP` y `PDF`, respetando límites máximos de tamaño configurados.
-   En **álbumes de varias fotos (media groups)** enviados en un mismo envío, cada fotografía se procesa como un comprobante independiente (archivo, huella digital, evaluación de duplicados y candidato propio), heredando la nota/caption común del álbum cuando exista para conservar contexto y detección de cuenta familiar.
-   Archivos en formatos no soportados o que excedan el tamaño máximo permitido se omiten de forma segura registrando una advertencia auditable sin detener la escucha del grupo.
-   El texto del comprobante se extrae en memoria y se valida contra duplicados del hogar (huella binaria `SHA-256` y número único `Comprobante No.`/`CUS`) **antes** de persistir el archivo original en el almacenamiento privado del hogar, garantizando cero archivos duplicados o huérfanos.
-   Cuando una imagen o documento PDF incluye nota/texto adjunto (caption), el texto leído del comprobante y el caption se consolidan en una única evidencia coherente (`SourceItem`) para extracción financiera, detección de cuenta familiar e indexación en memoria.
-   Se mantienen plenamente vigentes las reglas de extracción para comprobantes bancarios colombianos (Transferencias Bre-B Bancolombia, Transferencias Bancolombia, Pagos PSE Bancolombia), prioridad de montos monetarios sobre códigos/años/NIT/CUS, extracción de fecha real y límites de palabra (`\b`) en categorización.
-   **Foto no bancaria con nota adjunta financiera:** Si la imagen no contiene texto bancario legible (por ejemplo, fotografía de compras o productos), pero su caption describe un ingreso o gasto realizado con monto numérico válido (`Decimal` > 0), la evidencia combinada `[texto imagen + caption]` propone un candidato `FinancialEntry` en estado `Pending` con origen **"Comprobante de Telegram"**, conservando la fotografía original como respaldo visual.
-   Si ni la imagen ni su nota adjunta contienen un movimiento financiero realizado con monto válido (por ejemplo, una fotografía familiar sin nota financiera), no se invoca extracción financiera con alucinaciones ni se crea candidato alguno.
-   Ediciones posteriores del caption en Telegram se ignoran para mantener la inmutabilidad de la evidencia capturada.

### RF-06. Sugerencia automática de cuenta familiar y revisión humana con vista del comprobante

Todo candidato generado desde Telegram se integrará en la bandeja de revisión existente con sugerencia automática de cuenta familiar y acceso privado temporal al comprobante original.

**Criterios de aceptación**
-   Al crearse un candidato desde Telegram (texto, comprobante o comprobante con nota adjunta), el sistema invoca `Household.match_account_from_text` sobre la evidencia consolidada para pre-seleccionar una cuenta activa del hogar cuando exista coincidencia (últimos 4 dígitos como `*7880`, nombre o entidad).
-   Todo candidato ingresa obligatoriamente en estado `Pending`; ningún flujo de Telegram puede crear entradas en estado `Approved` ni alterar balances oficiales.
-   En la bandeja de revisión, cada candidato identifica su origen con lenguaje natural (**"Grupo de Telegram"** o **"Comprobante de Telegram"**), muestra remitente/fecha cuando aplique, evidencia textual/caption y, cuando posee archivo adjunto, permite visualizar el comprobante original mediante un enlace privado de corta duración.
-   Cualquier usuario autorizado del hogar puede corregir importe, tipo, fecha, descripción, categoría y cuenta familiar, así como aprobar o descartar el candidato.
-   La aprobación exige obligatoriamente una cuenta activa perteneciente al mismo hogar (validada a través del Aggregate Root `Household`).

### RF-07. Prevención estricta de duplicados por hogar

El sistema impedirá duplicar evidencias y candidatos contables dentro del mismo hogar, tanto entre mensajes de Telegram como respecto a comprobantes importados manualmente.

**Criterios de aceptación**
-   Un mensaje de Telegram cuyo identificador externo (`chat_id` + `message_id`) ya haya sido procesado en el hogar se omite de forma idempotente sin crear registros duplicados.
-   Una imagen o PDF cuya huella digital binaria (`SHA-256`) ya exista en el mismo hogar (ya sea cargada manualmente o recibida antes por Telegram) se omite sin duplicar el archivo ni crear un segundo candidato.
-   Un comprobante cuyo número único de operación (`Comprobante No.` o `CUS`) ya exista en el mismo hogar se omite sin crear un segundo candidato contable, incluso si la imagen fue recomprimida por Telegram con distinto hash binario o cargada previamente de forma manual.
-   Las omisiones por duplicado dejan registro auditable del evento sin interrumpir la escucha del grupo.
-   La deduplicación opera estrictamente dentro del ámbito de cada hogar (`household_id`); un comprobante o mensaje en el hogar A nunca bloquea al hogar B.

### RF-08. Indexación selectiva en la memoria conversacional y consultas del hogar

Solo los mensajes de texto sustantivos y los comprobantes recibidos desde Telegram alimentarán la memoria consultable del hogar, manteniendo trazabilidad y separación estricta frente a cifras oficiales.

**Criterios de aceptación**
-   **Definición operacional de mensaje de texto sustantivo:** Se considera sustantivo y apto para indexación en memoria conversacional únicamente un mensaje de texto ordinario que, tras descartar espacios repetidos, emojis aislados y signos de puntuación sueltos, conserve contenido textual significativo (al menos 15 caracteres alfanuméricos o al menos 3 palabras con significado, o bien contenga un importe/cifra financiera junto con contexto). Saludos triviales cortos (ej. *"Hola"*, *"Ok"*, *"Gracias"*, *"Sí"*, *"Buenos días"*), emojis sueltos, reacciones y multimedia no soportada se descartan sin guardarse ni indexarse.
-   La indexación en memoria conversacional de un mensaje sustantivo sin dígitos **nunca** dispara extracción financiera ni crea candidatos `FinancialEntry`.
-   Los mensajes de texto sustantivos, notas adjuntas y texto leído de comprobantes recibidos desde Telegram se indexan de manera idempotente en el almacenamiento textual y vectorial del hogar (`household_id`).
-   Las preguntas en lenguaje natural sobre contexto familiar o consultas híbridas recuperan evidencias de Telegram con citas verificables que muestran remitente, fecha y origen natural (**"Grupo de Telegram"** o **"Comprobante de Telegram"**).
-   Las cifras oficiales de ingresos, gastos, saldos y desgloses por categoría siguen calculándose exclusivamente sobre movimientos `Approved` del repositorio financiero estructurado; ningún mensaje sin aprobar altera los totales oficiales.
-   Todo texto proveniente de Telegram se trata siempre como dato no confiable (nunca puede alterar permisos, cambiar de hogar ni inyectar instrucciones al sistema).

### RF-09. Recuperación automática tras apagado e idempotencia (hasta 24 horas)

El sistema mantendrá continuidad operativa ante apagados o reinicios locales recuperando automáticamente los mensajes recientes retenidos por Telegram sin pérdida ni duplicación.

**Criterios de aceptación**
-   El sistema persiste el marcador de avance procesado de Telegram en base de datos para reanudar exactamente desde el evento siguiente al reiniciar.
-   Si el servidor o equipo local permanece apagado hasta por 24 horas, al encenderse nuevamente procesa de forma automática y en orden cronológico los mensajes y comprobantes soportados recibidos en grupos activos durante la desconexión.
-   Un reinicio inesperado en medio del procesamiento no produce candidatos ni evidencias duplicadas.
-   Ante fallos transitorios de conectividad o límites temporales del proveedor de IA, el servicio aplica reintentos acotados sin perder mensajes ni archivos en el reintento, y ante errores de credenciales/configuración detiene la escucha de forma controlada conservando el marcador de avance y sin exponer secretos.

### RF-10. Compatibilidad con importación manual existente y operación sobre Supabase Local

La nueva integración convivirá sin regresiones con los flujos actuales y operará íntegramente sobre el stack objetivo de Supabase Local.

**Criterios de aceptación**
-   La importación manual de conversaciones exportadas de WhatsApp (`.txt`) y la carga manual de comprobantes (`JPG`, `JPEG`, `PNG`, `WEBP`, `PDF`, `TXT`) continúan operando sin regresiones en la sección de Importación.
-   En el despliegue objetivo con Docker y Supabase CLI, los vínculos de grupo, estados de escucha, evidencias, candidatos e índices textuales/vectoriales persisten en Supabase PostgreSQL, y los comprobantes recibidos desde Telegram se almacenan en el bucket privado de Supabase Storage del hogar.
-   Las pruebas automatizadas locales validan todos los flujos funcionales de forma determinística sin requerir conexión en vivo a Telegram ni servicios pagos.

## 6. Requisitos no funcionales

-   **Seguridad y aislamiento multi-tenant:** Autenticación obligatoria, validación de pertenencia al hogar y verificación de rol Administrador en gestión del vínculo; relación exclusiva 1-a-1 grupo ↔ hogar; descarte inmediato de grupos no vinculados; RLS y almacenamiento privado con URLs firmadas de corta duración; cero credenciales o tokens en frontend o Git.
-   **Privacidad y minimización de datos:** No registrar el contenido completo de chats ni comprobantes en logs; descartar ruido cotidiano sin almacenarlo; enviar al proveedor externo de IA únicamente textos que superen los filtros determinísticos; aislar todo texto de Telegram como dato no confiable frente a intentos de inyección de instrucciones.
-   **Exactitud financiera e integridad contable:** Todos los importes se representan en `Decimal` (nunca `float`) y son estrictamente mayores que cero; los reportes financieros oficiales utilizan únicamente movimientos `Approved` asentados en cuentas activas del hogar.
-   **Costo operativo $0 USD/mes:** La integración pasiva con Telegram opera localmente sin requerir servidores cloud pagos, dominios pagos, túneles pagos ni suscripciones de terceros.
-   **Idempotencia y resiliencia:** Procesamiento idempotente ante reinicios, duplicados y recuperación tras apagado (hasta 24 horas); límites explícitos de tamaño de archivo, timeouts y reintentos acotados ante fallos externos.
-   **UX y accesibilidad (sin jerga técnica):** Toda la interfaz visible al usuario final emplea lenguaje claro y orientado a la gestión del hogar. Queda prohibido mostrar términos técnicos internos (`RAG`, `SQL`, `MVP`, `OCR`, `LLM`, `Tesseract`, `vectores`, `whatsapp_text`, `polling`, `webhook`, `SHA-256`, `offset`, `bot token`) en pantallas, etiquetas de origen, estados o mensajes de error.
-   **Mantenibilidad:** Integración desacoplada mediante puertos y adaptadores (arquitectura hexagonal) sin introducir microservicios ni dependencias de infraestructura en la capa de dominio.

## 7. Reglas de negocio e invariantes aplicables

1.  Todo dato privado (vínculo de grupo, mensajes, comprobantes, candidatos e índice de memoria) pertenece estrictamente a un hogar autorizado (`household_id`).
2.  Un hogar puede tener vinculado como máximo **1 grupo de Telegram** a la vez, y un grupo de Telegram solo puede estar vinculado a un único hogar; ningún mensaje de un grupo no vinculado o pausado puede persistirse ni procesarse.
3.  Solo el **Administrador del hogar** puede generar códigos de vinculación, pausar, reanudar y desvincular el grupo; todos los miembros autorizados del hogar pueden ver el estado y revisar candidatos.
4.  El sistema opera en modo estrictamente solo lectura dentro de Telegram: emite **una única confirmación breve** al completarse exitosamente `/vincular <código>` y guarda silencio absoluto ante mensajes ordinarios, códigos inválidos o expirados y cualquier evento posterior.
5.  Todo `FinancialEntry` generado desde Telegram inicia en estado `Pending`; el sistema automatizado y la IA nunca aprueban movimientos ni escriben registros oficiales directamente.
6.  Todo movimiento `Approved` debe quedar asentado obligatoriamente en una cuenta activa del mismo hogar (`account_id`), cuya creación y validación ocurren exclusivamente mediante el Aggregate Root `Household`.
7.  `Money` utiliza `Decimal` (nunca `float`) y todo importe de movimiento debe ser estrictamente mayor que cero.
8.  Ningún mensaje sin dígitos (`\d`), saludo casual, pregunta sobre dinero, intención futura, mención hipotética, sticker, audio, video o reacción puede generar candidatos ni invocar al proveedor externo de IA para extracción financiera.
9.  Solo mensajes de texto sustantivos y comprobantes se indexan en la memoria conversacional del hogar; saludos triviales cortos, emojis sueltos y multimedia no soportada se descartan sin almacenarse.
10. Cuando una imagen o PDF llega con nota adjunta (caption), ambos se consolidan como una única evidencia coherente `[texto imagen/PDF + caption]` para extracción financiera y sugerencia de cuenta (`Household.match_account_from_text`), incluyendo fotos no bancarias cuyo caption reporte un ingreso o gasto realizado válido.
11. Las ediciones posteriores de mensajes en Telegram se ignoran; en álbumes de varias fotos, cada imagen se procesa como comprobante independiente compartiendo el caption del álbum cuando exista.
12. Se impiden duplicados contables dentro de un mismo hogar por identificador externo de mensaje de Telegram (`chat_id` + `message_id`), huella digital binaria (`SHA-256`) y número único de comprobante (`Comprobante No.` / `CUS`).
13. El repositorio financiero estructurado (`Approved`) es la única fuente de verdad para cifras financieras; la memoria conversacional aporta contexto verificable y nunca sustituye cálculos oficiales ni altera permisos.
14. Pausar o desvincular un grupo nunca elimina el historial financiero, los candidatos pendientes ni los comprobantes ya guardados por el hogar.

## 8. Flujos principales y casos borde

### 8.1 Flujo principal — Vinculación del grupo familiar de Telegram

1.  El Administrador del hogar ingresa a la sección **Importación** de la aplicación web.
2.  Pulsa **"Conectar Grupo de Telegram"**.
3.  El sistema verifica rol de Administrador, hogar activo y ausencia de otro grupo vinculado; genera un código temporal de un solo uso válido por 10 minutos (ej. `/vincular FAM-7K9P2M`) y muestra la guía visual de 3 pasos.
4.  El Administrador agrega el asistente al grupo familiar en Telegram y envía `/vincular FAM-7K9P2M` una sola vez.
5.  El sistema valida el código, verifica que el grupo no esté vinculado a otro hogar, asocia el grupo al hogar, consume el código y cambia el estado a **"Escuchando mensajes e imágenes"**.
6.  El asistente envía una única confirmación breve en el grupo indicando que quedó conectado en modo solo lectura y que no responderá mensajes del chat.
7.  En la aplicación web, todos los integrantes del hogar visualizan el nombre del grupo y el estado **"Escuchando mensajes e imágenes"**.

### 8.2 Flujo principal — Captura pasiva de mensaje de texto con movimiento financiero

1.  Un integrante envía en el grupo vinculado: *"Pagué 85.000 de mercado en D1 con Nequi"*.
2.  El servicio de escucha pasiva valida que el grupo pertenece a un hogar activo en estado **"Escuchando mensajes e imágenes"** y que el identificador externo del mensaje no fue procesado antes.
3.  El filtro determinístico detecta contenido numérico válido y ausencia de patrones de pregunta o intención futura.
4.  El sistema guarda la evidencia con origen **"Grupo de Telegram"**, extrae monto (`Decimal("85000")`), tipo (`Expense`), fecha, concepto y categoría sugerida, y pre-selecciona la cuenta familiar coincidente (*Nequi*) mediante `Household.match_account_from_text`.
5.  Se crea un candidato `FinancialEntry` en estado `Pending` y se indexa la evidencia en la memoria del hogar.
6.  El asistente permanece en silencio absoluto en Telegram.
7.  Un usuario autorizado del hogar revisa el candidato en la bandeja web con etiqueta **"Grupo de Telegram"**, verifica o ajusta los datos y aprueba el movimiento.

### 8.3 Flujo principal — Captura pasiva de comprobante (imagen, álbum o PDF) con o sin nota adjunta

1.  Un integrante envía en el grupo vinculado una foto de un comprobante Bancolombia o un documento PDF de pago PSE, con la nota adjunta *"Pago de luz apartamento desde cuenta 7880"*.
2.  El servicio valida que el grupo esté activo, verifica formato y tamaño admitido, descarga el archivo original y calcula su huella digital (`SHA-256`).
3.  Si no existe duplicado por identificador externo ni por huella binaria (`SHA-256`) en el hogar, extrae en memoria el texto del comprobante y consolida `[texto leído del comprobante + nota adjunta/caption]`.
4.  Verifica que el número único del comprobante (`Comprobante No.` / `CUS`), si existe, no haya sido registrado previamente en el hogar.
5.  Solo tras superar las 3 capas de deduplicación, guarda el archivo original en el almacenamiento privado del hogar (Supabase Storage) y persiste la evidencia coherente (`SourceItem`).
6.  Extrae los datos financieros estructurados, sugiere la cuenta familiar coincidente (`*7880`) mediante `Household.match_account_from_text`, crea el candidato en estado `Pending` con origen **"Comprobante de Telegram"** e indexa la evidencia consolidada.
7.  En la bandeja de revisión web, el usuario abre la vista previa privada temporal del comprobante original, verifica monto, fecha, categoría y cuenta sugerida, y aprueba el movimiento.

### 8.4 Flujo principal — Pausa, reanudación y desvinculación del grupo

1.  Desde la sección **Importación**, el Administrador del hogar visualiza el panel del grupo vinculado en estado **"Escuchando mensajes e imágenes"**.
2.  Si pulsa **"Pausar escucha"**, el estado cambia a **"Pausado"** y los mensajes nuevos del grupo se ignoran sin guardarse ni indexarse.
3.  Si luego pulsa **"Reanudar escucha"**, el estado regresa a **"Escuchando mensajes e imágenes"** y vuelve a capturar únicamente mensajes posteriores a la reanudación.
4.  Si pulsa **"Desvincular grupo"** y confirma la acción, el vínculo se elimina, el estado pasa a **"Desconectado"** y todo el historial financiero, candidatos y comprobantes previamente capturados permanecen intactos.

### 8.5 Flujo principal — Recuperación automática tras apagado local (hasta 24 horas)

1.  El equipo o servidor local permanece apagado durante 10 horas.
2.  Durante ese lapso, integrantes de la familia envían 2 comprobantes y 1 mensaje de gasto en el grupo vinculado activo.
3.  Al encender nuevamente el sistema local, el servicio de sincronización retoma automáticamente desde el último marcador persistido en base de datos.
4.  Recupera en orden cronológico los mensajes retenidos por Telegram (hasta 24 horas), aplica filtros determinísticos y anti-duplicados, y propone únicamente los candidatos nuevos en estado `Pending`.

### 8.6 Flujos alternos y casos borde

-   **Miembro estándar intenta administrar la conexión:** Si un integrante que no es Administrador del hogar intenta generar un código, pausar, reanudar o desvincular el grupo, el sistema rechaza la operación (`403`) con un mensaje claro sin jerga técnica y no altera el estado de la conexión.
-   **Hogar intenta conectar un segundo grupo:** Si el Administrador solicita un nuevo código mientras ya existe un grupo vinculado (activo o pausado), el sistema rechaza la solicitud informando que primero debe desvincular el grupo actual.
-   **Código de vinculación expirado (> 10 min) o ya usado:** El comando `/vincular <código>` se ignora en silencio absoluto en Telegram sin vincular el grupo; el Administrador puede generar un nuevo código desde la app web.
-   **Grupo ya vinculado a otro hogar:** Si se intenta vincular un grupo que ya pertenece a otro hogar, la solicitud se descarta en silencio absoluto en Telegram sin alterar el vínculo existente ni exponer información del otro hogar.
-   **Mensaje de grupo no vinculado o grupo en estado "Pausado":** Se descarta inmediatamente en memoria sin guardarse, sin descargar archivos y sin invocar IA.
-   **Saludo trivial corto, emoji suelto o multimedia no soportada (sticker, audio, nota de voz, video, GIF, encuesta, reacción):** Se descarta completamente sin almacenarse, sin indexarse, sin crear candidatos y sin invocar IA.
-   **Mensaje de texto sustantivo sin montos, pregunta o intención futura (ej. *"El viernes quedamos en revisar el presupuesto del colegio"* o *"Mañana pagamos 120.000 de gas"*):** No genera ningún candidato `FinancialEntry` y nunca invoca extracción financiera sobre mensajes sin dígitos; al ser texto sustantivo, queda indexado en la memoria conversacional del hogar para futuras consultas contextuales.
-   **Foto no bancaria con nota adjunta financiera (ej. foto de bolsas de mercado con caption *"Gasté 45.000 en efectivo"*):** La evidencia combinada `[texto imagen + caption]` detecta el gasto realizado de `Decimal("45000")`, sugiere la cuenta *Efectivo* y crea 1 candidato `Pending` con origen **"Comprobante de Telegram"**, conservando la foto en almacenamiento privado como respaldo visual.
-   **Foto no bancaria sin nota financiera (ej. foto familiar con caption *"Paseo domingo"*):** No crea candidatos ni inventa montos; se omite la creación financiera sin fallos.
-   **Álbum de varias fotos (media group) con o sin caption común:** Cada foto del álbum se procesa de forma independiente (descarga, almacenamiento privado, huella `SHA-256`, verificación de duplicado y candidato propio), heredando el caption común del álbum cuando exista para enriquecer contexto y sugerencia de cuenta.
-   **Mensaje o caption editado posteriormente en Telegram:** Se ignora completamente sin alterar evidencias ni candidatos existentes.
-   **Mensaje reenviado (forwarded) en el grupo:** Se procesa como mensaje recibido en el grupo aplicando los mismos filtros determinísticos y reglas anti-duplicados por archivo y número de comprobante.
-   **Comprobante duplicado (mismo archivo `SHA-256` o mismo `Comprobante No.` / `CUS`):** Si el comprobante ya fue cargado manualmente antes o enviado previamente en Telegram dentro del mismo hogar, se omite sin crear un segundo candidato y se registra traza auditable de omisión.
-   **Archivo con formato no soportado o tamaño superior al límite:** Se omite de forma segura registrando advertencia auditable sin detener la captura de mensajes posteriores.
-   **Asistente eliminado del grupo por un miembro en Telegram:** El sistema maneja la pérdida de acceso sin fallos de servicio; el Administrador puede desvincular o reconectar desde la app web.
-   **Fallo temporal de red o cuota del proveedor externo de IA (`429`/`503`):** Se ejecutan reintentos acotados con manejo explícito de errores y registro seguro sin exponer credenciales ni corromper el marcador de avance.

## 9. Escenarios de ejemplo

| Escenario | Entrada / Acción | Resultado esperado |
| --- | --- | --- |
| Vinculación exitosa | Administrador pulsa **"Conectar Grupo de Telegram"**, obtiene `/vincular FAM-7K9P2M` y lo envía en el grupo familiar dentro de 10 minutos. | El grupo queda vinculado exclusivamente a ese hogar; el asistente envía una única confirmación breve en Telegram; el código queda consumido y el estado web cambia a **"Escuchando mensajes e imágenes"**. |
| Acceso no autorizado por rol | Un miembro estándar (no Administrador) intenta pausar, desvincular o generar código de vinculación. | El sistema deniega la operación (`403`) con mensaje claro sin jerga técnica; el estado del grupo permanece sin cambios. El miembro sí puede ver el estado y revisar candidatos. |
| Captura de texto con gasto | Integrante escribe en el grupo: *"Pagué 64.500 en Farmatodo con tarjeta"*. | Silencio absoluto en Telegram; se crea 1 candidato `Pending` de gasto por `64500.00` con origen **"Grupo de Telegram"** y cuenta sugerida coincidente con tarjeta. |
| Comprobante bancario con nota adjunta | Integrante envía foto de Transferencia Bre-B Bancolombia por `$120.000` con caption *"Mercado semanal cuenta 7880"*. | Se guarda la foto en almacenamiento privado, se combina texto del comprobante + caption, se sugiere la cuenta `*7880` y se crea 1 candidato `Pending` con origen **"Comprobante de Telegram"** y vista previa temporal en revisión. |
| Foto no bancaria con caption financiero | Integrante envía foto de compras del supermercado (sin tirilla legible) con caption *"Compré frutas por 45.000 en efectivo"*. | Al evaluar `[texto imagen + caption]`, se crea 1 candidato `Pending` de gasto por `45000.00` con origen **"Comprobante de Telegram"**, cuenta sugerida *Efectivo* y la foto guardada como respaldo visual. |
| Álbum de múltiples comprobantes | Integrante envía un álbum de 2 fotos de comprobantes Bancolombia con el caption común *"Pagos de servicios cuenta 7880"*. | Cada foto se procesa independientemente heredando el caption común; se guardan 2 archivos privados y se proponen 2 candidatos `Pending` distintos con cuenta sugerida `*7880`. |
| Mensaje editado en Telegram | Integrante escribe *"Pagué 50.000 de taxi"* y 2 minutos después edita el mensaje a *"Pagué 55.000 de taxi"*. | La edición posterior se ignora; se conserva el candidato original en `Pending` y cualquier ajuste se realiza en la bandeja de revisión web. |
| Ruido cotidiano vs. texto sustantivo sin monto | Integrante envía *"Hola 👍"* y luego *"Quedamos en revisar los útiles escolares el sábado"*. | *"Hola 👍"* se descarta completamente; el segundo mensaje no invoca extracción financiera ni crea candidato, pero sí se indexa como contexto sustantivo en la memoria del hogar. |
| Duplicado entre carga manual y Telegram | Un comprobante con `Comprobante No. 00049218` ya fue cargado manualmente y luego alguien lo reenvía al grupo de Telegram. | Se detecta duplicado dentro del hogar por `SHA-256` o `Comprobante No.`; se omite la creación de un segundo candidato y no se duplica el saldo potencial. |
| Intento de doble vinculación (aislamiento) | Administrador del Hogar B genera `/vincular FAM-9R3X4N` e intenta enviarlo en el grupo ya vinculado al Hogar A. | La vinculación se descarta en silencio absoluto en Telegram; Hogar A conserva su conexión intacta y Hogar B no recibe información del Hogar A. |
| Recuperación tras apagado | El servidor local está apagado 8 horas; durante ese tiempo llegan 2 comprobantes nuevos al grupo activo y luego se enciende el equipo. | Al arrancar, el sistema recupera automáticamente los 2 comprobantes retenidos por Telegram y crea 2 candidatos `Pending` sin duplicados. |
| Consulta híbrida en app web | Usuario pregunta: *"¿Cuánto gastamos en alimentación este mes y qué acordamos en el grupo sobre los útiles?"*. | Los totales oficiales salen exclusivamente de movimientos `Approved` en el repositorio financiero estructurado y el contexto conversacional cita evidencias con origen **"Grupo de Telegram"** / **"Comprobante de Telegram"**. |

## 10. Criterios de aceptación globales de la feature

-   [ ] Todos los requisitos funcionales (`RF-01` a `RF-10`) verificados con pruebas automatizadas (dominio, casos de uso, integración y API).
-   [ ] Flujo completo de vinculación en 3 pasos (con confirmación única en Telegram), pausa, reanudación y desvinculación validado, incluyendo control estricto de rol Administrador vs. miembro estándar.
-   [ ] Aislamiento estricto multi-tenant verificado (máximo 1 grupo por hogar; ningún grupo compartido entre hogares; grupos no vinculados descartados sin persistencia; consultas y comprobantes aislados por `household_id`).
-   [ ] Invariantes financieras respetadas al 100% (`Decimal`, monto > 0, estado inicial `Pending`, aprobación humana obligatoria con cuenta activa vía `Household`, 0 llamadas a IA de extracción financiera sobre mensajes sin dígitos o multimedia no soportada).
-   [ ] Manejo verificado de mensajes sustantivos en memoria, fotos no bancarias con caption financiero, álbumes de varias fotos y descarte de ediciones posteriores.
-   [ ] Prevención de duplicados validada por ID externo de Telegram (`chat_id` + `message_id`), huella digital binaria (`SHA-256`) y número único de comprobante (`Comprobante No.` / `CUS`).
-   [ ] Recuperación automática tras apagado (hasta 24 horas) e idempotencia verificadas.
-   [ ] Operación verificada sobre Supabase Local con Docker (PostgreSQL, Storage privado con vista temporal en bandeja de revisión, búsqueda textual y vectorial) y sin regresiones en la importación manual actual.
-   [ ] Interfaz de usuario 100% libre de jerga técnica (`RAG`, `SQL`, `MVP`, `OCR`, `LLM`, `Tesseract`, `vectores`, `whatsapp_text`, `polling`, `webhook`, `SHA-256`, `offset`, `bot token`).
-   [ ] Documentación maestra (`docs/specs/functional.md`, incluyendo actualización explícita de §4.2) sincronizada al completar la implementación.

## 11. Registro de iteraciones funcionales

### Iteración 1 (Borrador PO / Project Leader)
-   **Fecha:** 2026-12-22
-   **Resumen:** Borrador funcional inicial para `telegram-group-sync` cubriendo vinculación en 3 pasos por código temporal de 10 minutos, captura pasiva solo lectura de texto e imágenes/PDF (con y sin caption), control de estado (`Escuchando mensajes e imágenes`, `Pausado`, `Desconectado`), sugerencia automática de cuenta vía `Household`, prevención de duplicados unificada, recuperación tras apagado (hasta 24 h), memoria conversacional con trazabilidad, operación sobre Supabase Local y costo operativo $0 USD/mes.
-   **Preguntas abiertas / supuestos:** Se plantearon 5 decisiones priorizadas (P1 memoria conversacional, P2 permisos por rol, P3 confirmación única al vincular, P4 ediciones y álbumes de fotos, P5 límite de grupos y fotos no bancarias con caption financiero).

### Iteración 2 (Refinamiento y cierre funcional)
-   **Fecha:** 2026-12-22
-   **Decisiones cerradas:**
    1.  **P1 — Memoria conversacional selectiva:** Se indexan únicamente mensajes de texto sustantivos (definición operacional explícita en `RF-08`) y comprobantes/captions, descartando saludos cortos, emojis sueltos y multimedia no soportada, con 0 invocaciones de extracción financiera sobre mensajes sin dígitos.
    2.  **P2 — Permisos por rol del hogar:** Solo el **Administrador del hogar** puede generar códigos de vinculación, pausar, reanudar y desvincular el grupo (`403` para miembros estándar); todos los integrantes autorizados del hogar pueden consultar el estado y revisar/aprobar candidatos.
    3.  **P3 — Confirmación única en Telegram:** Se emite una única confirmación breve en el grupo al completarse exitosamente `/vincular <código>` y silencio absoluto ante cualquier evento posterior, códigos inválidos o expirados.
    4.  **P4 — Ediciones y álbumes de fotos:** Las ediciones posteriores en Telegram se ignoran por completo (las correcciones ocurren en la bandeja web) y en álbumes de varias fotos se procesa cada imagen como comprobante independiente compartiendo el caption del álbum cuando exista.
    5.  **P5 — Límite de grupos y fotos no bancarias con caption financiero:** Máximo 1 grupo de Telegram vinculado por hogar en esta iteración, y evaluación unificada `[texto imagen/PDF + caption]` que permite crear candidato `Pending` con respaldo visual cuando una foto no bancaria llega acompañada de un caption con ingreso o gasto realizado válido.
-   **Resultado:** Se eliminaron todas las ambigüedades provisionales, se consolidaron `RF-01` a `RF-10` con criterios verificables y se aprobó la versión `1.0` de la especificación funcional en `wip`.
