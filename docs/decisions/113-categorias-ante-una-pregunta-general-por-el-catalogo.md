# 113 — Las categorías de la tienda ante una pregunta general por el catálogo (prueba gratis)

## Contexto

Caso real (Brooklinen): después de hablar de una colección, el visitante preguntó "que productos
tenes?" y el agente de la prueba repitió la misma colección en lugar de contar qué vende la tienda.

Se pidió que, ante una pregunta general por el catálogo ("¿qué productos tenés?", "what do you
sell?"), el agente de la prueba responda siempre con las categorías principales de la tienda (4 a 6,
del catálogo leído, sin precios) y pregunte qué busca. Si la conversación venía de una colección, la
menciona en una línea antes de las categorías. Solo la prueba: el agente de clientes no cambia.

Lo que la spec no define:

1. **Dónde se resuelve.** Las instrucciones de los tipos de caso se guardan en la base al armar
   cada prueba (`northwind.configure_tools`): un cambio en `shopping.yaml` no llega a las pruebas ya
   armadas (las de los prospectos ni las del banco de staging), y depende de que el modelo lo siga.
2. **De dónde salen las categorías.** El campo `category` de las tiendas reales es muy desparejo
   (staging, 7/12/2026): Death Wish tiene 11, Scout & Zoe's 8 y JOCO 6, pero Allbirds tiene 3
   (Shoes, Socks, Apparel) y Le Pou (Tiendanube) ninguna.

## Opciones

- **A. Instrucción en `shopping.yaml`.** Simple, pero no llega a las pruebas armadas y el modelo
  puede seguir repitiendo la colección (que es justo el error).
- **B. En código, en `TrialAgent`.** La pregunta general se reconoce con una expresión regular
  acotada (el mensaje entero es la pregunta); la respuesta se arma con el catálogo leído, sin
  llamar al modelo. Vale para todas las pruebas desde el próximo mensaje.
- Para las categorías: **solo el campo `category`** (Allbirds mostraría 3, Le Pou ninguna) o
  **completar con los nombres** de los productos cuando falta la categoría.

## Recomendación (la que se implementó)

**B**, en `app/trial/overview.py` y `TrialAgent._respond_with_model`. El agente de clientes y
`loop.py` no cambian.

- **La pregunta:** solo un mensaje que es la pregunta general ("¿qué productos tenés?", "¿qué más
  venden?", "what do you sell?", "what products do you have?"). "Do you sell espresso machines?" o
  "what do you have for espresso?" siguen por el camino de siempre.
- **Las categorías:** las del campo `category`, sin las que no se venden (`catalog.discard_reason`:
  tarjetas de regalo, protección de envío), ordenadas por cantidad de productos, hasta 6. Si más de
  la mitad de los productos no tiene categoría, se agrupan por la primera palabra del nombre corto
  (Le Pou: Estampitas, Bolsitas, Velas…), con al menos 2 productos por grupo. Las primeras
  palabras genéricas, que no son una categoría (pack, set, kit, mix, combo, bundle, box, caja, mini,
  new, nuevo, promo, oferta, sale, gift, regalo y similares, en inglés y en castellano), se
  descartan: ese producto no aporta una categoría.
- **Menos de 4:** se muestran las que hay (Allbirds: 3), nunca se inventan. Con menos de 2, la
  pregunta sigue por el camino de siempre (el modelo).
- **La colección:** la categoría de los productos que nombró la última respuesta del agente, o una
  categoría nombrada en los últimos mensajes. Se menciona en una línea antes de las categorías.
- **Sin precios** y con fuente: se cita el documento del catálogo de la prueba
  (`catalogo_de_la_prueba`). Sin ese documento, sigue por el camino de siempre.
- Se registra en `audit_events` (`classified` como `shopping` y `catalog_overview`), y el caso queda
  como `shopping`, igual que una pregunta de productos.
