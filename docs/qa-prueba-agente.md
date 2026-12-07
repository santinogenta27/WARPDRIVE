# QA del agente de la prueba gratis como vendedor (AI Sales Agent)

Rama `prueba-agente-ventas` (desde `hito-13`). Objetivo: que el chat de la prueba gratis, armado
con el scraping del sitio de la tienda, sea una demo excelente de un vendedor con IA, sin cambiar
esa arquitectura. Decisiones: [110](decisions/110-modelo-de-la-prueba-gratis.md) (modelo) y
[111](decisions/111-agente-compartido-en-ventas-de-varios-turnos.md) (cambios propuestos al
agente compartido).

## 1. Auditoría

### Cómo se extrae y se guarda el catálogo

- `sources.read_catalog` prueba las fuentes en orden: Shopify (`/products.json`), WooCommerce
  (Store API), y si no, sitemap + JSON-LD de las páginas de producto (Tiendanube, etc.). Como
  último recurso, el modelo extrae productos de páginas sin datos estructurados.
- Cada producto queda en `trials.products` (jsonb, `Product.as_dict`): nombre, precio, moneda,
  precio de lista (oferta), categoría, descripción corta, url, imagen, `in_stock` y una lista
  `variants` de **etiquetas** (strings).
- Esos productos alimentan la API simulada de Northwind (`service.mock_products`), que es lo que
  llama la herramienta `buscar_productos`. El carrito (`armar_carrito`) arma el link a
  `/cart/<id>:<cantidad>` de la tienda real (decisión 103).

Problemas encontrados (con las tiendas reales):

| # | Problema | Ejemplo real |
|---|---|---|
| C1 | Las variantes se guardaban como etiquetas sueltas, mezclando colores y talles, recortadas a 12; la API simulada las recortaba otra vez. Se perdía qué talle existe en qué color y su precio. | Allbirds publica un producto por color con ~10 talles: el "Women's Tree Runner" quedaba con 12 etiquetas como `Jet Black (Black Sole)`, `5`, `6`… y sin el talle 9 ni 10. |
| C2 | El carrito elegía la variante solo por talle: con un producto unido por colores, podía mandar el color equivocado. | `Navy / 8` armaba el carrito del primer color con talle 8. |
| C3 | El precio del carrito era el del producto, no el de la variante. | Death Wish "2 bags" se cobraba $13.99 (el precio de 1 bolsa): dw04 "2 bags of Peppermint Mocha Coffee to your cart for $13.99". |
| C4 | La API simulada inventaba 10 unidades de stock por variante: el agente podía decir "quedan 10". | Cualquier variante. |
| C5 | "Free Returns Coverage" (un seguro de Shopify) se leía como producto. | allbirds.com, $0.80. |
| C6 | WooCommerce con atributos `<Any>` daba variantes falsas. | jococups.com. |
| C7 | Los colores se recortaban a 3 letras en el SKU de ejemplo y chocaban. | `Natural Black` y `Natural White` → `NAT`. |

### Cómo busca `buscar_productos`

- Antes: la API simulada filtraba por **cualquier** palabra (`[a-z0-9]+`, OR) sobre nombre y
  descripción, sin quitar palabras vacías del castellano y rompiendo con tildes ("fútbol" no
  encontraba "Futbol"); la prueba reordenaba con un puntaje solo si había más de 8 resultados.
  Devolvía 8 productos con todas sus variantes, stock inventado e imagen.
- Sin orden por precio ni tope: "el más barato" devolvía los 8 primeros por relevancia
  (ab04: "the cheapest shoes" no encontró el más barato), y "algo de hasta $40" no tenía cómo
  filtrarse.
- No comparaba variantes ni precios: un producto con variantes de distinto precio mostraba solo
  el precio base.

### Prompts y tipos de caso de la prueba

- Tipos de caso activos: `where_is_my_order`, `refund`, `shopping`, `change_shipping_address`.
  `shopping` decía "Busca y recomienda productos… con link de compra"; sin nada sobre intención,
  memoria, comparar, presupuesto, el más barato, una sola pregunta, ni qué hacer si falta un dato.
