"""El agente de la prueba gratis como vendedor (docs/qa-prueba-agente.md): las variantes reales
del catálogo (color, talle, precio y stock), la búsqueda de un vendedor (sin tildes, el más barato,
hasta un precio) y el carrito por color y talle con el precio de la variante. Sin base de datos ni
modelo: el catálogo, la tienda de ejemplo y el carrito."""

from datetime import date
from typing import Any

import httpx
import pytest

from app.demo import northwind
from app.onboarding.toolgen import build_manifests
from app.trial import catalog, service, shop, sources

STORE = "https://shoes.example"


# -- el catálogo: cada variante con su color, su talle, su precio y su stock -------------------
def _shopify(products: list[dict[str, Any]]) -> httpx.Client:
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        if path == "/":
            return httpx.Response(200, text='<link href="https://cdn.shopify.com/x.css"><p>Hi</p>')
        if path == "/meta.json":
            return httpx.Response(200, json={"name": "Shoes", "currency": "USD"})
        if path == "/products.json" and request.url.params.get("page") == "1":
            return httpx.Response(200, json={"products": products})
        return httpx.Response(404, text="no")

    return httpx.Client(transport=httpx.MockTransport(handler))


def _runner(
    color: str, handle: str, base_id: int, price: str, sold_out: set[str]
) -> dict[str, Any]:
    """Como Allbirds: un producto por color, con los talles como variantes."""
    return {
        "id": base_id,
        "title": f"Women's Tree Runner - {color}",
        "handle": handle,
        "body_html": "<p>Breathable.</p>",
        "published_at": "2026-01-01",
        "product_type": "Shoes",
        "tags": [],
        "options": [{"name": "Size", "position": 1}],
        "variants": [
            {
                "id": base_id + n,
                "title": size,
                "option1": size,
                "price": price,
                "available": size not in sold_out,
            }
            for n, size in enumerate(["7", "8", "9"], start=1)
        ],  # fmt: skip
        "images": [{"src": "https://cdn.shopify.com/r.jpg"}],
    }


def _coffee() -> dict[str, Any]:
    return {
        "id": 50,
        "title": "Dark Roast",
        "handle": "dark-roast",
        "body_html": "<p>Strong.</p>",
        "published_at": "2026-01-01",
        "product_type": "Coffee",
        "tags": [],
        "options": [{"name": "Grind"}, {"name": "Amount"}],
        "variants": [
            {
                "id": 51,
                "title": "Ground / 1 bag",
                "option1": "Ground",
                "option2": "1 bag",
                "price": "13.99",
                "available": True,
            },
            {
                "id": 52,
                "title": "Ground / 2 bags",
                "option1": "Ground",
                "option2": "2 bags",
                "price": "27.98",
                "available": True,
            },
        ],  # fmt: skip
        "images": [],
    }


def _returns_coverage() -> dict[str, Any]:
    return {
        "id": 90,
        "title": "Free Returns Coverage",
        "handle": "free-returns-coverage",
        "body_html": "",
        "published_at": "2026-01-01",
        "product_type": "return,package_protection",
        "tags": [],
        "variants": [{"id": 91, "title": "$0.80", "option1": "$0.80", "price": "0.80"}],
        "images": [],
    }


@pytest.fixture
def store_products(monkeypatch: pytest.MonkeyPatch) -> list[dict[str, Any]]:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    monkeypatch.setattr(sources, "MIN_INTERVAL", 0.0)
    raw = [
        _runner("Jet Black (Black Sole)", "tr-black", 100, "100.00", {"9"}),
        _runner("Navy Night (White Sole)", "tr-navy", 200, "60.00", set()),
        _coffee(),
        _returns_coverage(),
    ]
    found = sources.read_catalog(_shopify(raw), STORE + "/")
    return [p.as_dict() for p in found.products]


def test_cada_color_conserva_sus_talles_su_precio_y_su_stock(
    store_products: list[dict[str, Any]],
) -> None:
    runner = next(p for p in store_products if p["name"] == "Women's Tree Runner")
    skus = {(s["color"], s["size"]): s for s in runner["skus"]}
    assert len(skus) == 6  # 2 colores × 3 talles, sin mezclar colores con talles
    black9 = skus[("Jet Black (Black Sole)", "9")]
    assert black9["available"] is False and black9["price"] == 100.0 and black9["id"] == "103"
    navy9 = skus[("Navy Night (White Sole)", "9")]
    assert navy9["available"] is True and navy9["price"] == 60.0 and navy9["id"] == "203"


