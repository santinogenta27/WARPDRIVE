# 121 — Prueba de prospecto mayorista: sin precios

**Estado:** implementada en este PR.

## Contexto

Algunas tiendas a las que se les arma una prueba son mayoristas. Sus precios solo los ve un
cliente registrado, y el agente de la prueba los daba igual: los lee del catálogo público, que
suele traer el precio minorista o uno de referencia.

Además, el agente ofrecía armar el carrito, y en una tienda mayorista la compra pasa por la cuenta
del cliente.

## Decisión

**Una casilla en Prospect trials: "Mayorista: sin precios", apagada por defecto.**

- La marca el operador. No hay detección automática.
- Las pruebas sin la casilla y las de `/try` no cambian nada.
- Se guarda en `trials.wholesale` (migración 0041).
- Al lado, un campo opcional para el link de registro de la tienda (`trials.signup_url`). Si
  queda vacío, se arma con el dominio de la tienda:
  - Shopify: `/account/register`;
  - WooCommerce: `/my-account/`;
  - otra plataforma: la portada.
- La lista de pruebas marca las mayoristas con "Mayorista".

**1. Nunca da precios ni rangos, aplicado en código (`app/trial/wholesale.py`).**

- **El catálogo que ve el modelo va sin precios:**
  - el documento del catálogo que indexa el RAG (`product_line`, sin el precio);
  - el resultado de `buscar_productos`: la API simulada saca toda clave de precio
    (`PRICE_KEYS`) de lo que devuelve;
  - las páginas del sitio que trae la búsqueda de documentos: se les sacan los montos antes de
    llegar al modelo.
- **La búsqueda no filtra ni ordena por precio.** Sin `max_price` ni `sort` en su OpenAPI, y la
  API simulada ignora esos parámetros si llegan.
- **Cualquier monto de la respuesta se saca,** en cualquier acción.
  - Un monto es un número con moneda (`$`, `USD`, `ARS`, `pesos`, `dollars`…) o con una palabra
    de precio al lado ("precio: 12.500").
  - "14K", "5mm", "22in", talles y stock no son montos.
  - Se va el monto con lo que lo presenta ("sale", "desde", "entre … y …", "(antes …)"). Si la
    frase queda vacía, se va la frase. El link del producto queda.
  - Lo que se guarda en el caso es lo mismo que ve el cliente.
- **No corre la corrección de precios de la decisión 117,** ni pide páginas a la tienda por
  precios.

**2. Responde igual por productos, quilates, medidas, variantes y stock, con el link exacto.**

- Las instrucciones de `shopping` son las de siempre, sin precios ni carrito
  (`case_types/*/shopping_wholesale.yaml`).
- Si el cliente pregunta el precio, o si se sacó un monto, la respuesta termina con "Los precios
  mayoristas se ven al registrarte en la tienda: {link}" (o en inglés). Va una sola vez.
- El link lo pone el código, no el modelo: así nunca es inventado.

**3. No ofrece "purchase".**

- Para estas pruebas, la herramienta `armar_carrito` no existe: no está en las instrucciones,
  así que no se genera.
- La API simulada rechaza `POST /checkouts` con un 403.
- El widget no muestra la nota de compra.
- Las instrucciones dicen que mande el link del producto y ofrezca abrir la cuenta mayorista.

**También sin precios:**

- La página de la prueba: los productos que muestra mientras se arma y ya lista, y el total de
  los pedidos de ejemplo.

## Lo que queda

- **El total y el monto de un pedido de ejemplo siguen en el resultado de la herramienta.** El
  reembolso los necesita. Igual no llegan al cliente: la respuesta sale sin montos.
- **Un precio escrito con palabras** ("mil pesos") no se reconoce como monto. El modelo no tiene
  de dónde sacarlo: el catálogo y las páginas le llegan sin precios.
- **Si el modelo deriva una pregunta por precio a una persona,** el mensaje de derivación no
  cambia. Solo se le sacan los montos.

## Tests

`test_prueba_mayorista.py`:

- **Sin base:**
  - qué montos se sacan y qué no (quilates, medidas, talles);
  - el link de registro;
  - el catálogo, la búsqueda y las instrucciones sin precios ni carrito;
  - que sin la casilla todo eso es igual que antes.
- **Con base (los corre el CI):**
  - la casilla apagada por defecto;
  - una prueba sin la casilla da el precio como hoy, con carrito y nota de compra;
  - una prueba mayorista de punta a punta: el catálogo indexado, la búsqueda, las herramientas,
    el chat, el caso guardado y la página.
