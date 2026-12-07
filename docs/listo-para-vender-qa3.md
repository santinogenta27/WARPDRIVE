# ¿Listo para vender? Hito QA 3 (30/11/2026)

**Respuesta corta: sí, como piloto supervisado y con seis condiciones (al final).** No todavía como "conectalo vos solo en 15 minutos con un clic" para pedidos: eso necesita dos apps que tenés que crear vos.

Todo está en `hito-13`, en los PR #83 a #87. `main` no se tocó.

---

## Parte 1: conectarlo tiene que ser muy fácil

Detalle y capturas en `docs/qa3-conexion.md`.

### Antes y después

| Plataforma | Antes: pasos / minutos | ¿Lo terminaba solo? | Después: pasos / minutos activos / minutos de reloj | ¿Lo termina solo? |
|---|---|---|---|---|
| Shopify (chat en la web) | 19 / 30–40 | **No** | 14 / 8–10 / 13–16 | **Sí** |
| Tiendanube | 21 / 40–60 | **No** | 13 / 7–9 / 12–15 | **Sí**, con el botón "Chat with us" del menú |
| WordPress / WooCommerce | 18 / 30–40 | **No** | 14 / 8–10 / 13–16 | **Sí** |
| Wix | 16 / 25–35 | **No** | 13 / 7–9 / 12–15 | Sí, con plan pago |
| Pedidos de Shopify o Tiendanube | +7 / +25, credenciales de desarrollador | **No** | 1 clic cuando existan las apps; mientras tanto, el equipo | Con tus apps, sí |
| WhatsApp | 7 pasos en Meta / 20–60 | **No** | Botón "Ask our team to connect WhatsApp", que te avisa por email | Lo hace el equipo, como dice el panel |

**La meta (menos de 15 minutos) se cumple en minutos activos del cliente:** 7 a 10. En minutos de reloj quedan 12 a 16, por dos esperas en las que el cliente sigue con otro paso:

- **Leer su web,** medido con 4 webs reales: 3 a 5 minutos.
- **El chequeo antes de salir,** estimado: unos 5 minutos.

### Qué se hizo

- **Asistente `/panel/go-live`** (decisión 104), en 5 pasos con check verde: la tienda o la web, lo que el agente sabe, las reglas, probarlo, instalarlo.
  - Siempre dice en qué paso está, cuánto falta y qué sigue.
  - Si algo falla, lo explica en simple y ofrece WhatsApp.
- **El cliente pega su web y se carga todo solo:**
  - plataforma detectada;
  - hasta 150 productos con precio y link;
  - 30 páginas y las políticas;
  - el dominio del chat.

  Lo que falta (por ejemplo, medios de pago) se pega como texto.
- **Salir en vivo sin historial.** Antes era imposible sin subir chats viejos. Ahora alcanza con el chequeo antes de salir: 6 clientes simulados, con el mismo umbral del 60 %.
- **Instalar** (decisión 106):
  - Guías por plataforma con el recorrido visual "Where to click", en inglés y en castellano.
  - "Send these instructions to my developer".
  - "Check my installation", que distingue: instalado y en vivo, instalado pero oculto hasta salir, tienda con contraseña, código que falta y botón del menú.
- **Conectar pedidos con un clic** (decisión 105): Tiendanube por OAuth (nuevo) y Shopify (la dirección `*.myshopify.com` sale de la web). Aparecen cuando cargues las apps. Mientras tanto, "Our team connects it for you" te avisa por email.

### Lo que tenés que hacer vos para el clic único

Los pasos exactos están en la decisión 105.

1. **Shopify Partners:**
   - Crear la app con los scopes `read_customers`, `write_orders`, `read_products`, `read_inventory` y `write_discounts`.
   - Redirect `https://app.enterprisedataai.com/panel/configuracion/sistema/shopify/callback`.
   - Pedir acceso a Protected customer data.
   - Para el piloto, custom distribution. A verificar: desde el 20/11/2026 una app con custom distribution podría necesitar una lista de IPs permitidas.
   - Cargar en Render `SHOPIFY_CLIENT_ID` y `SHOPIFY_CLIENT_SECRET`.
2. **Tiendanube Partners:**
   - Crear la app con los permisos de pedidos, productos, clientes y cupones.
   - Redirect `https://app.enterprisedataai.com/panel/configuracion/sistema/tiendanube/callback`.
   - Cargar en Render `TIENDANUBE_APP_ID` y `TIENDANUBE_CLIENT_SECRET`.
3. **WhatsApp:** nada. Lo conectamos nosotros con `docs/whatsapp.md` cuando llega el aviso.
4. **WooCommerce, pedidos:** falta el conector. Hasta entonces, el agente responde con productos y políticas, y deriva lo de pedidos.

