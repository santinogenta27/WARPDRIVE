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
