"""La pregunta general por el catálogo en la prueba gratis (decisión 113).

Caso real (Brooklinen): después de hablar de una colección, "que productos tenes?" repetía la
misma colección. Ante una pregunta general por el catálogo, el agente de la prueba responde
siempre con las categorías principales de la tienda (del catálogo leído, sin precios) y pregunta
qué busca: como primer mensaje, en el medio o después de hablar de un producto. Si la conversación
venía de una colección, la menciona en una línea antes. Se resuelve en código, sin el modelo.
"""

import re
import uuid
from collections.abc import Iterator
from pathlib import Path
from typing import Any

import httpx
import psycopg
import pytest
import yaml

from app.contacts import hash_phone
from app.db.connection import tenant_scope
from app.llm.client import PostgresUsageRecorder
from app.llm.embedder import VoyageEmbedder
from app.mailer import Email
from app.trial import models, overview, service, sources, texts

# -- reconocer la pregunta general -----------------------------------------------------------------
GENERAL = [
    "que productos tenes?",
    "¿Qué productos tenés?",
    "¿Qué venden?",
    "Hola! ¿qué tienen?",
    "¿y qué más venden?",
    "Bueno, ¿qué otras cosas tienen en la tienda?",
    "What do you sell?",
    "what products do you have?",
    "Ok, what else do you sell?",
    "Hi! What kind of products do you carry?",
    "what does the store sell?",
]
SPECIFIC = [
    "Do you sell espresso machines?",
    "Ok, what do you have for espresso then?",
    "What do you have in size 9?",
    "¿Venden camperas o abrigos?",
    "Bueno, ¿y medias tienen?",
    "¿Qué velas tienen?",
    "What colors does it come in?",
    "What's the cheapest coffee you sell?",
    "What are your cheapest men's shoes?",
    "Ok, what about toys?",
    "Where is my order DEMO-1001?",
]


@pytest.mark.parametrize("text", GENERAL)
def test_reconoce_la_pregunta_general_por_el_catalogo(text: str) -> None:
    assert overview.asks(text)


@pytest.mark.parametrize("text", SPECIFIC)
def test_una_pregunta_puntual_sigue_por_el_camino_de_siempre(text: str) -> None:
    assert not overview.asks(text)


def test_en_el_banco_de_ventas_solo_los_casos_de_catalogo_toman_el_camino_nuevo() -> None:
    """Las demás conversaciones del banco (evals/ventas_prueba.py) no cambian: ningún turno suyo
    es una pregunta general por el catálogo, así que el agente hace lo mismo que antes."""
    path = Path(__file__).resolve().parents[2] / "evals/fixtures/ventas_prueba/casos.yaml"
    cases = yaml.safe_load(path.read_text("utf-8"))["casos"]
    for case in cases:
        hits = [t for t in case["turnos"] if overview.asks(t)]
        if case["categoria"] == "catalogo":
            assert hits == [case["turnos"][-1]], case["id"]
        else:
            assert hits == [], case["id"]
    assert sum(1 for c in cases if c["categoria"] == "catalogo") == 4


# -- las categorías ------------------------------------------------------------------------------
def _p(name: str, category: str = "", short: str = "") -> dict[str, Any]:
    return {"name": name, "short": short or name, "category": category, "price": 10.0}


def test_las_categorias_salen_del_catalogo_por_cantidad_de_productos() -> None:
    products = (
        [_p(f"Coffee {n}", "Coffee") for n in range(5)]
        + [_p(f"Tee {n}", "Apparel") for n in range(4)]
        + [_p(f"Mug {n}", "Mugs") for n in range(3)]
        + [_p(f"Bag {n}", "accessories") for n in range(2)]
        + [_p("Chocolate bar", "Chocolate"), _p("Filter", "Coffee Filter")]
        + [_p("Cold brew kit", "Brewing"), _p("Pods", "coffee")]  # "coffee" es "Coffee"
        + [_p("Digital Gift Card", "Gift Card"), _p("Route", "return,package_protection")]
    )
    found = [label for label, _ in overview.groups(products, "en")]
    assert found[:4] == ["Coffee", "Apparel", "Mugs", "Accessories"]
    assert len(overview.top(products, "en")) == overview.MAX == 6
    assert not {"Gift Card", "return,package_protection"} & set(found)


