# 104 — Asistente "Go live" para clientes no técnicos (Hito QA 3, parte 1)

**Contexto.** La auditoría de `docs/qa3-conexion.md` encontró que un dueño de tienda que no sabe programar no llega solo a tener el agente atendiendo en su web.

- **Salir en vivo exige el reporte de preparación,** que solo se arma con el historial de chats o tickets (decisión 056). Sin historial, el último paso queda bloqueado.
- **Lo que el agente sabe empieza por "subí tus archivos".** Leer la web lee solo páginas: no carga el catálogo, cosa que la prueba gratis sí hace.
- **El chat no aparece si el cliente no carga su dominio a mano** en "Allowed domains".
- **Los pasos están repartidos en seis pantallas,** con contadores distintos ("0 of 6", "0 of 4").
- **El texto tiene jerga:** API, token, `</body>`, webhook, subdomain.

La spec no define un recorrido guiado ni cómo sale en vivo una empresa sin historial.

## Opciones

1. **Corregir cada pantalla por separado.** Menos código, pero el cliente sigue sin un camino único.
2. **Un asistente nuevo, `/panel/go-live`, que arma el camino con lo que ya existe.** Deploy queda como pantalla avanzada.
3. **Rehacer Deploy como asistente.** Rompe lo que ya usan los que conectan su sistema por API, y sus tests.

**Recomendación: la 2.**

## Qué se decidió

**Cinco pasos, siempre en este orden,** con un check verde en cada uno, "Step N of 5", los minutos que faltan y qué sigue:

| Paso | Hecho cuando | Qué hace el cliente |
|---|---|---|
| 1. Your store or website | La web quedó cargada | Pega la dirección de su web |
| 2. What your agent knows | Hay al menos un documento listo | Revisa qué encontramos y pega lo que falte |
| 3. Rules | Guardó el horario o el email de avisos | Elige días y horario, y a quién avisar |
| 4. Try it | Su agente respondió en el chat de prueba y pasó el chequeo antes de salir | Escribe como un cliente y corre el chequeo |
| 5. Install | Salió en vivo | Copia el código, lo pega en su plataforma, lo comprueba y sale en vivo |

- **El paso actual es el primero que no está hecho.** Los hechos se ven cerrados con su resumen, y se pueden abrir para cambiarlos.
- **Minutos que faltan:** una estimación fija por paso (2, 3, 2, 4 y 5 minutos), sumando los que faltan.

### Paso 1: la web carga todo sola (`app/companies/site_import.py`)

Reúsa las piezas de la prueba gratis (decisión 101) y de Knowledge (decisión 088):

1. Normaliza la dirección (`normalize_site`), abre el sitio con el cliente seguro (decisión 076) y detecta la plataforma: Shopify, Tiendanube, WooCommerce, Wix, Squarespace u otra.
2. Lee el catálogo por la fuente pública de la plataforma (`sources.read_catalog`) y lo indexa como un documento "Catalog" con nombre, precio, stock y link.
3. Lee las páginas del sitio con `knowledge.sync`: las de ayuda y políticas, primero. Quedan en Knowledge como "Your website", con la sincronización semanal.
4. Agrega el dominio, con y sin `www.`, a los dominios permitidos del chat: el cliente no los escribe.
5. Guarda en `tenants.settings.site` la plataforma, la cantidad de productos y páginas y qué políticas encontró (envíos, devoluciones, pagos, preguntas frecuentes, contacto).

**Corre en segundo plano**, como un job (`site_import`) del worker de la API. Leer la tienda lleva unos 20 s. Indexar 150 productos y 30 páginas con embeddings gratis llevó más de 4 minutos en la auditoría con deathwishcoffee.com, y un pedido web tan largo se corta.

- Mientras tanto, el paso 1 dice "Reading" y la página se actualiza sola (consulta `/panel/go-live/site/status` cada 5 s). El cliente puede seguir con las reglas.
- Si falla, explica el motivo en simple y ofrece WhatsApp. Una carga "leyendo" por más de 20 minutos se da por fallida.
- Correrlo de nuevo reemplaza lo anterior sin duplicar: las páginas van por URL y el catálogo por su `source`.

### Paso 2: lo que el agente sabe

- Muestra los productos y las páginas que encontramos.
- Lista las cinco políticas que más preguntan los clientes (envíos, devoluciones y cambios, medios de pago, horarios y contacto, preguntas frecuentes), con un check verde si la encontramos y un aviso si no.
- **Pegar el texto:** para lo que falta, un cuadro "Paste it here" crea un documento con ese título. No hace falta tener un archivo. Subir archivos sigue en Knowledge.

### Paso 3: reglas

El formulario de horario y email de avisos, el mismo de Agent → Rules. Guarda y vuelve al asistente (`volver=go-live`).

### Paso 4: probarlo y el chequeo antes de salir

- El chat de prueba de la empresa en la página, con tres preguntas sugeridas: un producto encontrado, envíos y devoluciones.
- **Pre-launch check:** una simulación de 6 clientes (decisión 080), 3 veces cada uno. Es el reemplazo del reporte de preparación para quien no tiene historial.

**Salir en vivo sin historial.** `go_live.readiness`:
- Si hay reporte de preparación, manda el reporte (como hasta ahora).
- Si no hay, usa la última simulación terminada. Queda "listo" si el pass^3 es de al menos el umbral (`GO_LIVE_MIN_RESOLUTION`, 60 %), el mismo umbral que el reporte. No se baja.
- Los ataques se siguen frenando en código (guardián, decisiones 013 y 048), con o sin reporte.

### Paso 5: instalar y salir en vivo

- **El código para copiar,** con la guía de la plataforma detectada abierta y las demás a un clic. Las guías nuevas están escritas en palabras simples y tienen ilustraciones numeradas.
- **"Send these instructions to my developer"** y **"Check my installation"** (decisión 106).
- **El botón "Go live",** cuando el chequeo antes de salir pasó.

### En todas las pantallas del asistente

- **Sin jerga.** Donde hace falta un término, un "What's this?" de una línea (`<details>`).
- **Si algo falla,** el aviso explica qué pasó en simple y ofrece "Talk to our team on WhatsApp" (`https://wa.me/5491128492480`).
- **La portada.** "Get started" lleva al asistente: cada paso de los primeros pasos enlaza al paso del asistente.
- **El menú.** "Go live" va arriba de Deploy. Deploy sigue para conectar la tienda por API, las acciones y WhatsApp.

## Qué no cambia

- La conexión de la tienda para pedidos sigue en Deploy (decisión 105 para el clic único).
- Los permisos de las herramientas siguen en el guardián.
- La lectura de la web no manda nada a un modelo, salvo los embeddings. El catálogo se lee por las fuentes públicas, sin el modelo de respaldo de la prueba: en el panel, una tienda sin catálogo público se queda con sus páginas. Las páginas se guardan igual que con "Find pages" de Knowledge.
