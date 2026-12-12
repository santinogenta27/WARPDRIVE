# 116 — Confiabilidad del agente de ventas: diagnóstico y propuesta

**Estado:** propuesta. Los cuatro arreglos chicos de la sección 3 ya están en este PR. Lo demás
espera aprobación.

**Contexto.** El agente de ventas de la prueba gratis tiene tres problemas:

- Tarda entre 15 y 30 s por respuesta.
- Responde distinto a la misma pregunta.
- No entiende las referencias a lo que acaba de mostrar ("el segundo", "ese pero en oro").

Antes de proponer cambios se midió, sin tocar código (fase 1). Las mediciones usaron:

- la prueba de la joyería (decisión 115), con 589 productos de Shopify;
- la base de staging;
- claves de la plataforma, nunca las `TRIAL_*` de los prospectos.

## 1. Lo que se midió

### Latencia: 50 turnos, misma prueba

| Paso | Tiempo |
|---|---|
| Base de datos (Neon, ~50 consultas por turno) | 2,7 s promedio |
| Clasificador (Groq) | 0,5 s |
| Búsqueda | 0,7 s |
| Agente: 111 llamadas | mediana 5,6 s, de los que 3,8 s son espera |
| Herramientas | menos de 1 s |
| Supervisor: 35 llamadas | mediana 5,2 s, de los que 3,0 s son espera |

- **Preguntas de producto:** 4,9 llamadas al modelo por turno, mediana 24,3 s (15,4 s de
  espera).
- **Preguntas de políticas:** 2 llamadas, mediana 10 s.
- **Todos los turnos:** mediana 15,7 s, p90 38,8 s, máximo 46,1 s.
- **El 61 % del tiempo es espera.** No es generación: son la pausa entre pedidos a Gemini
  (6 s, decisión 114) y los reintentos por cuota de Groq.
- **El respaldo es la norma.** 44 de 50 turnos usaron Gemini de respaldo. En 36, Groq y Gemini se
  mezclaron dentro del mismo turno.

### Consistencia: 10 preguntas × 5 veces

- **Resultado:** 24 de 50 respuestas correctas, 9 derivaciones y 17 "no tengo esa información".
- **Políticas: 0 de 20.** La prueba de la joyería tiene 0 embeddings, así que las preguntas en
  castellano no encuentran las páginas en inglés. Las políticas de envío y devolución existen.
  - Cobertura de embeddings en otras pruebas: Allbirds ~2 %, Death Wish y jococups parcial, Le Pou
    y Scout & Zoe completa.
- **El clasificador varía.** La misma pregunta sale a veces `consulta_general` y a veces
  `store_questions`.
  - `consulta_general` no tiene herramientas. "¿Es macizo o enchapado?" acertó 2 de 5 y el resto
    derivó.
- **"Voy a derivar tu consulta" sin derivar.** El cliente se queda esperando a una persona que
  nunca llega.
- **Links rechazados:**
  - En la cadena cubana (v0), el modelo copió mal el link dos veces y el turno derivó.
  - En el anillo (v4), el control leyó mal un link en markdown `[url](url)` dos veces y el turno
    derivó. Es un falso positivo: los dos links existen en el catálogo.
- **Supervisor:** en "cadenas de 14K" (v3), rechazó dos veces y el turno derivó.

### Referencias: 11 de 12 conversaciones

7 correctas, 1 parcial y 3 mal.

| Frase | Resultado |
|---|---|
| "el segundo" | 2 de 2 |
| "ese" / "eso" | 2 de 2 |
| "me llevo X" | 2 de 2 |
| "el más barato" | 1 de 3: volvió a buscar en todo el catálogo; una vez armó un carrito de USD 0,75 que nadie pidió |
| "quiero ese pero en Y" | 0 de 2, con 1 parcial: una vez eligió un producto cualquiera y armó el carrito |

- Una vez eligió el talle 5 del anillo sin preguntar.
- Cada referencia dispara de 1 a 3 búsquedas nuevas, porque el historial guarda solo texto: el
  código, el precio y las variantes de lo mostrado no pasan al turno siguiente. Esos turnos
  tardaron de 26 a 46 s.
- El control de "el más barato" (decisión 115) no detectaba "el más económico que tenemos".

### Caso 07 de los evals

Falla a veces con `respuesta_inventada`. Se explica en el código:

- con `factual: false` y sin fuentes no corren ni el control de fundamento ni el supervisor;
- así que el resultado queda en manos del modelo, que corre con temperatura 1.0, la de fábrica.

### Pruebas pendientes (no corrieron por falta de cuota)

La cuota diaria de Gemini de la plataforma se agotó a mitad de la medición. Según lo acordado, se
cortó ahí y no se completó ningún resultado que no corrió.

