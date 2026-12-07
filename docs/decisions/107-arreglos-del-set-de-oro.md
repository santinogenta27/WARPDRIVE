# 107 — Arreglos encontrados con el set de oro (Hito QA 3, parte 2)

**Contexto.** El set de oro (`evals/oro.py`, criterios en `docs/qa3-criterios.md`) corrió primero en modo simulado. Hubo 0 fallas críticas. El simulador clasifica por reglas guionadas para Acme y Northwind, así que no puede juzgar empresas nuevas.

Con el modelo real gratis (Groq), los primeros 8 casos del nivel a encontraron tres fallas de producto. Cada una tiene su test y su arreglo en código.

## 1. Una empresa conectada solo con su web derivaba las preguntas de producto

**Qué pasaba.** El clasificador decía que una pregunta de producto va al tipo de caso que busca productos "si lo hay".

- **A quiénes les pasaba:** las empresas creadas con Go live (decisión 104) y las de la prueba gratis convertida no tienen ese tipo.
- **Qué hacía el modelo:** elegía `otro`, y el agente derivaba con "El tipo de caso no está activo".
- **Ejemplo:** "¿Cuánto sale el buzo canguro?" iba a una persona, aunque el catálogo cargado tenía el precio.

**Opciones.**
1. Crear un tipo de caso de compras para toda empresa nueva. Sus herramientas necesitan la tienda conectada.
2. Sin el tipo de compras, la pregunta de producto es general y se responde con el catálogo cargado.

**Decisión: la 2,** en código (`classifier.py`, `products_general`).

- El texto del clasificador cambia solo si la empresa no tiene el tipo `shopping`. Northwind y las tiendas conectadas siguen igual.
- **Efecto en Acme:** Acme no tiene `shopping`, así que su prompt del clasificador también cambió y las respuestas guardadas en caché de los evals con Groq dejan de servir para sus casos. Los evals simulados no cambian.

## 2. El supervisor chico rechazaba por "falta citar la fuente" con la fuente citada

**Qué pasaba.**

- El agente respondía bien y citaba `catalogo_del_sitio`.
- El supervisor de Groq pedía reescribir porque "falta la etiqueta `<fuentes_citadas>`", aunque venía completa. Pasó 2 veces seguidas, y a la segunda se derivaba.
- La decisión 092 ya le pide no exigirlo; un modelo chico no siempre lo cumple.

**Decisión.**
- Si el motivo del rechazo es la cita y todas las fuentes citadas son documentos de esa búsqueda, el motivo se comprueba en código y no vale: se aprueba, con el motivo en la auditoría.
- **Otros motivos se siguen respetando:** un dato que no coincide, el tono o una promesa.
- **Sin fuente citada,** o con una que no es de la búsqueda, el rechazo vale.

## 3. La retención hacía decir "no" dos veces y prometía una revisión que no existía

**Qué pasaba.**

1. El agente ofreció el cambio en su respuesta.
2. El cliente dijo "No exchange, just the refund".
3. Recién ahí el agente llamó al reembolso.
4. El guardián lo frenó como si fuera la primera vez (decisión 062).
5. El cliente tuvo que volver a decir que no, y mientras tanto el agente le había dicho "needs a quick review" sin que existiera ninguna solicitud.

**Decisión.**
- Si la respuesta anterior del agente en el mismo caso ya nombró una de las alternativas aprobadas **para el mismo pedido** (el número del pedido está en esa respuesta), la retención se da por hecha y el pedido sigue. Si supera el umbral, va a aprobación humana.
- **Una oferta sobre otro pedido no cuenta.** Lo detectó el CI con la demo de Northwind: un cupón ofrecido por el pedido demorado NW-4521 salteaba la retención del reembolso de NW-4528.
- **Cómo se reconoce cada alternativa:** cambio, cupón, envío express o crédito, con patrones en castellano y en inglés (`_ALTERNATIVE_WORDS`).
- **Si la respuesta anterior no nombra ninguna,** la primera llamada sigue trayendo las alternativas, como antes.

## También en este cambio

**Go live leía solo 10 productos de una tienda por sitemap.** Pasaba con Tiendanube.

- Visto en la auditoría con lepou.com.ar: la prueba gratis muestra los primeros 10 mientras arma y deja el resto para después.
- En Go live la carga ya es un job: se leen hasta 150, con un plazo de 90 s.

## 4. Un catálogo grande tapaba a las políticas cortas en la búsqueda

**Qué pasaba.**

- **Con Gemini, en Death Wish Coffee:** "I didn't like the coffee. Can I get a refund?" trajo los 5 fragmentos del catálogo (40 cafés) y ninguno de la política de reembolsos. El agente derivó.
- **La búsqueda híbrida** fusionaba las dos listas y se quedaba con los 5 primeros, sin límite por documento.

**Decisión.**

- **Tope de 3 fragmentos por documento** entre los 5 (`MAX_PER_SOURCE`) cuando hay candidatos de otros documentos.
- **Si no hay otros,** los lugares se completan en el orden de la fusión, como antes.

**Medido con embeddings reales (Gemini) después del cambio:**

- `rag_recall.py`: recall@1 y recall@5 de 23/23.
- `knowledge_recall.py`: recall@5 de 46/46.
- Evals simulados de Acme y Northwind: sin regresiones.
