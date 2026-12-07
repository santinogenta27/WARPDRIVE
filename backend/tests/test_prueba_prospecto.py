"""Prueba armada para un prospecto (decisión 109) — test de aceptación.

El operador pega la URL de la tienda en su pantalla y recibe un link `/try/p/{código}` que vence a
los 14 días. Quien lo abre chatea con el agente de su tienda sin email ni login. La pantalla
muestra 3 preguntas con lo que el agente respondió de verdad, y el operador recibe un aviso
cuando el prospecto abre el link y otro cuando escribe, una sola vez cada uno. Mientras el
catálogo se sigue leyendo, el agente nunca dice "no lo tenemos".
"""

import json
import re
import time
import uuid
from collections.abc import Callable, Iterator
from contextlib import nullcontext
from datetime import timedelta
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient

from app.agent import loop
from app.agent.loop import AgentResult
from app.channels.web.routes import WebDeps, web_deps
from app.companies.agent import build_agent, build_guardian
from app.companies.create import create_company
from app.contacts import hash_phone
from app.db.connection import tenant_scope
from app.jobs.queue import Job
from app.llm.client import PostgresUsageRecorder
from app.llm.embedder import VoyageEmbedder
from app.mailer import Email
from app.main import app
from app.panel import auth
from app.panel.routes import PanelDeps, panel_deps
from app.trial import build, models, prospect, service
from app.trial.routes import form_stamp

OPERATOR, OPERATOR_PASSWORD = "santino@plataforma.example", "clave-del-operador"
BASE = "https://app.enterprisedataai.com"
SITE = "https://mates-del-sur.example"
MATE = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": "Mate de calabaza",
    "offers": {"@type": "Offer", "price": "12500", "priceCurrency": "ARS"},
}
TERMO = {
    "@context": "https://schema.org",
    "@type": "Product",
    "name": "Termo acero 1 L",
    "offers": {"@type": "Offer", "price": "38900", "priceCurrency": "ARS"},
}
PAGES = {
    "/": (
        "<title>Mates del Sur</title>"
        '<a href="/politicas/devoluciones">Devoluciones</a> <a href="/envios">Envíos</a>'
        ' <a href="/productos/mate">Mate</a> <a href="/productos/termo">Termo</a>'
        "<p>Mates y termos artesanales.</p>"
    ),
    "/politicas/devoluciones": (
        "<title>Devoluciones</title><p>Tenés 30 días desde que recibís tu compra para "
        "devolverla.</p>"
    ),
    "/envios": "<title>Envíos</title><p>Despachamos en 48 horas hábiles.</p>",
    "/productos/mate": (
        f'<title>Mate</title><script type="application/ld+json">{json.dumps(MATE)}</script>'
    ),
    "/productos/termo": (
        f'<title>Termo</title><script type="application/ld+json">{json.dumps(TERMO)}</script>'
    ),
}


class _Outbox:
    def __init__(self) -> None:
        self.sent: list[Email] = []

    def send(self, email: Email) -> None:
        self.sent.append(email)

    def to(self, address: str) -> list[Email]:
        return [e for e in self.sent if e.to == address]


