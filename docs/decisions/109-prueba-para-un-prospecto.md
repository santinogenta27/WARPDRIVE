# 109 — Prueba armada para un prospecto

**Contexto.** Para vender, el operador quiere mandarle a un prospecto un link donde chatee con el agente armado con su propia tienda, sin email, sin código y sin login. Junto con el link quiere 3 preguntas con las respuestas reales del agente, para pegar en el email.

Hoy la prueba gratis (`/try`, decisión 075) pide el email del visitante y un código.

**Alcance pedido:**

- solo `backend/app/trial/` y una pantalla del operador;
- la misma clave del modelo de la prueba (`TRIAL_GEMINI_API_KEY`);
- los mismos límites (30 mensajes);
- migración aditiva y jobs idempotentes.

## Decisiones

1. **La prueba del prospecto es una fila de `trials` con `prospect = true`.**
   - Usa el mismo armado, el mismo agente, los mismos límites y el mismo borrado.
   - **Opción descartada: una tabla aparte.** Duplicaba el armado, que lee y escribe `trials`.
   - **Los índices únicos de email y dominio pasan a ser parciales (`where not prospect`):**
     - El prospecto no tiene email obligatorio.
     - Su tienda puede haber pedido antes una prueba en `/try`, cuya fila queda después de borrada.
   - Una fila vieja (sin la columna) queda con `prospect = false`, así que el código de otras ramas sigue igual contra la base compartida. Es la única parte no aditiva, y relaja la restricción en lugar de endurecerla.
2. **El link: `/try/p/{código}`.**
   - **El código** es `secrets.token_urlsafe(24)`: 192 bits al azar, no se adivina.
   - **En la base,** como en `/try`, va su hash en `token_hash`. Además va cifrado con la clave de la empresa (`code_enc`), para que el botón "Copy link" lo pueda mostrar de nuevo.
   - **Vence a los 14 días** (`prospect_expires_at`). El borrado de la empresa se encola para ese día.
   - **Un código inválido, vencido o borrado** muestra una página amable con el WhatsApp del equipo.
3. **Sin email ni código para chatear.** La empresa de prueba se crea al armarla.
   - La verificación por código sigue solo para ver los pedidos de ejemplo `DEMO-100x`. El código llega al email del contacto, si el operador lo cargó.
   - Sin email, la página explica que para ver esos pedidos hay que escribirnos.
4. **Las 3 preguntas son del agente de verdad.**
   - **Cuándo:** al terminar el armado, una fase del mismo job (`phase: questions`, con su clave idempotente).
   - **Qué hace:** le hace 3 preguntas al agente de la prueba, por el mismo camino que el chat (`handle_inbound`), y guarda el texto que el agente mandó, leído de `case_messages`.
   - **Las preguntas:**
     - el precio de un producto;
     - el más barato (o el link para comprar);
     - envíos (o devoluciones si no hay página de envíos).
   - **Esperan a que termine la indexación** (`progress.background = "done"`): vuelven a mirar cada minuto, hasta 20 minutos desde que se armó la prueba, y después preguntan igual. El tope es por tiempo: el worker puede tardar varios minutos en despertar.
     - **Por qué:** con Death Wish corrieron con 100 de 464 fragmentos con vector.
     - **Qué pasó:** la de devoluciones derivó, aunque la política ("60 day money back guarantee") estaba leída. La búsqueda por palabras no la encontró porque dice "refund" y no "return".
   - **Si la pregunta de la política deriva,** se le pregunta al agente la otra (envíos o devoluciones) y se muestra la que respondió. Las dos son respuestas reales; ninguna se edita.
   - **No cuentan** para los 30 mensajes del prospecto. Esos casos se archivan, así no aparecen en su resumen.
   - **Si una respuesta deriva o falla,** se marca así y no se reemplaza.
5. **Los avisos, una sola vez.**
   - **Qué los marca:** `opened_at` y `first_message_at` se marcan con `update … where … is null returning`.
   - **Cómo se manda el email:** por un job con clave idempotente (`prospect-opened-{id}`, `prospect-first-{id}`). Un doble clic o un reintento no manda dos emails, y si el turno del chat se revierte, el aviso tampoco sale.
   - **Abrirlo el operador desde su lista no cuenta como apertura.** La lista agrega una firma (`op=`) al link.
6. **Mientras el catálogo se sigue indexando, nunca "no lo tenemos".**
   - **Cuándo aplica:** mientras `progress.background = "pending"`.
   - **En la herramienta:** si `buscar_productos` no encuentra nada, lo devuelve con `catalog_loading: true`.
   - **En el agente:** si la respuesta niega tener el producto ("no lo tenemos", "we don't carry"…), se reemplaza en código por "lo estoy buscando, ¿me das más detalles?".
   - **También aplica a `/try`:** es el mismo agente de la prueba.
7. **Borrar desactiva.** Es el mismo `expire` de la prueba: borra la empresa y marca la fila `expired`. El link muestra la página amable.
