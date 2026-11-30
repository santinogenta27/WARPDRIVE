"""Worker del onboarding dentro del proceso de la API (decisión 026).

El plan gratis de Render tiene un solo servicio, sin proceso worker. El pipeline se encola en
`jobs` como cualquier otro job y lo toma un hilo de este proceso, con el mismo `Worker` de la
cola (mismas garantías: un job no se ejecuta dos veces y, si falla, se reintenta).

El hilo no consulta la base todo el tiempo (mantendría despierta la base de Neon): duerme hasta
que alguien encola una corrida (`kick`) y, por las dudas, revisa cada 10 minutos. Al arrancar la
API revisa una vez, para retomar una corrida que haya quedado a mitad por un reinicio.
"""

import logging
import os
import threading
from datetime import timedelta

from app.companies.onboarding import JOB_KIND, run_onboarding_job
from app.jobs.worker import Handler, Worker

logger = logging.getLogger(__name__)
_wake = threading.Event()
_lock = threading.Lock()
_thread: threading.Thread | None = None
IDLE_SECONDS = 600.0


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


def _loop() -> None:
    while True:
        try:
            # Una corrida puede tardar varios minutos: un job en curso no se da por colgado
            # hasta pasada una hora.
            worker = Worker(None, _handlers(), lock_timeout=timedelta(hours=1))
            try:
                while worker.run_once():
                    pass
            finally:
                worker.close()
        except Exception:  # noqa: BLE001 — el hilo no se cae: lo intenta en la próxima vuelta
            logger.exception("El worker del onboarding falló")
        _weekly_reports()
        _site_syncs()
        _wake.wait(IDLE_SECONDS)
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
