# Desplegar el chat web en Render (plan gratis)

Deja el chat de Acme Store en un link fijo del tipo `https://acme-chat-demo.onrender.com`. La base sigue en Neon y la configuración está en `render.yaml`, un Blueprint de Render.

## Antes de empezar

- El servicio usa la rama `main`, que tiene `render.yaml` en la raíz. Las secciones "Pasar al panel" y "Pasar al hito 6" cuentan cómo se llegó hasta acá: en un servicio nuevo no hacen falta.
- Tené a mano tu `.env`: vas a copiar tres valores (`DATABASE_URL`, `GEMINI_API_KEY` y `ENCRYPTION_KEY`).
- La base de Neon ya tiene a Acme Store con el chat web asignado (`make demo-setup`). Si algún día usás otra base, corré `make demo-setup` contra ella antes.

## Paso a paso en render.com

1. **Creá la cuenta.** Entrá a https://render.com → **Get Started** → **GitHub**, y autorizá a Render con tu cuenta.
2. **Dale acceso al repositorio.** El repositorio es privado: cuando GitHub pregunte a qué repositorios puede acceder Render, elegí **Only select repositories** → `santinogenta27/WARPDRIVE` → **Install**.
3. **Creá el Blueprint.** En el panel de Render: **New +** → **Blueprint**.
   - Elegí el repositorio `WARPDRIVE`.
   - En **Branch**, elegí `main`.
   - En **Blueprint Name**, poné `acme-chat-demo`.
4. **Cargá los secretos.** Render muestra el servicio `acme-chat-demo` (Web Service, plan **Free**) y pide cuatro valores. Copialos de tu `.env`: lo que está después del `=`, sin comillas ni espacios.
   - `DATABASE_URL`
   - `GROQ_API_KEY`: el modelo del chat (`openai/gpt-oss-20b`).
   - `GEMINI_API_KEY`: los embeddings y el respaldo si Groq se queda sin cuota.
   - `ENCRYPTION_KEY`: tiene que ser la misma que en tu PC, porque con ella se leen los datos cifrados de la base.

   El resto (`LLM_PROVIDER=groq`, los modelos, los límites y la versión de Python) ya viene de `render.yaml`.

   **Clave propia de la prueba gratis (necesaria para la prueba).** La prueba gratis (`/try` y `/probar`) usa solo `TRIAL_GEMINI_API_KEY`: el armado, los embeddings y el chat del agente de prueba. Nunca usa las claves de la plataforma. Agregala en el servicio → **Environment** → **Add Environment Variable**: `TRIAL_GEMINI_API_KEY` (de otro proyecto de aistudio.google.com, para que tenga su propia cuota) → **Save Changes**. Si no está o se agotó su cuota, el chat de la prueba le muestra al visitante que la demo está muy ocupada y que pruebe en unos minutos (decisión 100).

   **Si ya habías creado el servicio** antes de pasar a Groq, Render toma solo las variables nuevas con valor. `GROQ_API_KEY` es secreta y no se pide sola: agregala en el servicio → **Environment** → **Add Environment Variable** → **Save Changes**.
5. **Desplegá.** Tocá **Deploy Blueprint** (o **Apply**). Render instala las dependencias y arranca el servicio. Tarda unos minutos. En **Logs** vas a ver:
   - `Migraciones aplicadas: ninguna (al día)`
   - `Uvicorn running on http://0.0.0.0:10000`
   - el estado **Live**.
6. **Copiá el link.** Arriba, en la página del servicio, aparece la URL: `https://acme-chat-demo.onrender.com`, o con un sufijo si ese nombre ya estaba tomado. Ese es el link fijo de la demo.

## Pasar al panel (Hito 5)

El mismo servicio sirve el chat (`/`) y el panel de la empresa (`/panel`). No hace falta otro servicio ni otro plan. Si el servicio ya existe, hay que hacer dos cambios:

1. **Cambiar la rama.** En el servicio → **Settings** → **Build & Deploy** → **Branch**, elegí `hito-5` → **Save Changes**. Si lo creaste como Blueprint, el `render.yaml` de `hito-5` ya dice `branch: hito-5`; en **Blueprints** → `acme-chat-demo` → **Settings**, cambiá también la rama del Blueprint a `hito-5`.
2. **Agregar dos variables secretas.** En el servicio → **Environment** → **Add Environment Variable**:
   - `PANEL_EMAIL`: el email con el que vas a entrar al panel. Por ejemplo, `demo@acme.example`.
   - `PANEL_PASSWORD`: una clave larga, que no uses en otro lado.

   Después, **Save Changes**. Render redespliega solo.

La sesión del panel se firma con `ENCRYPTION_KEY`, que ya está cargada. Si querés una clave aparte, agregá `PANEL_SECRET`. Sin `PANEL_EMAIL` y `PANEL_PASSWORD`, el panel no deja entrar a nadie.

