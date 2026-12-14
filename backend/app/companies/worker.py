"""Worker del onboarding dentro del proceso de la API (decisión 026).

El plan gratis de Render tiene un solo servicio, sin proceso worker. El pipeline se encola en
`jobs` como cualquier otro job y lo toma un hilo de este proceso, con el mismo `Worker` de la
cola (mismas garantías: un job no se ejecuta dos veces y, si falla, se reintenta).

El hilo no consulta la base todo el tiempo: eso no deja que Neon se apague (decisión 119).
Duerme hasta que pasa una de estas cosas:
  * alguien encola un job y llama a `kick` (después de confirmar la transacción);
  * vence un job programado de la cola: un reintento, el resto de un armado, un vencimiento;
  * tocan el informe semanal y la sincronización de sitios, que corren como mucho cada 6 horas.
Al arrancar la API revisa una vez, para retomar una corrida que haya quedado a mitad por un
reinicio.
"""

import logging
import os
import threading
import time
from dataclasses import dataclass
from datetime import timedelta

from app.companies.onboarding import JOB_KIND, run_onboarding_job
from app.jobs.worker import Handler, Worker

logger = logging.getLogger(__name__)
_wake = threading.Event()
_lock = threading.Lock()
_thread: threading.Thread | None = None
# El informe semanal y la sincronización de sitios: como mucho una vez cada 6 horas.
PERIODIC_EVERY = timedelta(hours=6)
# Si la base no responde, vuelve a probar más tarde (o antes, con un kick).
RETRY_AFTER_ERROR = timedelta(minutes=15)
# Una corrida puede tardar varios minutos: un job en curso no se da por colgado hasta pasada una
# hora.
LOCK_TIMEOUT = timedelta(hours=1)
MIN_WAIT_SECONDS = 1.0


def _handlers() -> dict[str, Handler]:
    """El onboarding y la prueba gratis: su armado y su borrado a los 7 días (decisión 075)."""
    from app.companies import site_import
    from app.simulation import runner as simulation
    from app.trial import service as trial

    return {
        JOB_KIND: run_onboarding_job,
        # Simulaciones por empresa (decisión 080).
        simulation.JOB_KIND: lambda conn, job: simulation.run_simulation_job(conn, job),
        trial.JOB_KIND: trial.run_build_job,
        trial.EXPIRE_JOB: trial.run_expire_job,
        # Cargar la web de una empresa desde Go live (decisión 104).
        site_import.JOB_KIND: site_import.run_job,
    }


def _weekly_reports() -> None:
    """El informe semanal a los admins (decisión 083): en cada vuelta, el de la semana anterior a
    las empresas que todavía no lo recibieron. Idempotente."""
    from app.db.connection import connect
    from app.mailer import mailer_from_env
    from app.outcomes import weekly

    try:
        with connect() as conn:
            weekly.send_due(conn, mailer_from_env())
    except Exception:  # noqa: BLE001 — el hilo no se cae por el informe
        logger.exception("El informe semanal falló")


def _site_syncs() -> None:
    """Los sitios con sincronización semanal (decisión 088). Idempotente."""
    from app.companies import knowledge
    from app.db.connection import connect
    from app.llm.client import PostgresUsageRecorder
    from app.llm.factory import embedder_from_env

    try:
        with connect() as conn:
            knowledge.sync_due(conn, lambda c: embedder_from_env(PostgresUsageRecorder(c)))
    except Exception:  # noqa: BLE001 — el hilo no se cae por un sitio
        logger.exception("La sincronización de sitios falló")


def _drain() -> float | None:
    """Procesa los jobs listos. Devuelve en cuántos segundos vence el próximo (None: ninguno)."""
    worker = Worker(None, _handlers(), lock_timeout=LOCK_TIMEOUT)
    try:
        while worker.run_once():
            pass
        due = worker.next_due()
    finally:
        worker.close()
    return None if due is None else due.total_seconds()


@dataclass
class State:
    last_periodic: float | None = None  # time.monotonic() de la última vez


def cycle(state: State, now: float) -> float:
    """Una vuelta del hilo: la cola y, si tocan, las tareas de cada 6 horas. Devuelve cuántos
    segundos dormir si nadie llama a `kick` antes."""
    try:
        next_job = _drain()
    except Exception:  # noqa: BLE001 — el hilo no se cae: lo intenta en la próxima vuelta
        logger.exception("El worker del onboarding falló")
        next_job = RETRY_AFTER_ERROR.total_seconds()
    every = PERIODIC_EVERY.total_seconds()
    if state.last_periodic is None or now - state.last_periodic >= every:
        _weekly_reports()
        _site_syncs()
        state.last_periodic = now
    wait = every - (now - state.last_periodic)
    if next_job is not None:
        wait = min(wait, next_job)
    return max(wait, MIN_WAIT_SECONDS)


def _loop() -> None:
    state = State()
    while True:
        _wake.wait(cycle(state, time.monotonic()))
        _wake.clear()


def enabled() -> bool:
    return os.environ.get("ONBOARDING_WORKER", "on").strip().lower() != "off"


def kick() -> None:
    """Avisa que hay una corrida en la cola (y arranca el hilo si todavía no corre)."""
    global _thread
    if not enabled():
        return
    with _lock:
        if _thread is None or not _thread.is_alive():
            _thread = threading.Thread(target=_loop, name="onboarding-worker", daemon=True)
            _thread.start()
    _wake.set()