def test_sin_categorias_agrupa_por_el_nombre() -> None:
    products = (
        [_p(f"Estampita {n} x 16 un.", short=f"Estampita {n}") for n in range(6)]
        + [_p("Vela de madera"), _p("Vela de vidrio")]
        + [_p("Bolsita de lienzo"), _p("Bolsita de lienzo con tag")]
        + [_p("Cajitas personalizadas"), _p("Cajitas x 4")]
        + [_p("Poster de bautismo")]  # uno solo: no es un grupo
    )
    assert overview.top(products, "es") == ["Estampitas", "Velas", "Bolsitas", "Cajitas"]


def test_las_palabras_genericas_del_nombre_no_son_categorias() -> None:
    """Una tienda como Le Pou, sin categorías: "Pack" y "Set" no son categorías."""
    names = [
        "Estampitas x 16 un. Primera Comunión",
        "Estampitas x 16 un. Bautismo",
        "Estampitas x 30 un. Confirmación",
        "Invitacion de bautismo",
        "Invitacion de cumpleaños",
        "Tarjetas de agradecimiento",
        "Tarjetas personalizadas",
        "Pack x 10 estampitas",
        "Pack souvenir bautismo",
        "Pack ahorro comunión",
        "Set de invitaciones",
        "Set de tarjetas",
        "Kit de souvenirs",
        "Kit de cumpleaños",
        "Bolsitas de lienzo",
        "Bolsitas con tag",
        "Mix de estampitas",
        "Mix souvenir",
    ]
    found = overview.top([_p(n) for n in names], "es")
    assert found == ["Estampitas", "Invitaciones", "Tarjetas", "Bolsitas"]
    assert not {"Pack", "Packs", "Set", "Sets", "Kit", "Kits", "Mix"} & set(found)
    # Si al filtrar quedan menos de 2, la pregunta sigue por el camino de siempre (el modelo).
    only_generic = ["Pack x 10", "Pack x 20", "Set chico", "Set grande", "Vela de soja", "Vela"]
    assert overview.top([_p(n) for n in only_generic], "es") == []
    english = ["Mini Bag", "Mini Tote", "Gift Box", "Gift Set", "Bundle A", "Bundle B"]
    assert overview.top([_p(n) for n in english], "en") == []


def test_con_pocas_categorias_muestra_las_que_hay_sin_inventar() -> None:
    products = [_p(f"Runner {n}", "Shoes") for n in range(8)] + [
        _p("Crew Sock", "Socks"),
        _p("Tee", "Apparel"),
    ]
    assert overview.top(products, "en") == ["Shoes", "Socks", "Apparel"]
    assert overview.top([_p("Runner", "Shoes")], "en") == []  # con una sola no hay respuesta


def test_la_coleccion_de_la_que_se_venia_hablando() -> None:
    products = [_p(f"Linen Sheet {n}", "Linen", f"Linen Sheet {n}") for n in range(3)] + [
        _p(f"Duvet {n}", "Duvets") for n in range(3)
    ]
    found = overview.groups(products, "en")
    past = [
        ("cliente", "Tell me about your linen collection"),
        ("asistente", "Sure! The Linen Sheet 1 is breathable and the Linen Sheet 2 too."),
    ]
    assert overview.collection(past, found) == "Linen"
    assert overview.collection([("cliente", "hi")], found) is None
    assert overview.collection([], found) is None


def test_el_mensaje_lleva_categorias_y_pregunta_y_nunca_precios() -> None:
    text = overview.message("en", "Death Wish", ["Coffee", "Apparel", "Mugs", "Accessories"])
    assert "Coffee" in text and "Accessories" in text and text.endswith("?")
    assert texts.T["en"]["overview_ask"] in text and "$" not in text
    with_collection = overview.message("es", "Le Pou", ["Estampitas", "Velas"], "Velas")
    first, *rest = with_collection.split("\n")
    assert "Velas" in first and texts.T["es"]["overview_ask"] in rest[-1]


# -- un turno real del agente de la prueba, sin modelo -------------------------------------------
class _Outbox:
    def __init__(self) -> None:
        self.sent: list[Email] = []

    def send(self, email: Email) -> None:
        self.sent.append(email)


@pytest.fixture
def embedder(conn: psycopg.Connection) -> VoyageEmbedder:
    from simulated.voyage import voyage_transport

    return VoyageEmbedder(
        recorder=PostgresUsageRecorder(conn),
        api_key="sim",
        http_client=httpx.Client(transport=voyage_transport()),
    )