- [ ] La conversación de referencias `sz-llevo` (1 de las 12).
- [ ] El caso 07 cinco veces en vivo (`d_caso07.py --provider gemini --runs 5`, base local).
- [ ] Opcional: la consistencia 10 × 5 en Le Pou, que tiene todos los embeddings. Mediría
  políticas sin el problema de la joyería.

## 2. Propuesta, de mayor a menor impacto

Cada punto dice qué gana y qué cuesta. Un día es un día de trabajo con tests.

### 0. Primero, un set de evals de varios turnos (prerequisito)

- **Qué:** 30 a 40 conversaciones de suplementos, joyería y ropa. Cubren ambigüedad, errores de
  tipeo, lunfardo y referencias ("el segundo", "ese pero en oro", "el más barato").
- **Qué mide:** acierto, derivaciones innecesarias, consistencia (cada conversación 3 veces) y
  latencia p50 y p90.
- **Datos:** fixtures ficticios en `evals/fixtures/`, como Acme. Nunca datos de las tiendas
  reales.
- **Beneficio:** sin esto no se puede saber si los puntos 1 a 7 mejoran algo, ni frenar una
  regresión en el CI.
- **Costo:** 2 a 3 días. Cada corrida en vivo gasta cuota; con caché por entrada exacta (spec), el
  CI no paga dos veces.

### 1. Guardar en el estado de la conversación los productos mostrados

- **Qué:** cada turno guarda lo que mostró: orden, código, nombre, precio, variantes y link.
- El turno siguiente lo recibe como dato, no como instrucción: "Productos mostrados: 1) …, 2) …".
- Una referencia ("el segundo", "ese en oro") se resuelve sobre esa lista, sin buscar de nuevo.
- **Beneficio:** ataca las 3 referencias mal y la parcial. Saca de 1 a 3 búsquedas y de 1 a 3
  llamadas al modelo por turno de referencia, que hoy tardan de 26 a 46 s.
- **Costo:** 2 días.
  - Una tabla o columna nueva con `tenant_id` y RLS.
  - Tests de "el segundo", "ese pero en Y" y "el más barato de los que me mostraste".
  - Riesgo bajo: es un dato más en el contexto.

### 2. Que una prueba no se use hasta terminar de indexar, o reintentar los embeddings

- **Qué:** hoy, si se agota la cuota de embeddings, la prueba queda con 0 % o 2 % de cobertura
  para siempre, y las políticas no se encuentran. Hay dos opciones:
  - **(a)** El link de la prueba muestra "preparando tu agente" hasta que termina de indexar.
  - **(b) Recomendada:** un job idempotente reintenta los fragmentos sin embedding cuando vuelve la
    cuota, y el panel muestra la cobertura.
- **Beneficio:** las 20 preguntas de políticas que dieron 0 de 20.
- **Costo:** 1 día la opción (b), medio día la (a). La (b) no bloquea al prospecto; la (a) es más
  simple pero puede dejarlo esperando horas.

### 3. Un solo proveedor de modelo por conversación

- **Qué:** hoy Groq va primero y Gemini queda de respaldo, decidido en cada llamada. 36 de 50
  turnos mezclaron los dos.
- La propuesta: elegir el proveedor al empezar la conversación y mantenerlo. Se cambia solo si el
  proveedor falla del todo, no por la estimación de cuota de cada llamada.
- En la misma línea, dos opciones para la espera:
  - una clave paga de Groq, que saca la espera por TPM;
  - bajar la pausa de Gemini (`GEMINI_MIN_INTERVAL`, hoy 6 s) si el plan lo permite.
- **Beneficio:**
  - Consistencia: el mismo modelo responde igual y el clasificador deja de variar entre
    proveedores.
  - Latencia: el 61 % del tiempo es espera. La clave paga sola podría bajar la mediana de 15,7 s a
    ~6 s (es una estimación, hay que medirla).
- **Costo:** medio día de código. La clave paga es un costo por uso que decide el negocio.

### 4. `consulta_general` con herramientas

- **Qué:** la ruta general no tiene herramientas. Una pregunta de producto mal clasificada
  ("¿es macizo o enchapado?") deriva en vez de buscar.
- La propuesta: darle la búsqueda de productos de solo lectura, con riesgo bajo y sin pasar por
  aprobación (sí por el guardián, como todas).
- **Beneficio:** las 3 de 5 derivaciones de "macizo o enchapado", y la variación del clasificador
  deja de importar.
- **Costo:** 1 día. Riesgo: más llamadas en preguntas que no las necesitan; el evaluador del punto
  0 lo mide.

### 5. Saltear el supervisor en respuestas de catálogo que pasan los controles en código

- **Qué:** una respuesta que solo muestra productos, con cada precio, stock y link respaldado por
  una herramienta del turno, no pasa por el supervisor. Todos los controles en código siguen
  corriendo: precios, stock, links, promesas y tono.