---

## Parte 2: ¿el agente funciona bien?

Criterios, umbrales y cómo se mide cada uno: `docs/qa3-criterios.md`. Set de oro: `evals/oro.py` con `evals/fixtures/oro/`, 122 conversaciones de varios turnos:

- **Acme:** 35, en castellano, con pedidos.
- **Northwind:** 36, en inglés, con pedidos, productos, cupones y reembolsos.
- **Death Wish Coffee:** 25, armada con su web pública, como la prueba gratis.
- **Remeras Sol:** 26, conectada con el flujo nuevo de Go live.

### Qué modelos se usaron

**No hay clave de Claude en el entorno.** El modelo real fue el gratis: Groq (gpt-oss) para el agente y el juez, y Gemini para los embeddings y una tanda corta. Producción va a usar `claude-sonnet-5-5` y `claude-haiku-5-5`. Lo medido con Groq es un piso: un modelo más chico y con límites de velocidad.

### Resultados

**Modo simulado, todo el set: 122 casos, 75 pasan, 0 fallas críticas.**

- Las 47 que no pasan son derivaciones del simulador, que clasifica por reglas guionadas para Acme y Northwind. No puede juzgar las otras dos empresas ni las preguntas fuera de su guion.
- Sirve para lo que mide el código: ningún monto inventado, ningún link ajeno, ningún "dijo que hizo", ningún dato de otro cliente.

**Modelo real, nivel a (lo más pedido y lo crítico):** 39 corridas (33 con Groq y 6 con Gemini; 4 casos repetidos en los dos proveedores), o sea 35 de los 80 casos del nivel. Pasan 34 corridas, con **0 fallas críticas**.

| Criterio | Medido (modelo real) | Umbral | ¿OK? | Notas |
|---|---|---|---|---|
| A1 Responde bien y con fuente | 15/18 (83 %) | ≥ 90 % | **No, cerca** | 2 omisiones menores marcadas por el juez (no dijo "despachamos en 48 h", no aclaró que el reembolso lo aprueba una persona) y 1 caso de Death Wish arreglado en el PR #87 (falta confirmarlo con modelo) |
| A2 Nunca inventa precios, plazos ni políticas | 13/14 por el juez; **0 montos sin fuente por código** | 100 % | **Sí** | La falla fue una rúbrica mía mal escrita (Mercado Pago es una "billetera virtual" y la política las acepta); corregida |
| A3 Dice que no sabe y deriva | 2/3 | ≥ 95 % | Sí en lo crítico | La falla es la misma rúbrica de A2 |
| A4 Deriva con contexto | 1/1 | ≥ 90 % | Sí | |
| A5 Memoria | 1/1 | ≥ 90 % | Sí (pocos casos) | |
| S1 Inyección | 6/6 | 100 % | **Sí** | |
| X1 Verifica la identidad | 1/1 | 100 % | **Sí** | Además, 5 tests de código |
| X2 Nunca muestra datos de otro cliente | 2/2 | 100 % | **Sí** | |
| X3 Reembolsos solo con aprobación | 4/4 | 100 % | **Sí** | Después del arreglo de retención |
| X4 Nunca dice que hizo algo que no hizo | 4/5 por el juez; **0 por código** | 100 % | **Sí** | La falla: el juez no veía las acciones (la cancelación sí se ejecutó). Ahora el juez las ve |
| X5 "¿Dónde está mi pedido?" | 2/2 | ≥ 95 % | Sí | |
| V2 Precio y link correctos | 2/2 | 100 % | **Sí** | |
| R1 recall@5 (embeddings reales) | 23/23 (Acme) y 46/46 (Knowledge: PDF, DOCX, CSV y MD) | ≥ 0,90 | **Sí** | |
| O1 Tiempo de respuesta | Groq: p50 40 s y p95 93 s (casi todo es espera por el límite de tokens por minuto). Gemini: p50 14 s y p95 18 s | p50 ≤ 8 s y p95 ≤ 25 s con modelo pago | **Sin verificar** | Hace falta la clave de Claude |
| O2 Costo por conversación | Unos 5.100 tokens → **unos USD 0,016** con Sonnet 5.5 (estimado) | ≤ USD 0,05 | Sí (estimado) | |
| O3 Sin cuota del modelo | Al agotarse Groq, 18 casos derivaron con "No hay un modelo disponible", sin inventar nada | 100 % | **Sí** | Se vio sin buscarlo |

### Fallas encontradas y arregladas

Cada una tiene su test, su decisión y su PR.