def _site() -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        body = PAGES.get(request.url.path)
        if body is None:
            return httpx.Response(404)
        return httpx.Response(200, text=body, headers={"content-type": "text/html"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def scripted(reply: Callable[[str], str]) -> Callable[..., AgentResult]:
    """`Agent.handle_message` guionado: guarda el caso y los mensajes como el de verdad, sin
    modelo. Lo que el agente responde es lo que devuelve `reply`."""

    def handle(self: Any, tenant_id: uuid.UUID, contact_id: uuid.UUID, text: str) -> AgentResult:
        answer = reply(text)
        with tenant_scope(self._conn, tenant_id):
            row = self._conn.execute(
                "insert into cases (tenant_id, contact_id) values (%s, %s) returning id",
                (tenant_id, contact_id),
            ).fetchone()
            assert row is not None
            for role, body in (("customer", text), ("agent", answer)):
                self._conn.execute(
                    "insert into case_messages (tenant_id, case_id, role, text)"
                    " values (%s, %s, %s, %s)",
                    (tenant_id, row[0], role, body),
                )
        return AgentResult(case_id=row[0], action="responder", message=answer, case_type="shopping")

    return handle


def real_answer(text: str) -> str:
    """Una respuesta con formato raro a propósito: se tiene que guardar tal cual."""
    return f"Respuesta  del agente a «{text}»:\n  *según la tienda*."


@pytest.fixture
def embedder(conn: psycopg.Connection) -> VoyageEmbedder:
    from simulated.voyage import voyage_transport

    return VoyageEmbedder(
        recorder=PostgresUsageRecorder(conn),
        api_key="sim",
        http_client=httpx.Client(transport=voyage_transport()),
    )


@pytest.fixture
def box(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Outbox]:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")  # el dominio de prueba no resuelve
    monkeypatch.setenv("PUBLIC_BASE_URL", BASE)
    monkeypatch.setenv("PANEL_EMAIL", OPERATOR)
    monkeypatch.setenv("PANEL_PASSWORD", OPERATOR_PASSWORD)
    monkeypatch.setenv("TRIAL_GEMINI_API_KEY", "")  # vacía: el .env no la vuelve a cargar
    monkeypatch.setattr(loop.Agent, "handle_message", scripted(real_answer))
    auth._failures.clear()
    service.reset_sandboxes()
    models.reset()
    outbox = _Outbox()
    # El operador entra a la empresa de demo de la plataforma.
    demo = create_company(conn, "Demo del operador", "demo@plataforma.example", "clave-demo-1")
    app.dependency_overrides[panel_deps] = lambda: PanelDeps(
        connection=lambda: nullcontext(conn),
        tenant_id=demo.tenant_id,
        guardian=build_guardian,
        embedder=lambda c: None,  # type: ignore[arg-type,return-value]
        kick_worker=lambda: None,
        mailer=lambda: outbox,
    )

    def no_platform_agent(c: psycopg.Connection) -> Any:
        raise AssertionError("el chat de la prueba usa el agente de la prueba")

    app.dependency_overrides[web_deps] = lambda: WebDeps(
        connection=lambda: nullcontext(conn), agent=no_platform_agent, agent_for=build_agent
    )
    try:
        yield outbox
    finally:
        app.dependency_overrides.clear()
        service.reset_sandboxes()
        models.reset()


def _operator() -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/panel/login",
        data={"email": OPERATOR, "password": OPERATOR_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return client


def _csrf(client: TestClient) -> str:
    found = re.search(r'name="csrf" value="([^"]+)"', client.get("/panel/operator/prospects").text)
    assert found is not None
    return found.group(1)


def _jobs(conn: psycopg.Connection, key: str) -> list[Job]:
    rows = conn.execute(
        "select id, kind, payload from jobs where idempotency_key = %s", (key,)
    ).fetchall()
    return [Job(r[0], r[1], r[2], attempts=1, max_attempts=3) for r in rows]


def _build(conn: psycopg.Connection, trial: service.Trial, box: _Outbox, embedder: Any) -> None:
    (job,) = _jobs(conn, f"trial-build-{trial.id}")
    build.run_job(conn, job, embedder=embedder, http=_site(), mailer=box)


def _indexed(conn: psycopg.Connection, trial_id: uuid.UUID, done: bool = True) -> None:
    """El segundo plano terminó (o no) de indexar el sitio."""
    value = '{"background": "done"}' if done else '{"background": "pending"}'
    conn.execute(
        "update trials set progress = progress || %s::jsonb where id = %s", (value, trial_id)
    )


def _create(
    conn: psycopg.Connection, operator: TestClient, **fields: str
) -> tuple[service.Trial, str]:
    data = {"csrf": _csrf(operator), "sitio": SITE, "idioma": "es", **fields}
    response = operator.post("/panel/operator/prospects", data=data, follow_redirects=False)
    assert response.status_code == 303, response.text
    assert response.headers["location"] == "/panel/operator/prospects"
    (trial,) = [t for t in prospect.rows(conn) if t.site_url.startswith(SITE)]
    code = prospect.code_of(trial)
    assert code is not None
    return trial, code


def _ready(
    conn: psycopg.Connection, box: _Outbox, embedder: Any, **fields: str
) -> tuple[service.Trial, str, TestClient]:
    operator = _operator()
    trial, code = _create(conn, operator, **fields)
    _build(conn, trial, box, embedder)
    _indexed(conn, trial.id)
    (questions,) = _jobs(conn, f"prospect-questions-{trial.id}")
    build.run_job(conn, questions, mailer=box)
    ready = service.get(conn, trial.id)
    assert ready is not None and ready.status == "ready", ready.progress if ready else None
    return ready, code, operator


# -- el link sin login --------------------------------------------------------------------------
def test_el_operador_arma_la_prueba_y_el_link_anda_sin_login(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    trial, code, operator = _ready(
        conn, box, embedder, nombre="Ana Pérez", empresa="Mates del Sur SA"
    )
    assert trial.prospect and trial.email == "" and trial.tenant_id is not None
    assert trial.contact_name == "Ana Pérez" and trial.contact_company == "Mates del Sur SA"
    # El aviso de "lista" no le llega a nadie más que al operador (no se pidió un email).
    assert {e.to for e in box.sent} == {OPERATOR}
    # El borrado queda encolado para dentro de 14 días.
    (expire,) = _jobs(conn, f"trial-expire-{trial.id}")
    left = conn.execute("select run_after - now() from jobs where id = %s", (expire.id,)).fetchone()
    days = timedelta(days=prospect.PROSPECT_DAYS)
    assert left is not None and days - timedelta(minutes=5) < left[0] < days + timedelta(minutes=5)

    listing = operator.get("/panel/operator/prospects").text
    link = f"{BASE}/try/p/{code}"
    assert link in listing and "Mates del Sur" in listing and "Copy link" in listing

    visitor = TestClient(app)  # sin cookies: ni email, ni código, ni login
    page = visitor.get(f"/try/p/{code}")
    assert page.status_code == 200 and "Mates del Sur" in page.text
    assert 'name="codigo"' not in page.text and 'type="password"' not in page.text
    slug = service.view(conn, trial).chat_slug
    assert f'src="/demo/{slug}"' in page.text
    session = visitor.post("/chat/session", params={"canal": slug})
    assert session.status_code == 201
    sent = visitor.post(
        "/chat/messages", json={"session": session.json()["session"], "text": "Hola"}
    )
    assert "event: message" in sent.text
    # Mismo límite que /try: 30 mensajes.
    assert service.chat_allowance(conn, trial.tenant_id) == service.MAX_MESSAGES - 1
    # /probar/{código} lleva al mismo lugar (vencimiento y avisos de /try/p/…).
    redirect = visitor.get(f"/probar/{code}", follow_redirects=False)
    assert redirect.headers["location"] == f"/try/p/{code}"


def test_avisos_al_operador_una_sola_vez(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    trial, code, _ = _ready(conn, box, embedder, email="ana@mates-del-sur.example")
    visitor = TestClient(app)
    # El operador lo abre desde su lista: no cuenta.
    visitor.get(f"/try/p/{code}", params={"op": prospect.operator_signature(trial.id)})
    assert _jobs(conn, f"prospect-opened-{trial.id}") == []
    visitor.get(f"/try/p/{code}", params={"op": "firma-falsa"})  # esta sí cuenta
    for _ in range(3):
        assert visitor.get(f"/try/p/{code}").status_code == 200
    (opened,) = _jobs(conn, f"prospect-opened-{trial.id}")

    slug = service.view(conn, trial).chat_slug
    token = visitor.post("/chat/session", params={"canal": slug}).json()["session"]
    for text in ("¿Tienen mates?", "¿Y termos?"):
        visitor.post("/chat/messages", json={"session": token, "text": text})
    (first,) = _jobs(conn, f"prospect-first_message-{trial.id}")
    before = len(box.to(OPERATOR))
    build.run_job(conn, opened, mailer=box)
    build.run_job(conn, first, mailer=box)
    notices = box.to(OPERATOR)[before:]
    assert [n.subject.split(":")[0] for n in notices] == [
        "El prospecto abrió la prueba",
        "El prospecto escribió en la prueba",
    ]
    assert "¿Tienen mates?" in notices[1].body and "mates-del-sur.example" in notices[0].body
    found = service.get(conn, trial.id)
    assert found is not None and found.opened_at and found.first_message_at


# -- códigos ------------------------------------------------------------------------------------
def test_codigo_invalido_vencido_o_borrado_da_una_pagina_amable(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    visitor = TestClient(app)
    for bad in ("x", "no-existe-" + "a" * 30, "a" * 70):
        page = visitor.get(f"/try/p/{bad}")
        assert page.status_code == 404 and "no longer available" in page.text
        assert "wa.me" in page.text and "Traceback" not in page.text

    trial, code, operator = _ready(conn, box, embedder)
    conn.execute(
        "update trials set prospect_expires_at = now() - interval '1 minute' where id = %s",
        (trial.id,),
    )
    # En inglés por defecto (decisión 112); en castellano si se elige con el selector.
    expired = visitor.get(f"/try/p/{code}")
    assert expired.status_code == 404 and "no longer available" in expired.text
    expired = visitor.get(f"/try/p/{code}", params={"lang": "es"})
    assert expired.status_code == 404 and "ya no está disponible" in expired.text
    assert _jobs(conn, f"prospect-opened-{trial.id}") == []  # un link vencido no avisa

    # Borrar desactiva: la empresa de prueba se borra y el link muestra la página amable.
    conn.execute(
        "update trials set prospect_expires_at = now() + interval '1 day' where id = %s",
        (trial.id,),
    )
    assert visitor.get(f"/try/p/{code}").status_code == 200
    response = operator.post(
        f"/panel/operator/prospects/{trial.id}/borrar",
        data={"csrf": _csrf(operator)},
        follow_redirects=False,
    )
    assert response.status_code == 303
    gone = service.get(conn, trial.id)
    assert gone is not None and gone.status == "expired"
    assert (
        conn.execute("select 1 from tenants where id = %s", (trial.tenant_id,)).fetchone() is None
    )
    assert visitor.get(f"/try/p/{code}").status_code == 404
    assert f"{BASE}/try/p/{code}" not in operator.get("/panel/operator/prospects").text
    # Una persona que no es el operador no arma ni borra.
    assert (
        TestClient(app).get("/panel/operator/prospects", follow_redirects=False).status_code == 303
    )


def test_el_codigo_no_se_adivina(conn: psycopg.Connection, box: _Outbox) -> None:
    codes = set()
    for n in range(3):
        trial, code = prospect.create(conn, site=f"https://tienda-{n}.example", language="en")
        assert re.fullmatch(r"[A-Za-z0-9_-]{32}", code)  # 24 bytes al azar: 192 bits
        stored = conn.execute(
            "select token_hash, code_enc from trials where id = %s", (trial.id,)
        ).fetchone()
        assert stored is not None and code not in stored  # nunca en claro
        codes.add(code)
    assert len(codes) == 3
    # El mismo dominio que una prueba de /try ya pedida: el prospecto igual se arma.
    token = service.start(
        conn, box, site="https://tienda-0.example", email="otra@x.example", language="es",
        ip_hash="t",
    )  # fmt: skip
    assert token


# -- las 3 preguntas ----------------------------------------------------------------------------
def test_las_3_preguntas_salen_de_respuestas_reales(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    trial, _, operator = _ready(conn, box, embedder)
    assert trial.tenant_id is not None
    found = trial.progress["questions"]
    assert [q["kind"] for q in found] == ["price", "link", "returns"]
    assert "Mate de calabaza" in found[0]["question"] or "Termo" in found[0]["question"]
    assert found[0]["question"].split()[-1] != found[1]["question"].split()[-1]
    with tenant_scope(conn, trial.tenant_id):
        for item in found:
            row = conn.execute(
                "select m.text, c.archived_at is not null from case_messages m"
                " join cases c on c.id = m.case_id where c.id = %s and m.role = 'agent'",
                (item["case_id"],),
            ).fetchone()
            assert row is not None
            assert item["answer"] == row[0] == real_answer(item["question"])  # ni una coma
            assert row[1]  # archivados: no son del prospecto
    again = service.get(conn, trial.id)
    assert again is not None and again.messages == 0  # no cuentan para sus 30
    assert service.summary(conn, again)["resolved"] == []

    # Idempotente: correr la fase otra vez no vuelve a preguntar.
    prospect.run_questions(conn, trial.id)
    with tenant_scope(conn, trial.tenant_id):
        cases = conn.execute("select count(*) from cases").fetchone()
    assert cases == (3,)

    listing = operator.get("/panel/operator/prospects").text
    assert "Copy questions and answers" in listing and "Respuesta  del agente" in listing


def test_una_respuesta_que_deriva_se_marca_y_no_se_inventa(
    conn: psycopg.Connection,
    box: _Outbox,
    embedder: VoyageEmbedder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    def boom(self: Any, tenant_id: uuid.UUID, contact_id: uuid.UUID, text: str) -> AgentResult:
        raise RuntimeError("sin modelo")

    operator = _operator()
    trial, _ = _create(conn, operator)
    _build(conn, trial, box, embedder)
    _indexed(conn, trial.id)
    monkeypatch.setattr(loop.Agent, "handle_message", boom)
    (questions,) = _jobs(conn, f"prospect-questions-{trial.id}")
    build.run_job(conn, questions, mailer=box)
    found = service.get(conn, trial.id)
    assert found is not None
    assert all(q["answer"] is None and q["error"] for q in found.progress["questions"])
    assert "no answer" in operator.get("/panel/operator/prospects").text


def test_las_preguntas_esperan_al_indice_y_cambian_la_politica_si_deriva(
    conn: psycopg.Connection,
    box: _Outbox,
    embedder: VoyageEmbedder,
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    """Con Death Wish, las preguntas corrieron con 100 de 464 fragmentos indexados y la de
    devoluciones derivó, aunque la política estaba en el sitio."""
    operator = _operator()
    trial, _ = _create(conn, operator)
    _build(conn, trial, box, embedder)
    _indexed(conn, trial.id, done=False)
    (first,) = _jobs(conn, f"prospect-questions-{trial.id}")
    build.run_job(conn, first, mailer=box)
    waiting = service.get(conn, trial.id)
    assert waiting is not None and "questions" not in waiting.progress  # todavía no pregunta
    (later,) = _jobs(conn, f"prospect-questions-{trial.id}-w1")
    assert later.payload["wait"] == 1

    def reply(text: str) -> str:
        if "return" in text.lower() or "devoluc" in text.lower():
            return "I'm passing you to a member of our team."
        return real_answer(text)

    def escalating(self: Any, tenant_id: uuid.UUID, contact_id: uuid.UUID, text: str) -> Any:
        result = scripted(reply)(self, tenant_id, contact_id, text)
        if result.message.startswith("I'm passing"):
            with tenant_scope(conn, tenant_id):
                conn.execute(
                    "update cases set status = 'escalated' where id = %s", (result.case_id,)
                )
        return result

    monkeypatch.setattr(loop.Agent, "handle_message", escalating)
    _indexed(conn, trial.id)
    build.run_job(conn, later, mailer=box)
    done = service.get(conn, trial.id)
    assert done is not None
    found = done.progress["questions"]
    assert [q["kind"] for q in found] == ["price", "link", "shipping"]
    assert found[2]["answer"] == real_answer(found[2]["question"]) and not found[2]["escalated"]
    assert done.tenant_id is not None
    with tenant_scope(conn, done.tenant_id):
        open_cases = conn.execute("select count(*) from cases where archived_at is null").fetchone()
    assert open_cases == (0,)  # también el de la pregunta que derivó


def test_pasado_el_tope_pregunta_aunque_siga_indexando(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    """Sin cuota de embeddings el segundo plano puede tardar horas: el operador no se queda sin
    las preguntas."""
    operator = _operator()
    trial, _ = _create(conn, operator)
    _build(conn, trial, box, embedder)
    _indexed(conn, trial.id, done=False)
    conn.execute(
        "update trials set created_at = now() - %s where id = %s",
        (prospect.MAX_WAIT + timedelta(minutes=1), trial.id),
    )
    (questions,) = _jobs(conn, f"prospect-questions-{trial.id}")
    build.run_job(conn, questions, mailer=box)
    found = service.get(conn, trial.id)
    assert found is not None and len(found.progress["questions"]) == 3
    assert _jobs(conn, f"prospect-questions-{trial.id}-w1") == []


# -- catálogo que se sigue leyendo ---------------------------------------------------------------
@pytest.mark.parametrize("kind", ["prospect", "try"])
def test_producto_aun_no_indexado_no_recibe_no_lo_tenemos(
    conn: psycopg.Connection,
    box: _Outbox,
    embedder: VoyageEmbedder,
    monkeypatch: pytest.MonkeyPatch,
    kind: str,
) -> None:
    if kind == "prospect":
        trial, _, _ = _ready(conn, box, embedder)
    else:  # una prueba de /try, con email y código
        client = TestClient(app)
        data = {"sitio": SITE, "email": "duena@x.example", "t": form_stamp(time.time() - 10)}
        token = client.post("/probar", data=data, follow_redirects=False).headers["location"]
        token = token.rsplit("/", 1)[-1]
        code = re.search(r"\b(\d{6})\b", box.sent[-1].body)
        assert code is not None
        confirmed = service.confirm(conn, token, code.group(1))
        service.run_build(conn, confirmed.id, embedder=embedder, http=_site())
        found = service.find(conn, token)
        assert found is not None
        trial = found
    assert trial.tenant_id is not None
    tenant = trial.tenant_id
    monkeypatch.setattr(
        loop.Agent, "handle_message", scripted(lambda text: "Lo siento, no tenemos ese producto.")
    )

    def ask(text: str) -> AgentResult:
        with tenant_scope(conn, tenant):
            row = conn.execute(
                "insert into contacts (tenant_id, phone_hash) values (%s, %s) returning id",
                (tenant, hash_phone(f"web:{uuid.uuid4()}")),
            ).fetchone()
        assert row is not None
        return build_agent(conn, tenant).handle_message(tenant, row[0], text)

    # Mientras se sigue leyendo el catálogo: lo está buscando y pide detalles.
    conn.execute(
        'update trials set progress = progress || \'{"background": "pending"}\' where id = %s',
        (trial.id,),
    )
    result = ask("¿Tienen la bombilla de plata?")
    assert "no tenemos" not in result.message.lower()
    assert "lo sigo buscando" in result.message.lower() and "detalles" in result.message
    with tenant_scope(conn, tenant):
        saved = conn.execute(
            "select text from case_messages where case_id = %s and role = 'agent'",
            (result.case_id,),
        ).fetchone()
    assert saved == (result.message,)  # lo mismo que vio el visitante

    # La búsqueda de la tienda de ejemplo también lo dice.
    service.reset_sandboxes()
    search = service.sandbox(conn, tenant).get("/products", params={"query": "bombilla plata"})
    data = search.json()
    if not data.get("products"):
        assert data["catalog_loading"] is True and "Don't say" in data["note"]

    # Con el catálogo completo, la respuesta es la del agente.
    conn.execute(
        'update trials set progress = progress || \'{"background": "done"}\' where id = %s',
        (trial.id,),
    )
    assert ask("¿Tienen la bombilla de plata?").message == "Lo siento, no tenemos ese producto."


def test_frases_que_niegan_un_producto() -> None:
    for text in (
        "No tenemos ese producto.",
        "Lo siento, no lo vendemos.",
        "No encontré ningún producto con ese nombre.",
        "Sorry, we don't carry that.",
        "We don’t sell those.",
        "I couldn't find that product in the catalog.",
        "We don't have that one right now.",
    ):
        assert models.denies_product(text), text
    for text in (
        "El mate de calabaza sale $12.500.",
        "We don't have information about shipping to Mars.",
        "That one is out of stock right now.",
        "No te preocupes, te ayudo.",
    ):
        assert not models.denies_product(text), text
