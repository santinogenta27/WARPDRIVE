# 106 — Guías visuales, "Send to my developer" y "Check my installation" (Hito QA 3, parte 1)

**Contexto.**

- **Las guías de instalación de Deploy** (decisiones 053 y 086) son texto con nombres técnicos: `theme.liquid`, `</body>`, Google Tag Manager.
- **"Check installation"** dice qué falta con la misma jerga.
- **El pedido:** guías visuales numeradas, un botón para mandarle las instrucciones al programador, y una comprobación que confirme que el chat aparece y responde, o explique en simple qué falta.

## Opciones para las guías

1. **Capturas reales del admin de cada plataforma.** No hay cuentas de prueba de Shopify, Tiendanube, Wix ni Squarespace. Además, las capturas envejecen con cada cambio de diseño de la plataforma.
2. **Un recorrido visual "Where to click".** Los botones que hay que tocar, en orden y numerados, con los nombres que muestra la plataforma, arriba de los pasos escritos. Se arma en código, sin imágenes.

**Recomendación: la 2 ahora.** Las capturas reales quedan como pendiente: se suman con la primera cuenta de prueba de cada plataforma.

## Qué se decidió

### Guías

- **Por plataforma,** en `app/panel/golive_guides.py`: Shopify, Tiendanube, WordPress/WooCommerce, Wix, Squarespace y cualquier otra web. Cada una tiene el recorrido "Where to click" y los pasos numerados en palabras simples.
- **La guía de la plataforma detectada** (decisión 104) va abierta y primera.
- **Shopify:** **Customize → Footer → Add section → Custom Liquid**, el editor visual del tema. No se toca el código del tema. Si un tema no ejecuta el código en ese bloque, "Check my installation" lo detecta y ofrece mandárselo al programador o al equipo.
- **Tiendanube:** un botón **"Chat with us"** en el menú (**Tienda online → Menús → + Agregar link → URL**). Anda en todos los planes y no lleva código. "Check my installation" lo reconoce como instalado (`linked`).

### Send these instructions to my developer

- Un email en texto plano para el programador, con:
  - la línea de código;
  - los pasos de la plataforma detectada;
  - la nota de los dominios permitidos;
  - el link para comprobarlo.
- Va con copia al usuario que lo pidió.
- Tope de 5 por empresa y por día (`settings.developer_sent`), para que no sirva para mandar correo a cualquiera.

### Check my installation

`deploy.check_install` lee la página de inicio de los dominios de la empresa (solo direcciones públicas, decisión 076) y responde una de estas:

| Resultado | Qué le decimos |
|---|---|
| El chat cargó desde su dominio y está en vivo | "Done! Your chat shows up on X and answers your customers." |
| El chat cargó, pero todavía no salió en vivo | "Your chat is installed on X. It stays hidden for customers until you go live (step 4 below)." |
| El código está, pero el chat todavía no cargó | "Open your website once in your browser and check again." |
| Hay un link a la página del chat | Instalado como botón del menú |
| **Nuevo:** la tienda tiene contraseña (`/password` de Shopify) | "Your store is password protected… Remove the password when you open your store and check again." |
| El código no está | "Follow the steps for your store, click Save or Publish, and check again." |
| La web no abre | "Check that your website is online." |

- **Que el chat responde** se confirma con el pedido del chat desde el dominio (`widget_seen`): ese pedido solo se acepta si el dominio está permitido. A eso se suma el estado en vivo.
- **No se manda un mensaje de prueba al agente:** gastaría modelo en cada comprobación, y el chequeo antes de salir (decisión 104) ya prueba las respuestas.
- **Cada error** ofrece "Talk to our team on WhatsApp" (decisión 104).

## Sin verificar

- Que el bloque **Custom Liquid** ejecute scripts en todos los temas de Shopify. En Dawn y en los temas Online Store 2.0, sí, según la comunidad de Shopify. Hay reportes de temas que lo limpian.
- Los nombres de menú de Wix (**Settings → Custom Code**, **Body - end**) y de Squarespace (**Code Injection**) salen de su ayuda pública. No se probaron con una cuenta.
- WordPress: **Appearance → Editor → Patterns → Footer** en temas de bloques, y **Widgets** en los clásicos.
