# Documento de despliegue y ejecución local

## MVP de finanzas familiares con IA y RAG

**Versión:** 1.0\
**Objetivo:** permitir que un desarrollador clone el repositorio y
ejecute el sistema desde cero sin configurar manualmente recursos no
documentados.

## 1. Arquitectura local

Se utilizará Supabase Local mediante Supabase CLI y Docker para
PostgreSQL, Auth, Storage y Studio.

Los servicios de aplicación se ejecutarán localmente: - Frontend
Next.js. - Backend FastAPI. - Tesseract OCR instalado en el sistema. -
Llamadas a LLM y embeddings mediante API externa.

La ejecución de la aplicación es local, pero las funciones reales de IA
requieren conectividad y credenciales de proveedor externo.

## 2. Requisitos previos

-   Git.
-   Node.js 22 LTS y npm.
-   Python 3.12.
-   Docker Desktop activo.
-   Supabase CLI.
-   Tesseract OCR.
-   Idioma español de Tesseract (`spa`).
-   Cuenta y API keys de proveedor LLM y embeddings.
-   Acceso a internet para instalar dependencias y llamar APIs.

Verificar versiones:

``` bash
node --version
npm --version
python --version
docker --version
supabase --version
tesseract --version
tesseract --list-langs
```

La lista de idiomas debe incluir `spa`.

## 3. Estructura esperada

``` text
project-root/
├── backend/
├── web/
├── supabase/
│   ├── config.toml
│   ├── migrations/
│   └── seed.sql
├── docs/
├── AGENTS.md
├── TASK.json
├── .env.example
└── README.md
```

## 4. Iniciar Supabase local

Desde la raíz:

``` bash
supabase start
supabase status
```

Servicios locales habituales: - API: `http://127.0.0.1:54321` -
PostgreSQL: `127.0.0.1:54322` - Studio: `http://127.0.0.1:54323` -
Inbucket: `http://127.0.0.1:54324`

Los puertos exactos y las claves se obtienen de la salida de
`supabase status`. No se deben copiar claves ficticias de este
documento.

Aplicar migraciones y seed:

``` bash
supabase db reset
```

Este comando debe reconstruir la base de datos aplicando todas las
migraciones y los datos de prueba.

## 5. Migraciones de base de datos

Las migraciones deben: 1. Habilitar la extensión pgvector. 2. Crear
tablas funcionales y RAG (incluyendo `accounts`, `messaging_channels`,
`messaging_sync_cursors`, columnas de paridad, `external_message_id` y
`media_group_id` en `source_items` e índices de deduplicación). 3. Crear
índices y funciones de búsqueda (`match_document_chunks`,
`text_search_document_chunks`). 4. Crear políticas RLS completas y
funciones `SECURITY DEFINER` (`is_household_member`, `is_household_admin`,
`household_has_any_members`) sobre `households`, `household_members`,
`accounts`, `messaging_channels`, `messaging_sync_cursors`,
`import_batches`, `source_items`, `financial_entries`, `document_chunks`,
`document_embeddings` y `storage.objects` por prefijo
`{household_id}/...`. 5. Crear bucket privado `family-finance-files`
con soporte para `text/plain`, `image/jpeg`, `image/jpg`, `image/png`,
`image/webp` y `application/pdf`. 6. Definir permisos mínimos y backfill
determinístico de rol `admin` en hogares existentes. 7. Cargar categorías
y datos sintéticos mediante seed.

No insertar usuarios directamente en tablas internas de Supabase Auth.
Los usuarios de prueba deben crearse mediante el flujo de Auth o una
utilidad de desarrollo documentada.

Las funciones de búsqueda vectorial deben recibir el hogar autorizado y
filtrar resultados por ese ámbito.

## 6. Configurar backend

Crear entorno virtual:

``` bash
cd backend
python -m venv .venv
```

Activar en Windows PowerShell:

``` powershell
.venv\Scripts\Activate.ps1
```

Activar en macOS/Linux:

``` bash
source .venv/bin/activate
```

Instalar dependencias:

``` bash
pip install -r requirements.txt
```

Crear `.env` a partir de `.env.example` y completar: - URL local
Supabase (`SUPABASE_URL`); - claves obtenidas mediante `supabase status`
(`SUPABASE_ANON_KEY`, `SUPABASE_SERVICE_ROLE_KEY`, `SUPABASE_JWT_SECRET`);
- conexión PostgreSQL (`DATABASE_URL=postgresql://postgres:postgres@127.0.0.1:54322/postgres`);
- proveedor y API key del LLM; - modelo LLM; - proveedor y API key de
embeddings; - modelo y dimensión de embeddings; - idioma OCR.

