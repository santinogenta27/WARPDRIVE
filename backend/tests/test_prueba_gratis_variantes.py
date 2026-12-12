"""Prueba gratis: el catálogo entero de Shopify y las variantes concretas (decisión 115).

Visto con una joyería en Shopify (un prospecto): la prueba leía 150 productos y la tienda tenía
casi 600, así que la cadena que pidió el visitante no estaba; una recomendación de "un anillo de
14K para regalar" derivaba; y "el más barato" se afirmaba sin haber leído todo el catálogo.

Todo con una joyería inventada (Joyería Acme), nunca con datos de la tienda real.
"""

import json
from typing import Any

import httpx
import pytest

from app.agent.grounding import check_grounding, check_sales
from app.demo import northwind
from app.trial import catalog, models, service, shop, sources

SITE = "https://joyeria-acme.example"


@pytest.fixture(autouse=True)
def _fast(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    monkeypatch.setattr(sources, "MIN_INTERVAL", 0.0)
    monkeypatch.setattr(sources, "SHOPIFY_PAGE_INTERVAL", 0.0)
    monkeypatch.delenv(sources.SHOPIFY_MAX_ENV, raising=False)


# -- la joyería inventada --------------------------------------------------------------------------
def _variant(vid: int, options: list[str], price: str, available: bool = True, grams: int = 0):
    found: dict[str, Any] = {
        "id": vid,
        "title": " / ".join(options),
        "price": price,
        "available": available,
        "grams": grams,
    }
    for n, value in enumerate(options, start=1):
        found[f"option{n}"] = value
    return found


def _chain() -> dict[str, Any]:
    """Una cadena con ancho y largo: cada combinación con su precio, su stock y su peso."""
    widths, lengths = ["3 MM", "5 MM", "7 MM"], ["18 INCHES", "22 INCHES", "26 INCHES"]
    variants = []
    vid = 9000
    for w, width in enumerate(widths):
        for n, length in enumerate(lengths):
            vid += 1
            available = not (width == "7 MM" and length == "26 INCHES")
            price = f"{700 + 400 * w + 150 * n}.00"
            variants.append(_variant(vid, [width, length], price, available, 4 + 3 * w + n))
    return {
        "id": 1,
        "title": "10K Solid Yellow Gold Cuban Link Chain – 3–7mm",
        "handle": "cadena-cubana-10k",
        "body_html": "<p>Cadena cubana maciza.</p><p><strong>Material:</strong> 10K yellow gold"
        "</p><p><strong>Weight:</strong> Approximately 4–14 g</p>"
        "<p><strong>Returns:</strong> 30 days</p>",
        "published_at": "2026-01-01T00:00:00-03:00",
        "product_type": "Chain",
        "tags": [],
        "options": [{"name": "Chain Width"}, {"name": "Chain Length"}],
        "variants": variants,
        "images": [{"src": "https://cdn.shopify.com/s/files/cadena.jpg"}],
    }


def _rope_both() -> dict[str, Any]:
    """Una cadena con 10K y 14K en el mismo producto (las otras opciones iguales)."""
    variants = []
    vid = 9500
    for length in ("20 in", "24 in"):
        for karat, base in (("10K", 1000), ("14K", 1600)):
            vid += 1
            extra = 200 if length == "24 in" else 0
            variants.append(_variant(vid, [length, "2.5 mm", karat], f"{base + extra}.00"))
    return {
        "id": 2,
        "title": "10K & 14K Yellow Gold Hollow Rope Chain",
        "handle": "rope-10k-14k",
        "body_html": "<p>Rope chain.</p>",
        "published_at": "2026-01-01",
        "product_type": "Chain",
        "tags": [],
        "options": [{"name": "Chain Length"}, {"name": "Chain Width"}, {"name": "Gold Purity"}],
        "variants": variants,
        "images": [],
    }


def _simple(n: int, title: str, price: str, kind: str, body: str = "") -> dict[str, Any]:
    return {
        "id": 100 + n,
        "title": title,
        "handle": f"producto-{n}",
        "body_html": body or f"<p>{title}.</p>",
        "published_at": "2026-01-01",
        "product_type": kind,
        "tags": [],
        "options": [{"name": "Title"}],
        "variants": [_variant(5000 + n, ["Default Title"], price, grams=2)],
        "images": [],
    }


def _jewelry() -> list[dict[str, Any]]:
    return [
        _chain(),
        _rope_both(),
        _simple(1, "14K Yellow Gold Figa Hand Pendant – 0.98g", "231.53", "Pendant",
                "<p><strong>Weight:</strong> Approximately 0.98 g</p>"),
        _simple(2, "14K Yellow Gold Tension Ring", "945.00", "Ring"),
        _simple(3, "14K Gold Initial Ring", "472.50", "Ring"),
        _simple(4, "10K Gold Signet Ring", "300.00", "Ring"),
        _simple(5, "14K Natural Diamond Heart Earrings – 0.26ct", "287.60", "Earrings"),
        _simple(6, "10K Diamond-Cut Curb Bracelet", "178.50", "Bracelet",
                "<p>Diamond-cut links, no stones.</p>"),
    ]  # fmt: skip


def _shopify(products: list[dict[str, Any]], seen: list[str], blocked_page: int = 0):
    def handler(request: httpx.Request) -> httpx.Response:
        path = request.url.path
        full = path + (f"?{request.url.query.decode()}" if request.url.query else "")
        seen.append(full)
        if path == "/":
            return httpx.Response(
                200, text='<link href="https://cdn.shopify.com/x.css"><p>Joyas</p>',
                headers={"content-type": "text/html"},
            )  # fmt: skip
        if path == "/meta.json":
            return httpx.Response(200, json={"name": "Joyería Acme", "currency": "USD"})
        if path == "/products.json":
            page = int(request.url.params.get("page", "1"))
            if page == blocked_page:
                return httpx.Response(429, headers={"retry-after": "0"}, json={})
            return httpx.Response(
                200, json={"products": products[(page - 1) * 250 : page * 250]}
            )  # fmt: skip
        return httpx.Response(404, text="no", headers={"content-type": "text/html"})

    return httpx.Client(transport=httpx.MockTransport(handler))


def _many(count: int) -> list[dict[str, Any]]:
    return [_simple(1000 + n, f"Dije Acme {n}", f"{20 + n}.00", "Pendant") for n in range(count)]


def _items() -> list[dict[str, Any]]:
    found = sources.Catalog(currency="USD")
    raw = [sources._shopify_product(item, SITE, found) for item in _jewelry()]
    return [p.as_dict() for p in catalog.select([p for p in raw if p], 2000)]


# -- 1. el catálogo entero de Shopify ---------------------------------------------------------
def test_shopify_lee_todas_las_paginas_hasta_el_tope_y_marca_el_catalogo_completo() -> None:
    seen: list[str] = []
    found = sources.read_catalog(
        _shopify(_many(600), seen), SITE + "/", shopify_limit=sources.shopify_max_products()
    )
    assert sources.shopify_max_products() == 2000
    assert len(found.products) == 600
    assert [s for s in seen if s.startswith("/products.json")] == [
        f"/products.json?limit=250&page={n}" for n in (1, 2, 3)
    ]
    assert found.complete is True


def test_con_el_tope_alcanzado_el_catalogo_no_esta_completo(
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    monkeypatch.setenv(sources.SHOPIFY_MAX_ENV, "300")  # configurable
    assert sources.shopify_max_products() == 300
    seen: list[str] = []
    found = sources.read_catalog(
        _shopify(_many(600), seen), SITE + "/", shopify_limit=sources.shopify_max_products()
    )
    assert len(found.products) == 300
    assert found.complete is False
    assert "/products.json?limit=250&page=3" not in seen


def test_un_429_corta_la_lectura_sin_insistir_y_el_catalogo_queda_incompleto() -> None:
    """Despacio y sin evadir bloqueos: ante un 429, una espera corta y un solo reintento."""
    seen: list[str] = []
    found = sources.read_catalog(
        _shopify(_many(600), seen, blocked_page=2), SITE + "/", shopify_limit=2000
    )
    assert len(found.products) == 250
    assert found.complete is False
    assert seen.count("/products.json?limit=250&page=2") == 2  # el pedido y un reintento
    assert "/products.json?limit=250&page=3" not in seen


def test_las_paginas_de_shopify_van_despacio(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setattr(sources, "SHOPIFY_PAGE_INTERVAL", 1.0)
    pauses: list[float] = []
    monkeypatch.setattr(sources.time, "sleep", pauses.append)
    sources.read_catalog(_shopify(_many(600), []), SITE + "/", shopify_limit=2000)
    assert pauses.count(1.0) == 2  # antes de la página 2 y de la 3


def test_el_armado_usa_el_tope_de_shopify_y_el_resto_de_las_fuentes_sigue_en_150() -> None:
    assert sources.MAX_PRODUCTS == service.MAX_PRODUCTS == 150
    found = sources.read_catalog(_shopify(_many(200), []), SITE + "/")  # sin tope de Shopify
    assert len(found.products) == 150 and found.complete is False


def test_cada_variante_trae_sus_opciones_su_precio_su_stock_su_id_y_su_peso() -> None:
    chain = next(p for p in _items() if p["name"].startswith("10K Solid"))
    assert chain["option_names"] == ["Chain Width", "Chain Length"]
    sku = next(s for s in chain["skus"] if s["size"] == "5 MM / 22 INCHES")
    assert sku == {
        "color": "", "size": "5 MM / 22 INCHES", "price": 1250.0, "available": True,
        "id": "9005", "grams": 8,
    }  # fmt: skip
    assert chain["specs"]["Weight"] == "Approximately 4–14 g"


def test_en_un_catalogo_de_mas_de_999_productos_los_skus_de_ejemplo_siguen_andando() -> None:
    products = [
        {"name": f"Dije {n}", "price": 10.0, "currency": "USD",
         "skus": [{"color": "", "size": "Small", "price": 10.0, "available": True, "id": str(n)}]}
        for n in range(1200)
    ]  # fmt: skip
    index, item = shop.find_sku(products, "DEMO-P1100-STA-S1")
    assert index == 1099 and item is not None and item["id"] == "1099"
    assert service._DEMO_SKU.match("DEMO-P1100-STA-S1")


# -- 2. una variante concreta ------------------------------------------------------------------
def test_medidas_de_un_texto() -> None:
    assert shop.measures('10K, 5 mm y 22"') == {"karat": {10.0}, "mm": {5.0}, "in": {22.0}}
    assert shop.measures("14 kt 22 pulgadas 5MM") == {"karat": {14.0}, "in": {22.0}, "mm": {5.0}}
    assert shop.measures("5 MM / 22 INCHES") == {"mm": {5.0}, "in": {22.0}}
    assert shop.measures("Cuban Link Chain – 3–11mm") == {}  # un rango no es una medida
    assert shop.measures("0.26ct diamonds") == {}  # quilates de diamante, no de oro


def _sandbox(products: list[dict[str, Any]], complete: bool = True) -> service._Sandbox:
    api = northwind.api_module()
    client = service._Sandbox(
        api.create_app([], catalog=service.mock_products(products), currency="USD")
    )
    client.trial_products = len(products)
    client.products = products
    client.complete = complete
    return client


def _search(products: list[dict[str, Any]], **params: Any) -> dict[str, Any]:
    response = _sandbox(products, params.pop("complete", True)).get("/products", params=params)
    assert response.status_code == 200
    return response.json()


def test_la_variante_pedida_existe_con_precio_stock_y_link_a_esa_variante() -> None:
    found = _search(_items(), query="10K solid cuban chain 5mm 22in")
    first = found["products"][0]
    assert first["name"].startswith("10K Solid Yellow Gold Cuban")
    (variant,) = first["requested_variant"]
    assert variant["options"] == "5 MM / 22 INCHES"
    assert variant["price"] == 1250.0 and variant["available"] is True
    assert variant["url"] == f"{SITE}/products/cadena-cubana-10k?variant=9005"
    assert variant["weight_grams"] == 8
    assert variant["sku"].startswith("DEMO-P")  # para armar el carrito
    # Las opciones de a una, no las 9 combinaciones.
    assert first["options"] == {
        "Chain Width": ["3 MM", "5 MM", "7 MM"],
        "Chain Length": ["18 INCHES", "22 INCHES", "26 INCHES"],
    }
    assert "Returns" not in first["specs"]  # la política está en los documentos


def test_las_medidas_tambien_sirven_en_size_y_escritas_en_castellano() -> None:
    found = _search(_items(), query="cuban chain 10K", size='5 mm 22"')
    assert found["products"][0]["requested_variant"][0]["options"] == "5 MM / 22 INCHES"
    found = _search(_items(), query="cadena cuban 10 quilates 5 milímetros 22 pulgadas")
    assert found["products"][0]["requested_variant"][0]["price"] == 1250.0


def test_si_la_combinacion_no_existe_lo_dice_y_ofrece_las_mas_cercanas() -> None:
    found = _search(_items(), query="10K cuban chain 5mm 30in")
    first = found["products"][0]
    assert first["requested_variant_exists"] is False
    closest = first["closest_variants"]
    assert len(closest) == 3
    assert closest[0]["options"] == "5 MM / 26 INCHES"  # el mismo ancho, el largo más cercano
    assert all("?variant=" in v["url"] for v in closest)


def test_dos_quilates_se_comparan_en_la_misma_variante() -> None:
    found = _search(_items(), query="rope chain 10K 14K")
    rope = next(p for p in found["products"] if "Rope" in p["name"])
    ten, fourteen = rope["same_variant_comparison"]
    assert (ten["options"], ten["price"]) == ("20 in / 2.5 mm / 10K", 1000.0)
    assert (fourteen["options"], fourteen["price"]) == ("20 in / 2.5 mm / 14K", 1600.0)
    assert rope["same_variant_price_difference"] == 600.0  # la cuenta, de la herramienta


def test_el_peso_de_la_ficha_llega_al_agente() -> None:
    found = _search(_items(), query="14K figa pendant")
    figa = found["products"][0]
    assert figa["name"].startswith("14K Yellow Gold Figa")
    assert figa["specs"]["Weight"] == "Approximately 0.98 g"


# -- 3. recomendaciones ------------------------------------------------------------------------
def test_un_anillo_de_14k_trae_los_de_14k_primero_y_el_de_10k_al_final() -> None:
    found = _search(_items(), query="14K ring")
    names = [p["name"] for p in found["products"]]
    rings = [n for n in names if "Ring" in n]
    assert rings[:2] == ["14K Yellow Gold Tension Ring", "14K Gold Initial Ring"] or rings[:2] == [
        "14K Gold Initial Ring", "14K Yellow Gold Tension Ring",
    ]  # fmt: skip
    assert names.index("10K Gold Signet Ring") > names.index("14K Gold Initial Ring")
    assert all(p.get("url") for p in found["products"])  # cada opción con su link


def test_un_resultado_largo_entra_en_el_turno() -> None:
    """Ocho productos con muchas variantes: corto, para Groq y para el supervisor."""
    chains = []
    for n in range(10):
        chain = _chain()
        chain.update(id=10 + n, title=f"14K Cuban Chain Model {n}", handle=f"cubana-{n}")
        chains.append(chain)
    found = sources.Catalog(currency="USD")
    items = [sources._shopify_product(c, SITE, found).as_dict() for c in chains]  # type: ignore[union-attr]
    result = _search(items, query="cuban chain")
    assert len(result["products"]) == 8
    assert len(json.dumps(result)) < 12000


# -- 4. "el más barato" ------------------------------------------------------------------------
def test_diamond_cut_no_es_un_diamante() -> None:
    found = _search(_items(), query="diamond", sort="price_asc")
    names = [p["name"] for p in found["products"]]
    assert names[0].startswith("14K Natural Diamond Heart Earrings")
    assert not any("Diamond-Cut" in n for n in names)


def test_con_el_catalogo_completo_el_orden_cubre_toda_la_tienda() -> None:
    found = _search(_items(), query="diamond", sort="price_asc", complete=True)
    assert found["catalog_complete"] is True
    assert "whole catalog" in found["order_note"]


def test_sin_el_catalogo_completo_dice_entre_los_que_tengo_cargados() -> None:
    found = _search(_items(), query="diamond", sort="price_asc", complete=False)
    assert found["catalog_complete"] is False
    assert "among the products I have loaded" in found["order_note"]


@pytest.mark.parametrize(
    ("text", "language", "expected"),
    [
        (
            "El más barato con diamantes son los aros a $287.60.",
            "es",
            "El más barato (entre los que tengo cargados) con diamantes son los aros a $287.60.",
        ),
        (
            "El anillo más económico es el Initial Ring.",
            "es",
            "El anillo más económico (entre los que tengo cargados) es el Initial Ring.",
        ),
        (
            "The cheapest one is the Heart Earrings.",
            "en",
            "The cheapest (among the ones I have loaded) one is the Heart Earrings.",
        ),
        # Con "que" y lo que hay en la tienda también es un superlativo (decisión 116; antes se
        # tomaba como una comparación y no se aclaraba).
        (
            "El más económico que tenemos es el Initial Ring.",
            "es",
            "El más económico (entre los que tengo cargados) que tenemos es el Initial Ring.",
        ),
        (
            "La cadena más barata que hay es la Rope Chain.",
            "es",
            "La cadena más barata (entre los que tengo cargados) que hay es la Rope Chain.",
        ),
        (
            "Lo más accesible que manejamos son los aros.",
            "es",
            "Lo más accesible (entre los que tengo cargados) que manejamos son los aros.",
        ),
        # Ya lo dice, o compara (no es un superlativo): sin cambios.
        ("Entre los que tengo cargados, el más barato es X.", "es", None),
        ("La de 14K es más cara que la de 10K.", "es", None),
        ("El oro es más caro que la plata.", "es", None),
        ("Elegí la más barata que el resto: la de plata.", "es", None),
        ("La cadena sale USD 1,071.", "es", None),
    ],
)
def test_el_mas_barato_sin_el_catalogo_completo_se_aclara_en_codigo(
    text: str, language: str, expected: str | None
) -> None:
    assert models.qualify_superlative(text, language) == (expected or text)


# -- el control de precios con montos en dólares en castellano -----------------------------------
def test_un_precio_en_dolares_con_punto_decimal_en_castellano_tiene_respaldo() -> None:
    """ "$287.60" en una respuesta en castellano no son 287 y 60 (derivaba el turno)."""
    evidence = ['{"products": [{"name": "Heart Earrings", "price": 287.6}]}']
    message = "Los aros salen $287.60 y la cadena USD 1,071."
    evidence[0] = evidence[0].replace("}]}", '}, {"price": 1071.0}]}')
    assert check_sales(message, evidence, {}, "es").ok
    assert check_grounding(message, [], True, {}, evidence, True, language="es").ok
    # Un monto que no está sigue sin respaldo, se lea como se lea.
    assert not check_sales("Los aros salen $287.70.", evidence, {}, "es").ok
    assert not check_sales("Salen $35.000.", evidence, {}, "es").ok
    # "1.653,75", como lo escribe el castellano, es 1653.75.
    assert check_sales("La de 14K sale $1.653,75.", ['{"price": 1653.75}'], {}, "es").ok
    assert not check_sales("La de 14K sale $1.653,70.", ['{"price": 1653.75}'], {}, "es").ok


@pytest.mark.parametrize("language", ["es", "en"])
def test_las_instrucciones_de_la_prueba_son_yaml_valido(language: str) -> None:
    """Un ": " de más en una condición rompía el armado entero (lo vimos al escribir esta)."""
    from app.companies import review

    for kind, text in service.case_type_texts(language).items():
        assert review.parse_instructions(text).get("nombre"), kind


def test_con_el_catalogo_entero_no_encontrar_no_es_todavia_no_lo_cargue() -> None:
    """Con el catálogo de Shopify entero, el segundo plano solo lee páginas: "diamantes" en una
    tienda en inglés no es "el catálogo se sigue cargando", es buscar en el idioma del catálogo."""
    client = _sandbox(_items(), complete=True)
    client.loading = True
    found = client.get("/products", params={"query": "diamantes", "sort": "price_asc"}).json()
    assert "catalog_loading" not in found
    assert "catalog's language" in found["note"]
    client.complete = False  # con el catálogo a medio leer, sí
    found = client.get("/products", params={"query": "diamantes"}).json()
    assert found["catalog_loading"] is True
