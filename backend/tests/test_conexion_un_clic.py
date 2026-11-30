"""Hito QA 3, parte 1 — test de aceptación: la tienda y WhatsApp con un clic (decisión 105).

- Sin las apps de la plataforma creadas, el asistente lo dice con honestidad: "Our team connects
  it for you", con un botón que avisa al operador por email (una vez cada 24 h por tema).
- WhatsApp: "In your pilot, our team connects WhatsApp for you." y el botón para pedirlo.
- Con la app de Shopify configurada, un solo botón: la dirección *.myshopify.com sale de la web.
- Tiendanube por OAuth: el state firmado y la cookie, el código se cambia por el token, se conecta,
  se prueba y se suman los dominios.
"""

import json
import re
from urllib.parse import parse_qs, urlsplit

import httpx
import pytest
import test_go_live_asistente as asistente
from test_go_live_asistente import World, csrf, paste_site

from app.channels.web import widget
from app.companies import connection as system
from app.companies import site_import
from app.connectors import platforms

OPERATOR = "operador@plataforma.example"
world = asistente.world  # la misma empresa con la tienda simulada (fixture)


@pytest.fixture(autouse=True)
def operator(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("PANEL_EMAIL", OPERATOR)
    for name in ("SHOPIFY_CLIENT_ID", "SHOPIFY_CLIENT_SECRET", "TIENDANUBE_APP_ID"):
        monkeypatch.setenv(name, "")
    monkeypatch.setenv("TIENDANUBE_CLIENT_SECRET", "")


def extras(page: str) -> str:
    found = re.search(r'<section class="card" id="extras".*?</section>', page, re.S)
    assert found is not None
    return found.group(0)


def test_sin_apps_el_equipo_conecta_la_tienda_y_avisa_una_vez(world: World) -> None:
    paste_site(world)
    page = world.client.get("/panel/go-live").text
    box = extras(page)
    assert "Orders and sales" in box and "Our team connects it for you" in box
    for _ in range(2):
        done = world.client.post("/panel/go-live/help", data={"csrf": csrf(page), "tema": "store"})
        assert "We let our team know" in done.text
    to_operator = [m for m in world.mailer.sent if m.to == OPERATOR]
    assert len(to_operator) == 1  # el segundo pedido del mismo día no manda otro email
    assert "Remeras Sol" in to_operator[0].subject
    assert "remerasol.example" in to_operator[0].body and "Shopify" in to_operator[0].body


def test_whatsapp_lo_conecta_el_equipo(world: World) -> None:
    page = world.client.get("/panel/go-live").text
    box = extras(page)
    assert "In your pilot, our team connects WhatsApp for you." in box
    world.client.post("/panel/go-live/help", data={"csrf": csrf(page), "tema": "whatsapp"})
    sent = [m for m in world.mailer.sent if m.to == OPERATOR]
    assert len(sent) == 1 and "WhatsApp" in sent[0].subject


def test_shopify_con_la_app_un_solo_boton(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("SHOPIFY_CLIENT_ID", "cid")
    monkeypatch.setenv("SHOPIFY_CLIENT_SECRET", "secreto")
    paste_site(world)
    assert site_import.load(world.conn, world.tenant).shop == "remerasol.myshopify.com"  # type: ignore[union-attr]
    box = extras(world.client.get("/panel/go-live").text)
    assert 'action="/panel/configuracion/sistema/shopify/instalar"' in box
    assert 'name="tienda" value="remerasol.myshopify.com"' in box
    assert 'name="volver" value="go-live"' in box
    assert "Connect with one click" in box
    assert "Our team connects it for you" not in box


def test_tiendanube_con_un_clic(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("TIENDANUBE_APP_ID", "4321")
    monkeypatch.setenv("TIENDANUBE_CLIENT_SECRET", "secreto-tn")
    asked: list[dict[str, str]] = []

    def upstream(request: httpx.Request) -> httpx.Response:
        if request.url.host == "www.tiendanube.com":
            body = json.loads(request.content)
            asked.append(body)
            if body.get("code") != "codigo-bueno":
                return httpx.Response(400, json={"error": "invalid_grant"})
            return httpx.Response(
                200,
                json={
                    "access_token": "tn-token",
                    "token_type": "bearer",
                    "scope": "read_orders,read_products",
                    "user_id": 777,
                },
            )
        if request.url.path == "/v1/777/store":
            assert request.headers["Authentication"] == "bearer tn-token"
            return httpx.Response(
                200,
                json={
                    "id": 777,
                    "name": {"es": "Remeras Sol"},
                    "url_with_protocol": "https://remerasol.mitiendanube.com",
                    "original_domain": "remerasol.mitiendanube.com",
                    "domains": ["www.remerasol.com.ar"],
                    "main_currency": "ARS",
                },
            )
        return httpx.Response(404, json={})

    monkeypatch.setattr(platforms, "UPSTREAM", httpx.MockTransport(upstream))
    page = world.client.get("/panel/go-live").text
    assert "Connect Tiendanube with one click" in extras(page)
    start = world.client.post(
        "/panel/go-live/tiendanube", data={"csrf": csrf(page)}, follow_redirects=False
    )
    assert start.status_code == 303
    target = urlsplit(start.headers["location"])
    assert (target.netloc, target.path) == ("www.tiendanube.com", "/apps/4321/authorize")
    state = parse_qs(target.query)["state"][0]
    # Una vuelta sin la cookie de este navegador (o con otro state) no conecta nada.
    other = world.client.get(
        "/panel/configuracion/sistema/tiendanube/callback",
        params={"code": "codigo-bueno", "state": "otro"},
    )
    assert "Try again" in other.text and asked == []
    done = world.client.get(
        "/panel/configuracion/sistema/tiendanube/callback",
        params={"code": "codigo-bueno", "state": state},
    )
    assert str(done.url).startswith("https://app.example/panel/go-live")
    assert asked[0]["grant_type"] == "authorization_code"
    assert asked[0]["client_id"] == "4321" and asked[0]["client_secret"] == "secreto-tn"
    found = system.load(world.conn, world.tenant)
    assert found is not None and found.base_url == "tiendanube:777"
    assert found.status == "tested"
    domains = widget.load(world.conn, world.tenant).domains
    assert "www.remerasol.com.ar" in domains
    assert "Tiendanube is connected" in done.text
