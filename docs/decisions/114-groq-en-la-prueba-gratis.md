# 114 — Groq en el chat de la prueba gratis, con Gemini de respaldo

**Contexto.** El chat de la prueba gratis tardaba ~23 s por mensaje, sin pagar APIs. Va con
Gemini 3.5 Flash-Lite y la clave de la prueba (decisiones 100 y 110). Antes de cambiar nada se
midió cada turno con el log de tiempos (decisión 025), con dos agregados:

- la pausa entre llamadas de Gemini (`GEMINI_MIN_INTERVAL`, 6 s por defecto) se cuenta como
  `espera` y no como generación;
- cada llamada dice qué modelo respondió.

Se midieron 5 preguntas típicas, cada una en una conversación nueva, contra la prueba de
lepou.com.ar en staging. El script es `python evals/tiempos_prueba.py --label <etiqueta>` y la
tabla comparada sale con `--report antes,despues`.

## Lo medido (11/12/2026)

| Pregunta | Antes (s) | Después (s) | Llamadas | Quién respondió después |
|---|---|---|---|---|
| ¿Qué talle me recomendás? | 16,0 | 5,2 | 2 | Groq |
| ¿Tienen envío? | 21,3 | 5,4 | 3 | Groq |
| ¿Cuánto sale (un producto)? | 36,8 | 26,9 | 5 | Groq el clasificador; Gemini el resto (429 de Groq) |
| ¿Qué medios de pago aceptan? | 20,8 | 4,8 | 3 | Groq |
| ¿Puedo cambiar un producto si no me queda? | 21,1 | 15,2 | 3 | Groq el clasificador; Gemini el resto (429 de Groq) |
| **Promedio** | **23,2** | **11,5** | 3,2 | |

- **Antes:** 77 de los 116 s (el 67 %) fueron la pausa de 6 s entre llamadas a Gemini. Cada
  llamada genera en 1 a 4 s y la búsqueda tarda menos de 1 s.
- **Con Groq:** `openai/gpt-oss-20b` responde cada llamada en 0,4 a 0,9 s, y un mensaje completo
  tarda ~5 s. De eso, 1,6 a 2,7 s son consultas a la base de staging.
- **El límite de Groq:** la clave gratis de Groq tiene 8.000 tokens por minuto y 1.000 pedidos por
  día. Una llamada de la prueba usa entre 700 y 2.400 tokens de entrada, así que dos mensajes
  seguidos en el mismo minuto lo agotan y el resto del turno sale por Gemini con su pausa. Es lo
  que pasó en las preguntas 3 y 5: corrieron una detrás de otra.

## Opciones

1. Bajar la pausa de Gemini. Es el arreglo más grande con Gemini, pero sube el riesgo de 429 por
   minuto en el nivel gratis (la decisión 110 lo deja para cuando haya facturación).
2. Groq primero, con su propia clave de la prueba, y Gemini de respaldo, sin esperar a que Groq
   renueve su cuota.
3. Groq solo, sin respaldo. Queda sin modelo apenas se agotan los tokens del minuto.

## Recomendación (aplicada): 2

- **Las claves.** `TRIAL_GROQ_API_KEY` y `TRIAL_GROQ_MODEL` (por defecto `openai/gpt-oss-20b`) se
  leen solo en `app/trial/keys.py`, como `TRIAL_GEMINI_API_KEY`, y un test lo verifica. Nunca se
  usan `GROQ_API_KEY` ni `GEMINI_API_KEY` de la plataforma.
- **El proveedor.** `TrialChatProvider` en `keys.py` reusa `app/llm/groq.py` con un transporte
  sin esperas ni reintentos. Ante un 429, un 5xx, un corte de red, un timeout de 20 s, una salida
  que Groq no pudo interpretar o un modelo sin precio, la misma llamada sale por Gemini con la
  clave de la prueba (`TrialProvider`), con el evento `respaldo` en `usage`.
- **El descanso de Groq.** Después de una falla, Groq no se vuelve a probar por un rato:
  - 20 s después de un 429 por minuto;
  - 1 h después de agotar la cuota diaria;
  - 60 s después de cualquier otra falla.
- **Si fallan los dos.** Si Gemini también está sin cuota, sigue igual que antes: "la demo está
  muy ocupada" (decisión 100).
- **Sin clave de Groq.** Sin `TRIAL_GROQ_API_KEY`, el chat va solo con Gemini, como antes.
- **Lo que no cambia.** El armado de la prueba y los embeddings siguen solo con Gemini (Groq no
  tiene embeddings). Todo pasa por `LLMClient` y el uso queda en `usage`.
- **Razonamiento mínimo.** Con Gemini, el chat pide `thinkingLevel: MINIMAL` en todas sus
  llamadas. Antes el supervisor no pedía nivel y usaba el que Gemini trae por defecto. Con Groq,
  `reasoning_effort: low`, el mínimo de gpt-oss.
- **Un cambio en `groq.py`.** Con `max_retries=0`, una salida inválida terminaba en
  `AssertionError`. Ahora lanza `GroqGenerationFailed`, que el proveedor ya convierte en rechazo.

## Propuestas, sin aplicar

Llamadas que se pueden saltear o juntar en el turno de la prueba, según la medición:

1. **Juntar el clasificador con la primera llamada del agente.** La prueba tiene pocos tipos de
   caso. Ahorra una llamada y ~700 tokens por mensaje, con lo que entra un mensaje más por minuto
   en Groq. Cambia el ciclo compartido del agente, así que pide su propia tarea y los evals.
2. **Saltear el supervisor cuando la respuesta solo repite datos de una herramienta del
   catálogo** (precio, link). Ahorra 1 llamada (0,6 s con Groq; ~6 s con Gemini y la pausa). Es
   un cambio de calidad: medirlo antes con `evals/ventas_prueba.py`.
3. **Bajar la pausa de Gemini solo en el chat de la prueba** (de 6 a 1–2 s). Hoy es lo que más
   pesa cuando Groq se queda sin tokens del minuto. Con Groq absorbiendo la mayoría de las
   llamadas, Gemini recibe menos de 15 por minuto, pero con varias pruebas a la vez podría dar
   429 por minuto. Medirlo con el banco antes de aplicarlo.
4. **Pagar Groq** (Dev tier, ~US$ 0,075 / 0,30 por millón de tokens con gpt-oss-20b) quita el
   límite de 8.000 tokens por minuto. Queda fuera de esta tarea, que es sin pagar.
