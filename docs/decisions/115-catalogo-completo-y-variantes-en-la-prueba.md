# 115 — Catálogo completo de Shopify y variantes concretas en la prueba gratis

**Contexto.** Una joyería en Shopify pidió una demo. La prueba derivó tres de cinco preguntas
típicas:

- **La cadena pedida no estaba leída.** Era una cadena cubana maciza de 10K, 5 mm y 22". La
  prueba leía 150 productos (decisión 101) y la tienda tiene 589 productos con 4.854 variantes.
- **Una recomendación derivaba.** "Un anillo de 14K para regalar" terminaba en una persona.
- **"El más barato con diamantes" se afirmaba sin respaldo.** La prueba no había leído todo el
  catálogo. Además, "diamond-cut" (un tallado del oro) contaba como diamante.

Cada respuesta tardaba ~30 s.

## Decisión

### 1. Shopify se lee entero, con un tope configurable

- `/products.json?limit=250&page=N` se pagina hasta una página incompleta o hasta
  `TRIAL_SHOPIFY_MAX_PRODUCTS` (por defecto 2000).
- Las demás fuentes siguen en 150: leen HTML producto por producto y son mucho más caras.
- Se respetan los límites de Shopify:
  - 1 s entre páginas, además de la pausa general entre pedidos (`Polite`).
  - Ante un 429, una espera corta y un solo reintento.
  - Si sigue un 429 o llega un 403, la lectura se corta con lo que ya hay.
  - No se rotan cabeceras, IP ni clientes.
- Con una tienda de 2000 productos son 8 páginas, unos 10 s.
- `Catalog.complete` queda en verdadero solo si la última página vino incompleta, sin tope ni
  corte. Se guarda en `quality.complete` y el informe al operador dice "Catálogo completo".
- El documento "Catálogo" del RAG se queda con 300 productos (`CATALOG_DOC_PRODUCTS`). La
  búsqueda (`buscar_productos`) ve todos.

### 2. Cada variante con sus opciones, precio, stock, peso y link

**Lo que se guarda de cada producto:**