def test_las_opciones_que_no_son_color_van_como_talle_con_su_precio(
    store_products: list[dict[str, Any]],
) -> None:
    coffee = next(p for p in store_products if p["name"] == "Dark Roast")
    assert [(s["size"], s["price"]) for s in coffee["skus"]] == [
        ("Ground / 1 bag", 13.99),
        ("Ground / 2 bags", 27.98),
    ]


def test_la_proteccion_de_devoluciones_no_es_un_producto(
    store_products: list[dict[str, Any]],
) -> None:
    assert "Free Returns Coverage" not in {p["name"] for p in store_products}
    assert (
        catalog.discard_reason(catalog.Product("Shipping Protection", 2.0, "USD", "", STORE))
        == "not_for_sale"
    )


def test_una_opcion_any_de_woocommerce_no_es_una_opcion() -> None:
    assert not catalog.real_option("<Any>")
    assert not catalog.real_option("Default Title")
    assert catalog.real_option("Amberlight")


# -- la búsqueda de un vendedor ------------------------------------------------------------------
CATALOG = [
    {"name": "Estampita Futbol x 16 un", "price": 52800.0, "currency": "ARS", "category": "",
     "description": "Papel texturado premium.", "url": "https://lepou.example/futbol/"},
    {"name": "Vela de vidrio", "price": 19700.0, "currency": "ARS", "category": "",
     "description": "Vela en vidrio personalizada de 6 cm.", "url": "https://lepou.example/vv/"},
    {"name": "Vela de madera", "price": 14900.0, "currency": "ARS", "category": "",
     "description": "Vela en cuenco de madera de 7 cm.", "url": "https://lepou.example/vm/"},
    {"name": "Bolsita de lienzo", "price": 5900.0, "currency": "ARS", "category": "",
     "description": "Bolsita de lienzo natural de 11x15 cm.", "url": "https://lepou.example/b/"},
]  # fmt: skip


def test_busca_sin_tildes_ni_palabras_vacias() -> None:
    order, _ = shop.search(CATALOG, "estampita de fútbol")
    assert CATALOG[order[0]]["name"] == "Estampita Futbol x 16 un"
    order, _ = shop.search(CATALOG, "vela de madera")
    assert CATALOG[order[0]]["name"] == "Vela de madera"  # "de" no suma


def test_el_mas_barato_sale_del_catalogo_entero() -> None:
    order, total = shop.search(CATALOG, "", sort="price_asc")
    assert total == 4 and CATALOG[order[0]]["name"] == "Bolsita de lienzo"
    order, _ = shop.search(CATALOG, "velas", sort="price_asc")
    assert [CATALOG[n]["name"] for n in order] == ["Vela de madera", "Vela de vidrio"]


def test_hasta_un_precio() -> None:
    order, total = shop.search(CATALOG, "", max_price=15000)
    assert total == 2
    assert {CATALOG[n]["name"] for n in order} == {"Vela de madera", "Bolsita de lienzo"}


def test_el_openapi_de_la_prueba_suma_tope_de_precio_y_orden() -> None:
    spec = shop.openapi()
    [search] = [m for m in build_manifests(spec, {"shopping": ["buscarProductos"]})]
    schema = search["input_schema"]["properties"]
    assert schema["max_price"]["type"] == "number"
    assert schema["sort"]["enum"] == ["relevance", "price_asc", "price_desc"]
    # La API de Northwind (la demo y los clientes) no cambia.
    assert "max_price" not in str(northwind.openapi()["paths"]["/products"])


# -- la tienda de ejemplo y el carrito ----------------------------------------------------------
def _sandbox(products: list[dict[str, Any]]) -> Any:
    api = northwind.api_module()
    client = service._Sandbox(
        api.create_app(
            service.sample_orders(products, "en", date(2026, 12, 7)),
            catalog=service.mock_products(products, "en"),
            customers=[],
            order_prefix="DEMO",
            currency="USD",
            checkout_base="https://agente.example/demo/x",
        )
    )
    client.products = products
    return client


