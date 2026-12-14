"""Prueba de prospecto mayorista: sin precios (decisión 121).

La casilla "Mayorista: sin precios" de Prospect trials, apagada por defecto. Sin detección
automática. Solo en las pruebas con la casilla marcada:

1. El agente nunca da precios ni rangos, en código: el catálogo que ve el modelo (el documento,
   la búsqueda, las páginas del sitio) va sin precios y cualquier monto de la respuesta se saca.
2. Responde igual por productos, quilates, medidas, variantes y stock, con el link del producto.
   Si preguntan el precio, la respuesta dice que los precios mayoristas se ven al registrarse y
   da el link de registro de la tienda.
3. No hay carrito: ni la herramienta ni la ruta de la API simulada. Ofrece el link del producto
   o abrir la cuenta mayorista.

Una prueba sin la casilla da precios igual que antes.
"""

import json
import uuid
from typing import Any

import psycopg
import pytest
from fastapi.testclient import TestClient
from test_prueba_prospecto import (  # noqa: F401 — `box` y `embedder` son fixtures
    SITE,
    _create,
    _operator,
    _Outbox,
    _ready,
    box,
    embedder,
    scripted,
)

from app.agent import loop
from app.channels.web import routes as web_routes
from app.companies import review
from app.db.connection import tenant_scope
from app.main import app
from app.rag.search import SearchResult
from app.trial import build, prices, prospect, service, shop, wholesale

SIGNUP = "https://mates-del-sur.example/account/register"
PRODUCT = "https://mates-del-sur.example/productos/mate"


# -- sacar los montos de la respuesta -----------------------------------------------------------
@pytest.mark.parametrize(
    "message",
    [
        f"El Mate de calabaza sale ARS 12.500 y hay stock: {PRODUCT}",
        f"Mate de calabaza: $12,500 · {PRODUCT}",
        f"- Mate de calabaza (antes $15.000) — $ 12.500,50 — {PRODUCT}",
        f"The Cuban chain 14K 5mm costs USD 1,250 and is in stock: {PRODUCT}",
        f"Tenemos opciones entre USD 900 y USD 1.500. Mirá el mate: {PRODUCT}",
        f"Cuesta 12500 pesos. Mirá el mate: {PRODUCT}",
        f"It's €99.90, a great pick. Here it is: {PRODUCT}",
        f"Precio: 12.500 ARS\nLink: {PRODUCT}",
    ],
)
def test_ningun_monto_sale_en_la_respuesta(message: str) -> None:
    reply = wholesale.reply("Hola", message, "es", SIGNUP)
    for amount in ("12.500", "12,500", "12500", "1,250", "900", "1.500", "99.90", "15.000"):
        assert amount not in reply
    assert not wholesale.MONEY.search(reply)
    assert PRODUCT in reply  # el link del producto queda
    assert SIGNUP in reply  # se sacó un precio: va la cuenta mayorista


def test_quilates_medidas_y_talles_no_son_montos() -> None:
    message = f"La Cuban chain 14K de 5mm y 22in viene en talle 7, 8 y 10. Stock: 3. {PRODUCT}"
    assert wholesale.reply("¿Viene en 5mm?", message, "es", SIGNUP) == message


@pytest.mark.parametrize(
    ("question", "language", "note"),
    [
        ("¿Cuánto sale el mate?", "es", "Los precios mayoristas se ven al registrarte"),
        ("¿Qué precio tiene?", "es", "Los precios mayoristas se ven al registrarte"),
        ("How much is the Cuban chain?", "en", "Wholesale prices are shown once you sign up"),
        ("What's the cheapest one?", "en", "Wholesale prices are shown once you sign up"),
    ],
)
def test_si_preguntan_el_precio_da_el_link_de_registro(
    question: str, language: str, note: str
) -> None:
    answer = f"Te paso el producto: {PRODUCT}"
    reply = wholesale.reply(question, answer, language, SIGNUP)
    assert reply.startswith(answer) and note in reply and reply.endswith(SIGNUP)
    # Una sola vez, aunque el modelo ya lo haya dicho con el link.
    assert wholesale.reply(question, reply, language, SIGNUP).count(SIGNUP) == 1