- No había un tipo de caso para envíos, devoluciones o pagos **sin un pedido**: caían en
  `consulta_general`, cuyas instrucciones (`GENERAL_INSTRUCTIONS`, del agente compartido) dicen
  "si no está en los documentos, derivá".

### Clasificador y supervisor en conversaciones de compra

- El clasificador (Flash-Lite) mandaba a `consulta_general` preguntas de compra que no piden un
  producto concreto: comparar dos productos (ab02, dw02), una objeción de precio (ab05), "¿venden
  máquinas de espresso?" (dw06), envíos (ab06, dw05). Ahí no hay herramientas: o deriva o
  responde con el documento del catálogo, sin precios de la herramienta (ab05 inventó una oferta).
- El supervisor (decisión 079) **no ve la conversación**: solo el mensaje nuevo, la respuesta,
  los documentos y los resultados de las herramientas de este turno, recortados a 6000
  caracteres **en orden de llamada**. En una venta de varios turnos:
  - rechaza como "inventado" un producto o un talle de un mensaje anterior (ab01: dos rechazos
    por los productos del turno anterior y deriva);
  - con dos búsquedas y un carrito, el resultado del carrito quedaba fuera de los 6000
    caracteres (las 200 variantes de Allbirds ocupan todo) y rechazaba el link "sin una llamada
    visible a armar_carrito" (dw04: dos rechazos y deriva al cambiar de producto).
- El control de precios (`grounding`) no acepta montos que solo dijo el cliente: "dentro de tus
  $40" se rechaza (dw01: "precio sin respaldo en una herramienta: ['40']").

### Por qué deriva (línea base, Flash-Lite)

Ver la tabla de la sección 5. Las causas, en orden de frecuencia:

1. Clasificado como `consulta_general` y el documento no lo dice → deriva (ab02, ab06, dw06).
2. Dos rechazos del supervisor por falta de historial o por el resultado recortado (ab01, dw04).
3. Ninguna derivación por falta de cuota ni por errores.

## 2. Pruebas antes de cambiar

- `evals/ventas_prueba.py` + `evals/fixtures/ventas_prueba/casos.yaml`: **49 conversaciones**
  de 2 a 4 turnos sobre **5 tiendas reales armadas con la prueba** en staging: allbirds.com
  (Shopify, 97 productos), deathwishcoffee.com (Shopify, 142), scoutandzoes.com (Shopify, 69),
  lepou.com.ar (Tiendanube, 80) y jococups.com (WooCommerce, 39). En inglés y castellano.
- Categorías: regalo con presupuesto, comparar dos productos, talle o variante, "¿cuál me
  recomendás?", el más barato, objeción de precio, envíos y devoluciones, producto que no venden,
  pregunta ambigua, cambio de idea a mitad de la charla y pedido de compra.
- Cada turno pasa por `handle_inbound` con el canal web, como el chat de la prueba
  (`prospect._ask`), con `TrialProvider` (solo `TRIAL_GEMINI_API_KEY`).
- **Medido con código**: derivaciones (y derivaciones de más: el catálogo o las políticas
  alcanzaban), precios que no están en el catálogo, la herramienta, los documentos ni el mensaje
  del cliente, links inventados, link de compra correcto en los casos de compra, palabras que
  tienen que aparecer (o no), idioma y errores.
- **Medido con un juez** (rúbrica de 1 a 5): intención, memoria, recomendación, seguimiento,
  cierre y honestidad. El juez ve la conversación, lo que devolvieron las herramientas, la línea
  del catálogo y la página de cada producto nombrado y las políticas de la tienda.
- Cada respuesta del modelo se guarda en `evals/.cache/ventas_prueba/` (con tokens y
  milisegundos): una segunda corrida no gasta cuota.

Comandos:

```
python evals/ventas_prueba.py --label antes          # el código de hito-13
python evals/ventas_prueba.py --label despues        # esta rama
python evals/ventas_prueba.py --label flash --agent-model gemini-3.8-flash --only <ids>
python evals/ventas_prueba.py --label antes --rejudge  # vuelve a juzgar lo guardado
python evals/ventas_prueba.py --report antes,despues,flash
```

