"""Decisión 118 — las políticas de la tienda en la prueba gratis.

En la prueba de una joyería en Shopify, "¿Hacen envíos?" y "¿Cuál es la política de
devoluciones?" terminaban derivadas a una persona aunque el armado había leído
`/policies/shipping-policy` y `/policies/refund-policy`:

- los fragmentos no tenían vectores (el segundo plano que los completa no corrió) y la búsqueda
  por texto no une una pregunta en castellano con una política en inglés;
- las preguntas frecuentes y la garantía quedaron para el segundo plano: los 4 lugares de
  políticas del armado se los llevaron las de Shopify, privacidad incluida.

Ahora:
- el armado lee primero las políticas por tipo (envíos, devoluciones, preguntas frecuentes,
  garantía, pagos, términos), con privacidad al final;
- cada política lleva el link de su página, para responder con fuente;
- en la prueba, una pregunta de envíos, devoluciones, pagos o garantía trae la política de ese
  tipo, en cualquier idioma y aunque falten vectores; si ninguna lo dice (los medios de pago),
  no trae nada y el agente no inventa;
- un 429 frena los pedidos a la tienda 15 minutos (o Retry-After, si es más) y lo que faltó se
  lee en segundo plano después de esa pausa.

Todo con una tienda inventada.
"""

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import psycopg
import pytest

from app.companies.create import create_company
from app.rag.search import SearchResult
from app.trial import build, policies

SITE = "https://joyeria-acme.example"
SHIPPING = f"{SITE}/policies/shipping-policy"
REFUND = f"{SITE}/policies/refund-policy"
TERMS = f"{SITE}/policies/terms-of-service"
PRIVACY = f"{SITE}/policies/privacy-policy"
FAQ = f"{SITE}/pages/faqs-1"
WARRANTY = f"{SITE}/pages/lifetime-warranty-policy"


def _html(title: str, *paragraphs: str) -> str:
    body = "".join(f"<p>{p}</p>" for p in paragraphs)
    return f"<html><head><title>{title}</title></head><body><h1>{title}</h1>{body}</body></html>"


PAGES = {
    SHIPPING: _html(
        "Shipping policy – Joyería Acme",
        "We ship to every state in the United States with insured delivery.",
        "Orders over $100 ship free and arrive in 3 to 5 business days.",
        "International shipping is not available at this time.",
    ),
    REFUND: _html(
        "Refund policy – Joyería Acme",
        "You can return any item within 30 days of delivery for a full refund.",
        "Items must be unworn and in their original packaging. Engraved items can't be returned.",
    ),
    TERMS: _html(
        "Terms of service – Joyería Acme",
        "These terms govern the use of this website. The laws of New York apply.",
        # Como la plantilla de Shopify: nombra la tarjeta sin decir qué medios se aceptan.
        "You agree to provide current billing information, including your credit card number.",
    ),
    PRIVACY: _html("Privacy policy – Joyería Acme", "We protect your personal information."),
    FAQ: _html(
        "FAQ – Joyería Acme",
        "Is the gold real? Yes, every piece is solid 10K or 14K gold.",
        "Can you resize a ring? Yes, we resize rings in our store in New York.",
    ),
    WARRANTY: _html(
        "Lifetime warranty – Joyería Acme",
        "Every chain has a lifetime warranty against manufacturing defects.",
    ),
}


# -- 1. el armado: las políticas primero, por tipo ---------------------------------------------
def test_el_armado_lee_primero_las_politicas_que_responden_preguntas() -> None:
    """Las cuatro de Shopify van al principio de la cola; los links de la portada traen las
    preguntas frecuentes y la garantía. Privacidad no le saca el lugar a ninguna."""
    crawler = build.Crawler(SITE)
    for url in reversed((SHIPPING, REFUND, PRIVACY, TERMS)):
        crawler.add(url, first=True)
    for path in ("/products/cadena-cubana", "/collections/oro", "/pages/faqs-1",
                 "/pages/lifetime-warranty-policy", "/products/dije-figa"):  # fmt: skip
        crawler.add(SITE + path)
    first = crawler.pick(build.POLICY_FIRST)
    assert {SHIPPING, REFUND, FAQ, WARRANTY, TERMS} <= set(first)
    assert PRIVACY not in first
    assert first.index(SHIPPING) < first.index(TERMS) and first.index(REFUND) < first.index(TERMS)