def test_una_respuesta_que_era_solo_el_precio_queda_en_el_registro() -> None:
    reply = wholesale.reply("¿Cuánto sale?", "Sale ARS 12.500.", "es", SIGNUP)
    assert reply == wholesale.note("es", SIGNUP)


def test_sin_precio_ni_pregunta_por_precio_no_cambia_nada() -> None:
    answer = f"Sí, el mate de calabaza tiene stock. Acá lo ves: {PRODUCT}"
    assert wholesale.reply("¿Tienen mates?", answer, "es", SIGNUP) == answer
    assert not wholesale.asks_price("¿Cuánto tarda el envío?")
    assert not wholesale.asks_price("¿Viene en 14K?")


def test_los_documentos_que_ve_el_modelo_van_sin_montos() -> None:
    page = SearchResult(uuid.uuid4(), uuid.uuid4(), "Mate", "web", "Mate de calabaza $12.500", 1.0)
    (clean,) = wholesale.documents([page])
    assert "12.500" not in clean.text and "Mate de calabaza" in clean.text


# -- el catálogo y la búsqueda sin precios -----------------------------------------------------
MATE: dict[str, Any] = {
    "name": "Mate de calabaza",
    "price": 12500.0,
    "price_max": 15000.0,
    "compare_at": 16000.0,
    "currency": "ARS",
    "category": "Mates",
    "variants": ["Chico", "Grande"],
    "description": "Calabaza curada a mano, 14K virola.",
    "url": PRODUCT,
}


def test_la_linea_del_catalogo_sin_la_casilla_es_la_de_hoy() -> None:
    assert service.product_line(MATE, "es") == (
        "- Mate de calabaza: desde ARS 12,500 hasta ARS 15,000 (en oferta, antes ARS 16,000)"
        " · categoría: Mates · opciones: Chico, Grande · Calabaza curada a mano, 14K virola."
        f" · {PRODUCT}"
    )


def test_la_linea_del_catalogo_mayorista_no_tiene_precio() -> None:
    line = service.product_line(MATE, "es", wholesale=True)
    assert line == (
        "- Mate de calabaza · categoría: Mates · opciones: Chico, Grande"
        f" · Calabaza curada a mano, 14K virola. · {PRODUCT}"
    )
    text = service._catalog_text([MATE], "es", wholesale=True)
    assert "12,500" not in text and "ARS" not in text
    doc = build.catalog_doc([MATE], "es", wholesale=True)
    assert "12,500" not in doc.text
    assert "12,500" in build.catalog_doc([MATE], "es").text


def test_la_busqueda_sin_la_casilla_da_los_precios_de_hoy() -> None:
    assert shop.openapi() == shop.openapi(wholesale=False)
    params = {p["name"] for p in shop.openapi()["paths"]["/products"]["get"]["parameters"]}
    assert {"max_price", "sort"} <= params
    store = service.offline_sandbox([MATE], prices.PriceBook())
    (found,) = store.get("/products", params={"query": "mate"}).json()["products"]
    assert found["price"] == 12500.0 and found["price_max"] == 15000.0
    assert found["on_sale_was"] == 16000.0


def _keys(value: Any) -> set[str]:
    if isinstance(value, dict):
        return set(value) | {k for v in value.values() for k in _keys(v)}
    if isinstance(value, list):
        return {k for v in value for k in _keys(v)}
    return set()


def test_la_busqueda_mayorista_no_tiene_precios_ni_filtros_por_precio() -> None:
    spec = shop.openapi(wholesale=True)
    operation = spec["paths"]["/products"]["get"]
    assert {p["name"] for p in operation["parameters"]}.isdisjoint({"max_price", "sort"})
    assert "price" not in operation["summary"].lower()
    store = service.offline_sandbox([MATE], prices.PriceBook(), wholesale=True)
    data = store.get("/products", params={"query": "mate", "max_price": "10"}).json()
    (found,) = data["products"]  # el tope de precio no filtra: no hay precios
    assert found["name"] == "Mate de calabaza" and found["url"] == PRODUCT
    assert _keys(data).isdisjoint(wholesale.PRICE_KEYS)
    assert "12500" not in json.dumps(data) and "filters" not in data