@pytest.fixture
def box(monkeypatch: pytest.MonkeyPatch) -> Iterator[_Outbox]:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    monkeypatch.setattr(sources, "MIN_INTERVAL", 0.0)
    service.reset_sandboxes()
    try:
        yield _Outbox()
    finally:
        service.reset_sandboxes()


def _product(n: int, title: str, kind: str) -> dict[str, Any]:
    return {
        "id": n,
        "title": title,
        "handle": f"p-{n}",
        "body_html": "<p>Rico.</p>",
        "published_at": "2026-01-01",
        "product_type": kind,
        "tags": [],
        "variants": [{"title": "Default", "option1": "Default", "price": "19.00"}],
        "images": [{"src": f"https://cdn.shopify.com/{n}.jpg"}],
    }


def _site() -> httpx.Client:
    kinds = {"Coffee": 5, "Apparel": 4, "Mugs": 3, "Accessories": 2}
    products, n = [], 1
    for kind, count in kinds.items():
        for i in range(count):
            products.append(_product(n, f"{kind} Item {i}", kind))
            n += 1
    routes: dict[str, Any] = {
        "/": '<title>Cafe Fuerte</title><link href="https://cdn.shopify.com/s.css"><p>Hi</p>',
        "/meta.json": {"name": "Cafe Fuerte", "currency": "USD"},
        "/products.json": {"products": products},
    }

    def handler(request: httpx.Request) -> httpx.Response:
        answer = routes.get(request.url.path)
        if answer is None or (
            request.url.path == "/products.json" and request.url.params.get("page") != "1"
        ):
            return httpx.Response(404, text="no", headers={"content-type": "text/html"})
        if isinstance(answer, dict):
            return httpx.Response(200, json=answer)
        return httpx.Response(200, text=answer, headers={"content-type": "text/html"})

    return httpx.Client(transport=httpx.MockTransport(handler))


class _NoModel:
    def complete(self, **_: Any) -> Any:
        raise AssertionError("la pregunta general se responde sin el modelo")


def test_el_agente_responde_las_categorias_sin_el_modelo(
    conn: psycopg.Connection, box: _Outbox, embedder: VoyageEmbedder
) -> None:
    site = "https://cafe-fuerte.example"
    token = service.start(conn, box, site=site, email="d@cafe-fuerte.example", language="en",
                          ip_hash="categorias")  # fmt: skip
    code = re.search(r"\b(\d{6})\b", box.sent[-1].body)
    assert code is not None
    trial = service.confirm(conn, token, code.group(1))
    tenant = trial.tenant_id
    assert tenant is not None
    service.run_build(conn, trial.id, embedder=embedder, http=_site())
    with tenant_scope(conn, tenant):
        row = conn.execute(
            "insert into contacts (tenant_id, phone_hash) values (%s, %s) returning id",
            (tenant, hash_phone(f"web:{uuid.uuid4()}")),
        ).fetchone()
    assert row is not None
    agent = models.agent_for(conn, tenant)
    assert isinstance(agent, models.TrialAgent)
    agent._llm = _NoModel()  # type: ignore[assignment]

    # Como primer mensaje.
    result = agent.handle_message(tenant, row[0], "What do you sell?")
    assert result.action == "responder" and result.case_type == "shopping"
    for category in ("Coffee", "Apparel", "Mugs", "Accessories"):
        assert category in result.message
    assert "19" not in result.message and result.message.rstrip().endswith("?")
    assert result.sources  # el documento del catálogo de la prueba

    # Después de hablar de una colección: la menciona en una línea, antes de las categorías.
    with tenant_scope(conn, tenant):
        conn.execute(
            "insert into case_messages (tenant_id, case_id, role, text) values"
            " (%s, %s, 'customer', 'Show me your mugs'),"
            " (%s, %s, 'agent', 'We have the Mugs Item 0 and the Mugs Item 1, both 19 USD.')",
            (tenant, result.case_id, tenant, result.case_id),
        )
    again = agent.handle_message(tenant, row[0], "que productos tenes?")
    assert again.case_id == result.case_id
    first, *rest = again.message.split("\n")
    assert "Mugs" in first and "Coffee" in "\n".join(rest)
    assert again.message.rstrip().endswith("?")
    with tenant_scope(conn, tenant):
        kinds = [
            r[0]
            for r in conn.execute(
                "select kind from audit_events where case_id = %s order by seq", (result.case_id,)
            ).fetchall()
        ]
    assert kinds.count("catalog_overview") == 2 and "escalated" not in kinds
