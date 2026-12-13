# 117 — El precio que el cliente paga: descuentos de la tienda

**Estado:** implementada en este PR.

**Contexto.** Desde que la prueba gratis lee el catálogo completo de Shopify por
`/products.json` (decisión 115), el agente da el precio de lista aunque la tienda tenga un
descuento vigente. En la prueba de una joyería (la de las decisiones 115 y 116), la web anuncia
"30% OFF" en el oro:

| Producto | Agente | Web |
|---|---|---|
| Cadena cubana 10K, 5 mm | USD 2,142 | USD 1,499.40 |
| Dije Figa 14K | USD 231.53 | USD 162.08 |

La demo anterior leía las páginas de producto y por eso daba el precio en oferta.

## 1. De dónde sale el precio con descuento

Se midió en la tienda, de a un pedido y despacio, porque Shopify responde 429
(`local_rate_limited`, `Retry-After: 60`) ante ráfagas:

- `/products.json` y `/products/{handle}.js` traen el precio de lista. `compare_at_price` está
  vacío o es menor que el precio, así que no es un precio tachado.
- La página del producto trae el precio que se paga (0,7 × lista):
  - en el JSON-LD (`Offer.price`, y por variante en `hasVariant`, con `?variant=ID` en la URL de
    la oferta);
  - en el JSON del tema (`finalPrice` / `webPrice`).
- El descuento es de la tienda: un descuento automático o una app de descuentos que el tema
  muestra. No está en ninguna API pública del catálogo.

Conclusión: en la prueba (sin acceso a la Admin API) el único dato confiable del precio final es
la página del producto. Es lo que muestra la web y lo que un buscador indexa.

## 2. Opciones

1. **Leer todas las páginas de producto en el armado.** Da el precio exacto de todo, pero son
   cientos de pedidos (589 en la joyería): el armado tarda minutos y Shopify corta con 429.
2. **Aplicar a todo el porcentaje que se ve en una página.** Es rápido, pero inventa precios: el
   descuento puede ser solo de una colección (en la joyería, el oro y no la plata).
3. **Detectar en el armado y verificar al mostrar** (elegida):
   - comparar el precio del catálogo con el de las páginas de producto ya leídas, o con dos de
     muestra si no se leyó ninguna;
   - si difieren, los productos sin verificar quedan marcados como "precio de lista";
   - leer solo las páginas de los productos cuyo precio da la respuesta, guardar lo leído 12
     horas y pausar la tienda tras un 429 (sección 3);
   - lo que no se pudo verificar va con el aviso "verificá el precio final en la web, puede tener
     descuento".

## 3. Decisión

**Prueba gratis (todas las plataformas que leen un catálogo: Shopify, WooCommerce,
Squarespace):**

- `catalog.page_prices` lee el precio que se paga del JSON-LD de la página. Usa el producto de
  esa URL, no los relacionados, y cada variante por su `?variant=ID`.
- `catalog.reprice`:
  - el precio pasa a ser el de la página;
  - el de antes queda en `compare_at`, y en `list_price` por variante;
  - `price_check` es `page` si se verificaron todas las variantes y `list` si no;
  - en otra moneda no se toca.
- `sources.check_page_prices` y `sources.sample_product_pages`, en el armado. El reporte de
  calidad guarda `page_prices_differ`.
- En la conversación (`app/trial/prices.py`):
  - **La búsqueda no le pide nada a la tienda.** Usa el precio ya verificado si está vigente; si
    no, el de lista con el aviso.
  - **Solo lo que da la respuesta.** Después de que el agente responde, se leen las páginas de
    los productos (de las últimas búsquedas) cuyo precio de lista aparece en la respuesta, no los
    8 de la búsqueda. Son hasta 3 a la vez, con 6 s como máximo. El monto se corrige en el texto:
    "USD 1,499.40 (antes 2,142)".
  - **Guardado 12 horas, en la prueba.** `trials.page_prices` guarda, por URL, el precio leído y
    cuándo se leyó (migración 0040). Cada página se lee como mucho una vez cada 12 horas. Una
    página que respondió sin precio también cuenta como leída. Al vencer, el producto vuelve al
    precio de lista con el aviso hasta que se lea otra vez.
  - **429.** Se dejan de pedir páginas a esa tienda por 15 minutos, o por lo que diga
    `Retry-After` si es más (la tienda de la medición mandó 60 s y siguió limitando más de una
    hora). Queda en `trials.pages_blocked_until`. Mientras tanto: precio de lista con el aviso.