Cuando `DATABASE_URL` inicia con `postgresql://` o `postgres://`,
`bootstrap.py` conecta automáticamente contra Supabase PostgreSQL vía
`psycopg` v3 (usando `pgvector` y FTS español nativo). Cuando
`SUPABASE_URL` y `SUPABASE_SERVICE_ROLE_KEY` están presentes, se activa
automáticamente `SupabaseStorageAdapter` sobre el bucket privado
`family-finance-files`.

Las API keys externas son secretos de backend. Nunca deben exponerse al
navegador.

Ejecutar:

``` bash
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

Comprobar: - `http://127.0.0.1:8000/health` -
`http://127.0.0.1:8000/ready`

`/health` confirma que el proceso está activo. `/ready` verifica
la conexión real a la base de datos activa (`SELECT 1`) y reporta
`{"status": "ready", "database": "connected", "engine": "postgresql" | "sqlite"}`
sin exponer credenciales ni `DATABASE_URL`.

Para ejecutar las pruebas de integración reales contra Supabase Local
(PostgreSQL + `pgvector` + FTS español + RLS entre 2 hogares + Storage
privado con URL firmada + Auth JWT y UUIDv5):

``` bash
supabase start
supabase db reset
pytest backend/tests/integration/test_supabase_local_integration.py -v
```

## 7. Configurar frontend

En otra terminal:

``` bash
cd web
npm ci
```

Crear `.env.local`:

``` env
NEXT_PUBLIC_SUPABASE_URL=http://127.0.0.1:54321
NEXT_PUBLIC_SUPABASE_ANON_KEY=VALOR_LOCAL_DE_SUPABASE
NEXT_PUBLIC_API_URL=http://127.0.0.1:8000
```

Completar la clave con la salida de `supabase status`.

Ejecutar:

``` bash
npm run dev
```

Abrir `http://localhost:3000`.

## 8. Configurar Tesseract

Instalar Tesseract y el paquete de idioma español de acuerdo con el
sistema operativo.

Verificar:

``` bash
tesseract --version
tesseract --list-langs
```

La configuración del backend debe utilizar `OCR_LANGUAGE=spa`.

Si el ejecutable no está en PATH, configurar la ruta en una variable
documentada por el proyecto. No codificar rutas absolutas específicas de
una máquina.

## 9. Configurar proveedores de IA y Telegram (Opcional, $0 USD/mes)

### 9.1 Proveedores de IA

El backend debe aceptar proveedores configurables mediante adaptadores.

Variables conceptuales:

``` env
LLM_PROVIDER=
LLM_API_KEY=
LLM_MODEL=

EMBEDDING_PROVIDER=
EMBEDDING_API_KEY=
EMBEDDING_MODEL=
EMBEDDING_DIMENSION=
```

La dimensión debe coincidir con la salida real del modelo de embeddings
y con el tipo `VECTOR(N)` de PostgreSQL.

Antes de ejecutar pruebas reales: - verificar credenciales; - comprobar
que el modelo está habilitado; - comprobar límites y cuotas; - validar
respuesta estructurada; - medir latencia y consumo; - revisar política
de datos del proveedor.

No se debe asumir que el proveedor o modelo es gratuito.

### 9.2 Grupo familiar de Telegram en modo solo lectura (`@BotFather`)

Para habilitar la captura pasiva de mensajes, fotos, álbumes y documentos PDF desde un grupo familiar de Telegram con costo **$0 USD/mes** (sin webhooks públicos ni contenedores adicionales):

1. Abrir `@BotFather` en Telegram y crear un bot con `/newbot` para obtener el token y nombre de usuario.
2. **Paso obligatorio:** ejecutar `/setprivacy` en `@BotFather` → seleccionar el bot → elegir **`Disable`**. Sin este paso, Telegram bloquea los mensajes ordinarios del grupo y el bot solo recibe comandos `/...`.
3. Configurar en `backend/.env`:
   ```env
   TELEGRAM_BOT_TOKEN=<token_de_botfather>
   TELEGRAM_BOT_USERNAME=<usuario_del_bot_sin_arroba>
   TELEGRAM_POLLING_ENABLED=true
   ```
4. En modo SQLite local, ejecutar `uvicorn` con `--workers 1`. En modo Supabase PostgreSQL, `Database.try_advisory_lock()` coordina automáticamente la exclusión mutua entre workers.
5. Desde la interfaz web (**Subir Recibos y Chats**), el Administrador del hogar pulsa **"Conectar Grupo de Telegram"**, agrega el bot al grupo y envía `/vincular FAM-XXXXXX` una sola vez.