- **Cada variante:** precio, disponibilidad, id y gramos (`grams`).
- **Del producto:** los nombres de sus opciones (`option_names`, como "Chain Width" y "Chain
  Length") y la ficha de la descripción (`specs`, renglones del tipo "Etiqueta: valor").

**Medidas (`shop.measures`):** quilates (10K, 14 kt, 18 quilates), milímetros y pulgadas, en
inglés y en castellano. Los rangos como "3–11mm" no cuentan como medida.

**Lo que devuelve la búsqueda con medidas en la consulta:**

- **La combinación existe:** `requested_variant`, con precio, stock, peso, SKU y un link
  `?variant=ID` que abre esa variante en la tienda.
- **La combinación no existe:** `requested_variant_exists: false` y las 3 combinaciones más
  cercanas (`closest_variants`), cada una con precio y link.
- **Se piden dos quilates del mismo producto:** `same_variant_comparison` compara la misma
  variante (mismo ancho y largo) y `same_variant_price_difference` trae la diferencia. Así el
  agente no hace cuentas.
- **Opciones del producto:** `options` lista los valores de cada opción por separado. No lista
  las combinaciones.
- **Orden:** el quilate pedido suma puntos y uno distinto resta. "14K ring" trae primero los de
  14K.

### 3. Recomendaciones con opciones reales

Las instrucciones de compras (es y en) piden:

- Ante una recomendación o un regalo: buscar enseguida y ofrecer 2 o 3 productos con precio y
  link, sin preguntar antes ni derivar.
- El peso, el material y las medidas salen de `specs` y de `weight_grams`.
- El objetivo de compras incluye esas preguntas. Antes, "¿cuánto pesa?" se clasificaba como
  consulta general y derivaba.

### 4. "El más barato" solo con el catálogo entero, y el control vive en código

- El resultado ordenado por precio dice `catalog_complete` y trae una nota de orden.
- Si el catálogo no está completo y la respuesta dice "el más barato" o "el más caro",
  `qualify_superlative` agrega "(entre los que tengo cargados)" antes de enviarla. No depende de
  que el modelo cumpla la instrucción.
- "Diamond-cut" se normaliza a una sola palabra: buscar "diamond" ya no lo trae.
- Con el catálogo de Shopify entero, una búsqueda sin resultados no se informa como "el catálogo
  se sigue cargando". El segundo plano solo completa otras fuentes.

### 5. Montos en castellano en el control de fundamento (`app/agent/grounding.py`)

Antes, una respuesta en castellano con montos en dólares derivaba:

- "$287.60" se leía como 287 y 60.
- "$1.653,75" se leía como 1653 y 75.

Ahora cada número escrito se acepta si alguna lectura, en castellano o en inglés, está en la
evidencia. Un monto que no está sigue sin respaldo, en cualquier lectura. Este cambio toca el
control compartido por todos los agentes, no solo la prueba.

### 6. Groq por presupuesto de tokens

El plan gratis de Groq permite 8.000 tokens por minuto. Una llamada con la búsqueda supera ese
presupuesto y daba un 429 seguro.

- Se estima el tamaño de cada llamada: largo del pedido / 4, más hasta 512 de salida.
- Se lleva la cuenta del último minuto.
- Lo que no entra va directo a Gemini, sin gastar el pedido.

## Lo medido (11/12/2026)

**Joyería** (`python evals/prueba_prospecto.py --site <url> --build`, después `--ask`):

| Pregunta | Antes | Ahora | Tiempo |
|---|---|---|---|
| Cadena cubana 10K, 5 mm, 22" | derivaba | USD 2.142, en stock, link a la variante | 21,3 s |
| Rope chain 10K vs 14K | — | misma variante: 1.071 vs 1.653,75 (diferencia 582,75) | 27,3 s |
| Peso del dije Figa 14K | — | ~0,98 g, con precio y link | 17,0 s |
| Anillo de 14K para regalar | derivaba | 3 anillos con precio y link | 20,8 s |
| El más barato con diamantes | sin respaldo | aros de 287,60 (catálogo entero, sin aclaración) | 26,9 s |

**lepou.com.ar** (`python evals/tiempos_prueba.py --report antes,despues,variantes`):

- Antes de Groq: 23,2 s de promedio.
- Decisión 114: 11,5 s.
- Ahora: 12,5 s.

Lo que domina el tiempo son las esperas, no la generación:

- Groq responde el clasificador y a veces un paso del agente, en 0,3–0,9 s.
- La segunda vuelta del agente (con la búsqueda) y el supervisor no entran en los 8.000 tokens
  por minuto de Groq y van a Gemini.
- Cada llamada a Gemini espera ~4–5 s por `GEMINI_MIN_INTERVAL` (6 s).

## Opciones para bajar de ~20 s (no incluidas)

1. **Groq pago (Developer).** El límite por minuto sube un orden de magnitud. Todo el turno iría
   por Groq, y lo medido con Groq completo da 4–5 s. Es la de mayor efecto.
2. **Bajar `GEMINI_MIN_INTERVAL` solo para la clave de la prueba.** Si el límite por minuto de
   esa clave lo permite, bajarlo de 6 s a 4 s ahorraría ~2 s por llamada, con más riesgo de 429.
   Hay que confirmar el límite en la consola de Google antes de cambiarlo.
3. **Saltear el supervisor en las respuestas de catálogo.** Esas respuestas ya pasan los
   controles de fundamento y de precios. Ahorra una llamada (~5 s), pero pierde una revisión.
4. **Juntar el clasificador con el agente.** Ahorra poco: el clasificador ya va por Groq.

**Recomendación:** la 1 si la demo es para cerrar clientes, y la 2 como paso gratis. La 3
merece su propia decisión.

## Pendiente

- Las preguntas de la joyería varían de una corrida a otra. Con el mismo código, la pregunta 1
  derivó una vez: el modelo de respaldo escribió mal un link y el control de links lo rechazó, que
  es lo correcto. Las instrucciones ahora piden copiar el link letra por letra.
