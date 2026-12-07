# 110 — Modelo del agente de la prueba gratis: Flash-Lite o Flash

**Contexto.** La prueba gratis atiende con Gemini y la clave propia de la prueba (decisión 100):
`gemini-3.5-flash-lite` para el agente, el clasificador y el supervisor (`render.yaml`). La tarea
pide medir las mismas conversaciones de compra con Flash-Lite y con Gemini Flash
(`gemini-3.8-flash`) y recomendar uno, **sin cambiarlo**. El banco y el método están en
[qa-prueba-agente.md](../qa-prueba-agente.md).

## Lo medido (7/12/2026)

| | Flash-Lite (3.5) | Flash (3.8) |
|---|---|---|
| Cuota gratis de la clave de la prueba | **500 pedidos por día** | **20 pedidos por día** (igual 3.6) |
| Disponibilidad hoy | estable (solo el límite por minuto, ~15) | **503 en los 2 intentos** de la noche |
| Llamadas por mensaje del visitante | 4,8 (clasificador, agente ×2–3, supervisor) | ~2,4 del agente (el resto sigue en Flash-Lite) |
| Tokens por llamada (entrada / salida) | 3.278 / 104 | similar de entrada |
| Duración por llamada | 2,7 s | 5,6 s (medido en 3.6, con salidas más largas) |
| Costo por mensaje, plan pago | US$ 0,0060 | US$ 0,0098 (solo el agente en Flash) |
| Costo por prueba (30 mensajes), plan pago | **US$ 0,17** | **US$ 0,29**; US$ 0,50 con los precios desde el 1/1/2027 |
| Calidad en el banco (antes) | ver el informe | **no se pudo medir**: 503 y 20 pedidos por día |

Con la cuota gratis, la clave de la prueba alcanza para **~100 mensajes por día entre todas las
pruebas** (500 / 4,8): unas 3 pruebas completas de 30 mensajes. Flash, con 20 pedidos por día,
alcanza para ~8 mensajes por día. Este banco agotó la cuota diaria de Flash-Lite el 7/12 a las
00:50 (hora local). Si la clave del `.env` es la misma que usa producción, una prueba real en
esas horas habría quedado sin modelo hasta que se renovara, con el aviso de "la demo está muy
ocupada" (decisión 100).

Latencia: `GEMINI_MIN_INTERVAL` no está definido en producción y la prueba espera 6 s entre
llamadas. Con 4,8 llamadas por mensaje son ~20 s de pausas, además de los ~13 s de modelo (p50
8 s, p90 35 s en el banco con 1–3 s de pausa).

## Opciones

1. **Flash-Lite con la cuota gratis (como hoy).** US$ 0, pero ~100 mensajes por día en total y
   pausas de 6 s. Una tanda de prospectos o una prueba compartida en una charla la agota.
2. **Flash-Lite con facturación en la clave de la prueba.** ~US$ 0,17 por prueba completa. Sin
   el techo diario, y con el límite por minuto del plan pago se puede bajar la pausa a 0–1 s
   (~15–20 s menos por mensaje).
3. **Flash para el agente.** Necesita facturación sí o sí (20 pedidos por día no sirven para una
   demo), cuesta ~1,7× hoy y ~3× desde 2027, cada llamada tarda ~2× y hoy no estuvo disponible.

## Recomendación

**Mantener Flash-Lite y activar la facturación en la clave de la prueba (opción 2)**, con un tope
de gasto mensual en Google AI Studio, y después definir `GEMINI_MIN_INTERVAL=1` para la prueba.
Las mejoras de calidad del banco salen del catálogo, la búsqueda y las instrucciones
([qa-prueba-agente.md](../qa-prueba-agente.md)), no del modelo. Volver a evaluar Flash con
`python evals/ventas_prueba.py --label flash --agent-model gemini-3.8-flash` cuando la clave
tenga facturación: ese número es el que falta para descartarlo por calidad y no solo por cuota,
costo y disponibilidad. Este documento no cambia el modelo.
