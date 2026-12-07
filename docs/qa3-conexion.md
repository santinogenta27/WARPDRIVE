# QA 3: conectar el agente como un cliente no técnico

Auditoría del Hito QA 3, parte 1. Se hizo de cuenta que el dueño de una tienda que no sabe programar se registra desde cero y conecta el agente a:

- una tienda Shopify;
- una Tiendanube;
- una WooCommerce o WordPress;
- una web cualquiera, con el widget;
- WhatsApp.

## Cómo se midió

- **Recorrido real:** con Playwright y Chrome contra el servidor local (`hito-13`, base de staging, sin claves pagas). El script registra una empresa nueva (`qa3-NNNN@example.com`), confirma el email con el enlace del log y recorre cada pantalla del panel. Guarda la captura y el texto visible, y cuenta la jerga técnica con una lista fija de 44 términos.
- **Pasos fuera del panel** (el admin de Shopify o de Tiendanube, Meta, WordPress): se cuentan desde las guías del panel y la documentación de cada plataforma. No hay cuentas de prueba de esas plataformas.
- **Los minutos son estimados.** Lectura a 200 palabras por minuto, más un tiempo fijo por acción: un clic o un campo, 10 s; copiar y pegar entre ventanas, 30 s; buscar un menú en otra plataforma, 1 a 2 min. A eso se suma un margen por trabarse donde la pantalla no dice qué hacer. No se midió con personas reales.

---

## Antes de los cambios (`hito-13`, 30/11/2026)

### Lo que ve el cliente

| Pantalla | Palabras | Jerga técnica que aparece |
|---|---|---|
| Registro | 60 | — |
| Home ("Get started", 6 pasos) | 190 | domains |
| Deploy (5 pasos) | 634 | API ×8, API key ×3, token ×6, webhook, OpenAPI ×2, `</body>`, header, Bearer, Base URL, HTTPS, domains ×3, subdomain, Phone Number ID ×2, Business Account ID ×2, App Secret ×3, callback, system user ×2 |
| Knowledge | 264 | domain |
| Agent → Rules | 220 | — |
| Test → Readiness | 57 | — |

Capturas: `docs/img/qa3/antes-1-registro.png` a `antes-6-test.png`.

![Deploy antes](img/qa3/antes-3-deploy.png)

### Lo que traba a un cliente no técnico

1. **No puede salir en vivo sin historial (bloqueante).**
   - "Go live" exige el reporte de preparación, que solo se arma subiendo chats de WhatsApp o tickets y corriendo el análisis (`go_live.readiness`).
   - La pantalla dice "The readiness report is missing: upload your history and run it".
   - Una tienda sin chats exportados, o que viene de la prueba gratis, no tiene forma de salir. Afecta a todas las plataformas.
2. **Conectar la tienda pide credenciales de desarrollador (bloqueante para pedidos).**
   - **Shopify:** crear una app en el Dev Dashboard, marcar 5 permisos con su nombre técnico, publicar una versión, instalarla, copiar el Client ID y el Client secret. Son 6 pasos y unos 25 min fuera del panel, con términos como scopes, release y client secret. "Install with Shopify" (un clic) existe en el código, pero no aparece: la plataforma no tiene su app configurada.
   - **Tiendanube:** "Create an app in the Tiendanube Partners portal… copy its access token". Un dueño de tienda no puede hacerlo: el portal de Partners es para desarrolladores.
   - **WooCommerce:** no hay conector. La única opción es "Other platform (API)": subir un OpenAPI, Base URL, Bearer y header.
3. **El chat no aparece aunque el código esté bien pegado (bloqueante silencioso).**
   - El widget solo carga en los "Allowed domains". Si la tienda no está conectada, la lista está vacía y el cliente tiene que escribir su dominio a mano en un cuadro que habla de "subdomain" y `*.yourstore.com`.
   - Si no lo hace, pega el código, abre su tienda y no ve nada.
4. **La instalación pide editar el código del tema.**
   - **Shopify:** Edit code → `theme.liquid` → buscar `</body>`.
   - **Tiendanube:** Google Tag Manager, solo en planes pagos, o editar el código del diseño.
   - **WordPress:** el editor de patrones o instalar WPCode.
   - Las guías son texto, sin capturas.
   - El error de "Check installation" dice "Paste it right before `</body>`".