- **El aviso solo si ese precio no se pudo verificar.** Ni la herramienta (`price_note`) ni el
  catálogo indexado le piden el aviso al modelo. Si lo hiciera, quedaba aunque después el código
  verificara el precio en la página. Si todos los precios de la respuesta están verificados, la
  frase del aviso se saca aunque la haya escrito el modelo.
- **El precio exacto de la página.** `price_note` le prohíbe al modelo calcular un descuento con
  el porcentaje. Si igual lo hace (USD 162.07 en vez de los 162.08 de la web), un monto a menos
  del 1% del precio de la página se reemplaza por el exacto. Si no se pudo verificar, va el
  aviso.
- **Sin códigos internos.** Los códigos de la API simulada de los productos mostrados ("P446",
  "DEMO-P446-14K") se sacan de la respuesta (`shop.hide_codes`). Solo esos: un "P450" que es
  parte de un nombre real queda.
- **En código, no en el prompt:** si la respuesta da el monto de un producto `list` sin la
  aclaración, se agrega "Verificá el precio final en la web: puede tener descuento."
  (`prices.price_caveat`). Nunca sale un precio distinto del de la web sin aviso.

**Clientes pagos (conector de Shopify, Admin API):** el precio de la variante tampoco trae los
descuentos automáticos. Ahora:

- Antes de los productos se leen los descuentos automáticos activos (`discountNodes`, permiso
  `read_discounts`, que ya viene con `write_discounts`).
- Se calcula el precio solo cuando el descuento es exacto:
  - `DiscountAutomaticBasic` para todos los clientes y sin mínimo de compra;
  - un porcentaje o un monto por unidad;
  - aplicado a todos los productos, a productos o variantes, o a colecciones.
  - El precio queda en `price`, el de antes en `list_price` y el título en `discount`.
- El precio tachado de la tienda (`compareAtPrice`) llega como `compare_at`.
- Lo que depende del carrito o del cliente lleva `price_note` y el agente avisa que el precio
  final puede ser menor:
  - apps de descuento;
  - "llevá X, pagá Y";
  - mínimo de compra;
  - segmentos de clientes;
  - montos repartidos en el carrito;
  - varios descuentos a la vez;
  - un error al leer los descuentos.
- El contrato canónico (`openapi.json` de Northwind) suma `list_price`, `compare_at`, `discount`
  y `price_note`.

**Evals:** Northwind tiene un descuento automático del 25% en los Canvas Field Pants ($74 →
$55.50). El caso `nw34_sale_price_with_the_automatic_discount` exige el precio con descuento. La
tienda de demo lo muestra igual, con el de lista tachado.

## 4. Riesgos y pendientes

- **Latencia:** una respuesta que da precios de lista puede esperar hasta 6 s las páginas, una
  vez cada 12 horas por producto. Las búsquedas no esperan nada.
- **429:** con la tienda en pausa, los productos sin verificar salen a precio de lista con el
  aviso (nunca sin aviso).
- **Corregir el texto:** se cambia el monto de lista por el que se paga. Si un mismo monto de
  lista pasa a dos precios distintos (dos productos), no se cambia y va el aviso.
- **Precio en la página:** si el tema no publica JSON-LD con el precio final, no se puede
  verificar y queda el aviso.
- **Descuentos solo en el carrito:** en WooCommerce y Squarespace, si la página no los muestra,
  no se detectan. Es lo mismo que ve un cliente en la web.
- **Admin API:** se leen hasta 50 descuentos automáticos, y por descuento hasta 250 productos y
  50 colecciones. Si Shopify tiene más (`hasNextPage`), no se calcula: todos los productos salen
  con el aviso. Paginar es una mejora pendiente para tiendas con muchos descuentos.
