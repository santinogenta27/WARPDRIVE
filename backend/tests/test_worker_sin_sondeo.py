"""El worker de la API no despierta la base sin motivo (decisión 119).

Duerme hasta que `kick()` avisa que hay un job, hasta que vence uno programado (un reintento, el
resto del armado, un vencimiento) o hasta que tocan el informe semanal y la sincronización de
sitios, que corren como mucho cada 6 horas. Ya no revisa la cola cada 10 minutos.
"""

import uuid
from datetime import UTC, datetime, timedelta

import psycopg
import pytest

from app.companies import worker as api_worker
from app.jobs.queue import enqueue
from app.jobs.worker import Worker

HOUR = 3600.0


class _Spy:
    def __init__(self, next_job: float | None = None, fail: bool = False) -> None:
        self.next_job = next_job
        self.fail = fail
        self.drains = 0
        self.periodic: list[str] = []


@pytest.fixture
def spy(monkeypatch: pytest.MonkeyPatch) -> _Spy:
    found = _Spy()

    def drain() -> float | None:
        found.drains += 1
        if found.fail:
            raise RuntimeError("la base no responde")
        return found.next_job

    monkeypatch.setattr(api_worker, "_drain", drain)
    monkeypatch.setattr(api_worker, "_weekly_reports", lambda: found.periodic.append("informe"))
    monkeypatch.setattr(api_worker, "_site_syncs", lambda: found.periodic.append("sitios"))
    return found


def test_ya_no_hay_sondeo_cada_10_minutos() -> None:
    assert not hasattr(api_worker, "IDLE_SECONDS")
    assert api_worker.PERIODIC_EVERY == timedelta(hours=6)


def test_sin_jobs_duerme_hasta_las_tareas_de_cada_6_horas(spy: _Spy) -> None:
    state = api_worker.State()
    assert api_worker.cycle(state, now=0.0) == pytest.approx(6 * HOUR)
    assert spy.drains == 1 and spy.periodic == ["informe", "sitios"]


def test_el_informe_y_los_sitios_corren_como_mucho_cada_6_horas(spy: _Spy) -> None:
    state = api_worker.State()
    api_worker.cycle(state, now=0.0)
    # Un kick una hora después procesa la cola, pero no repite el informe ni los sitios.
    assert api_worker.cycle(state, now=1 * HOUR) == pytest.approx(5 * HOUR)
    assert spy.drains == 2 and spy.periodic == ["informe", "sitios"]
    api_worker.cycle(state, now=6 * HOUR - 1)
    assert spy.periodic == ["informe", "sitios"]
    api_worker.cycle(state, now=6 * HOUR)
    assert spy.periodic == ["informe", "sitios"] * 2


def test_despierta_cuando_vence_un_job_programado(spy: _Spy) -> None:
    spy.next_job = 90.0  # un reintento o el resto del armado, dentro de un minuto y medio
    assert api_worker.cycle(api_worker.State(), now=0.0) == pytest.approx(90.0)
    spy.next_job = 7 * 24 * HOUR  # el vencimiento de una prueba: antes tocan las tareas
    assert api_worker.cycle(api_worker.State(), now=0.0) == pytest.approx(6 * HOUR)


def test_nunca_queda_girando_sin_dormir(spy: _Spy) -> None:
    spy.next_job = 0.0
    assert api_worker.cycle(api_worker.State(), now=0.0) >= 1.0


def test_si_la_base_falla_reintenta_mas_tarde_sin_caerse(spy: _Spy) -> None:
    spy.fail = True
    wait = api_worker.cycle(api_worker.State(), now=0.0)
    assert wait == pytest.approx(api_worker.RETRY_AFTER_ERROR.total_seconds())
    assert spy.periodic == ["informe", "sitios"]


def test_el_hilo_duerme_lo_que_dice_la_vuelta(spy: _Spy, monkeypatch: pytest.MonkeyPatch) -> None:
    waits: list[float | None] = []

    class _Stop(Exception):
        pass

    def wait(timeout: float | None = None) -> bool:
        waits.append(timeout)
        if len(waits) == 2:
            raise _Stop
        return True

    monkeypatch.setattr(api_worker._wake, "wait", wait)
    with pytest.raises(_Stop):
        api_worker._loop()
    assert waits == [pytest.approx(6 * HOUR)] * 2
    assert spy.drains == 2 and spy.periodic == ["informe", "sitios"]


# -- cuándo vence el próximo job (base de datos) ---------------------------------------------
def _worker(url: str, kind: str, lock: timedelta = timedelta(hours=1)) -> Worker:
    return Worker(url, {kind: lambda conn, job: None}, lock_timeout=lock)


def _kind() -> str:
    return f"prueba-{uuid.uuid4().hex[:8]}"


def test_sin_jobs_no_hay_proximo(migrated: str) -> None:
    w = _worker(migrated, _kind())
    try:
        assert w.next_due() is None
    finally:
        w.close()


def test_el_proximo_es_el_job_en_cola_que_vence_primero(migrated: str) -> None:
    kind = _kind()
    with psycopg.connect(migrated) as conn:
        enqueue(conn, kind, {}, run_after=datetime.now(UTC) + timedelta(days=7))
        enqueue(conn, kind, {}, run_after=datetime.now(UTC) + timedelta(minutes=10))
        enqueue(conn, f"{kind}-otro", {}, run_after=datetime.now(UTC) + timedelta(minutes=1))
    w = _worker(migrated, kind)
    try:
        due = w.next_due()
        assert due is not None and timedelta(minutes=9) < due <= timedelta(minutes=10)
    finally:
        w.close()


def test_un_job_ya_vencido_da_cero(migrated: str) -> None:
    kind = _kind()
    with psycopg.connect(migrated) as conn:
        enqueue(conn, kind, {}, run_after=datetime.now(UTC) - timedelta(minutes=5))
    w = _worker(migrated, kind)
    try:
        assert w.next_due() == timedelta(0)
    finally:
        w.close()


def test_un_job_en_curso_cuenta_cuando_se_daria_por_colgado(migrated: str) -> None:
    kind = _kind()
    with psycopg.connect(migrated) as conn:
        job_id = enqueue(conn, kind, {})
        conn.execute(
            "update jobs set status = 'running', attempts = 1,"
            " locked_at = now() - interval '20 minutes' where id = %s",
            (job_id,),
        )
    w = _worker(migrated, kind, lock=timedelta(hours=1))
    try:
        due = w.next_due()
        assert due is not None and timedelta(minutes=39) < due <= timedelta(minutes=40)
    finally:
        w.close()