5. **Lo que el agente sabe empieza por subir archivos.**
   - El paso 1 de "Get started" lleva a Knowledge, que arranca con "Drag your files here".
   - Leer la web está más abajo ("Your website" → Find pages) y lee solo páginas: no carga el catálogo de productos con precios y links, cosa que la prueba gratis sí hace.
6. **El orden está repartido.**
   - Los pasos están en Home (6), Deploy (5), Knowledge, Agent → Rules, Agent → Voice y Test.
   - Home dice "0 of 6", Deploy dice "0 of 4 required" y los pasos no coinciden.
   - Sin un camino único, no se sabe qué sigue.
7. **WhatsApp es un formulario de Meta para desarrolladores.**
   - Phone Number ID, Business Account ID, token permanente de un usuario del sistema, App Secret, callback y verify token. Meta pide unos 20 a 60 min.
   - No hay aviso de que el equipo lo puede hacer por el cliente.
8. **Sin salida cuando algo falla.** Los errores no ofrecen hablar con una persona.
9. **Sin "mandale esto a tu programador".** El que tiene a alguien que le maneja la web tiene que copiar las guías a mano.

### Pasos y minutos estimados para tener el agente atendiendo en la web

Recorrido mínimo: registro, conocimiento, reglas, probar, instalar y salir en vivo. Para conectar la tienda y ver pedidos, ver la fila aparte.

| Plataforma | Pasos | Minutos estimados | ¿Lo termina solo? |
|---|---|---|---|
| Shopify (chat en la web) | 19 | 30–40 | **No:** se traba en el dominio permitido (3) y no puede salir en vivo sin historial (1) |
| Tiendanube (chat en la web) | 21 | 40–60 | **No:** igual que Shopify, y la instalación pide GTM o editar el diseño |
| WordPress / WooCommerce (chat en la web) | 18 | 30–40 | **No:** igual que Shopify |
| Web cualquiera / Wix | 16 | 25–35 | **No:** igual que Shopify |
| Shopify, además pedidos | +7 | +25 | **No:** Dev Dashboard, scopes, Client secret |
| Tiendanube, además pedidos | +4 | — | **No:** hace falta una app de Partners |
| WooCommerce, además pedidos | — | — | **No:** solo con OpenAPI |
| WhatsApp | 7 (en Meta) | 20–60 | **No:** pasos de desarrollador en Meta |

**Conclusión del "antes":** hoy ningún cliente no técnico llega solo a tener el agente atendiendo en su web. El bloqueo duro es salir en vivo sin historial; los otros dos son el dominio permitido y las credenciales de la tienda.

---

## Después de los cambios (PR #83 a #86, 30/11/2026)

### Cómo se midió

**Recorrido real.** Playwright y Chrome contra el servidor local, con el asistente nuevo `/panel/go-live`. El recorrido fue:

1. Registro.
2. "Set up step by step".
3. Pegar la web y "Load my website".
4. Las reglas, mientras se lee la web.
5. Esperar a que el paso 1 quede hecho.

Se probó con cuatro webs públicas reales. No se instaló nada en esas tiendas: la instalación final se cuenta desde las guías nuevas, que son los clics de "Where to click".

### Resultado de la carga automática

| Web | Plataforma detectada | Productos | Páginas | Políticas encontradas | Minutos de carga (en segundo plano) |
|---|---|---|---|---|---|
| allbirds.com | Shopify (+ `weareallbirds.myshopify.com`) | 112 | 30 | Cambios y devoluciones | 4,8 |
| lepou.com.ar | Tiendanube | 10 → 150 con el arreglo¹ | 30 | Contacto | 3,5 |
| jococups.com | WooCommerce | 39 | 30 | Envíos y devoluciones, contacto | 3,9 |
| basecamp.com (no es tienda) | otra | 0 | 30 | — | 3,2 |

¹ Con el arreglo, se leen hasta 150 productos del sitemap (decisión 107; test `test_una_tienda_por_sitemap_carga_todos_sus_productos`). No se volvió a medir contra lepou.com.ar, para no repetir visitas seguidas a la tienda.

- **Antes**, el cliente subía archivos o tocaba "Find pages", que no carga el catálogo.
- **Ahora** no sube nada: pega la dirección y sigue con las reglas mientras se lee.
- **El dominio** quedó en los permitidos del chat sin escribirlo, en los cuatro casos.
- **Jerga visible en el asistente:** ninguna de la lista de 44 términos. "HTML" aparece solo como nombre de un bloque de WordPress ("Custom HTML"), que es como se llama en su menú.

