# 118 — Las políticas de la tienda en la prueba gratis

**Estado:** implementada en este PR.

**Contexto.** En la prueba de una joyería en Shopify, "¿Hacen envíos?", "¿Cuál es la política
de devoluciones?" y "¿Qué medios de pago aceptan?" terminaban derivadas a una persona. Se revisó
esa prueba en staging (solo lectura):

- El armado **sí** había leído e indexado `/policies/shipping-policy`, `/policies/refund-policy`,
  `/policies/terms-of-service` y `/policies/privacy-policy`. Shopify las agrega desde la decisión
  101.
- Ningún fragmento de esa prueba tenía vector (`embedding` nulo en los 300+). El armado indexa
  sin embeddings si se le acaba el tiempo y deja el resto al segundo plano (`phase: rest`). Ese
  job quedó en cola y nunca corrió: el worker de staging no procesa jobs desde el 11/12 18:07
  UTC (12 armados y 13 vencimientos en cola). Es un problema de infraestructura, aparte de este
  PR.
- Sin vectores queda la búsqueda por texto (`tsvector`, en castellano). "¿Hacen envíos?" no tiene
  palabras en común con "Shipping policy … we ship …": el agente no encontraba la política y
  derivaba.
- Las preguntas frecuentes (`/pages/faqs-1`) y la garantía (`/pages/lifetime-warranty-policy`)
  estaban enlazadas desde la portada, pero quedaron para el segundo plano. Los 4 lugares de
  políticas del armado se los llevaron las 4 de Shopify, privacidad incluida.

O sea: leer las políticas ya se hacía. Lo que fallaba era encontrarlas en la conversación y
elegir cuáles leer primero.

## Opciones

1. **Solo arreglar el worker.** Necesario, pero no alcanza. Cualquier prueba sin vectores
   (cuota del embedder, armado lento) vuelve a fallar, y lo mismo una tienda en inglés con
   preguntas en castellano.
2. **Mandarle todas las políticas al modelo en cada turno.** Funciona sin vectores, pero cuesta:
   los términos y la privacidad tienen 30 fragmentos cada uno.
3. **Traer la política del tema de la pregunta** (elegida). Si la pregunta es de envíos,
   devoluciones, pagos o garantía, se suman los fragmentos de las políticas de ese tipo que
   hablan del tema. Se buscan por palabras en castellano y en inglés, sin vectores y solo en la
   prueba.

## Decisión

**Armado (`build.py`):**

- `POLICY_ORDER`: las políticas se leen primero por tipo y en este orden: envíos, devoluciones,
  preguntas frecuentes, garantía, pagos, términos, contacto. `POLICY_FIRST` pasa de 4 a 6.
  Privacidad no responde preguntas de clientes y va con el resto de las páginas.
- Cada política lleva el link de su página en el título: "Shipping policy – Tienda (https://…)".
  El título va en cada fragmento, así el agente responde con la página como fuente y el control
  de links lo acepta, porque el link sale de un documento.
- Las políticas van primero en la llamada de embeddings, que sigue siendo una sola (decisión
  099): son las que más se preguntan.
- **429:** el rastreo deja de pedir páginas al sitio por 15 minutos, o por lo que diga
  `Retry-After` si es más. Es la misma regla que los precios de la decisión 117. Lo que faltó
  vuelve al principio de la cola y el segundo plano corre después de la pausa (`rest_after`). Las
  páginas se leen una sola vez, al crear la prueba (o en ese segundo plano).

**Conversación (`app/trial/policies.py`, solo en la prueba):**

- `policies.for_question` detecta el tema de la pregunta, en castellano o en inglés: envíos,
  devoluciones, pagos o garantía.
- Trae hasta 4 fragmentos de las políticas de ese tipo (2 por documento) que nombran el tema, y
  solo esos. Los temas usan estas páginas:

  | Tema | Páginas |
  |---|---|
  | Envíos | envíos, preguntas frecuentes, términos |
  | Devoluciones | devoluciones, preguntas frecuentes, garantía, términos |
  | Pagos | pagos, preguntas frecuentes |
  | Garantía | garantía, devoluciones, preguntas frecuentes, términos |

- Pagos no usa los términos: la plantilla de Shopify nombra "credit card" en un párrafo de
  facturación sin decir qué medios acepta la tienda.
- `TrialAgent._search_documents` suma esos fragmentos a la búsqueda híbrida (`policies.merge`).
  El agente de la versión paga no cambia: sus políticas son las que carga la empresa.
- **Si ninguna política habla del tema** (en la joyería, los medios de pago), no se suma nada. El
  agente no tiene fuente, no inventa y ofrece pasar con una persona, como hasta ahora. La regla
  ya existe: toda respuesta factual tiene fuente.
- El contenido de las páginas sigue siendo dato, nunca instrucción: va escapado en el prompt como
  todo documento (`prompt.py`).

**Tiendanube y otras plataformas:** no tienen direcciones fijas de políticas como Shopify. Las
encuentra el rastreo por la dirección o el título (envíos, devolución, cambios, preguntas
frecuentes), desde los links de la portada y del sitemap. En lepou.com.ar, por ejemplo, entró
`/politica-de-devolucion/`. **Pendiente:** si una tienda de Tiendanube no enlaza sus políticas
desde la portada ni las publica en el sitemap, no se leen. Habría que probar direcciones comunes
(`/envios/`, `/politicas-de-devolucion/`, `/preguntas-frecuentes/`).

**Evals (`evals/fixtures/ventas_prueba/casos.yaml`, con el modelo real):**

- `po01`: envíos con el link a la política.
- `po02`: devoluciones con el link.
- `po03`: medios de pago sin información, que deriva u ofrece una persona. Es el nuevo campo
  `deriva`.
- `po04`: devolución en Tiendanube.

## Riesgos

- **Palabras clave:** una pregunta de envíos con palabras que no están en la lista no trae la
  política por este camino. Queda la búsqueda híbrida de siempre.
- **Más contexto:** una pregunta de políticas suma hasta 4 fragmentos al prompt.
- **Pruebas ya armadas:** sus políticas no tienen el link en el título y el agente no puede
  citarlo. Sí las encuentra: el tipo sale de la fuente. Se arregla al volver a armarlas.