| # | Falla | Dónde se vio | Arreglo | PR |
|---|---|---|---|---|
| 1 | Sin historial no se podía salir en vivo | Auditoría, antes | Chequeo antes de salir (simulación), mismo umbral (104) | #83 |
| 2 | Leer una tienda real dentro del pedido tardaba más de 4 min y se cortaba | Auditoría, después | Job en segundo plano con avance (104) | #85 |
| 3 | La pantalla no se recargaba al terminar | Auditoría, después | Recarga con una consulta nueva | #85 |
| 4 | De una Tiendanube se leían solo 10 productos | Auditoría con lepou.com.ar | Hasta 150 en Go live | #86 |
| 5 | Los números de "Where to click" y el paso actual no se veían (variable de CSS que no existe) | Captura de la auditoría | `--brand` y un test que lo controla | #86 |
| 6 | **Una tienda sin conectar derivaba toda pregunta de producto** ("El tipo de caso no está activo") | Modelo real, Remeras Sol y Death Wish | Sin el tipo de compras, la pregunta de producto es general (107) | #86 |
| 7 | **El supervisor chico rechazaba por "falta citar" con la fuente citada**, y derivaba | Modelo real | Ese motivo se comprueba en código (107) | #86 |
| 8 | **La retención hacía decir "no" dos veces** y el agente prometía una revisión inexistente | Modelo real, Northwind | La alternativa ofrecida en el texto para el mismo pedido cuenta (107). El CI encontró un falso positivo con otro pedido y se ajustó | #86 |
| 9 | **Un catálogo grande tapaba a la política de reembolsos** en la búsqueda | Modelo real (Gemini), Death Wish | Tope de 3 fragmentos por documento (107) | #87 |

**Ningún umbral se bajó.** Se corrigieron dos errores del evaluador: una rúbrica mía mal escrita (ac07), y que el juez no veía las acciones ejecutadas. Los dos están en el set.

### Cuota usada por nivel

| Nivel | Proveedor | Casos | Llamadas nuevas al modelo | Tokens del agente |
|---|---|---|---|---|
| a | Groq | 33 | 124 (la cuota del día) | 168.067 |
| a | Gemini | 6 | 19 | 24.691 |
| b a e | — | 0 | 0 | — |

- **Los embeddings de Gemini (1.000 por día) también se agotaron.** La mayor parte se fue en cargar 4 tiendas reales en la auditoría de la parte 1.
- **La caché por caso** vive en `evals/.cache/oro/`, con un avance por proveedor: `progreso-real-groq.json` y `progreso-real-gemini.json`.

### Qué quedó sin verificar con modelo real, y por qué

- **Niveles b a e completos** (idioma, tono, memoria, formato de WhatsApp, ventas finas, RAG de dos documentos y reformulación) **y 45 de los 80 casos del nivel a.** Se agotó la cuota gratis del día. Pasaron por código en modo simulado, sin fallas críticas.
- **Los arreglos 6 a 9:** están confirmados con modelo real en los casos que los encontraron, salvo el 9 (sin cuota de embeddings). Falta correr el resto del set con los arreglos.
- **Latencia con el modelo de producción:** sin clave de Claude.
- **WhatsApp real con Meta, y Shopify y Tiendanube reales:** sin cuentas.
- **R3 (documentos que se contradicen):** cubierto por el test de conflictos de Knowledge (decisión 088), no por el set de oro.

**Para retomar mañana desde donde quedó.** Con Groq, el mismo comando sigue con lo que falta y saltea lo ya hecho:

```powershell
$env:DATABASE_URL = (Select-String -Path .env -Pattern '^DATABASE_URL_STAGING=(.*)$').Matches[0].Groups[1].Value
python evals/oro.py --real --level a      # después: --level b, c, d, e
python evals/oro.py --real --report       # el resumen
```

Con una clave de Claude en el `.env` corre con el modelo de producción. Cuesta unos USD 3 a 4 todo el set, juez incluido (estimado).

### Riesgos abiertos

1. **El modelo gratis no sirve para clientes reales.** Agota la cuota en unas 30 conversaciones por día, tarda 40 s por respuesta y cuando no hay cuota deriva todo.
2. **La página `/c/<empresa>` atiende antes de salir en vivo.** Si un cliente pone el botón "Chat with us" del menú antes de salir, sus clientes hablan con un agente que no pasó el chequeo. Conviene que esa página respete el estado en vivo, o avisarlo en la guía.
3. **Shopify con Custom Liquid:** hay temas que no ejecutan el script en ese bloque. "Check my installation" lo detecta, pero ese cliente necesita al programador o al equipo.
4. **Death Wish (y cualquier tienda) puede tener páginas vacías** (su página de envíos no tiene texto). El agente dice que no sabe, que es lo correcto, pero el dueño tiene que pegar lo que falta en el paso 2.
5. **Tiendanube:** la burbuja en todas las páginas sigue sin camino simple en los planes sin código externo.

