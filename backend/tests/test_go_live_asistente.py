"""Hito QA 3, parte 1 — test de aceptación: el asistente "Go live" (decisión 104).

- Cinco pasos en orden, con check verde, "Step N of 5", los minutos que faltan y qué sigue.
- Paso 1: pegar la dirección de la web detecta la plataforma y carga solos los productos, las
  páginas y las políticas, y suma el dominio a los permitidos del chat.
- Paso 2: qué políticas encontró y cuáles faltan; lo que falta se pega como texto.
- Paso 3: las reglas se guardan desde el asistente y se vuelve a él.
- Sin historial, se sale en vivo con el chequeo antes de salir (una simulación), con el mismo
  umbral que el reporte.
- Sin jerga; si algo falla, dice qué pasó en simple y ofrece hablar con el equipo por WhatsApp.
"""

import re
import uuid
from collections.abc import Iterator
from contextlib import nullcontext
from dataclasses import dataclass
from typing import Any

import httpx
import psycopg
import pytest
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb
from simulated.stack import RecordingMailer, SimulatedStack, build_simulated_stack

from app.channels.web import widget
from app.companies import go_live, knowledge, site_import
from app.companies.create import create_company
from app.db.connection import tenant_scope
from app.main import app
from app.onboarding.ingest import Document
from app.panel import auth
from app.panel.routes import PanelDeps, panel_deps
from app.trial import sources

OWNER, PASSWORD = "dueno@remerasol.example", "clave-remeras-sol"
STEPS = ["site", "knows", "rules", "try", "install"]
SITE = "https://remerasol.example"
WHATSAPP = "https://wa.me/5491128492480"
JARGON = re.compile(
    r"\b(API|token|webhook|snippet|DNS|OAuth|OpenAPI|endpoint|subdomain)\b|&lt;/body&gt;", re.I
)


def _product(n: int) -> dict[str, Any]:
    return {
        "id": n,
        "title": f"Remera {n}",
        "handle": f"remera-{n}",
        "body_html": "<p>Remera de algodón.</p>",
        "published_at": "2026-01-01T00:00:00-03:00",
        "product_type": "Remeras",
        "tags": [],
        "options": [{"name": "Size", "values": ["S", "M"]}],
        "variants": [
            {"title": s, "option1": s, "price": f"{10 + n}.00", "available": True}
            for s in ("S", "M")
        ],
        "images": [{"src": f"https://cdn.shopify.com/s/files/remera-{n}.jpg"}],
    }