El reporte de preparación se lee de la base, porque la corrida del Hito 4 quedó guardada en Neon. No hay que correr nada en Render.

La API simulada de Acme vive en memoria. Cuando el servicio se duerme o se redespliega, los pedidos vuelven a su estado inicial; los casos, mensajes, aprobaciones y auditoría quedan en la base.

## Pasar al hito 6 (empresas, onboarding y métricas)

La demo de Acme sigue andando en `hito-5` sin tocar nada. Para sumar lo del hito 6:

1. **Cambiar la rama.** En el servicio → **Settings** → **Build & Deploy** → **Branch**, elegí `main` (después de aprobar el pull request de `hito-6`) o `hito-6` → **Save Changes**.
2. **No hace falta ninguna variable nueva.** Al arrancar, el servicio aplica solo las migraciones 0014 a 0016. Son aditivas: columnas y tablas nuevas.
3. **Opcional:**
   - `OTEL_EXPORTER_OTLP_ENDPOINT` y `OTEL_EXPORTER_OTLP_HEADERS`: envían las trazas a un backend de OpenTelemetry.
   - `OTEL_TRACES_CONSOLE=1`: escribe las trazas en **Logs**.
   - `ALERT_LATENCY_MS`, `ALERT_COST_PER_CASE_USD` y `ALERT_ERRORS`: umbrales de las alertas (decisión 028).
   - `ALERT_EMAIL_TO`: a quién le llegan las alertas por email (decisión 033). Necesita `RESEND_API_KEY` y `MAIL_FROM`. Sin esta variable van a `PANEL_EMAIL`; si ese email es de prueba (`@acme.example`), no se envía nada.

Qué cambia al pasar:

- **El operador** entra con `PANEL_EMAIL` y `PANEL_PASSWORD`, como antes, y ve a Acme. Tiene una pantalla más, **Empresas**, para crear empresas.
- **Las sesiones abiertas del panel se cierran** una vez: la cookie cambió de formato. Hay que volver a ingresar.
- **El análisis del onboarding corre dentro del mismo servicio**, en un hilo. No hace falta un worker aparte.
- **Las alertas** aparecen en **Logs**: buscá `ALERTA`.
- **Acme no cambia.** Sus tipos de caso, herramientas, casos y reporte quedan como están. `make demo-setup` es opcional: regenera sus herramientas desde el OpenAPI por el flujo nuevo, con el mismo resultado.

Para volver atrás, elegí otra vez la rama `hito-5`. Las columnas y tablas nuevas no molestan al código anterior.

## Enviar el código de verificación por email (Resend)

Sin estas variables, el chat no envía emails: el código aparece en **Logs**. Con ellas, le llega al cliente por email. Decisión 029.

### 1. Crear la cuenta

1. Entrá a https://resend.com → **Get Started** y creá la cuenta. El plan gratis alcanza: 3.000 emails por mes, 100 por día y un dominio.
2. Confirmá tu email con el link que te mandan.

### 2. Verificar el dominio `enterprisedataai.com`

1. En Resend: **Domains** → **Add Domain**.
   - **Name:** `enterprisedataai.com`.
   - **Region:** `us-east-1` (la más cercana al servicio de Render, en Virginia).
2. Resend muestra los registros DNS que hay que crear: uno `MX` y uno `TXT` (SPF) en el subdominio `send`, y uno `TXT` (DKIM) en `resend._domainkey`.
3. Abrí el panel del proveedor donde compraste el dominio → **DNS** → agregá cada registro tal como lo muestra Resend: tipo, nombre, valor y prioridad.
   - Copiá los valores con el botón de copiar. El de DKIM es largo.
   - Si tu proveedor agrega solo el dominio al final del nombre, escribí `send` y `resend._domainkey`, sin `.enterprisedataai.com`.
   - No toques los registros que ya tenga el dominio.
4. Volvé a Resend → **Verify DNS Records**. Suele tardar unos minutos; puede tardar unas horas.
5. Esperá a que el dominio diga **Verified**. Antes de eso, Resend rechaza los envíos.

### 3. Crear la clave

1. En Resend: **API Keys** → **Create API Key**.
   - **Name:** `render-acme-chat-demo`.
   - **Permission:** **Sending access**.
   - **Domain:** `enterprisedataai.com`.
2. Copiá la clave (empieza con `re_`). Resend la muestra una sola vez.

### 4. Cargar las variables en Render

En el servicio → **Environment** → **Add Environment Variable**:

- `RESEND_API_KEY`: la clave del paso 3.
- `MAIL_FROM`: el remitente, del dominio verificado. Por ejemplo: `Enterprise Data AI <codigos@enterprisedataai.com>`. La casilla no tiene que existir.

