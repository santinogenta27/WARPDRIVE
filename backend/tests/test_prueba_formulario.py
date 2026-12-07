"""El formulario de la prueba gratis y el logo del sitio en todas sus páginas.

Todas las páginas de la prueba muestran el ícono de enterprisedataai.com dentro de `.logo-mark`.
El formulario (`/try` y `/probar`) va en dos columnas: a la izquierda la presentación y "Qué vas
a obtener"; a la derecha, solo la tarjeta del formulario. Ya no lleva el chat de ejemplo, y el
email tiene un placeholder.
"""

import html
import re
import uuid
from datetime import UTC, datetime
from typing import Any

import pytest
from fastapi.responses import HTMLResponse
from fastapi.testclient import TestClient

from app.main import app
from app.trial import routes, service
from app.trial.routes import T

LOGO_PATHS = ('<path d="M12 3l9 5-9 5-9-5 9-5z"></path>', '<path d="M3 13l9 5 9-5"></path>')


def _has_logo(page: str) -> bool:
    mark = re.search(r'<span class="logo-mark">(.*?)</span>', page, flags=re.S)
    return (
        mark is not None
        and mark.group(1).startswith('<svg viewBox="0 0 24 24"')
        and all(path in mark.group(1) for path in LOGO_PATHS)
    )


def _trial(status: str, language: str = "en") -> service.Trial:
    return service.Trial(
        id=uuid.uuid4(),
        tenant_id=uuid.uuid4(),
        site_url="https://tienda-luna.example",
        domain="tienda-luna.example",
        email="duena@tienda-luna.example",
        language=language,
        status=status,
        progress={"name": "Tienda Luna", "error_code": "blocked"},
        products=[],
        messages=0,
        pilot_requested_at=None,
        contact_requested_at=None,
        converted_at=None,
        created_at=datetime.now(UTC),
    )


def _pages(language: str, monkeypatch: pytest.MonkeyPatch) -> dict[str, str]:
    """Cada página de la prueba, armada sin base de datos."""
    monkeypatch.setattr(service, "can_retry", lambda conn, trial: True)
    t = T[language]
    path = "/probar/token"
    built: dict[str, HTMLResponse] = {
        "form": routes._form_page(language),
        "form_error": routes._form_page(language, t["err_site"]),
        "code": routes._code_page(_trial("code_sent", language), "token", language),
        "building": routes._building_page(_trial("building", language), "token", language, path),
        "failed": routes._failed_page(None, _trial("failed", language), "token", language, path),
        "ready": routes._ready_page(
            service.View(trial=_trial("ready", language), chat_slug="luna", orders=[]),
            "token",
            language,
            path,
        ),
        "converted": routes._message_page(
            language, t["converted"], t["converted_lead"], path, "/panel/login"
        ),
        "expired": routes._message_page(language, t["expired"], "", path, status=410),
    }
    pages = {name: bytes(page.body).decode() for name, page in built.items()}
    pages["not_found"] = bytes(routes._not_found(None, path).body).decode()
    return pages


@pytest.mark.parametrize("language", ["en", "es"])
def test_todas_las_paginas_de_la_prueba_llevan_el_logo(
    language: str, monkeypatch: pytest.MonkeyPatch
) -> None:
    for name, page in _pages(language, monkeypatch).items():
        assert _has_logo(page), name
        shown = re.search(r'<html lang="(\w+)"', page)
        assert shown is not None
        home = T[shown.group(1)]["home_url"]  # el logo lleva al sitio en el idioma de la página
        assert f'<a class="logo" href="{home}"' in page, name
        assert ".logo-mark{" in page.replace(" ", ""), name


def test_la_pagina_de_un_prospecto_que_no_existe_lleva_el_logo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    class _NoTrial:
        def __enter__(self) -> "_NoTrial":
            return self

        def __exit__(self, *args: Any) -> None:
            return None

    monkeypatch.setattr(service, "find", lambda conn, code: None)
    from app.panel.routes import PanelDeps, panel_deps

    app.dependency_overrides[panel_deps] = lambda: PanelDeps(
        connection=lambda: _NoTrial(),
        tenant_id=None,
        guardian=lambda c, t: None,
        embedder=lambda c: None,
        kick_worker=lambda: None,
        mailer=lambda: None,
    )
    try:
        page = TestClient(app).get("/try/p/no-existe").text
    finally:
        app.dependency_overrides.clear()
    assert _has_logo(page)


@pytest.mark.parametrize(("path", "language"), [("/try", "en"), ("/probar", "es")])
def test_el_formulario_no_tiene_el_chat_de_ejemplo(path: str, language: str) -> None:
    page = TestClient(app).get(path).text
    for gone in ('class="phone"', 'class="chat-head"', 'class="msgs"', 'class="buy"'):
        assert gone not in page
    text = html.unescape(page)
    for gone in (
        "Do you have this in M?",
        "¿La tienen en talle M?",
        "An example.",
        "Es un ejemplo.",
    ):
        assert gone not in text
    for language_texts in T.values():
        assert not any(key.startswith("preview_") for key in language_texts)
    # La presentación, el formulario y los 3 puntos, en ese orden (en celular se apilan así).
    hero = re.search(
        r'<div class="hero"><div class="intro">.*?<h1>.*?</div>\s*<div class="card form">'
        r'.*?</form>.*?</div>\s*<section class="gets-box"[^>]*>(.*?)</section></div>',
        page,
        re.S,
    )
    assert hero is not None
    assert T[language]["get_title"] in html.unescape(hero.group(1))
    assert hero.group(1).count('class="num"') == 3
    # En escritorio la presentación y los 3 puntos van en la columna izquierda; el formulario, solo.
    css = page.replace(" ", "")
    assert 'grid-template-areas:"intro form" "gets form"'.replace(" ", "") in css
    assert "align-items:start" in css


@pytest.mark.parametrize(
    ("path", "placeholder"), [("/try", "you@yourstore.com"), ("/probar", "tu@tutienda.com")]
)
def test_el_email_tiene_placeholder(path: str, placeholder: str) -> None:
    page = TestClient(app).get(path).text
    email = re.search(r'<input id="email"[^>]*>', page)
    assert email is not None and f'placeholder="{placeholder}"' in email.group(0)