def fake_store() -> httpx.Client:
    """Una tienda Shopify simulada: la portada y su catálogo público."""
    routes: dict[str, Any] = {
        "/": '<html><head><link href="https://cdn.shopify.com/x.css"><title>Remeras Sol</title>'
        '</head><body><script>Shopify.shop = "remerasol.myshopify.com";</script>'
        "<p>Remeras de algodón hechas en Argentina.</p></body></html>",
        "/meta.json": {"name": "Remeras Sol", "currency": "ARS"},
        "/products.json": {"products": [_product(n) for n in range(3)]},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        answer = routes.get(request.url.path)
        if answer is None:
            return httpx.Response(404, text="not found", headers={"content-type": "text/html"})
        if isinstance(answer, dict):
            return httpx.Response(200, json=answer)
        return httpx.Response(200, text=answer, headers={"content-type": "text/html"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def fake_crawl(url: str) -> list[tuple[str, Document]]:
    return [
        (f"{SITE}/", Document(title="Remeras Sol", source="inicio", text="Remeras de algodón.")),
        (
            f"{SITE}/pages/envios",
            Document(
                title="Envíos",
                source="envios",
                text="Envíos a todo el país en 3 a 5 días hábiles. Gratis desde $50.000.",
            ),
        ),
        (
            f"{SITE}/policies/refund-policy",
            Document(
                title="Cambios y devoluciones",
                source="devoluciones",
                text="Tenés 30 días para cambiar o devolver un producto sin uso.",
            ),
        ),
    ]


@dataclass
class World:
    conn: psycopg.Connection
    stack: SimulatedStack
    tenant: uuid.UUID
    client: TestClient
    mailer: RecordingMailer


@pytest.fixture
def world(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[World]:
    monkeypatch.setattr(auth, "DEFAULT_LANGUAGE", "en")
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")  # el dominio de prueba no resuelve
    monkeypatch.setattr(sources, "MIN_INTERVAL", 0.0)
    monkeypatch.setattr(site_import, "_client", fake_store)
    monkeypatch.setattr(knowledge, "_crawl", fake_crawl)
    auth._failures.clear()
    stack = build_simulated_stack(conn)
    company = create_company(conn, "Remeras Sol", OWNER, PASSWORD)
    mailer = RecordingMailer()
    app.dependency_overrides[panel_deps] = lambda: PanelDeps(
        connection=lambda: nullcontext(conn),
        tenant_id=stack.seed.tenant_id,
        guardian=lambda c, t: stack.agent._guardian,
        embedder=lambda c: stack.embedder,
        kick_worker=lambda: None,
        mailer=lambda: mailer,
    )
    client = TestClient(app, base_url="https://app.example")
    assert client.post("/panel/login", data={"email": OWNER, "password": PASSWORD}).is_success
    try:
        yield World(conn, stack, company.tenant_id, client, mailer)
    finally:
        app.dependency_overrides.clear()


def csrf(page: str) -> str:
    found = re.search(r'name="csrf" value="([^"]+)"', page)
    assert found is not None
    return found.group(1)


def step(page: str, key: str) -> str:
    found = re.search(rf'<section class="card gstep[^"]*" id="{key}".*?</section>', page, re.S)
    assert found is not None, key
    return found.group(0)


def visible(markup: str) -> str:
    """El texto que lee el cliente: sin etiquetas, sin scripts y sin los "What's this?"."""
    text = re.sub(r"(?is)<(script|style)\b.*?</\1>", " ", markup)
    text = re.sub(r'(?is)<details class="whatis".*?</details>', " ", text)
    text = re.sub(r'(?is)<(pre|code)[^>]*class="[^"]*mono[^"]*".*?</\1>', " ", text)
    return re.sub(r"<[^>]+>", " ", text)


def paste_site(world: World, address: str = "remerasol.example") -> httpx.Response:
    """Pega la dirección y corre la lectura encolada, como el worker de la API."""
    page = world.client.get("/panel/go-live").text
    done = world.client.post("/panel/go-live/site", data={"csrf": csrf(page), "sitio": address})
    found = site_import.progress(world.conn, world.tenant)
    if found.status != "loading":
        return done
    assert "We&#x27;re reading your website" in done.text or "reading" in done.text
    site_import.process(world.conn, world.tenant, found.url, world.stack.embedder, "en")
    return world.client.get("/panel/go-live")


def test_la_web_se_lee_en_segundo_plano_con_el_avance(world: World) -> None:
    page = world.client.get("/panel/go-live").text
    world.client.post(
        "/panel/go-live/site", data={"csrf": csrf(page), "sitio": "remerasol.example"}
    )
    with tenant_scope(world.conn, world.tenant):
        job = world.conn.execute(
            "select payload from jobs where kind = %s and payload ->> 'tenant_id' = %s"
            " order by created_at desc limit 1",
            (site_import.JOB_KIND, str(world.tenant)),
        ).fetchone()
    assert job is not None and job[0]["url"] == "https://remerasol.example/"
    reading = world.client.get("/panel/go-live").text
    assert "Reading" in step(reading, "site") and "/panel/go-live/site/status" in reading
    # Al terminar recarga de verdad (con otra consulta), no solo cambia el ancla.
    assert "location.href='/panel/go-live?leida='+Date.now()" in reading
    assert world.client.get("/panel/go-live/site/status").json() == {"status": "loading"}
    # Si falla, lo dice en simple con la salida a WhatsApp, y se puede volver a probar.
    monkeypatch_error = site_import.ImportError_("Your website didn't let us in.")

    def broken(*_: object, **__: object) -> None:
        raise monkeypatch_error

    original = site_import.run
    site_import.run = broken  # type: ignore[assignment]
    try:
        site_import.process(
            world.conn, world.tenant, "https://remerasol.example/", world.stack.embedder, "en"
        )
    finally:
        site_import.run = original  # type: ignore[assignment]
    failed = step(world.client.get("/panel/go-live").text, "site")
    assert "let us in" in failed and WHATSAPP in failed and 'name="sitio"' in failed


def test_cinco_pasos_en_orden_con_lo_que_falta_y_lo_que_sigue(world: World) -> None:
    page = world.client.get("/panel/go-live").text
    keys = re.findall(r'<section class="card gstep[^"]*" id="(\w+)"', page)
    assert keys == STEPS
    assert "Step 1 of 5" in page
    assert "About 16 minutes left" in page
    assert "Next: What your agent knows" in page
    assert 'class="card gstep current' in step(page, "site")
    # El menú y la portada llevan al asistente.
    assert 'href="/panel/go-live"' in page
    home = world.client.get("/panel/home").text
    assert 'href="/panel/go-live"' in home and "Set up step by step" in home


def test_pegar_la_web_carga_productos_paginas_politicas_y_dominio(world: World) -> None:
    done = paste_site(world)
    assert str(done.url).startswith("https://app.example/panel/go-live")
    page = done.text
    assert "We found your Shopify store" in page
    site_step = step(page, "site")
    assert "gstep done" in site_step and "✓" in site_step
    assert "3 products" in site_step and "3 pages" in site_step
    # El catálogo con precio y link, buscable por el agente.
    with tenant_scope(world.conn, world.tenant):
        catalog = world.conn.execute(
            "select text from documents where source = %s", (site_import.CATALOG_SOURCE,)
        ).fetchone()
    assert catalog is not None
    assert "Remera 1" in catalog[0] and "ARS 11" in catalog[0]
    assert f"{SITE}/products/remera-1" in catalog[0]
    # El dominio, con y sin www, en los permitidos: el chat carga en su web sin escribirlo.
    domains = widget.load(world.conn, world.tenant).domains
    assert "remerasol.example" in domains and "www.remerasol.example" in domains
    # Paso 2: qué políticas encontró y cuáles faltan.
    knows = step(page, "knows")
    assert re.search(r"✓</span>\s*Shipping", knows)
    assert re.search(r"✓</span>\s*Returns and exchanges", knows)
    assert re.search(r"!</span>\s*Payment methods", knows)
    assert "Step 3 of 5" in page and "Next: Try it" in page
    # Otra vez: no duplica nada.
    paste_site(world)
    with tenant_scope(world.conn, world.tenant):
        count = world.conn.execute(
            "select count(*) from documents where source = %s", (site_import.CATALOG_SOURCE,)
        ).fetchone()
    assert count is not None and count[0] == 1


def test_pegar_lo_que_falta_crea_el_documento(world: World) -> None:
    paste_site(world)
    page = world.client.get("/panel/go-live").text
    done = world.client.post(
        "/panel/go-live/knowledge",
        data={
            "csrf": csrf(page),
            "tema": "payments",
            "texto": "Aceptamos tarjetas de crédito en 6 cuotas sin interés y transferencia.",
        },
    )
    knows = step(done.text, "knows")
    assert re.search(r"✓</span>\s*Payment methods", knows)
    with tenant_scope(world.conn, world.tenant):
        row = world.conn.execute(
            "select title from documents where text like 'Aceptamos tarjetas%'"
        ).fetchone()
    assert row is not None and row[0] == "Payment methods"


def test_reglas_desde_el_asistente(world: World) -> None:
    page = world.client.get("/panel/go-live").text
    rules = step(page, "rules")
    assert 'action="/panel/configuracion/reglas"' in rules
    assert 'name="volver" value="go-live"' in rules
    done = world.client.post(
        "/panel/configuracion/reglas",
        data={
            "csrf": csrf(page),
            "dia_1": "si",
            "dia_2": "si",
            "desde": "09:00",
            "hasta": "18:00",
            "derivar_a": "equipo@remerasol.example",
            "volver": "go-live",
        },
    )
    assert str(done.url).startswith("https://app.example/panel/go-live")
    assert "gstep done" in step(done.text, "rules")


def _simulation(world: World, pass3: float) -> None:
    with tenant_scope(world.conn, world.tenant):
        world.conn.execute(
            "insert into simulation_runs (tenant_id, requested_by, size, status, summary,"
            " updated_at) values (%s, %s, 6, 'done', %s, clock_timestamp())",
            (world.tenant, OWNER, Jsonb({"pass3": pass3, "clientes": 6})),
        )


def test_sin_historial_sale_en_vivo_con_el_chequeo(world: World) -> None:
    found = go_live.readiness(world.conn, world.tenant)
    assert not found.ready
    assert "chequeo antes de salir" in " ".join(found.reasons)
    _simulation(world, 0.5)  # debajo del umbral: no sale
    found = go_live.readiness(world.conn, world.tenant)
    assert not found.ready and found.resolution == 0.5
    _simulation(world, 5 / 6)
    found = go_live.readiness(world.conn, world.tenant)
    assert found.ready and found.threshold == 0.6
    go_live.set_live(world.conn, world.tenant, True)
    assert go_live.is_live(world.conn, world.tenant)


def test_el_chequeo_se_pide_desde_el_paso_4(world: World) -> None:
    paste_site(world)  # sin conocimiento no hay nada que probar
    page = world.client.get("/panel/go-live").text
    tried = step(page, "try")
    assert "Run the pre-launch check" in tried
    world.client.post("/panel/go-live/check", data={"csrf": csrf(page)})
    with tenant_scope(world.conn, world.tenant):
        row = world.conn.execute("select size, status from simulation_runs").fetchone()
    assert row is not None and row[0] == 6 and row[1] == "queued"


def test_sin_jerga_y_con_salida_a_whatsapp_si_falla(world: World) -> None:
    page = world.client.get("/panel/go-live").text
    main = page.split("<main", 1)[1]
    assert not JARGON.search(visible(main)), JARGON.findall(visible(main))
    failed = paste_site(world, "esto no es una web")
    assert "open that address. Check that it" in failed.text
    assert WHATSAPP in failed.text and "Talk to our team on WhatsApp" in failed.text


def test_una_tienda_por_sitemap_carga_todos_sus_productos(world: World) -> None:
    """Visto en la auditoría QA 3 con una Tiendanube: solo cargaban los primeros 10 productos del
    sitemap (lo que la prueba gratis muestra mientras arma). En Go live ya es segundo plano."""
    from test_prueba_gratis_catalogo import SITE as SHOP
    from test_prueba_gratis_catalogo import _client, _product_page

    urls = "".join(f"<url><loc>{SHOP}/productos/estampita-{n}/</loc></url>" for n in range(15))
    routes: dict[str, Any] = {
        "/": "<html><body><p>Tienda de estampitas, hecha en Tiendanube.</p>"
        '<script src="https://d26lpennugtm8s.cloudfront.net/x.js"></script>'
        "<p>mitiendanube</p></body></html>",
        "/sitemap.xml": f'<?xml version="1.0"?><urlset>{urls}</urlset>',
        **{f"/productos/estampita-{n}/": _product_page(n) for n in range(15)},
    }
    site_import._client = lambda: _client(routes)  # type: ignore[assignment]
    found = site_import.run(world.conn, world.tenant, SHOP, world.stack.embedder, language="es")
    assert found.platform == "tiendanube"
    assert found.products == 15
