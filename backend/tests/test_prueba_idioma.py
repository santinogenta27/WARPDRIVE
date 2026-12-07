"""Las páginas de la prueba gratis con la marca del sitio y el selector EN | ES (decisión 112).

El inglés es el idioma original: `/try`, `/try/p/{código}` y toda página sin idioma elegido se ven
en inglés; `/probar` sigue en castellano. En el formulario el selector recarga la página en el
otro idioma conservando lo escrito, y la prueba se crea en ese idioma. En las páginas de una
prueba ya creada cambia solo la interfaz: `?lang` > cookie `edai_lang` > idioma de la prueba.
"""

import html
import re
import string
import time
from collections.abc import Iterator
from contextlib import nullcontext
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient

from app.companies.agent import build_guardian
from app.mailer import Email
from app.main import app
from app.panel.routes import PanelDeps, panel_deps
from app.trial import service
from app.trial.routes import T, form_stamp

SITE = "https://tienda-luna.example"
EMAIL = "duena@tienda-luna.example"


class _Outbox:
    def __init__(self) -> None:
        self.sent: list[Email] = []

    def send(self, email: Email) -> None:
        self.sent.append(email)


@pytest.fixture
def box(conn: psycopg.Connection, monkeypatch: pytest.MonkeyPatch) -> Iterator[_Outbox]:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    outbox = _Outbox()
    app.dependency_overrides[panel_deps] = lambda: PanelDeps(
        connection=lambda: nullcontext(conn),
        tenant_id=None,
        guardian=build_guardian,
        embedder=lambda c: None,
        kick_worker=lambda: None,
        mailer=lambda: outbox,
    )
    try:
        yield outbox
    finally:
        app.dependency_overrides.clear()


def _lang(page: str) -> str:
    found = re.search(r'<html lang="(\w+)"', page)
    assert found is not None
    return found.group(1)


def _current(page: str) -> str:
    """El idioma resaltado en el selector EN | ES."""
    found = re.search(r'<a[^>]*aria-current="true"[^>]*>(EN|ES)</a>', page)
    assert found is not None, "falta el selector de idioma"
    return found.group(1).lower()


def _hidden_lang(page: str) -> str:
    found = re.search(r'name="lang" value="(\w+)"', page)
    assert found is not None
    return found.group(1)


def test_try_en_ingles_y_probar_en_castellano() -> None:
    client = TestClient(app)
    page = client.get("/try").text
    assert _lang(page) == _current(page) == _hidden_lang(page) == "en"
    assert "Try it with your store" in html.unescape(page) and T["en"][
        "get_title"
    ] in html.unescape(page)
    page = client.get("/probar").text
    assert _lang(page) == _current(page) == _hidden_lang(page) == "es"
    assert "Probalo con tu tienda" in page and T["es"]["get_title"] in html.unescape(page)
    # El logo lleva al sitio, en el idioma de la página.
    assert 'href="https://www.enterprisedataai.com/es/"' in page
    assert 'href="https://www.enterprisedataai.com"' in client.get("/try").text


def test_cambiar_el_idioma_del_formulario_conserva_lo_escrito() -> None:
    client = TestClient(app)
    page = client.get("/try", params={"lang": "es", "sitio": "luna.com", "email": "a@b.co"}).text
    assert _lang(page) == _current(page) == _hidden_lang(page) == "es"
    assert 'value="luna.com"' in page and 'value="a@b.co"' in page
    # El otro idioma, con lo escrito en la query string (el JS suma lo que se tipeó después).
    switch = re.search(r'<a[^>]*href="([^"]*lang=en[^"]*)"[^>]*>EN</a>', page)
    assert switch is not None and "sitio=luna.com" in switch.group(1)
    page = client.get("/probar", params={"lang": "en"}).text
    assert _lang(page) == "en" and "Try it with your store" in html.unescape(page)


def test_un_error_del_formulario_sale_en_el_idioma_elegido(box: _Outbox) -> None:
    client = TestClient(app)
    data = {"sitio": "no es un sitio", "email": EMAIL, "t": form_stamp(time.time() - 10)}
    page = client.post("/probar", data={**data, "lang": "en"}).text
    assert _lang(page) == "en" and T["en"]["err_site"] in html.unescape(page)
    page = client.post("/probar", data={**data, "lang": "es"}).text
    assert _lang(page) == "es" and T["es"]["err_site"] in html.unescape(page)


def _trial(conn: psycopg.Connection, box: _Outbox, lang: str = "es") -> str:
    return service.start(conn, box, site=SITE, email=EMAIL, language=lang, ip_hash="idioma")


def test_en_una_prueba_creada_el_selector_cambia_solo_la_interfaz(
    conn: psycopg.Connection, box: _Outbox
) -> None:
    token = _trial(conn, box, "es")
    client = TestClient(app)
    page = client.get(f"/probar/{token}").text
    assert _lang(page) == _current(page) == "es" and T["es"]["code_title"] in html.unescape(page)

    response = client.get(f"/probar/{token}", params={"lang": "en"})
    assert _lang(response.text) == _current(response.text) == "en"
    assert T["en"]["code_title"] in html.unescape(response.text)
    cookie = response.headers["set-cookie"]
    assert "edai_lang=en" in cookie and "samesite=lax" in cookie.lower()
    assert "max-age=31536000" in cookie.lower()

    page = client.get(f"/probar/{token}").text  # la cookie manda sin parámetro
    assert _lang(page) == "en" and T["en"]["code_title"] in html.unescape(page)
    trial = service.find(conn, token)
    assert trial is not None and trial.language == "es"  # la prueba y el agente no cambian

    # Un código mal escrito: el error en el idioma de la interfaz.
    wrong = client.post(f"/probar/{token}/codigo", data={"codigo": "000000"}).text
    assert _lang(wrong) == "en" and T["en"]["err_code"] in html.unescape(wrong)

    page = client.get(f"/probar/{token}", params={"lang": "es"}).text  # ?lang le gana
    assert _lang(page) == "es"


def test_la_prueba_de_un_prospecto_es_en_ingles_por_defecto(box: _Outbox) -> None:
    client = TestClient(app)
    page = client.get("/try/p/no-existe").text
    assert _lang(page) == _current(page) == "en" and T["en"]["gone_title"] in html.unescape(page)
    page = client.get("/try/p/no-existe", params={"lang": "es"}).text
    assert _lang(page) == "es" and T["es"]["gone_title"] in html.unescape(page)
    page = client.get("/probar/no-existe", params={"lang": "en"}).text
    assert _lang(page) == "en" and T["en"]["not_found_title"] in html.unescape(page)


def _fields(text: str) -> set[str]:
    return {name for _, name, _, _ in string.Formatter().parse(text) if name}


def test_los_dos_diccionarios_tienen_las_mismas_claves() -> None:
    assert set(T["en"]) == set(T["es"])
    for key in T["en"]:  # y los mismos {campos} en cada texto (los JSON no son plantillas)
        if T["en"][key].startswith(("{", "[")):
            continue
        assert _fields(T["en"][key]) == _fields(T["es"][key]), key


def test_el_aviso_de_demo_ocupada_sale_del_diccionario() -> None:
    from app.trial import models

    busy: dict[str, Any] = models.BUSY
    assert busy == {"en": T["en"]["busy"], "es": T["es"]["busy"]}
    assert "very busy" in busy["en"]
