# 108 — Arreglos del informe QA 3 (lo más pedido, niveles a y b)

**Contexto.** `docs/listo-para-vender-qa3.md` marcó, en lo que más piden los clientes:

- **A1 (responde bien y con fuente): 83 %,** con umbral del 90 %. Hubo dos omisiones con modelo real:
  - **ac01:** dijo el plazo de entrega a Córdoba, pero no que el pedido se despacha antes, en 48 h hábiles.
  - **ac03:** dijo el plazo de arrepentimiento, pero no que el reembolso lo aprueba una persona.
  - El tercer caso (dw01) ya se arregló en el PR #87 (tope de fragmentos por documento).
- **Riesgo 2:** la página `/c/<empresa>` atiende aunque la empresa no haya salido en vivo. Si el dueño pone el botón "Chat with us" antes de salir, sus clientes hablan con un agente que no pasó el chequeo.

Los otros riesgos no son del agente ni de lo más pedido:

- **El modelo gratis:** es una condición de venta.
- **Custom Liquid y Tiendanube sin código externo:** son de instalación.
- **Páginas vacías:** el agente ya dice que no sabe.

El nivel b no corrió con modelo real (sin cuota), así que no tiene fallas registradas.

## 1. Respuestas con política: las condiciones que cambian lo que va a pasar

**Opciones.**
1. Escribir rúbricas más blandas. Descartada: sería bajar el umbral.
2. Una regla en el prompt: al responder con una política, sumar en una frase las condiciones del mismo documento que cambian lo que va a pasar (el despacho antes de la entrega, quién aprueba, un costo o una excepción).
3. Agregar los fragmentos vecinos del mismo documento en la búsqueda. Ya llegan: el modelo los tenía y no los dijo.

**Decisión: la 2.** Es el prompt `system_v6` (y `system_v6_en`). La versión nueva queda registrada en cada corrida de evals.

- No cambia las reglas de derivación ni de fuentes.
- Los evals simulados no cambian: clasifican por reglas.
- Hay que confirmarlo con modelo real cuando vuelva la cuota (ac01, ac03).

## 2. El chat antes de salir en vivo

**Opciones.**
1. Avisarlo en la guía. Descartada: depende de que el dueño la lea.
2. Cortar `/c/…` hasta salir en vivo, sin excepciones. Descartada: el dueño no podría probar su página ni la vista previa del panel.
3. **Un pase firmado.** El panel le da al dueño un pase con su empresa y un vencimiento (12 h, como la sesión del panel). Con el pase, `/c/…`, la vista detrás de escena y el widget abren una sesión. Sin el pase, el público ve un aviso amable.

**Decisión: la 3** (`app/channels/web/chat_pass.py`).

- **Atienden siempre al público:**
  - las empresas en vivo;
  - las empresas en pausa (responde una persona, decisión 090);
  - las de demo (Acme y Northwind);
  - las pruebas gratis.
- **Antes de salir en vivo:**
  - `GET /c/…` sin pase muestra "El chat de {empresa} llega pronto" (en el idioma de la empresa), con `noindex` y sin widget.
  - `POST /chat/session` sin pase responde 403. Es el control real: la página es solo la cara.
- **Dónde lleva el pase el panel:**
  - Test (playground);
  - la vista previa de Brand & voice;
  - "Open your chat page", que pasa por `/panel/chat-page` y redirige con el pase;
  - el link a detrás de escena.
- **El link público** (el del botón del menú, el del email al programador) no lleva pase. Funciona solo después de salir en vivo, que es lo buscado.
- **Las sesiones abiertas antes** de este cambio siguen andando hasta que el navegador las descarte. No se cortan conversaciones a la mitad.
- **El pase no da acceso al panel ni a datos:** solo deja abrir una sesión del chat de esa empresa, como cualquier visitante de una empresa en vivo.