Después, **Save Changes**. Render redespliega solo. Hacen falta las dos: con una sola, el código sigue saliendo en **Logs**.

### 5. Probar

1. Entrá al chat de una empresa cuyo sistema tenga un cliente con tu email real.
2. Pedí algo de tu cuenta y, cuando lo pida, escribí tu email. El código llega en unos segundos. Si no lo ves, mirá en spam.
3. En Resend → **Emails** se ve cada envío y su estado.

Qué tener en cuenta:

- **La demo de Acme no cambia.** Sus clientes tienen emails `@example.com`, que no existen. A esas direcciones no se les envía nada: el código sigue apareciendo en **Logs** (buscá `Mailer de consola`).
- **Si el envío falla**, el cliente ve "No pudimos enviarte el código en este momento" y puede pedir otro escribiendo de nuevo su email. El fallo aparece en la página **Métricas** como `MailError` y en la auditoría del caso.
  - `Resend respondió 403`: el dominio no está verificado o `MAIL_FROM` usa otro dominio.
  - `Resend respondió 401`: la clave está mal copiada o fue borrada.
  - `Resend respondió 429`: se pasó el límite del plan.
- **Para volver atrás**, borrá `RESEND_API_KEY` en **Environment**.

## Después

- **Código de verificación:** sin `RESEND_API_KEY` y `MAIL_FROM`, el chat no envía emails y el código aparece en **Logs** del servicio (buscá `Mailer de consola`). Ver "Enviar el código de verificación por email".
- **El plan gratis se duerme** después de 15 minutos sin visitas. La primera visita después de eso tarda alrededor de un minuto en responder; las siguientes, lo normal.
- **Cada push a la rama del servicio despliega solo** (`autoDeploy`). La rama es `main`: aprobar un pull request despliega.
- **Widget para el sitio de un cliente:** no pide variables nuevas. La migración 0017 se aplica sola al arrancar. Cómo instalarlo: `docs/widget.md`.
- **Cambiar los límites:** servicio → **Environment** → editá la variable → **Save Changes**. Se redespliega solo.
  - `WEB_CHAT_IP_DAILY_LIMIT`: mensajes por IP en 24 h. Por defecto, 30.
  - `WEB_CHAT_DAILY_LIMIT`: mensajes en total en 24 h. Por defecto, 300. Cuida la cuota diaria gratuita de Gemini.
  - `WEB_CHAT_CLIENT_IP`: de dónde sale la IP del visitante. Por defecto, `x-forwarded-for:first`. Ver "IP del visitante".
  - Si Groq se queda sin cuota diaria, responde Gemini. Si también Gemini se queda sin cuota, el chat responde "Tuvimos un problema para responderte" y no descuenta el mensaje.
  - `TRIAL_SHOPIFY_MAX_PRODUCTS`: cuántos productos lee la prueba gratis de una tienda Shopify. Por defecto, 2000 (decisión 115). Las demás plataformas siguen en 150.

## IP del visitante

Render pone un proxy delante de la app, así que la IP del visitante llega en el encabezado `X-Forwarded-For`. Según Render, la primera de la lista es la del cliente. Pero si Render conserva lo que manda el cliente, alguien podría inventarse otra IP para saltear el límite.

Después del primer despliegue se prueba así:
- Se manda un mensaje normal.
- Se manda otro con un `X-Forwarded-For` inventado.
- Si el contador del día (`remaining_today`) baja en los dos, la IP no se puede falsificar.
- Si el segundo arranca de cero, hay que cambiar `WEB_CHAT_CLIENT_IP` a `x-forwarded-for:last`.

Aunque se falsifique, el límite total diario (`WEB_CHAT_DAILY_LIMIT`) protege igual la cuota.

Decisión 019.

## Backups

La base es Postgres en Neon (la misma que usa la demo; ver `DATABASE_URL`).

- **Qué guarda Neon solo:** el historial de cambios para restaurar a un momento ("point-in-time restore"). En el plan gratis cubre pocas horas; en los pagos, días. El plazo exacto cambia con los planes: confirmalo en Neon → tu proyecto → **Settings**.
- **Copia propia, una vez por semana** (gratis, en tu PC), además de lo de Neon:

  ```
  pg_dump --format=custom --no-owner "%DATABASE_URL%" -f backup-AAAA-MM-DD.dump
  ```

  Guardala fuera de la PC (Drive o similar). Contiene datos de clientes: no la mandes por email.
- **Probar la restauración** cada mes, en una base vacía (por ejemplo, una rama nueva de Neon):

  ```
  pg_restore --no-owner --dbname "URL-DE-LA-BASE-VACIA" backup-AAAA-MM-DD.dump
  ```

  Después, `python -m pytest backend/tests/test_smoke.py` apuntando `DATABASE_URL` a esa base.