def test_la_busqueda_muestra_las_variantes_reales_sin_unidades_inventadas(
    store_products: list[dict[str, Any]],
) -> None:
    api = _sandbox(store_products)
    found = api.get("/products", params={"query": "tree runner jet black", "size": "9"}).json()
    [runner] = [p for p in found["products"] if p["name"] == "Women's Tree Runner"]
    assert set(runner["colors"]) == {"Jet Black (Black Sole)", "Navy Night (White Sole)"}
    assert runner["sizes"] == ["7", "8", "9"]
    first = runner["variants"][0]
    assert (first["color"], first["size"], first["available"]) == (
        "Jet Black (Black Sole)",
        "9",
        False,
    )
    assert all("stock" not in v for v in runner["variants"])  # nada de "quedan 10"
    assert runner["image"] == "https://cdn.shopify.com/r.jpg"


def test_el_carrito_lleva_el_color_y_el_talle_elegidos_con_su_precio(
    store_products: list[dict[str, Any]],
) -> None:
    api = _sandbox(store_products)
    runner = api.get("/products", params={"query": "tree runner navy"}).json()["products"][0]
    navy8 = next(
        v for v in runner["variants"] if v.get("color", "").startswith("Navy") and v["size"] == "8"
    )
    cart = api.post("/checkouts", json={"items": [{"sku": navy8["sku"], "quantity": 2}]}).json()
    assert cart["url"].startswith(f"{STORE}/cart/202:2")  # la variante real: azul, talle 8
    assert cart["total"] == 120.0 and cart["items"][0]["size"] == "8"
    coffee = api.get("/products", params={"query": "dark roast 2 bags"}).json()["products"][0]
    two = next(v for v in coffee["variants"] if v["size"] == "Ground / 2 bags")
    cart = api.post("/checkouts", json={"items": [{"sku": two["sku"], "quantity": 1}]}).json()
    assert cart["total"] == 27.98  # el precio de la bolsa de 2, no el de 1
    assert cart["url"].startswith(f"{STORE}/cart/52:1")


def test_el_sin_stock_no_se_puede_comprar(store_products: list[dict[str, Any]]) -> None:
    api = _sandbox(store_products)
    runner = api.get("/products", params={"query": "tree runner"}).json()["products"][0]
    sold_out = next(v for v in runner["variants"] if not v["available"])
    found = api.post("/checkouts", json={"items": [{"sku": sold_out["sku"], "quantity": 1}]})
    assert found.status_code == 409


def test_el_resultado_dice_los_filtros_aplicados(store_products: list[dict[str, Any]]) -> None:
    """ "Dentro de tus $70" necesita respaldo en la herramienta: el control de precios no acepta
    un monto que solo dijo el cliente."""
    api = _sandbox(store_products)
    found = api.get("/products", params={"query": "", "max_price": "70", "sort": "price_asc"})
    data = found.json()
    assert data["filters"] == {"max_price": 70.0, "sort": "price_asc"}
    assert [p["name"] for p in data["products"]] == ["Dark Roast", "Women's Tree Runner"]
    assert "filters" not in api.get("/products", params={"query": "roast"}).json()


def test_muchas_variantes_se_resumen_por_color(monkeypatch: pytest.MonkeyPatch) -> None:
    """Allbirds tiene ~200 variantes por modelo: el resultado lista el stock por color y solo
    las variantes del color pedido, no las 200."""
    colors = [f"Color {n}" for n in range(10)]
    skus = [
        {"color": c, "size": str(s), "price": 100.0, "available": c != "Color 3", "id": f"{i}{s}"}
        for i, c in enumerate(colors)
        for s in range(5, 13)
    ]
    product = {"name": "Runner", "price": 100.0, "currency": "USD", "category": "Shoes",
               "description": "x" * 500, "url": STORE + "/runner", "variants": colors,
               "skus": skus}  # fmt: skip
    api = _sandbox([product])
    [found] = api.get("/products", params={"query": "runner color 7", "size": "9"}).json()[
        "products"
    ]
    assert found["sizes_in_stock_by_color"]["Color 3"] == "out of stock"
    assert found["sizes_in_stock_by_color"]["Color 0"] == "5, 6, 7, 8, 9, 10, 11, 12"
    assert found["variants"][0]["color"] == "Color 7" and found["variants"][0]["size"] == "9"
    assert len(found["variants"]) <= shop.SHOWN_VARIANTS
    assert len(found["description"]) <= shop.MAX_DESCRIPTION