## 10. Orden de arranque

Se recomiendan tres terminales:

**Terminal 1 --- Infraestructura**

``` bash
supabase start
```

**Terminal 2 --- Backend**

``` bash
cd backend
# activar venv
uvicorn app.main:app --reload --host 127.0.0.1 --port 8000
```

**Terminal 3 --- Frontend**

``` bash
cd web
npm run dev
```

## 11. Pruebas iniciales

### 11.1 Salud

-   Abrir frontend.
-   Consultar `/health`.
-   Consultar `/ready`.
-   Confirmar conexión a PostgreSQL.

### 11.2 Importación TXT

Usar un fixture sintético:

``` text
15/11/2026, 8:30 a. m. - Juan: Pagué 45.000 de mercado.
15/11/2026, 9:10 a. m. - María: Me consignaron 1.500.000 de salario.
15/11/2026, 10:15 a. m. - Juan: Mañana pagaré 100.000 de servicios.
```

Resultado: - candidato de gasto por 45.000; - candidato de ingreso por
1.500.000; - no registrar como realizado el pago futuro; - mostrar
fuente original y estado pendiente.

### 11.3 OCR

-   Cargar imagen de prueba autorizada o sintética.
-   Confirmar texto OCR.
-   Verificar que el candidato conserva referencia a la imagen.
-   Confirmar que el usuario puede corregir valores.

### 11.4 RAG

-   Ejecutar indexación.
-   Consultar por significado y por términos exactos.
-   Verificar fuentes, remitente y fecha.
-   Comprobar respuesta de evidencia insuficiente cuando no existan
    resultados relevantes.

### 11.5 Consulta híbrida

Preguntar: "¿Cuánto hemos pagado por gastos escolares y qué nos falta
comprar?"

Verificar: - SQL usa movimientos aprobados; - RAG recupera mensajes; -
respuesta separa hechos confirmados de intenciones; - fuentes
corresponden al hogar consultado.

### 11.6 Persistencia

-   Reiniciar backend.
-   Confirmar que importaciones, candidatos, índices y resultados
    persistidos continúan disponibles.
-   Repetir importación y comprobar idempotencia.

## 12. Modo sin credenciales IA

Las pruebas unitarias y parte de las pruebas de integración deben
funcionar con adaptadores mock/fake sin API keys.

La interfaz debe informar que la IA externa no está configurada. No debe
fingir que se generaron embeddings o respuestas reales.

El modo de integración real requiere claves válidas y conectividad.

## 13. Recuperación y limpieza

Detener Supabase:

``` bash
supabase stop
```

Reiniciar servicios:

``` bash
supabase start
```

Recrear base de datos desde migraciones:

``` bash
supabase db reset
```

Advertencia: `db reset` elimina los datos locales y vuelve a aplicar
migraciones y seed. No ejecutar si se necesita conservar datos de prueba
no respaldados.

## 14. Seguridad local

-   No subir `.env` ni `.env.local` a Git.
-   Mantener `.env.example` sin secretos.
-   No enviar API keys al frontend.
-   No utilizar datos familiares reales sin autorización.
-   Usar fixtures sintéticos para pruebas y evaluación.
-   Mantener Storage privado.
-   Verificar aislamiento entre hogares incluso en local.

## 15. Checklist de instalación reproducible

-   [ ] Dependencias instaladas.
-   [ ] Docker activo.
-   [ ] Supabase Local inicia.
-   [ ] Migraciones aplican desde cero.
-   [ ] pgvector está habilitado.
-   [ ] Bucket privado creado.
-   [ ] Tesseract reconoce `spa`.
-   [ ] Backend inicia.
-   [ ] Frontend inicia.
-   [ ] Auth local funciona.
-   [ ] Importación TXT funciona.
-   [ ] OCR funciona.
-   [ ] API LLM responde.
-   [ ] API embeddings responde.
-   [ ] Búsqueda híbrida funciona.
-   [ ] RAG devuelve referencias.
-   [ ] Pruebas de aislamiento pasan.
-   [ ] Prueba E2E pasa.

## 16. Limitaciones

La ejecución local no implica que todos los componentes sean offline. La
base de datos, Storage, frontend, backend y OCR pueden ejecutarse
localmente; las operaciones reales de LLM y embeddings utilizan
servicios externos según la decisión arquitectónica del proyecto.
