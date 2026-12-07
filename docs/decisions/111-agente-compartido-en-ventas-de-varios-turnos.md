# 111 — El agente compartido en ventas de varios turnos (propuesta, sin implementar)

**Contexto.** La auditoría del agente de la prueba gratis como vendedor
([qa-prueba-agente.md](../qa-prueba-agente.md)) encontró causas de derivaciones y de respuestas
pobres que están en el agente compartido (`app/agent/`, `app/rag/`), no en la prueba. La tarea
permite tocarlo solo si también mejora al producto de los clientes y se demuestra con el set de
oro (`evals/oro.py`) y los evals de Acme y Northwind sin regresiones. Medir el set de oro con
modelo real necesita varios días de cuota gratis (decisión 107), así que estos cambios quedan
propuestos. En la prueba se resolvió lo que se pudo **desde `app/trial/`**.

## Propuestas

1. **El supervisor ve la conversación reciente** (`supervisor.review`).
   - Hoy ve solo el mensaje nuevo. En el turno 3 de una venta, "el talle 10 que dijiste" o un
     producto recomendado en el turno 1 le parecen inventados: pide reescribir dos veces y el
     caso termina derivado (ab01 en el banco de la prueba).
   - En la prueba: `TrialAgent._supervise` le agrega las últimas 6 líneas de la conversación al
     mensaje, como dato.
   - Propuesta: un bloque `<conversacion>` en `review`, con las mismas 6 líneas, para todas las
     empresas. Medir con `oro.py --real` niveles a y c (multi-turno) y `make evals`.
2. **El supervisor lee primero los resultados más nuevos.**
   - Lee 6000 caracteres de herramientas en orden de llamada. Con una búsqueda grande y después
     un carrito, el carrito quedaba afuera y rechazaba el link "sin una llamada visible a
     armar_carrito" (dw04).
   - En la prueba: `TrialAgent._supervise` invierte el orden, y la búsqueda de la prueba manda
     menos variantes (resumen por color).
   - Propuesta: invertirlo en `review` para todos.
3. **El control de precios acepta un presupuesto dicho antes por el cliente** (`grounding`).
   - Hoy un monto solo vale si viene de una herramienta o de un documento: "dentro de tus $40"
     se rechaza (dw01), y obliga a reescribir.
   - En la prueba: la búsqueda devuelve los filtros aplicados (`filters.max_price`), así que el
     monto tiene respaldo cuando el agente filtra por presupuesto.
   - Propuesta: aceptar montos que el cliente escribió en la conversación cuando la respuesta
     los usa como presupuesto (no como precio de un producto). Riesgo: que un precio inventado
     igual a un número del cliente pase; por eso necesita evals.
4. **`consulta_general` no deriva cuando la empresa es una tienda y la pregunta es de compra.**
   - `GENERAL_INSTRUCTIONS` dice "si no está en los documentos, derivá". Para una tienda, "¿qué
     diferencia hay entre A y B?" o "¿venden X?" terminan en una persona.
   - En la prueba: `shopping` cubre comparar, dudar por el precio y "¿venden X?", y un tipo
     nuevo, `store_questions`, cubre envíos, devoluciones y pagos sin derivar.
   - Propuesta: lo mismo como plantilla de tipos de caso para las empresas con catálogo.
5. **La búsqueda full-text usa `spanish` para todas las empresas** (`chunks.tsv`,
   `rag/search._FTS_QUERY`).
   - Para una tienda en inglés, "shipping" y "returns" se cortan con raíces del castellano, y
     los fragmentos de políticas sin vector (cuota de embeddings agotada) no aparecen.
   - Propuesta: la configuración de texto por idioma de la empresa (columna generada con
     `regconfig` del tenant), con migración aditiva y reindexado idempotente.
6. **La búsqueda de documentos usa solo el mensaje nuevo** (`loop`: `hybrid_search(text)`).
   - "¿Y si no me queda, lo puedo devolver?" funciona; "¿y a Canadá?" después de una pregunta
     de envíos no trae la política.
   - Propuesta: sumar el mensaje anterior del cliente a la consulta cuando el nuevo es corto.
7. **La pausa entre llamadas de la prueba es de 6 s** (`GEMINI_MIN_INTERVAL` sin definir en
   producción). Un turno con clasificador, dos llamadas del agente y supervisor suma ~18 s de
   pausas. Ver la decisión 110.

**Recomendación:** hacer 1 y 2 primero (son los que más derivan en ventas de varios turnos),
medidos con `oro.py --real` niveles a y c y `make evals`; después 4 y 5.