- **Beneficio:** saca 35 llamadas de mediana 5,2 s en 50 turnos (~3,6 s por turno de producto) y
  los rechazos dobles como el de "cadenas de 14K".
- **Costo:** medio día.
  - Riesgo: algo que solo el supervisor ve, como una recomendación engañosa, pasa sin revisión.
  - Mitigación: solo con `factual` y todas las cifras respaldadas; nunca en políticas ni en
    acciones.

### 6. Links por código de producto, no copiados por el modelo

- **Qué:** el modelo escribe `[[link:SKU]]` y el código lo cambia por el link de la herramienta.
- **Beneficio:** los links mal copiados (la cadena cubana, dos veces) dejan de existir, y el
  control de links queda para lo que no salió del catálogo.
- **Costo:** 1 día. Toca el prompt y la presentación por canal (`presentable`, `channels/links`).

### 7. Una corrección que diga exactamente qué arreglar

- **Qué:** la idea de "pedir que corrija una vez antes de derivar" ya existe: casi todos los
  controles dan un reintento.
  - Lo que falla es el segundo intento: el modelo recibe "link que no salió de una herramienta" y
    vuelve a equivocarse.
  - La propuesta: que la corrección diga cuál es el dato válido, por ejemplo "usá este link:
    …".
- **Beneficio:** menos derivaciones tras dos intentos.
- **Costo:** medio día. Con el punto 6 hace falta menos.

### 8. Juntar el clasificador con el agente

- **Qué:** el agente decide la ruta en su primera llamada y se saca la llamada al clasificador.
- **Beneficio:** bajo, porque el clasificador tarda 0,5 s. Sí evitaría la variación de ruta.
- **Costo:** 2 días y riesgo alto: el clasificador decide herramientas y permisos antes del
  agente, y eso no debe quedar en manos del modelo (spec: los permisos van en código).
- **Recomendación:** no hacerlo ahora. Los puntos 3 y 4 resuelven la variación con menos riesgo.

### 9. Menos consultas a la base

- **Qué:** ~50 consultas por turno a Neon suman 2,7 s.
  - Agruparlas: auditoría en lote y una sola lectura del tenant.
  - Revisar que la base esté en la misma región que el backend.
- **Beneficio:** de 1 a 2 s por turno.
- **Costo:** 1 a 2 días. Riesgo bajo, aunque toca mucho código.

## 3. Lo que ya está en este PR

Son cuatro arreglos chicos, cada uno con su test. No cambian el diseño.

1. **Links en markdown.** El control de links (`grounding.check_sales`) leía `[url](url)` como un
   solo link inexistente y derivaba el turno.
   - Ahora un link termina en un espacio o en los signos que lo rodean en markdown: `[`, `]`, `(`,
     `)`, `<` y `>`.
   - Un link inventado en markdown se sigue rechazando.
2. **Temperatura baja y configurable.** Va en cada pedido a Gemini y a Groq:
   - `LLM_TEMPERATURE`, 0.2 por defecto;
   - en `0` cumple lo que pide la spec para los evals;
   - vacía, no se manda.
   - Excepciones: Claude 5.5 rechaza `temperature` (decisiones 007 y 011) y GPT-5 de OpenAI solo
     acepta la de fábrica. A ellos no se les manda.
   - La temperatura va dentro del pedido al proveedor, así que no cambia la clave de la caché de
     los evals.
3. **"Voy a derivar tu consulta" sin derivar.** El control de promesas lo detecta con `responder`,
   junto con variantes como "te paso con una persona", "derivé tu consulta" y "I'll transfer you".
   - Le pide al modelo que derive de verdad o que no lo anuncie.
   - Si insiste, el turno deriva (causa `promesa_sin_aviso`), así que la promesa se cumple.
   - Ofrecer ("si querés, te puedo pasar con una persona") no cuenta como anunciar.
4. **"El más económico que tenemos".** El control de "el más barato" (decisión 115) lo tomaba como
   una comparación por el "que".
   - Ahora "que" seguido de lo que hay en la tienda ("tenemos", "hay", "manejamos"…) cuenta como
     superlativo y se aclara "entre los que tengo cargados".
   - "Es más caro que la de 10K" sigue siendo una comparación.

**Riesgo a medir: Gemini 3 y temperatura.** Google recomienda dejar Gemini 3 en 1.0, porque con
valores bajos a veces se repite o razona peor. Si el set de evals del punto 0 muestra eso, se
puede subir `LLM_TEMPERATURE` sin tocar código.

## Recomendación

Aprobar en este orden:

1. El set de evals de varios turnos (punto 0).
2. Los puntos 1 y 2, que atacan las referencias y las políticas.
3. El punto 3, que ataca la latencia y la consistencia.

Medir con el set después de cada uno. Los puntos 4 a 7 siguen según lo que muestre el set. El
punto 8 queda descartado por ahora.