def test_las_preguntas_de_politicas_tienen_su_tipo_de_caso() -> None:
    """Envíos y devoluciones sin un pedido caían en la consulta general, que deriva si los
    documentos no lo dicen: ahora tienen su tipo, con los documentos y sin herramientas."""
    import yaml

    assert "store_questions" in service.CASE_TYPES
    for lang in ("en", "es"):
        texts = service.case_type_texts(lang)
        policies = yaml.safe_load(texts["store_questions"])
        assert policies["herramientas"] == [] and policies["nombre"] == "store_questions"
        shopping = texts["shopping"]
        for word in ("price_asc", "max_price", "armar_carrito", "<historial>"):
            assert word in shopping


def test_el_supervisor_de_la_prueba_ve_la_conversacion(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin la conversación, el supervisor tomaba como inventado un producto o un talle de un
    mensaje anterior y el caso terminaba derivado. Y veía primero las búsquedas viejas."""
    from types import SimpleNamespace

    from app.agent.loop import Agent
    from app.trial import models

    seen: dict[str, Any] = {}

    def fake(self: Any, turn: Any, answer: str, cited: Any = None) -> str:
        seen.update(text=turn.text, calls=list(turn.tool_calls))
        return "ok"

    monkeypatch.setattr(Agent, "_supervise", fake)
    agent = object.__new__(models.TrialAgent)
    agent._reply = "en"
    history = [("customer", "Size 10, please"), ("agent", "The Tree Runner costs $100.")]
    monkeypatch.setattr(models.TrialAgent, "_history", lambda self, t, c: history)
    turn = SimpleNamespace(
        tenant_id=None, case_id=None, text="Ok, I'll take it", tool_calls=["old", "new"],
        decisions=[1, 2],
    )  # fmt: skip
    assert agent._supervise(turn, "Here is your link") == "ok"
    assert "customer: Size 10, please" in seen["text"] and seen["text"].endswith("I'll take it")
    assert seen["calls"] == ["new", "old"]
    assert turn.text == "Ok, I'll take it" and turn.tool_calls == ["old", "new"]  # sin cambios


def test_con_poca_informacion_la_prueba_lo_dice(store_products: list[dict[str, Any]]) -> None:
    from types import SimpleNamespace

    many = [{"name": f"P{n}", "price": 10.0} for n in range(40)]
    full = SimpleNamespace(
        language="es", products=many,
        progress={"quality": {"policies": ["shipping", "returns", "shipping"]}},
    )  # fmt: skip
    text, thin = service.coverage(full)  # type: ignore[arg-type]
    assert not thin
    assert (
        text == "Lo que el asistente leyó de tu sitio: 40 productos y estas políticas: Envíos, "
        "Devoluciones."
    )
    few = SimpleNamespace(language="en", products=many[:5] + [{"name": "X"}], progress={})
    text, thin = service.coverage(few)  # type: ignore[arg-type]
    assert thin and "6 products (1 without a price) and no shipping or returns policy" in text
    assert "doesn't know" in text
    # Y el agente lo ve en la búsqueda: el catálogo de ejemplo tiene 2 (los colores se unen).
    found = _sandbox(store_products).get("/products", params={"query": "roast"}).json()
    assert found["catalog_note"].startswith("Only 2 products were read")


def test_los_pedidos_de_ejemplo_usan_variantes_reales(
    store_products: list[dict[str, Any]],
) -> None:
    orders = service.sample_orders(store_products, "en", date(2026, 12, 7))
    line = orders[0]["items"][0]
    assert line["size"] in {"7", "8", "9", "Ground / 1 bag", "Ground / 2 bags"}
    assert line["unit_price"] == orders[0]["total"]