- **Borrar una empresa** (Empresas → Borrar) no la saca de los backups: se va sola cuando vencen. Los términos lo dicen ("hasta 7 días").
- **Exportar una empresa:** Empresas → **Exportar** descarga un .zip con sus datos, sin credenciales ni claves.

## Límites y alertas

Ya están activos: 20 mensajes por sesión y límites por IP y por día en el chat web (decisión 019), tope de gasto mensual por empresa (decisión 049), y alertas por latencia, costo por caso, errores y gasto, en los logs y por email a `ALERT_EMAIL_TO` (decisiones 028, 033 y 049). Para recibirlas, cargá `ALERT_EMAIL_TO` y el email real (Resend).

## Rotar los secretos

Cada secreto se cambia en Render → servicio → **Environment** → editar → **Save Changes** (se redespliega solo). Si también lo usás en tu PC, cambialo en `.env`. Rotalos si alguien que no debe los vio, si se subieron por error a un repositorio, o una vez por año.

| Secreto | Dónde se genera | Qué pasa al cambiarlo |
|---|---|---|
| `ENCRYPTION_KEY` | `python -c "from cryptography.fernet import Fernet; print(Fernet.generate_key().decode())"` | **No la reemplaces de una:** lo cifrado con la vieja no se podría leer. Pasos abajo. |
| `PANEL_SECRET` (si no está, se usa `ENCRYPTION_KEY`) | Cualquier texto largo al azar | Se cierran las sesiones del panel: todos vuelven a ingresar. |
| `PANEL_PASSWORD` | Elegila vos (larga) | La del operador. Las empresas tienen su propia clave. |
| `DATABASE_URL` | Neon → **Roles** → `neondb_owner` → **Reset password** | Copiá la URL nueva a Render y a `.env` enseguida: la vieja deja de andar. |
| `GROQ_API_KEY` | console.groq.com → **API Keys** → crear una nueva → borrar la vieja | Ninguno, si cargás la nueva antes de borrar la vieja. |
| `GEMINI_API_KEY` | aistudio.google.com → **API keys** | Igual que Groq. |
| `TRIAL_GEMINI_API_KEY` (la de la prueba gratis) | aistudio.google.com → **API keys**, en otro proyecto | Igual que Groq. Mientras falte, el chat de la prueba muestra que la demo está ocupada; no usa las claves de la plataforma. |
| `TRIAL_GROQ_API_KEY` (el chat de la prueba gratis) | console.groq.com → **API Keys**, en otra cuenta que la de la plataforma | Igual que Groq. Sin ella, el chat de la prueba va solo con Gemini (decisión 114). `TRIAL_GROQ_MODEL` cambia el modelo (por defecto `openai/gpt-oss-20b`). |
| `ANTHROPIC_API_KEY`, `VOYAGE_API_KEY` | console.anthropic.com y dash.voyageai.com | Igual que Groq. |
| `RESEND_API_KEY` | resend.com → **API Keys** | Igual que Groq. |
| `WHATSAPP_APP_SECRET` | Meta → tu app → **Configuración → Básica → Restablecer clave secreta** | Los webhooks firmados con la vieja se rechazan: cambiala en Render en el mismo momento. |
| `WHATSAPP_ACCESS_TOKEN`, `WHATSAPP_VERIFY_TOKEN` | Meta → **Usuarios del sistema** → generar token; el de verificación lo elegís vos | El de verificación hay que cargarlo igual en Meta y en Render. |
| `TWILIO_AUTH_TOKEN` | console.twilio.com → **Auth Tokens** → secundario → promoverlo | Ninguno, si promovés el secundario después de cargarlo. |
| Keys de modelos de cada empresa | Las carga cada empresa en Configuración → **Modelo y gasto** | Cada empresa la cambia cuando quiere; quedan cifradas con `ENCRYPTION_KEY`. |

### `ENCRYPTION_KEY`, paso a paso

1. Generá la clave nueva (comando de la tabla).
2. En Render, poné `ENCRYPTION_KEY=NUEVA,VIEJA` (la nueva primero, separadas por una coma). Guardá. Con las dos, todo se sigue leyendo.
3. En tu PC, con la misma variable en `.env`: `python -m app.rotate_keys` (desde `backend/`). Vuelve a cifrar con la nueva los tokens de canales, las credenciales de los sistemas, los emails verificados y las keys de modelos de cada empresa. Se puede correr dos veces sin problema.
4. Dejá solo la nueva: `ENCRYPTION_KEY=NUEVA`. Guardá.
5. Si no definiste `PANEL_SECRET`, las sesiones del panel se cierran en los pasos 2 y 4.

Decisión 055.