def test_cada_politica_lleva_el_link_de_su_pagina() -> None:
    doc = build.doc_of(build.page_of(SHIPPING, PAGES[SHIPPING]))
    assert SHIPPING in doc.title
    product = build.doc_of(build.page_of(f"{SITE}/products/dije-figa", _html("Dije Figa", "Oro")))
    assert "http" not in product.title


# -- 2. en la conversación: la política de lo que se pregunta ------------------------------------
class _NoVectors:
    """El embedder no se usa: los fragmentos quedan sin vectores, como en la prueba que falló."""

    def embed(self, texts: list[str], **_: Any) -> list[list[float]]:
        raise AssertionError("sin vectores")


@pytest.fixture
def store(conn: psycopg.Connection) -> uuid.UUID:
    tenant = create_company(
        conn, "Joyería Acme", "duena@joyeria-acme.example", "clave-joyeria-1"
    ).tenant_id
    docs = [build.doc_of(build.page_of(url, markup)) for url, markup in PAGES.items()]
    lines = "- Cadena cubana 10K: USD 1,499.40\n- Dije Figa: USD 162.08"
    docs.append(build.Doc(title="Catalog", source="catalogo_de_la_prueba", text=lines))
    build.index(conn, tenant, _NoVectors(), docs, embed=False)  # type: ignore[arg-type]
    return tenant


@pytest.mark.parametrize(
    ("question", "url", "said"),
    [
        ("¿Hacen envíos?", SHIPPING, "ship"),
        ("¿Cuánto tarda el envío?", SHIPPING, "business days"),
        ("Do you ship to Canada?", SHIPPING, "International shipping"),
        ("¿Cuál es la política de devoluciones?", REFUND, "30 days"),
        ("Si no me gusta, ¿lo puedo devolver?", REFUND, "full refund"),
        ("¿Tienen garantía las cadenas?", WARRANTY, "lifetime warranty"),
    ],
)
def test_sin_vectores_y_en_otro_idioma_trae_la_politica(
    conn: psycopg.Connection, store: uuid.UUID, question: str, url: str, said: str
) -> None:
    found = policies.for_question(conn, store, question)
    assert found, question
    assert url in found[0].title  # con el link de la página, para citarla
    assert any(said in r.text for r in found)
    assert all("privacy" not in r.source and r.source != "catalogo_de_la_prueba" for r in found)


@pytest.mark.parametrize(
    "question", ["¿Qué medios de pago aceptan?", "Can I pay with PayPal?", "¿El oro es real?"]
)
def test_si_ninguna_politica_lo_dice_no_trae_nada(
    conn: psycopg.Connection, store: uuid.UUID, question: str
) -> None:
    """Los medios de pago no están en ninguna página: nada que citar, el agente no inventa y
    ofrece pasar con una persona. Una pregunta que no es de políticas no cambia la búsqueda."""
    assert policies.for_question(conn, store, question) == []


def test_si_la_politica_dice_los_medios_de_pago_los_trae(conn: psycopg.Connection) -> None:
    tenant = create_company(
        conn, "Tienda Pagos", "duena@pagos-acme.example", "clave-pagos-1"
    ).tenant_id
    faq = f"{SITE}/pages/preguntas-frecuentes"
    said = "Aceptamos tarjetas de crédito y transferencia bancaria. Hasta 3 cuotas sin interés."
    page = build.page_of(faq, _html("Preguntas frecuentes", said))
    none: Any = _NoVectors()
    build.index(conn, tenant, none, [build.doc_of(page)], embed=False)
    found = policies.for_question(conn, tenant, "What payment methods do you accept?")
    assert found and "transferencia" in found[0].text and faq in found[0].title


