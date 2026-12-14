# 120 — Quién procesa la cola en Render y por qué quedaron jobs sin tomar

**Estado:** propuesta, pendiente de aprobación. No cambia código.

## Contexto

En la base de staging quedaron jobs en cola sin procesar desde el 11/12 a las 18:07 UTC: 12
armados de prueba (`trial_build`) y 13 vencimientos (`trial_expire`). Lo vio la decisión 118.
Esa base ya no se puede leer, así que esto sale del código, no de los datos.

## Qué proceso debería tomarlos

**El hilo `onboarding-worker` dentro de uvicorn** (`app/companies/worker.py`, decisión 026).

- El `startCommand` de `render.yaml` solo levanta uvicorn, y alcanza: al arrancar la API,
  `lifespan` (`app/main.py`) llama a `kick()` y ese hilo arranca dentro del mismo proceso.
- Toma `onboarding_run`, las simulaciones, `trial_build`, `trial_expire` y la lectura del sitio.
- `python -m app.jobs` (`make worker`) es otro worker: solo toma los mensajes de WhatsApp y
  Twilio. No está en `render.yaml`, y el plan gratis de Render no tiene servicios worker.

## Por qué no los toma

Lo que se puede afirmar desde el código, de más a menos probable:

1. **El hilo vive solo mientras vive el proceso web.**
   - El plan gratis de Render duerme el servicio tras 15 minutos sin visitas (`docs/render.md`), y
     el hilo muere con él.
   - Que el hilo trabaje no cuenta como visita: Render lo duerme igual.
   - Mientras duerme, nadie procesa la cola. Lo pendiente se procesa en el próximo arranque, que
     llega con la próxima visita.
2. **Un job encolado desde otro proceso no despierta a Render.**
   - `kick()` es un aviso dentro del proceso.
   - Los scripts locales contra staging encolan jobs en la misma base: `evals/prueba_prospecto.py`,
     el QA, un `make api` local.
   - Ejemplo: `prueba_prospecto.py --build` crea el prospecto con `prospect.create`, que encola el
     armado y el vencimiento. El script borra el armado y lo corre localmente. Pero
     `run_build` encola el resto del armado (`phase: rest`, con fecha) y el vencimiento queda.
     Es exactamente el job que la decisión 118 encontró sin correr.
   - Antes de la decisión 119, esos jobs dependían del sondeo cada 10 minutos, y solo si Render
     estaba despierto.
3. **Los jobs con fecha necesitan el proceso despierto cuando vencen.** Es el caso del resto del
   armado tras un 429, de los reintentos con espera y de los vencimientos. En el plan gratis, casi
   nunca lo está.
4. **No se sabe qué servicio de Render usa staging.**
   - `render.yaml` define un solo servicio (`acme-chat-demo`) con `DATABASE_URL`, que es la base
     de la demo.
   - Otro servicio, como `warpdrive-5vui` (decisión 094), se configuró desde el panel de Render.
   - Si ningún servicio tiene la URL de staging en `DATABASE_URL`, nadie procesa esa cola, salvo
     un uvicorn local.
5. **Puede que la base no respondiera.**
   - Si Neon cortó el cómputo (por ejemplo, por cuota agotada), `connect()` falla.
   - En ese caso el hilo deja en los logs "El worker del onboarding falló" y los jobs siguen en
     cola.
   - El sondeo cada 10 minutos mantenía Neon despierto: es lo que la decisión 119 saca.

**Sobre los 13 vencimientos.** No están necesariamente atrasados.

- `trial_expire` se encola para dentro de 7 días (prueba gratis) o 14 (prospecto).
- Uno creado el 11/12 vence entre el 18/12 y el 25/12.
- Solo estaban atrasados los que tenían `run_after` anterior a la fecha en que se miró la base.

**Para confirmarlo** (con la cuenta del dueño):

- En Render, qué servicio tiene la URL de staging en `DATABASE_URL`.
- Si ese servicio arrancó después del 11/12 a las 18:07 UTC.
- Si sus logs tienen "El worker del onboarding falló" después de esa fecha.
- En Neon, el consumo de cómputo del proyecto de staging, y si se suspendió.

## Opciones

1. **Un servicio siempre encendido.**
   - Un plan pago de Render (Starter) o un Background Worker con `python -m app.companies.worker`
     (habría que agregarle un `__main__`).
   - Es lo más robusto, pero cuesta plata todos los meses.
2. **Despertar a Render cada 6 horas desde afuera.**
   - Un workflow programado de GitHub Actions (gratis) hace `GET /health` a cada servicio.
   - El arranque llama a `kick()`, que procesa lo vencido y corre el informe y la sincronización.
   - No hace falta guardar secretos en GitHub: solo la URL pública.
   - Límite: Render vuelve a dormir 15 minutos después de la última visita. Si corta un job
     largo, queda `running` y se recupera en un despertar posterior, cuando vence su
     `lock_timeout` de una hora.
3. **Procesar la cola desde GitHub Actions.**
   - Un `python -m app.companies.worker --once` programado procesa la cola contra la base y
     termina.
   - No depende de Render.
   - Pero hay que poner en GitHub `DATABASE_URL`, `ENCRYPTION_KEY` y las claves de los modelos,
     y la base de producción quedaría al alcance de otro lugar más.
4. **Que los scripts locales no dejen jobs.** `evals/prueba_prospecto.py` procesaría al final, con
   un `Worker` local, los jobs de su prueba: el resto del armado; el vencimiento queda programado.
   No arregla Render, pero saca la fuente más común de jobs huérfanos en staging.

## Recomendación

**2 + 4, después de confirmar el punto 4 de la lista de causas.**

- Primero, asignar staging a un servicio de Render. Si no hay ninguno, la opción 2 no tiene a
  quién despertar.
- Con la decisión 119, un despertar cada 6 horas mantiene Neon encendido unos minutos por vez, no
  todo el día.
- Pasar a la opción 1 cuando haya clientes pagos: un armado o un vencimiento no puede esperar
  6 horas.
- Los jobs de la base vieja se pierden con ella. Si staging pasa a una base nueva, no hay nada
  que migrar.
