# 120 — Quién procesa la cola en Render y por qué quedaron jobs sin tomar

**Estado:** propuesta, pendiente de aprobación. No cambia código.

## Contexto

En la base de staging quedaron jobs en cola sin procesar desde el 11/12 a las 18:07 UTC: 12
armados de prueba (`trial_build`) y 13 vencimientos (`trial_expire`). Lo vio la decisión 118.
Esa base ya no se puede leer, así que esto sale del código, no de los datos.

UptimeRobot llama a `/health` cada 5 minutos, y `/health` no toca la base. Así Render no duerme
el servicio, y el hilo de la cola sigue vivo.

## Qué proceso debería tomarlos

**El hilo `onboarding-worker` dentro de uvicorn** (`app/companies/worker.py`, decisión 026).

- El `startCommand` de `render.yaml` solo levanta uvicorn, y alcanza: al arrancar la API,
  `lifespan` (`app/main.py`) llama a `kick()` y ese hilo arranca dentro del mismo proceso.
- Toma `onboarding_run`, las simulaciones, `trial_build`, `trial_expire` y la lectura del sitio.
- `python -m app.jobs` (`make worker`) es otro worker: solo toma los mensajes de WhatsApp y
  Twilio. No está en `render.yaml`, y el plan gratis de Render no tiene servicios worker.

## Por qué no los toma

Con el servicio siempre despierto, el sondeo de 10 minutos que había antes de la decisión 119
tendría que haberlos tomado. Que no lo hiciera apunta a que el hilo no llegaba a esa base o no
podía usarla. Lo que se puede afirmar desde el código, de más a menos probable:

1. **No se sabe qué servicio de Render usa staging.**
   - `render.yaml` define un solo servicio (`acme-chat-demo`) con `DATABASE_URL`, que es la base
     de la demo.
   - Otro servicio, como `warpdrive-5vui` (decisión 094), se configuró desde el panel de Render.
   - Si ningún servicio tiene la URL de staging en `DATABASE_URL`, nadie procesa esa cola, salvo
     un uvicorn local.
2. **Puede que la base no respondiera.**
   - Si Neon cortó el cómputo (por ejemplo, por cuota agotada), `connect()` falla.
   - En ese caso el hilo deja en los logs "El worker del onboarding falló" y los jobs siguen en
     cola.
   - El sondeo cada 10 minutos, con el servicio siempre despierto, mantenía Neon encendido todo
     el día: es lo que la decisión 119 saca.
3. **Los jobs encolados desde otro proceso no avisan a Render.**
   - `kick()` es un aviso dentro del proceso.
   - Los scripts locales contra staging encolan jobs en la misma base: `evals/prueba_prospecto.py`,
     el QA, un `make api` local.
   - Ejemplo: `prueba_prospecto.py --build` crea el prospecto con `prospect.create`, que encola el
     armado y el vencimiento. El script borra el armado y lo corre localmente. Pero
     `run_build` encola el resto del armado (`phase: rest`, con fecha) y el vencimiento queda.
     Es exactamente el job que la decisión 118 encontró sin correr.
   - Sola, esta causa no explica el atraso: con el sondeo, el hilo de Render los habría tomado.
     Sí define cuánto esperan desde la decisión 119.

**Sobre los 13 vencimientos.** No están necesariamente atrasados.

- `trial_expire` se encola para dentro de 7 días (prueba gratis) o 14 (prospecto).
- Uno creado el 11/12 vence entre el 18/12 y el 25/12.
- Solo estaban atrasados los que tenían `run_after` anterior a la fecha en que se miró la base.

**Para confirmarlo** (con la cuenta del dueño):

- En Render, qué servicio tiene la URL de staging en `DATABASE_URL`.
- Si sus logs tienen "El worker del onboarding falló" después del 11/12 a las 18:07 UTC.
- En Neon, el consumo de cómputo del proyecto de staging, y si se suspendió.

## Con la decisión 119

Con el servicio siempre despierto, el hilo se despierta solo:

- con un `kick()`;
- cuando vence un job programado (el resto de un armado, un reintento, un vencimiento);
- cada 6 horas.

En cada despertar procesa toda la cola. Un job encolado desde otro proceso espera, entonces, como
mucho 6 horas o hasta el próximo despertar.

## Opciones

1. **Asignar staging a un servicio de Render y revisar sus logs.** Es lo necesario: sin un
   servicio, nadie procesa esa cola.
2. **Que los scripts locales no dejen jobs.** `evals/prueba_prospecto.py` procesaría al final, con
   un `Worker` local, los jobs de su prueba: el resto del armado. El vencimiento queda programado
   y lo toma Render.
3. **Un servicio worker siempre encendido** (plan pago): no hace falta mientras UptimeRobot
   mantenga despierta la API.

No hace falta un workflow programado que llame a `/health`: UptimeRobot ya lo hace.

## Recomendación

**1 + 2.**

- Primero, confirmar qué servicio usa staging y si la base respondía.
- Después, que `prueba_prospecto.py` procese los jobs que deja su prueba, en un PR aparte.
- Los jobs de la base vieja se pierden con ella. Si staging pasa a una base nueva, no hay nada
  que migrar.