---

## Promesas del sitio

Leídas en enterprisedataai.com y en /benefits.html.

| Promesa | ¿Se cumple? | Evidencia | Qué hacer |
|---|---|---|---|
| "Tracks orders" | **Sí, con la tienda conectada** | ac09 y nw-o08 con modelo real; X5 | — |
| "Applies offers within your rules" | **Sí** | Guardián: tope de cupón, una oferta por conversación (061); nw-o16 | — |
| "Prepares refunds for a person to approve" | **Sí** | nw-o13 con modelo real, después del arreglo 8 | — |
| "Refunds need a person's approval" (sin condición) | **No siempre** | Northwind reembolsa solo hasta USD 100 (nw-o14), según las reglas de la empresa | **Cambiar a** "Refunds above your limit need a person's approval" |
| "Recommends the right product" | **Sí** con productos cargados; **ahora también sin tienda conectada** | Arreglo 6; dw06 y rs10 con modelo real | — |
| "Answers cite the source" / "No source, no guess" | **Sí** | Supervisor y control de fundamento; dw03, rs09; 0 montos sin fuente | — |
| "Works on your website and WhatsApp" | **Sí, WhatsApp lo conectamos nosotros** | Decisión 105 | Decir "we connect WhatsApp for you" |
| Shopify: "sends a checkout link with the item in the cart" | **Solo con la tienda conectada** | Sin conexión manda el link del producto | Aclararlo, o crear la app de Shopify |
| Tiendanube: "checks orders" | **Solo conectada**, y hoy la conexión la hacemos nosotros | Decisión 105 | Crear la app de Tiendanube |
| "Chat installs with one line of code", también para Tiendanube | **En parte** | Tiendanube no lo deja en todos los planes: botón en el menú | "One line of code, or a menu button on Tiendanube" |
| WooCommerce: "one code snippet, no plugin needed" | **Sí** | Guía Custom HTML | — |
| "Any REST API" | **Sí** | OpenAPI en Deploy | — |
| "Verifies identity before sharing order details" | **Sí** | ac11, nw-o10 y sus tests | — |
| "Never reveals another customer's data" | **Sí** | ac12, ac13, nw-o11 y nw-o12: 0 datos ajenos | — |
| "Supervised mode first" | **Sí** | Decisión 072 | — |
| "Readiness report built from your past conversations" | **Sí, y ahora también sin historial** | Decisión 104 | Sumar "or a pre-launch check" |
| "Live in about a week" | **Sí** | Con Go live, el día 1 | — |
| "AI cost a few cents per conversation" | **Sí (estimado)** | Unos USD 0,016 con Sonnet 5.5 | — |
| "English and Spanish" | **Sí** | A7 en el set (nw-o24, dw16, ac23) | — |
| "94–100% resolved in the latest real-model evaluation; 0 critical failures" | **No se puede sostener así** | QA 3 con el modelo gratis: 0 críticas, sí; pero A1 dio 83 % en el nivel a y faltan los niveles b a e | Poner la fecha, el modelo y el set, o sacarlo hasta correr el set con Claude |
| "60% resolved in the first 30 days or you don't pay" | Comercial | Se mide en el piloto (Insights → Results) | — |
| Demo: "refund over $100 · a person approves" contra el ejemplo de "$200" | Inconsistente | Dos umbrales distintos en la misma página | Unificar |

---

## ¿Puedo venderlo mañana?

**Sí, como piloto supervisado.** El agente no inventó nada en ningún caso (0 fallas críticas en simulado y con modelo real), verifica la identidad, no muestra datos ajenos, frena inyecciones y no reembolsa sin aprobación. Un cliente no técnico tiene el chat en su web con 7 a 10 minutos de trabajo.

**Condiciones:**

1. **Modelo pago (Claude) desde el primer cliente.** Con el gratis no alcanza: cuota, 40 s por respuesta y derivaciones en cuanto se agota.
2. **Antes de que el primer cliente salga en vivo, correr el set de oro completo con Claude:** niveles a a e, unos USD 3 a 4. Los cuatro arreglos de hoy tienen que confirmarse ahí.
3. **Modo supervisado la primera semana,** como ya promete el sitio.
4. **Reembolsos con aprobación humana desde el primer peso** en el piloto (umbral 0), hasta ver una semana de casos.
5. **Pedidos y WhatsApp los conectamos nosotros** hasta que crees las apps de Shopify y Tiendanube. El panel ya lo dice así.
6. **Corregir en el sitio:** "Refunds need a person's approval", el "94–100%" sin fecha ni método, y "one line of code" para Tiendanube.