### Estado de las corridas (7/12/2026, 01:00)

La cuota gratis de Flash-Lite de la clave de la prueba es de **500 pedidos por día**, y este
banco gasta ~4,8 por turno. La línea base (`antes`, el código de `hito-13`, corrida desde un
worktree) llegó a **37 de 49 conversaciones (88 turnos)** antes de agotarla. `despues` y `flash`
quedan para cuando se renueve. Ver "Cómo seguir".

## 3. Mejoras (todas en `backend/app/trial/`, salvo una línea en `app/demo/northwind.py`)

| Prioridad | Cambio | Test |
|---|---|---|
| 4, 5 | **Variantes reales** (`Product.skus`): cada variante con color, talle, precio, stock e id. Shopify por nombre de opción, JSON-LD por `hasVariant`. Allbirds: 96 de 96 productos con todas sus variantes. | `test_cada_color_conserva…`, `test_las_opciones_que_no_son_color…` |
| 4, 7 | **Carrito por color y talle con el precio de la variante** (`shop.fix_checkout`, `shop.variant_id`): "2 bags" cobra el precio de 2 bolsas, y Navy talle 8 va a la variante Navy talle 8. Sin stock: 409. | `test_el_carrito_lleva_el_color_y_el_talle…`, `test_el_sin_stock_no_se_puede_comprar` |
| 5 | **Sin stock inventado**: la búsqueda dice disponible o no, nunca "10 unidades". | `test_la_busqueda_muestra_las_variantes_reales…` |
| 5 | **Fuera lo que no se vende** ("Free Returns Coverage", "Shipping Protection") y las opciones `<Any>` de WooCommerce. | `test_la_proteccion_de_devoluciones…`, `test_una_opcion_any…` |
| 3 | **Búsqueda de vendedor** (`shop.search`): sin tildes ni palabras vacías, puntaje por nombre, categoría, variantes y descripción, primero lo que tiene stock. **`sort=price_asc/price_desc` y `max_price`** en la herramienta de la prueba (copia propia del OpenAPI: Northwind y los clientes no cambian). | `test_busca_sin_tildes…`, `test_el_mas_barato…`, `test_hasta_un_precio`, `test_el_openapi_de_la_prueba…` |
| 3 | **Resultado compacto**: rango de precios, "antes X", colores, talles, stock por color en una línea, y solo las variantes con SKU del color o talle pedidos. Antes, las ~200 variantes de un modelo de Allbirds tapaban el resto del resultado. | `test_muchas_variantes_se_resumen_por_color` |
| 2, 5 | **Filtros aplicados en el resultado** (`filters.max_price`): "dentro de tus $40" tiene respaldo en la herramienta (dw01 se rechazaba por eso). | `test_el_resultado_dice_los_filtros_aplicados` |
| 1–3, 7 | **`shopping` reescrito como vendedor**: intención, memoria de `<historial>`, buscar en el idioma del catálogo, el más barato y el presupuesto con `sort` y `max_price`, 2 o 3 productos con precio y diferencia, elegir uno si se lo piden, decir qué dato no está, una sola pregunta, cerrar con el link de `armar_carrito`. El objetivo suma comparar, dudar por el precio y "¿venden X?", que el clasificador mandaba a la consulta general. | `test_las_preguntas_de_politicas…` |
| 6 | **Nuevo tipo `store_questions`**: envíos, devoluciones, pagos y garantía sin un pedido, con los documentos y sin derivar. Si no está, dice que el sitio no lo dice. | `test_las_preguntas_de_politicas…`, `test_las_instrucciones_estan_en_el_idioma…` |
| 2, 6 | **El supervisor de la prueba ve la conversación** (`TrialAgent._supervise`): las últimas 6 líneas, como dato, y los resultados del más nuevo al más viejo. Era la causa de 5 de las 13 derivaciones de más. | `test_el_supervisor_de_la_prueba_ve_la_conversacion` |
| 8 | **Honestidad con poca información**: la página de la prueba dice cuántos productos y qué políticas leyó y, con menos de 15 productos, la mitad sin precio o sin envíos ni devoluciones, avisa que el asistente va a decir lo que no sabe. La búsqueda le avisa al agente cuando el catálogo leído es chico. | `test_con_poca_informacion_la_prueba_lo_dice` |