Capturas: `docs/img/qa3/despues-shopify-1-inicio.png` a `despues-shopify-5-extras.png`, `despues-tiendanube-4-instalar.png` y `despues-woocommerce-4-instalar.png`.

![Paso 5, instalar](img/qa3/despues-shopify-4-instalar.png)

### Problemas que encontró esta auditoría (arreglados)

1. **Cargar la web dentro del pedido tardaba más de 4 minutos** (los embeddings gratis van limitados), y Render corta un pedido así. Ahora es un job con el avance en pantalla.
2. **La pantalla no se actualizaba sola al terminar.** Cambiaba solo el `#site` de la dirección, y eso no recarga la página. Ahora recarga.
3. **De una Tiendanube se leían solo 10 productos.** Ahora se leen hasta 150.
4. **Los números de "Where to click" y el color del paso actual no se veían,** por una variable de CSS que el panel no tiene.

### Pasos y minutos estimados para tener el agente atendiendo en la web, después

Los minutos de reloj incluyen dos esperas que no piden nada al cliente: la carga de la web (medida: 3 a 5 min) y el chequeo antes de salir (6 clientes simulados, unos 5 min, estimado). Mientras tanto, el cliente sigue con otro paso.

| Plataforma | Pasos | Minutos activos del cliente | Minutos de reloj | ¿Lo termina solo? | Antes |
|---|---|---|---|---|---|
| Shopify | 14 | 8–10 | 13–16 | **Sí**, con el bloque Custom Liquid; si su tema no lo ejecuta, "Check my installation" lo detecta y ofrece mandarlo al programador o al equipo | No (19 pasos, 30–40 min, bloqueado) |
| Tiendanube | 13 | 7–9 | 12–15 | **Sí**, con el botón "Chat with us" en el menú (todos los planes). La burbuja en todas las páginas sigue necesitando un cambio de diseño | No (21 pasos, 40–60 min, bloqueado) |
| WordPress / WooCommerce | 14 | 8–10 | 13–16 | **Sí** (Apariencia → Editor → Patterns → Footer → Custom HTML) | No (18 pasos, 30–40 min, bloqueado) |
| Wix | 13 | 7–9 | 12–15 | **Sí, con plan pago y dominio propio** (Wix no lo permite en otros) | No |
| Web cualquiera | 11 + programador | 6–8 | depende del programador | Con "Send these instructions to my developer" | No |

**Los pasos dentro del panel**, medidos: 10 clics y 7 campos desde el registro hasta tener la web cargada y las reglas guardadas. Después:

- probar 2 o 3 preguntas;
- "Run the pre-launch check";
- copiar el código;
- los 5 o 6 clics de su plataforma;
- "Check my installation";
- "Go live".

### Conectar la tienda para pedidos y WhatsApp, después

| | Antes | Ahora |
|---|---|---|
| Shopify, pedidos | Dev Dashboard, scopes, Client secret (+7 pasos, unos 25 min, no técnico: no) | **1 clic** ("Connect with one click", con la dirección `*.myshopify.com` leída de la web), cuando la app de la plataforma esté creada (ver el informe). Mientras tanto: "Our team connects it for you" (te llega un email) |
| Tiendanube, pedidos | App de Partners y token (no técnico: no) | **1 clic** por OAuth, cuando la app esté creada. Mientras tanto: el equipo |
| WooCommerce, pedidos | Solo con OpenAPI | Igual (falta el conector, decisión 105). El agente responde con productos y páginas, y el equipo conecta pedidos |
| WhatsApp | Formulario de Meta para desarrolladores | "In your pilot, our team connects WhatsApp for you." + botón que te avisa por email. La guía técnica sigue en Deploy |

**Meta de la PARTE 1:** menos de 15 minutos sin ayuda para Shopify, Tiendanube y WordPress, saliendo del panel solo para pegar el código.

- **Se cumple en minutos activos (7 a 10).**
- **En minutos de reloj queda en 12 a 16**, por las dos esperas.
- **Condición:** que el chequeo antes de salir pase. Con el modelo gratis no se midió su duración real (ver el informe).
