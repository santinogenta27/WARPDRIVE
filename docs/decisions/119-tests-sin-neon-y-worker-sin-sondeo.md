# 119 — Tests y evals sin Neon, y un worker que deja dormir a la base

**Estado:** implementada en este PR.

## 1. Tests y evals solo contra una Postgres local o la del CI

**Contexto.** Los tests y los evals corrían contra `DATABASE_URL`, que en el `.env` de desarrollo
apunta a Neon (la demo o staging). Cada corrida gasta horas de cómputo de Neon y puede dejar datos
en una base que usan otros (ver la decisión 120). Encima, una corrida completa contra Neon tarda
unos 110 minutos (`docs/qa-informe.md`).

**Decisión.**

- `app/db/safety.py` dice si una URL apunta a Neon. Mira el **host** de la conexión, no el
  texto de la URL. Acepta URLs y cadenas `host=… dbname=…`.
- `make test` se niega a correr: `conftest.py` corta la sesión de pytest (código 2) antes de
  conectarse. Vale también para `pytest` a mano.
- `make evals` y `make evals-en` se niegan igual: `evals/runner.py` lo comprueba antes de migrar.
- El mensaje dice qué hacer: `make dev` con Docker y la URL local, o dejar que corra el CI.
- `make test-sin-base` (`TESTS_SIN_BASE=1`) corre solo los tests que no usan base y saltea el
  resto. Sirve en una PC sin Docker. Los evals siempre usan base: sin Docker los corre el CI.
- Los scripts de `evals/` que usan `DATABASE_URL_STAGING` a propósito (`prueba_prospecto.py`,
  `tiempos_prueba.py`, el QA) no cambian: no son `make test` ni `make evals`.

## 2. El worker de la API no consulta la base cada 10 minutos

**Contexto.** El hilo de `app/companies/worker.py` revisaba la cola cada 10 minutos
(`IDLE_SECONDS = 600`) y en cada vuelta corría el informe semanal y la sincronización de sitios.
Neon apaga el cómputo tras 5 minutos sin consultas, así que con el servicio despierto la base no se
apagaba nunca.

**Decisión.** El hilo duerme hasta que pasa una de estas cosas:

- **Un `kick()`.** Ya lo llaman todas las rutas que encolan: onboarding, simulaciones, chequeo de
  Go live, lectura del sitio, prueba gratis, prospectos.
  - El aviso de apertura de un prospecto (`/try/p/…`) llamaba a `kick()` antes de confirmar la
    transacción. Sin el sondeo, el worker no veía el job. Ahora lo llama después.
- **Vence un job programado de la cola.**
  - Ejemplos: un reintento con espera, el resto de un armado pausado por un 429, el vencimiento de
    una prueba.
  - `Worker.next_due()` dice cuánto falta. Lo pregunta con la misma conexión con la que acaba de
    procesar la cola: no despierta la base de nuevo.
  - Cuenta también un job `running` que se daría por colgado, por si el proceso se cayó a mitad.
- **Tocan las tareas periódicas.** El informe semanal y la sincronización de sitios corren como
  mucho cada 6 horas (`PERIODIC_EVERY`). Las dos son idempotentes. Un `kick` en el medio procesa
  la cola pero no las repite.

**Detalles.**

- Si la base falla, el hilo no se cae: vuelve a probar en 15 minutos (`RETRY_AFTER_ERROR`) o
  antes, con un `kick`.
- Las 6 horas se cuentan **por proceso**. Al arrancar, el servicio corre las tareas una vez.
  En el plan gratis de Render el servicio arranca con la primera visita después de dormirse, y
  en ese momento la base ya está despierta por el arranque y las migraciones. No hace falta
  guardar en la base cuándo corrieron.
- **Cambio de comportamiento.** Un job encolado desde **otro proceso** (un script local contra la
  misma base) ya no lo toma el hilo a los 10 minutos. Espera al próximo arranque, a un `kick` o
  a que venza otro job. La decisión 120 trata ese caso.

**Tests.**

- `test_base_de_tests.py`:
  - qué URLs se rechazan y cuáles no;
  - que pytest y `evals/runner.py` se niegan contra Neon sin conectarse.
- `test_worker_sin_sondeo.py`:
  - cuánto duerme el hilo en cada caso;
  - que las tareas no corren más de una vez cada 6 horas;
  - que una falla de la base no tumba el hilo;
  - `next_due()` contra la base (lo corre el CI).