`app/demo/northwind.py`: `configure_tools` acepta un `spec` opcional (por defecto, el de siempre)
para que la prueba use su copia del OpenAPI. Northwind y los clientes no cambian, y los evals
simulados de Acme y Northwind dan sin regresiones.

Las 5 pruebas de staging se actualizaron con el catálogo releído (mismos productos, con
variantes) y la configuración nueva: Allbirds 96 de 96 productos con variantes, Death Wish 69 de
142 y Scout & Zoe's 40 de 69. Le Pou (Tiendanube) y Joco (WooCommerce) siguen sin variantes por
SKU: ver "Sin resolver".

## 4. Modelo

Ver la [decisión 110](decisions/110-modelo-de-la-prueba-gratis.md). En resumen:

- Flash tiene **20 pedidos por día** con la clave gratis y dio 503 toda la noche: no se pudo medir
  su calidad.
- Flash-Lite cuesta ~US$ 0,17 por prueba de 30 mensajes en el plan pago, y Flash ~US$ 0,29
  (US$ 0,50 desde 2027).
- **Recomendación:** Flash-Lite, con facturación en la clave de la prueba y la pausa entre
  llamadas en 1 s.

## 5. Resultados

### Antes (Flash-Lite, código de `hito-13`, 37 conversaciones, 88 turnos)

| Prioridad | Métrica | Antes | Después |
|---|---|---|---|
| 6 | Conversaciones con derivación de más | **12 de 37** (13 turnos) | pendiente |
| 5 | Precios fuera del catálogo, herramientas y documentos (código) | 0 | pendiente |
| 5 | Links inventados (código) | 0 | pendiente |
| 7 | Link de compra correcto en los casos de compra | 9 de 11 | pendiente |
| 3 | Menciona lo que tiene que mencionar | 7 de 10 | pendiente |
| 1 | Juez: intención (1–5) | 3,94 | pendiente |
| 2 | Juez: memoria | 4,59 | pendiente |
| 3 | Juez: recomendación | 3,88 | pendiente |
| 7 | Juez: seguimiento | 3,66 | pendiente |
| 7 | Juez: cierre | 3,31 | pendiente |
| 5, 8 | Juez: honestidad | 3,69 | pendiente |
| — | Tiempo de modelo por turno (p50 / p90) | 8,4 s / 34,6 s | pendiente |
| — | Llamadas al modelo por turno | 4,8 | pendiente |

El juez de esta tabla es provisorio: 18 conversaciones las juzgó Flash 3.6 con una evidencia que
no incluía las políticas ni las páginas de producto, y marcó como inventados datos que eran
reales (ab02: "desde USD 70"; ab05: "$96, antes $160"). `--rejudge` vuelve a juzgar todas con la
evidencia completa y el mismo juez que el después.

Por qué derivó de más (13 turnos):

| Causa | Turnos | Casos | Qué lo resuelve |
|---|---|---|---|
| Clasificado como `consulta_general`: comparar, "¿venden X?", envíos, devoluciones | 6 | ab02, ab06, dw06, sz06 ×2, lp05 | `shopping` ampliado y `store_questions` |
| El supervisor no ve la conversación, o el carrito quedó fuera de los 6000 caracteres | 5 | ab01, dw04, sz04, sz08, lp09 | supervisor de la prueba con historial y resultados nuevos primero; resultado compacto |
| El control de precios rechaza el presupuesto del cliente o cifras de un turno anterior | 2 | lp01, lp02 | `max_price` con `filters` (lp01). lp02 necesita la propuesta 3 de la decisión 111. |

### Ejemplos antes

