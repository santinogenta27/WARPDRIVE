# 105 — Conectar la tienda y WhatsApp con un clic (Hito QA 3, parte 1)

**Contexto.** Para que el agente vea pedidos y ventas, hoy hay que crear credenciales de desarrollador:

- **Shopify:** una app en el Dev Dashboard, con 5 permisos, Release, Install, y copiar el Client ID y el Client secret (decisión 067).
- **Tiendanube:** una app en el portal de Partners y su token.
- **WooCommerce:** no hay conector.

Un dueño de tienda no técnico no puede hacerlo. WhatsApp tiene el mismo problema con Meta (decisión 068).

## Opciones

1. **Seguir con las credenciales y mejorar las guías.** No resuelve el problema: el paso sigue siendo de desarrollador.
2. **Una app de la plataforma por cada tienda, que se instala con un clic por OAuth.** El cliente aprueba los permisos en su propio admin y vuelve conectado. Necesita una app nuestra en cada plataforma, una sola vez.
3. **Que el equipo conecte cada tienda a mano.** Sirve para el piloto, pero no escala.

**Recomendación: la 2,** con la 3 como respaldo mientras las apps no estén creadas. El panel lo dice con honestidad.

## Qué se decidió

### Shopify: "Connect with one click"

- **La instalación por OAuth ya existe** (decisión 067). Solo aparece si el entorno tiene `SHOPIFY_CLIENT_ID` y `SHOPIFY_CLIENT_SECRET`.
- **Nuevo:** al cargar la web (decisión 104) se lee la dirección `*.myshopify.com` de la portada (`Shopify.shop`). Con eso, el asistente muestra un solo botón: el cliente no escribe nada.
- **La vuelta de Shopify** regresa al asistente si la instalación empezó ahí. Prueba la conexión en el momento y suma los dominios.

### Tiendanube: "Connect with one click" (nuevo, `app/connectors/tiendanube_auth.py`)

- Lleva a `https://www.tiendanube.com/apps/{app_id}/authorize?state=…`. El state está firmado con la clave del panel, vence en 10 min y va también en una cookie, como en Shopify.
- **La vuelta** cambia el código por el token en `https://www.tiendanube.com/apps/authorize/token` (`grant_type=authorization_code`). La respuesta trae `access_token` y `user_id` (el número de tienda). Después conecta con `platforms.connect`, prueba la conexión y suma los dominios.
- Solo aparece si el entorno tiene `TIENDANUBE_APP_ID` y `TIENDANUBE_CLIENT_SECRET`.

### Mientras no estén las apps: "Our team connects it for you"

- **Un botón que avisa al operador por email** (`PANEL_EMAIL`), con la empresa, quién lo pidió, la web y la plataforma.
- **Un pedido por tema cada 24 h:** repetirlo no manda otro email.
- **Para el piloto alcanza:** el operador conecta la tienda con las guías de Deploy, junto con el cliente.

### WhatsApp

- **El aviso dice la verdad:** "In your pilot, our team connects WhatsApp for you."
- **"Ask our team to connect WhatsApp"** avisa al operador por email, con el mismo mecanismo que la tienda.
- **La guía técnica** sigue en Deploy, para quien quiera hacerlo solo.

### WooCommerce (sin hacer)

- WooCommerce tiene su propia pantalla de autorización (`/wc-auth/v1/authorize`), que no necesita cuentas nuestras. Pero falta el conector de pedidos de WooCommerce (la API canónica).
- Queda como siguiente paso. Mientras tanto, el agente responde con los productos y las páginas cargadas desde la web, y "Our team connects it for you" para pedidos.

## Qué tiene que crear el dueño de la plataforma

Esto es para el dueño del producto, no para los clientes.

### Shopify (para "Connect with one click")

1. **Cuenta de Shopify Partners.** Gratis, en `partners.shopify.com`.
2. **Una app en el Dev Dashboard**, por ejemplo *Enterprise Data AI*.
3. **En la versión de la app, completar:**
   - **Scopes:** `read_customers`, `write_orders`, `read_products`, `read_inventory`, `write_discounts`.
   - **App URL:** `https://app.enterprisedataai.com/panel/go-live`.
   - **Redirect URL:** `https://app.enterprisedataai.com/panel/configuracion/sistema/shopify/callback`.
   - Después, tocar **Release**.
4. **Pedir acceso a Protected customer data,** nivel 1 y 2 (nombre, email, teléfono, dirección). Sin eso, Shopify no da los datos del cliente en los pedidos.
5. **Distribución:**
   - **Para el piloto:** *Custom distribution*, con un link de instalación por tienda. No necesita revisión de Shopify.
   - **Para muchos clientes:** *Public distribution*, que lleva la revisión de la App Store.
   - **A verificar:** desde el 20/11/2026, una app con custom distribution necesitaría una lista de IPs permitidas para instalarse en tiendas de otra organización. Lo dice un resultado de búsqueda; no se leyó en la documentación oficial.
6. **Cargar en Render:** `SHOPIFY_CLIENT_ID` y `SHOPIFY_CLIENT_SECRET`.

### Tiendanube (para "Connect with one click")

1. **Cuenta de Partners,** en `partners.tiendanube.com`.
2. **Crear una app.** Completar:
   - **Permisos:** leer pedidos, leer productos, leer clientes, escribir cupones.
   - **URL de redirección:** `https://app.enterprisedataai.com/panel/configuracion/sistema/tiendanube/callback`.
3. **Para el piloto alcanza con la app sin publicar,** instalada desde su link. Para la tienda de apps hay una homologación de Tiendanube.
4. **Cargar en Render:** `TIENDANUBE_APP_ID` y `TIENDANUBE_CLIENT_SECRET`.
5. **Siguiente paso:** con el permiso `write_scripts` y un script registrado en el portal, la app podría instalar el chat sola en la tienda (Scripts API), sin que el cliente pegue nada. Hoy no se puede probar sin la app.

### WhatsApp

Nada nuevo. El equipo lo conecta con la guía de `docs/whatsapp.md`. Si muchos clientes lo piden, conviene registrarse como Tech Provider de Meta y ofrecer el Embedded Signup.

## Sin verificar

- El formato exacto de la respuesta de Tiendanube al cambiar el código. Se tomó de su documentación pública (`access_token`, `token_type`, `scope`, `user_id`). El test usa esa forma.
- La lectura de `Shopify.shop` de la portada se probó con la forma que publican los temas de Shopify. Si un tema no la publica, el botón pide escribir la dirección `*.myshopify.com`.