def test_sin_carrito_en_la_api_mayorista() -> None:
    normal = service.offline_sandbox([MATE], prices.PriceBook())
    (found,) = normal.get("/products", params={"query": "mate"}).json()["products"]
    body = {"items": [{"sku": found["variants"][0]["sku"], "quantity": 1}]}
    assert normal.post("/checkouts", json=body).status_code == 201
    store = service.offline_sandbox([MATE], prices.PriceBook(), wholesale=True)
    refused = store.post("/checkouts", json=body)
    assert refused.status_code == 403 and "12500" not in refused.text


def test_las_instrucciones_mayoristas_no_tienen_carrito() -> None:
    for language in ("en", "es"):
        same = service.case_type_texts(language)
        assert same == service.case_type_texts(language, wholesale=False)
        assert "armar_carrito" in same["shopping"]
        sales = service.case_type_texts(language, wholesale=True)
        assert "armar_carrito" not in sales["shopping"]
        assert "nombre: shopping" in sales["shopping"]
        assert {k: v for k, v in sales.items() if k != "shopping"} == {
            k: v for k, v in same.items() if k != "shopping"
        }


@pytest.mark.parametrize(
    ("given", "source", "expected"),
    [
        ("https://tienda.example/pages/mayoristas", "shopify_json", "https://tienda.example/pages/mayoristas"),
        ("", "shopify_json", "https://mates-del-sur.example/account/register"),
        ("", "woocommerce", "https://mates-del-sur.example/my-account/"),
        ("", "jsonld", "https://mates-del-sur.example/"),
    ],
)  # fmt: skip
def test_el_link_de_registro(given: str, source: str, expected: str) -> None:
    trial = service.Trial(
        uuid.uuid4(), None, f"{SITE}/productos", "mates-del-sur.example", "", "es", "ready",
        {}, [{"name": "Mate", "source": source}], 0, None, None, None, None,  # type: ignore[arg-type]
        wholesale=True, signup_url=given,
    )  # fmt: skip
    assert wholesale.signup_link(trial) == expected


@pytest.mark.parametrize(
    ("raw", "expected"),
    [
        ("", ""),
        ("  ", ""),
        ("tienda.example/registro", "https://tienda.example/registro"),
        ("https://tienda.example/a?b=1", "https://tienda.example/a?b=1"),
    ],
)
def test_el_link_de_registro_del_formulario(raw: str, expected: str) -> None:
    assert wholesale.clean_signup(raw) == expected


@pytest.mark.parametrize("raw", ["javascript:alert(1)", "ftp://x.example", "no es un link"])
def test_un_link_de_registro_invalido_se_rechaza(raw: str) -> None:
    with pytest.raises(prospect.ProspectError):
        wholesale.clean_signup(raw)


# -- de punta a punta, con la base ------------------------------------------------------------
def _price_answer(text: str) -> str:
    return f"El Mate de calabaza sale ARS 12.500 y hay stock. Acá lo ves: {PRODUCT}"


def _chat(conn: psycopg.Connection, trial: service.Trial, text: str) -> str:
    visitor = TestClient(app)
    slug = service.view(conn, trial).chat_slug
    session = visitor.post("/chat/session", params={"canal": slug})
    sent = visitor.post("/chat/messages", json={"session": session.json()["session"], "text": text})
    for block in sent.text.split("\n\n"):
        if block.startswith("event: message"):
            return str(json.loads(block.split("data: ", 1)[1])["text"])
    raise AssertionError(sent.text)