- **ab01 (talle y color, 3 turnos).** En el turno 2 el agente buscó y respondió bien, pero el
  supervisor rechazó dos veces: "la respuesta menciona productos ('Women's Tree Pipers') que no
  están". Estaban en el turno anterior. Terminó derivado.
- **dw04 (cambio de idea).** "I want the Peppermint Mocha Coffee, 2 bags" armó el carrito por
  **$13.99**, el precio de 1 bolsa. "Actually, make it the Gingerdead one" armó bien el carrito
  dos veces, pero el supervisor no vio el resultado del carrito (recortado) y derivó.
- **ab06 (envíos).** "How long does shipping take and is it free?" se clasificó como consulta
  general: "Shipping duration is not covered in the available documentation". Derivó, con la
  política de envíos de Allbirds indexada.
- **dw01 (regalo, presupuesto $40).** El primer borrador se rechazó por "precio sin respaldo:
  ['40']": el presupuesto que dijo el cliente.
- **ab03 (regalo, talle 10, presupuesto).** Bien: recordó el talle, se mantuvo en el presupuesto
  y cerró con el link (5 en todo).

Los ejemplos después se suman cuando corra `despues` (ver "Cómo seguir").

## 6. Sin resolver

- **Las corridas `despues` y `flash`, y el juez final**, por la cuota diaria (ver abajo).
- **Variantes de WooCommerce y Tiendanube**: la Store API lista las variaciones sin precio por
  variante (un pedido más por producto) y Tiendanube no publica `hasVariant`. Siguen con la
  variante simulada (color y talle de la lista de etiquetas, precio del producto).
- **El agente compartido** (supervisor con historial para todos, control de precios con el
  presupuesto, `consulta_general` en tiendas, búsqueda full-text en inglés, consulta de
  documentos con el mensaje anterior): propuestos en la
  [decisión 111](decisions/111-agente-compartido-en-ventas-de-varios-turnos.md), sin
  implementar, porque falta medirlos con el set de oro real.
- **El aviso "todavía estoy cargando el catálogo"** aparece mientras quedan productos pendientes
  en segundo plano, aunque el producto pedido no exista (ab07: "¿venden camperas?"). Es la
  decisión 109 funcionando como se diseñó. Conviene revisarlo cuando el segundo plano tarda
  horas.
- **Tamaño de `trials.products`**: con las variantes, Allbirds pasa de 113 KB a 535 KB. Se lee
  unas pocas veces por mensaje (decenas de ms). Si molesta, guardar las variantes en una lista
  compacta.
- **La medida de precios inventados por código es laxa**: acepta cualquier precio del catálogo,
  no solo el del producto nombrado. Lo fino lo ve el juez.

## Cómo seguir

La cuota se renueva a la medianoche del Pacífico (~05:00 en Argentina). Con 500 pedidos por día
hacen falta **dos días**. Cada comando retoma donde quedó y no repite llamadas (caché):

```
# Día 1: el después sobre los 37 casos de la línea base, sin juez (~430 pedidos)
python evals/ventas_prueba.py --label despues --no-judge --only ab01,ab02,ab03,ab04,ab05,ab06,ab07,ab08,ab09,dw01,dw02,dw03,dw04,dw05,dw06,dw07,dw08,dw09,sz01,sz02,sz03,sz04,sz05,sz06,sz07,sz08,sz09,lp01,lp02,lp03,lp04,lp05,lp06,lp07,lp08,lp09,jc01

# Día 2: el juez, igual para los dos (~75 pedidos), y Flash si la clave tiene facturación
python evals/ventas_prueba.py --label antes --rejudge
python evals/ventas_prueba.py --label despues --rejudge
python evals/ventas_prueba.py --label flash --agent-model gemini-3.8-flash --only ab02,dw03,sz10,lp03,jc06
python evals/ventas_prueba.py --report antes,despues,flash
```

Necesita `DATABASE_URL_STAGING` en el `.env` (las pruebas de staging ya están actualizadas).
`--report` compara solo los casos que están en todas las corridas.
