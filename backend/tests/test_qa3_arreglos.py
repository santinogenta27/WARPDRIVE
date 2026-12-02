"""Arreglos del informe QA 3 (decisión 108) — test de aceptación.

1. Antes de salir en vivo, la página `/c/…` y el widget no atienden al público: muestran un aviso
   amable. El dueño lo prueba desde el panel (Test, la vista previa y "Open your chat page") con
   un pase firmado que vence.
2. A1 (responde bien y completo): al responder con una política, el agente suma las condiciones
   del mismo documento que cambian lo que va a pasar (prompt v6).
"""

import re
import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass

import psycopg
import pytest
from fastapi.testclient import TestClient
from simulated.stack import SimulatedStack, build_simulated_stack

from app.agent import prompt
from app.channels.web import chat_pass
from app.channels.web.routes import WebDeps, web_deps
from app.companies.create import create_company
from app.db.connection import tenant_scope
from app.main import app
from app.panel import auth
from app.panel.routes import PanelDeps, panel_deps

ADMIN, ADMIN_PASSWORD = "operador@plataforma.example", "clave-del-operador"
NORTE, NORTE_PASSWORD = "ana@tiendanorte.example", "clave-de-tienda-norte"


@dataclass
class World:
    conn: psycopg.Connection
    stack: SimulatedStack
    norte: uuid.UUID
    slug: str
    api: TestClient


@pytest.fixture
def world(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    monkeypatch.setenv("PANEL_EMAIL", ADMIN)
    monkeypatch.setenv("PANEL_PASSWORD", ADMIN_PASSWORD)
    auth._failures.clear()
    stack = build_simulated_stack(conn)
    company = create_company(conn, "Tienda Norte", NORTE, NORTE_PASSWORD)
    app.dependency_overrides[panel_deps] = lambda: PanelDeps(
        connection=lambda: nullcontext(conn),
        tenant_id=stack.seed.tenant_id,
        guardian=lambda c, t: stack.agent._guardian,
        embedder=lambda c: stack.embedder,
        kick_worker=lambda: None,
    )
    app.dependency_overrides[web_deps] = lambda: WebDeps(
        connection=lambda: nullcontext(conn), agent=lambda c: stack.agent
    )
    try:
        yield World(conn, stack, company.tenant_id, company.chat_slug, TestClient(app))
    finally:
        app.dependency_overrides.clear()


def _settings(world: World, values: str) -> None:
    with tenant_scope(world.conn, world.norte):
        world.conn.execute(
            "update tenants set settings = settings || %s::jsonb where id = %s",
            (values, world.norte),
        )


def _login() -> TestClient:
    client = TestClient(app)
    response = client.post(
        "/panel/login",
        data={"email": NORTE, "password": NORTE_PASSWORD},
        follow_redirects=False,
    )
    assert response.status_code == 303, response.text
    return client


def test_antes_de_salir_en_vivo_el_publico_ve_un_aviso_amable(world: World) -> None:
    page = world.api.get(f"/c/{world.slug}")
    assert page.status_code == 200
    assert "Tienda Norte" in page.text and "llega pronto" in page.text
    assert "/widget.js" not in page.text  # sin chat
    assert 'name="robots" content="noindex"' in page.text
    refused = world.api.post("/chat/session", params={"canal": world.slug})
    assert refused.status_code == 403
    assert refused.json()["detail"] == "Este chat todavía no está disponible."
    with tenant_scope(world.conn, world.norte):
        assert world.conn.execute("select count(*) from web_sessions").fetchone() == (0,)


def test_el_pase_del_panel_abre_el_chat_y_vence(world: World) -> None:
    pase = chat_pass.issue(world.norte)
    page = world.api.get(f"/c/{world.slug}", params={"pase": pase})
    assert 'src="/widget.js"' in page.text and f'data-pase="{pase}"' in page.text
    created = world.api.post("/chat/session", params={"canal": world.slug, "pase": pase})
    assert created.status_code == 201

    # Vencido, falsificado o de otra empresa: no sirve.
    old = chat_pass.issue(world.norte, now=0)
    other = chat_pass.issue(world.stack.seed.tenant_id)
    forged = pase.split(".")[0] + "." + "0" * 64
    for bad in (old, other, forged, "", "abc", "123."):
        assert not chat_pass.valid(world.norte, bad), bad
        response = world.api.post("/chat/session", params={"canal": world.slug, "pase": bad})
        assert response.status_code == 403, bad
        assert "llega pronto" in world.api.get(f"/c/{world.slug}", params={"pase": bad}).text


def test_en_vivo_en_pausa_o_prueba_gratis_atiende_a_cualquiera(world: World) -> None:
    for values in ('{"live": true}', '{"live": false}'):  # en vivo y en pausa (decisión 090)
        _settings(world, values)
        assert world.api.post("/chat/session", params={"canal": world.slug}).status_code == 201
        assert "/widget.js" in world.api.get(f"/c/{world.slug}").text
    with tenant_scope(world.conn, world.norte):
        world.conn.execute(
            "update tenants set settings = settings - 'live' || '{\"trial\": true}' where id = %s",
            (world.norte,),
        )
    assert world.api.post("/chat/session", params={"canal": world.slug}).status_code == 201
    # La demo (Acme) sigue abierta.
    assert chat_pass.is_public(world.conn, world.stack.seed.tenant_id)


def test_el_dueno_lo_prueba_desde_el_panel(world: World) -> None:
    owner = _login()
    jump = owner.get("/panel/chat-page", follow_redirects=False)
    assert jump.status_code == 303
    location = jump.headers["location"]
    assert location.startswith(f"/c/{world.slug}?pase=")
    pase = location.split("pase=", 1)[1]
    assert chat_pass.valid(world.norte, pase)
    assert "/widget.js" in owner.get(location).text
    behind = owner.get("/panel/chat-page?vista=demo", follow_redirects=False)
    assert behind.headers["location"].startswith(f"/demo/{world.slug}?pase=")

    # Test (playground) y la vista previa de la marca llevan el pase.
    for path in ("/panel/probar", "/panel/agent/voice"):
        found = re.search(r'data-pase="([^"]+)"', owner.get(path).text)
        assert found is not None, path
        assert chat_pass.valid(world.norte, found.group(1)), path
    # El link "Open your chat page" pasa por el panel: el público no recibe el pase.
    assert 'href="/panel/chat-page"' in owner.get("/panel/deploy").text
    # Sin sesión del panel no hay pase.
    anonymous = TestClient(app).get("/panel/chat-page", follow_redirects=False)
    assert anonymous.headers["location"] == "/panel/login"


def test_el_prompt_pide_las_condiciones_de_la_politica() -> None:
    """ac01 (no dijo "despachamos en 48 h") y ac03 (no dijo que el reembolso lo aprueba una
    persona) en el set de oro con modelo real."""
    assert prompt.SYSTEM_PROMPT_VERSION == "system_v6"
    spanish = (prompt.PROMPTS_DIR / "system_v6.txt").read_text(encoding="utf-8")
    english = (prompt.PROMPTS_DIR / "system_v6_en.txt").read_text(encoding="utf-8")
    assert "cuándo se despacha" in spanish and "aprueba el reembolso" in spanish
    assert "when the order ships" in english and "approves the refund" in english
    assert "cuándo se despacha" in prompt.system_prompt("Acme", "rioplatense", "")
    assert "when the order ships" in prompt.system_prompt("Northwind", "english", "")
