"""Hito QA 3, parte 1 — test de aceptación: instalar el chat sin trabarse (decisión 106).

- Cada guía muestra "Where to click": los botones de la plataforma, en orden y numerados.
- "Send these instructions to my developer": el código y los pasos de su plataforma, con copia
  al usuario y un tope por día.
- "Check my installation" explica en simple: instalado y en vivo, instalado pero oculto hasta salir
  en vivo, y una tienda con contraseña.
"""

import re

import pytest
import test_go_live_asistente as asistente
from psycopg.types.json import Jsonb
from test_go_live_asistente import World, csrf, paste_site

from app.companies import deploy, first_steps
from app.db.connection import tenant_scope
from app.panel import golive_guides as guides

world = asistente.world  # la misma empresa con la tienda simulada (fixture)
OWNER = asistente.OWNER


def install(page: str) -> str:
    found = re.search(r'<section class="card gstep[^"]*" id="install".*?</section>', page, re.S)
    assert found is not None
    return found.group(0)


def test_cada_guia_dice_donde_hacer_clic_en_orden() -> None:
    for key, _ in guides.NAMES:
        html = guides.guide(key, "https://app.example/c/remeras", language="en")
        spanish = guides.guide(key, "https://app.example/c/remeras", language="es")
        assert "Dónde hacer clic" in spanish and "Comprobar mi instalación" in spanish, key
        assert 'class="clicks"' in html, key
        steps = re.findall(r'<li><span class="n">(\d)</span>([^<]+)</li>', html)
        assert [int(n) for n, _ in steps] == list(range(1, len(steps) + 1)), key
        assert len(steps) >= 2, key
    shopify = [t for _, t in re.findall(
        r'<li><span class="n">(\d)</span>([^<]+)</li>', guides.guide("shopify", language="en")
    )]  # fmt: skip
    assert shopify == ["Online Store", "Themes", "Customize", "Add section", "Custom Liquid",
                       "Save"]  # fmt: skip


def test_la_guia_de_su_plataforma_va_abierta_y_primera(world: World) -> None:
    paste_site(world)
    section = install(world.client.get("/panel/go-live").text)
    first = re.search(r'<details class="choice"( open)?><summary>([^<]+)', section)
    assert first is not None and first.group(1) == " open" and first.group(2).strip() == "Shopify"


def test_mandar_las_instrucciones_al_programador(world: World) -> None:
    paste_site(world)
    page = world.client.get("/panel/go-live").text
    done = world.client.post(
        "/panel/go-live/developer", data={"csrf": csrf(page), "email": "dev@agencia.example"}
    )
    assert "Sent to dev@agencia.example" in done.text
    dev = [m for m in world.mailer.sent if m.to == "dev@agencia.example"]
    assert len(dev) == 1
    assert 'data-chat="' in dev[0].body and "Custom Liquid" in dev[0].body
    assert "<" not in dev[0].body.replace("<script", "").replace("</script>", "")
    assert any(m.to == OWNER and m.subject.startswith("Copy:") for m in world.mailer.sent)
    for _ in range(4):
        world.client.post(
            "/panel/go-live/developer", data={"csrf": csrf(page), "email": "dev@agencia.example"}
        )
    blocked = world.client.post(
        "/panel/go-live/developer", data={"csrf": csrf(page), "email": "dev@agencia.example"}
    )
    assert "5 times today" in blocked.text
    assert len([m for m in world.mailer.sent if m.to == "dev@agencia.example"]) == 5


def _check(world: World) -> str:
    page = world.client.get("/panel/go-live").text
    return world.client.post("/panel/go-live/check-install", data={"csrf": csrf(page)}).text


def test_instalado_pero_oculto_hasta_salir_en_vivo(world: World) -> None:
    paste_site(world)
    first_steps.note_widget_seen(
        world.conn, world.tenant, "https://remerasol.example", ("remerasol.example",)
    )
    text = _check(world)
    assert "Your chat is installed on remerasol.example" in text
    assert "hidden for customers until you go live" in text
    with tenant_scope(world.conn, world.tenant):
        world.conn.execute(
            "update tenants set settings = settings || %s where id = %s",
            (Jsonb({"live": True}), world.tenant),
        )
    assert "answers your customers" in _check(world)


def test_tienda_con_contrasena(world: World, monkeypatch: pytest.MonkeyPatch) -> None:
    paste_site(world)
    monkeypatch.setattr(
        deploy,
        "_fetch",
        lambda url: '<form method="post" action="/password"><input name="password"></form>',
    )
    text = _check(world)
    assert "password protected" in text
    assert "https://wa.me/5491128492480" in text


def test_los_colores_del_asistente_existen_en_el_panel() -> None:
    """En la auditoría QA 3 el número de cada botón de "Where to click" no se veía: el CSS usaba
    `--accent`, que el panel no define (es `--brand`)."""
    from pathlib import Path

    from app.panel import golive_routes, html

    defined = set(re.findall(r"(--[a-z-]+):", Path(html.__file__).read_text("utf-8")))
    used = re.findall(r"var\((--[a-z-]+)\)", golive_routes.CSS)  # sin respaldo
    assert used and set(used) <= defined, set(used) - defined