def test_la_prueba_suma_las_politicas_a_lo_que_trajo_la_busqueda() -> None:
    def result(source: str) -> SearchResult:
        return SearchResult(uuid.uuid4(), uuid.uuid4(), source, source, f"texto {source}", 1.0)

    searched = [result("catalogo"), result("home")]
    found = [result("shipping"), searched[1]]
    merged = policies.merge(searched, found)
    assert [r.source for r in merged] == ["shipping", "home", "catalogo"]


def test_el_agente_de_la_prueba_busca_tambien_en_las_politicas(
    conn: psycopg.Connection, store: uuid.UUID, monkeypatch: pytest.MonkeyPatch
) -> None:
    """La búsqueda híbrida no trae nada (sin vectores, otro idioma): el agente de la prueba
    recibe igual la política de envíos. El agente de la versión paga no cambia."""
    from app.agent import loop
    from app.trial.models import TrialAgent

    monkeypatch.setattr(loop, "hybrid_search", lambda *args, **kwargs: [])
    agent = object.__new__(TrialAgent)
    agent._conn, agent._embedder, agent._wholesale = conn, _NoVectors(), False
    found = agent._search_documents(store, "¿Hacen envíos?")
    assert found and SHIPPING in found[0].title
    paid = object.__new__(loop.Agent)
    paid._conn, paid._embedder = conn, _NoVectors()
    assert paid._search_documents(store, "¿Hacen envíos?") == []


# -- 3. un 429 frena los pedidos a la tienda ---------------------------------------------------
def _site(retry_after: str | None) -> tuple[httpx.Client, list[str]]:
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        url = str(request.url)
        seen.append(url)
        if url == SHIPPING:
            headers = {"retry-after": retry_after} if retry_after else {}
            return httpx.Response(429, text="local_rate_limited", headers=headers)
        return httpx.Response(200, text=PAGES.get(url, _html("Otra", "x")),
                              headers={"content-type": "text/html"})  # fmt: skip

    return httpx.Client(transport=httpx.MockTransport(handler)), seen


@pytest.mark.parametrize(
    ("retry_after", "paused"),
    [(None, timedelta(minutes=15)), ("60", timedelta(minutes=15)), ("3600", timedelta(hours=1))],
)
def test_un_429_frena_el_rastreo_y_deja_la_pagina_para_despues(
    monkeypatch: pytest.MonkeyPatch, retry_after: str | None, paused: timedelta
) -> None:
    monkeypatch.setattr(build, "WORKERS", 1)  # de a una: el orden de los pedidos es fijo
    client, seen = _site(retry_after)
    crawler = build.Crawler(SITE, client)
    for url in reversed((SHIPPING, REFUND, TERMS)):
        crawler.add(url, first=True)
    before = datetime.now(UTC)
    pages = crawler.read(10, build.time.monotonic() + 30, lambda page: None)
    assert seen == [SHIPPING]  # después del 429, ningún pedido más
    assert pages == [] and crawler.queue[0] == SHIPPING  # queda para el segundo plano
    assert crawler.paused_until is not None
    assert before + paused <= crawler.paused_until <= datetime.now(UTC) + paused
    # Mientras dura la pausa, no se pide nada.
    assert crawler.read(10, build.time.monotonic() + 30, lambda page: None) == []
    assert seen == [SHIPPING]


def test_el_segundo_plano_espera_la_pausa() -> None:
    now = datetime.now(UTC)
    assert build.rest_after(now, None, vectors=True) == now + build.REST_CONTINUE_WAIT
    assert build.rest_after(now, None, vectors=False) == now + build.REST_FIRST_WAIT
    later = now + timedelta(minutes=15)
    assert build.rest_after(now, later, vectors=True) == later