def test_la_casilla_esta_apagada_por_defecto(
    conn: psycopg.Connection,
    box: _Outbox,  # noqa: F811
) -> None:
    page = _operator().get("/panel/operator/prospects").text
    assert "Mayorista: sin precios" in page
    assert 'type="checkbox" name="mayorista" value="1">' in page.replace("  ", " ")
    assert 'name="mayorista" value="1" checked' not in page
    trial, _ = _create(conn, _operator())
    assert trial.wholesale is False and trial.signup_url == ""


def test_una_prueba_sin_la_casilla_da_precios_como_hoy(
    conn: psycopg.Connection,
    box: _Outbox,  # noqa: F811
    embedder: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trial, _, _ = _ready(conn, box, embedder)
    assert trial.wholesale is False and trial.tenant_id is not None
    monkeypatch.setattr(loop.Agent, "handle_message", scripted(_price_answer))
    reply = _chat(conn, trial, "¿Cuánto sale el mate?")
    # Lo de siempre (decisión 117 incluida), sin nada mayorista: el precio queda.
    expected = service.confirm_prices(conn, trial.tenant_id, _price_answer(""), "es")
    assert reply == expected and "12.500" in reply and PRODUCT in reply
    assert "mayoristas" not in reply and "register" not in reply
    names = {t.name for t in review.tools(conn, trial.tenant_id)}
    assert "armar_carrito" in names
    with tenant_scope(conn, trial.tenant_id):
        (text,) = conn.execute(
            "select string_agg(c.text, ' ') from chunks c join documents d on d.id = c.document_id"
            " where d.tenant_id = %s and d.source = %s",
            (trial.tenant_id, service.CATALOG_SOURCE),
        ).fetchone() or ("",)
    assert "12,500" in (text or "")
    assert web_routes._purchase_note(conn, trial.tenant_id) != ""


def test_una_prueba_mayorista_nunca_da_precios(
    conn: psycopg.Connection,
    box: _Outbox,  # noqa: F811
    embedder: Any,  # noqa: F811
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    trial, code, operator = _ready(
        conn, box, embedder, mayorista="1", registro="mates-del-sur.example/account/register"
    )
    assert trial.wholesale is True and trial.signup_url == SIGNUP
    assert trial.tenant_id is not None
    assert "Mayorista" in operator.get("/panel/operator/prospects").text

    # El catálogo que indexa el RAG va sin precios.
    with tenant_scope(conn, trial.tenant_id):
        (text,) = conn.execute(
            "select string_agg(c.text, ' ') from chunks c join documents d on d.id = c.document_id"
            " where d.tenant_id = %s and d.source = %s",
            (trial.tenant_id, service.CATALOG_SOURCE),
        ).fetchone() or ("",)
    assert text and "Mate de calabaza" in text
    assert "12,500" not in text and "38,900" not in text

    # La búsqueda de la herramienta va sin precios y no hay carrito.
    store = service.sandbox(conn, trial.tenant_id)
    found = store.get("/products", params={"query": "mate"}).json()
    assert found["products"] and _keys(found).isdisjoint(wholesale.PRICE_KEYS)
    assert "armar_carrito" not in {t.name for t in review.tools(conn, trial.tenant_id)}
    assert web_routes._purchase_note(conn, trial.tenant_id) == ""

    # La respuesta sale sin el monto, con el link del producto y el de registro.
    monkeypatch.setattr(loop.Agent, "handle_message", scripted(_price_answer))
    reply = _chat(conn, trial, "¿Cuánto sale el mate?")
    assert "12.500" not in reply and not wholesale.MONEY.search(reply)
    assert PRODUCT in reply and SIGNUP in reply and "mayoristas" in reply
    with tenant_scope(conn, trial.tenant_id):
        saved = conn.execute(
            "select text from case_messages where tenant_id = %s and role = 'agent'"
            " order by created_at desc limit 1",
            (trial.tenant_id,),
        ).fetchone()
    assert saved is not None and saved[0] == reply  # lo guardado es lo que vio el cliente

    # La página de la prueba tampoco muestra los precios del catálogo.
    state = TestClient(app).get(f"/probar/{code}/estado").json()
    assert state["products"] and _keys(state["products"]).isdisjoint(wholesale.PRICE_KEYS)
