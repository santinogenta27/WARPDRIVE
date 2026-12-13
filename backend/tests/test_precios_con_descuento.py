"""Decisión 117 — el precio que el cliente paga, con los descuentos de la tienda.

Una tienda Shopify con "30% OFF" automático: `/products.json` y `/products/{handle}.js` dan el
precio de lista (2142) y la página del producto muestra el que se paga (1499.40), en su JSON-LD.
Desde el PR #97 la prueba leía solo `/products.json` y el agente daba el de lista sin aviso.

- Prueba gratis: se compara con la página del producto. Si la tienda muestra otro precio, el
  agente da el de la página (con el de lista como "antes") o, si no lo pudo leer, el de lista con
  "verificá el precio final en la web, puede tener descuento", agregado en código.
- Clientes pagos (Admin API): los descuentos automáticos de Shopify se leen y se aplican al
  precio; si no se pueden calcular (mínimo de compra, solo algunos clientes, apps), se avisa.

Todo con tiendas inventadas: nunca datos de una tienda real.
"""

import json
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import httpx
import pytest
from shopify_admin import FakeShopify, product, variant

from app.connectors import shopify
from app.tools.runtime import ToolRuntime
from app.trial import catalog, models, prices, service, shop, sources

SITE = "https://joyeria-acme.example"
CHAIN_URL = f"{SITE}/products/cadena-cubana-10k"
FIGA_URL = f"{SITE}/products/dije-figa"


def _variant(vid: int, options: list[str], price: str) -> dict[str, Any]:
    found: dict[str, Any] = {"id": vid, "title": " / ".join(options), "price": price,
                             "available": True}  # fmt: skip
    for n, value in enumerate(options, start=1):
        found[f"option{n}"] = value
    return found


def _chain_json() -> dict[str, Any]:
    return {
        "id": 1,
        "title": "10K Solid Yellow Gold Cuban Link Chain",
        "handle": "cadena-cubana-10k",
        "body_html": "<p>Cadena cubana maciza.</p>",
        "published_at": "2026-01-01",
        "product_type": "Chain",
        "tags": [],
        "options": [{"name": "Chain Width"}],
        "variants": [_variant(11, ["5 MM"], "2142.00"), _variant(12, ["7 MM"], "2500.00")],
        "images": [],
    }


def _figa_json() -> dict[str, Any]:
    return {
        "id": 2,
        "title": "14K Yellow Gold Figa Hand Pendant",
        "handle": "dije-figa",
        "body_html": "<p>Dije.</p>",
        "published_at": "2026-01-01",
        "product_type": "Pendant",
        "tags": [],
        "options": [{"name": "Title"}],
        "variants": [_variant(21, ["Default Title"], "231.53")],
        "images": [],
    }


def _items(*raw: dict[str, Any]) -> list[dict[str, Any]]:
    found = sources.Catalog(currency="USD")
    products = [sources._shopify_product(item, SITE, found) for item in raw]
    return [p.as_dict() for p in products if p is not None]


def _ld(data: Any) -> str:
    return f'<script type="application/ld+json">{json.dumps(data)}</script>'


# Como la publica Shopify: el grupo con cada variante y su oferta (`?variant=`), y al pie un
# producto relacionado que no es este.
CHAIN_PAGE = (
    "<html><body><h1>Cadena</h1>"
    + _ld(
        {
            "@type": "ProductGroup",
            "url": "/products/cadena-cubana-10k",
            "hasVariant": [
                {
                    "@type": "Product",
                    "offers": {
                        "@type": "Offer",
                        "price": 1499.40,
                        "priceCurrency": "USD",
                        "url": f"{CHAIN_URL}?variant=11",
                    },
                },
                {
                    "@type": "Product",
                    "offers": {
                        "@type": "Offer",
                        "price": 1750.00,
                        "priceCurrency": "USD",
                        "url": f"{CHAIN_URL}?variant=12",
                    },
                },
            ],
        }
    )
    + _ld(
        {
            "@type": "Product",
            "url": f"{SITE}/products/otra-cadena",
            "offers": {"@type": "Offer", "price": 10.0, "priceCurrency": "USD"},
        }
    )
    + "</body></html>"
)
FIGA_PAGE = _ld(
    {
        "@type": "Product",
        "url": FIGA_URL,
        "offers": {"@type": "Offer", "price": "162.08", "priceCurrency": "USD"},
    }
)


# -- 1. el precio de la página ------------------------------------------------------------------
def test_lee_el_precio_de_cada_variante_en_la_pagina_y_no_el_de_un_relacionado() -> None:
    page = catalog.page_prices(CHAIN_PAGE, CHAIN_URL)
    assert page.prices == {"11": 1499.40, "12": 1750.00}
    assert page.currency == "USD"
    assert catalog.page_prices(FIGA_PAGE, FIGA_URL).prices == {"": 162.08}
    assert catalog.page_prices("<p>sin datos</p>", FIGA_URL).prices == {}


def test_con_el_precio_de_la_pagina_el_de_lista_queda_como_antes() -> None:
    chain, figa = _items(_chain_json(), _figa_json())
    fixed = catalog.reprice(chain, catalog.page_prices(CHAIN_PAGE, CHAIN_URL))
    assert fixed["price"] == 1499.40 and fixed["compare_at"] == 2142.00
    assert fixed["price_max"] == 1750.00
    assert fixed["price_check"] == catalog.PAGE_PRICE
    sku = next(s for s in fixed["skus"] if s["id"] == "11")
    assert sku["price"] == 1499.40 and sku["list_price"] == 2142.00
    one = catalog.reprice(figa, catalog.page_prices(FIGA_PAGE, FIGA_URL))
    assert (one["price"], one["compare_at"]) == (162.08, 231.53)


def test_si_la_pagina_muestra_el_mismo_precio_no_cambia_nada() -> None:
    [figa] = _items(_figa_json())
    same = FIGA_PAGE.replace("162.08", "231.53")
    fixed = catalog.reprice(figa, catalog.page_prices(same, FIGA_URL))
    assert fixed["price"] == 231.53 and fixed.get("compare_at") is None
    assert fixed["price_check"] == catalog.PAGE_PRICE


def test_una_pagina_en_otra_moneda_no_cambia_el_precio() -> None:
    [figa] = _items(_figa_json())
    other = FIGA_PAGE.replace('"USD"', '"EUR"')
    fixed = catalog.reprice(figa, catalog.page_prices(other, FIGA_URL))
    assert fixed["price"] == 231.53 and fixed["price_check"] == catalog.LIST_PRICE


# -- 2. al armar la prueba: ¿la tienda muestra otros precios? ----------------------------------
def test_si_una_pagina_muestra_otro_precio_los_demas_quedan_como_precio_de_lista() -> None:
    items = _items(_chain_json(), _figa_json())
    fixed, differs = sources.check_page_prices(items, [(CHAIN_URL, CHAIN_PAGE)])
    assert differs is True
    chain, figa = fixed
    assert chain["price"] == 1499.40 and chain["price_check"] == catalog.PAGE_PRICE
    assert figa["price"] == 231.53 and figa["price_check"] == catalog.LIST_PRICE


def test_si_las_paginas_coinciden_no_se_marca_nada() -> None:
    items = _items(_figa_json(), _chain_json())
    same = FIGA_PAGE.replace("162.08", "231.53")
    fixed, differs = sources.check_page_prices(items, [(FIGA_URL, same)])
    assert differs is False
    assert all(p.get("price_check") != catalog.LIST_PRICE for p in fixed)


def test_sin_paginas_de_esos_productos_no_se_sabe() -> None:
    items = _items(_figa_json())
    assert sources.check_page_prices(items, [(f"{SITE}/pages/about", "<p>hola</p>")]) == (
        items,
        None,
    )


def test_el_armado_lee_unas_paginas_de_muestra_si_no_hay(monkeypatch: pytest.MonkeyPatch) -> None:
    """Sin páginas de producto leídas, se leen dos de muestra, despacio."""
    monkeypatch.setenv("ALLOW_PRIVATE_SYSTEM_URLS", "1")
    monkeypatch.setattr(sources, "MIN_INTERVAL", 0.0)
    seen: list[str] = []

    def handler(request: httpx.Request) -> httpx.Response:
        seen.append(request.url.path)
        page = {"/products/cadena-cubana-10k": CHAIN_PAGE, "/products/dije-figa": FIGA_PAGE}
        return httpx.Response(
            200, text=page.get(request.url.path, ""), headers={"content-type": "text/html"}
        )

    client = httpx.Client(transport=httpx.MockTransport(handler))
    items = _items(_chain_json(), _figa_json())
    pages = sources.sample_product_pages(client, items, read=set())
    assert [url for url, _ in pages] == [CHAIN_URL, FIGA_URL]
    assert len(seen) == sources.PRICE_SAMPLE == 2


# -- 3. en la conversación: se verifica el precio de lo que dice la respuesta -------------------
NOW = datetime(2026, 12, 13, 12, 0, tzinfo=UTC)


def _listed() -> list[dict[str, Any]]:
    """La cadena, el dije y seis productos más, todos a precio de lista sin verificar."""
    items = _items(_chain_json(), _figa_json())
    for n in range(6):
        other = {**_figa_json(), "id": 100 + n, "title": f"Anillo {n}", "handle": f"anillo-{n}"}
        other["variants"] = [_variant(200 + n, ["Default Title"], f"{300 + n}.00")]
        items += _items(other)
    for item in items:
        item["price_check"] = catalog.LIST_PRICE
    return items


class _Store:
    """La tienda: cuenta las páginas que se le piden y responde cada una como se le diga."""

    def __init__(self, **answers: prices.PageRead) -> None:
        self.answers = answers
        self.read: list[str] = []

    def __call__(self, url: str) -> prices.PageRead:
        self.read.append(url)
        page = {CHAIN_URL: CHAIN_PAGE, FIGA_URL: FIGA_PAGE}.get(url, "<p>sin datos</p>")
        answer = self.answers.get(url.rsplit("/", 1)[-1].replace("-", "_"), prices.PageRead(page))
        if answer.status == 429:  # la otra página, en paralelo, ya salió
            time.sleep(0.05)
        return answer


def test_solo_se_leen_las_paginas_de_los_productos_que_da_la_respuesta() -> None:
    """La búsqueda trajo 8; la respuesta da el precio de uno: solo esa página se pide."""
    items, store, book = _listed(), _Store(), prices.PriceBook()
    message, _ = prices.confirm("La cadena sale USD 2,142.", items, book, store, NOW, "es")
    assert store.read == [CHAIN_URL]
    assert message == "La cadena sale USD 1,499.40 (antes 2,142)."
    assert items[0]["price_check"] == catalog.PAGE_PRICE
    # Sin precios en la respuesta no se pide nada.
    assert prices.confirm("¿Qué largo buscás?", items, book, store, NOW, "es")[0].endswith("?")
    assert store.read == [CHAIN_URL]


def test_la_respuesta_en_ingles_y_con_coma_decimal_se_corrige_igual() -> None:
    items, book = _listed(), prices.PriceBook()
    said = prices.confirm("The Figa is $231.53.", items, book, _Store(), NOW, "en")[0]
    assert said == "The Figa is $162.08 (was 231.53)."
    items = _listed()
    said = prices.confirm("El dije sale USD 231,53.", items, book, _Store(), NOW, "es")[0]
    assert said == "El dije sale USD 162,08 (antes 231,53)."


def test_el_precio_verificado_vale_12_horas() -> None:
    book, store = prices.PriceBook(), _Store()
    prices.confirm("USD 2,142", _listed(), book, store, NOW, "es")
    again = _listed()
    said, _ = prices.confirm("USD 2,142", again, book, store, NOW + timedelta(hours=11), "es")
    assert store.read == [CHAIN_URL]  # del guardado, sin pedirla
    assert said.startswith("USD 1,499.40") and again[0]["price"] == 1499.40
    prices.confirm("USD 2,142", _listed(), book, store, NOW + timedelta(hours=13), "es")
    assert store.read == [CHAIN_URL, CHAIN_URL]  # vencido: se lee de nuevo


def test_una_pagina_sin_precio_tambien_cuenta_como_leida() -> None:
    """Se leyó y no publica el precio: queda de lista con el aviso y no se vuelve a pedir."""
    book, store = prices.PriceBook(), _Store(dije_figa=prices.PageRead("<p>sin precio</p>"))
    said, _ = prices.confirm("Sale USD 231.53.", _listed(), book, store, NOW, "es")
    assert said == f"Sale USD 231.53. {models.CAVEAT['es']}"
    prices.confirm("Sale USD 231.53.", _listed(), book, store, NOW + timedelta(hours=1), "es")
    assert store.read == [FIGA_URL]


def test_la_busqueda_usa_lo_guardado_y_no_pide_paginas() -> None:
    """La búsqueda no le pide nada a la tienda: aplica el precio guardado (si está vigente)."""
    items = _listed()
    book = prices.PriceBook()
    book.entries[CHAIN_URL] = prices.entry(catalog.page_prices(CHAIN_PAGE, CHAIN_URL), NOW)
    sandbox = service.offline_sandbox(items, book)

    def no_reads(url: str) -> prices.PageRead:
        raise AssertionError("la búsqueda no lee páginas")

    sandbox.page_reader = no_reads
    sandbox.clock = lambda: NOW + timedelta(hours=1)
    found = sandbox.get("/products", params={"query": "cadena"}).json()["products"]
    assert found[0]["price"] == 1499.40 and "price_note" not in found[0]
    found = sandbox.get("/products", params={"query": "figa"}).json()["products"]
    assert found[0]["price"] == 231.53 and "discount" in found[0]["price_note"]
    sandbox.clock = lambda: NOW + timedelta(hours=13)  # vencido: vuelve al de lista, con aviso
    found = sandbox.get("/products", params={"query": "cadena"}).json()["products"]
    assert found[0]["price"] == 2142.0 and "price_note" in found[0]


@pytest.mark.parametrize(
    ("retry_after", "paused"),
    [(None, timedelta(minutes=15)), (60.0, timedelta(minutes=15)), (3600.0, timedelta(hours=1))],
)
def test_un_429_frena_los_pedidos_a_la_tienda(retry_after: float | None, paused: timedelta) -> None:
    """15 minutos sin pedirle páginas, o lo que diga Retry-After si es más; mientras tanto, el
    precio de lista con el aviso."""
    book = prices.PriceBook()
    limited = prices.PageRead(None, 429, retry_after)
    store = _Store(cadena_cubana_10k=limited)
    said, _ = prices.confirm("USD 2,142", _listed(), book, store, NOW, "es")
    assert said == f"USD 2,142 {models.CAVEAT['es']}"
    assert book.blocked_until == NOW + paused
    store.answers.clear()
    almost = NOW + paused - timedelta(seconds=1)
    said, _ = prices.confirm("USD 231.53", _listed(), book, store, almost, "es")
    assert store.read == [CHAIN_URL]  # el dije no se pidió
    assert said.endswith(models.CAVEAT["es"])
    prices.confirm("USD 231.53", _listed(), book, store, NOW + paused, "es")
    assert store.read == [CHAIN_URL, FIGA_URL]


def test_lo_verificado_y_la_pausa_quedan_guardados_en_la_prueba(conn: Any) -> None:
    """En la fila de la prueba: si el servidor se reinicia, no se vuelve a pedir ni a insistir."""
    trial_id = conn.execute(
        "insert into trials (site_url, domain, email, token_hash) values"
        " (%s, 'joyeria-acme.example', 'duena@joyeria-acme.example', %s) returning id",
        (SITE, uuid.uuid4().hex),
    ).fetchone()[0]
    book = prices.PriceBook()
    store = _Store(dije_figa=prices.PageRead(None, 429, None))
    _, changed = prices.confirm("USD 2,142 y USD 231.53", _listed(), book, store, NOW, "es")
    service.save_page_prices(conn, trial_id, changed)
    loaded = service.load_page_prices(conn, trial_id)
    assert loaded.fresh(CHAIN_URL, NOW + timedelta(hours=11)) is not None
    assert loaded.fresh(CHAIN_URL, NOW + timedelta(hours=13)) is None
    assert loaded.blocked_until == NOW + timedelta(minutes=15)


def test_la_herramienta_avisa_el_precio_de_lista_y_da_el_antes() -> None:
    chain, figa = _items(_chain_json(), _figa_json())
    figa["price_check"] = catalog.LIST_PRICE
    chain = catalog.reprice(chain, catalog.page_prices(CHAIN_PAGE, CHAIN_URL))
    view = {"code": "P001", "in_stock": True, "variants": []}
    listed = shop.present(view, figa)
    assert "price_note" in listed and "discount" in listed["price_note"]
    shown = shop.present(view, chain)
    assert shown["price"] == 1499.40 and shown["on_sale_was"] == 2142.00
    assert "price_note" not in shown


# -- 4. nunca un precio de lista sin aviso: en código ---------------------------------------------
@pytest.mark.parametrize(
    ("message", "language", "warned"),
    [
        ("El dije Figa sale USD 231.53.", "es", True),
        ("The Figa pendant is $231.53.", "en", True),
        ("El dije sale USD 231,53.", "es", True),
        # Ya lo aclara, o no da ese precio: sin cambios.
        (
            "Sale USD 231.53. Verificá el precio final en la web: puede tener descuento.",
            "es",
            False,
        ),
        ("La cadena sale USD 1,499.40 (antes USD 2,142).", "es", False),
        ("¿Querés ver otros dijes?", "es", False),
    ],
)
def test_un_precio_de_lista_sin_verificar_lleva_el_aviso(
    message: str, language: str, warned: bool
) -> None:
    chain, figa = _items(_chain_json(), _figa_json())
    figa["price_check"] = catalog.LIST_PRICE
    chain = catalog.reprice(chain, catalog.page_prices(CHAIN_PAGE, CHAIN_URL))
    result = models.price_caveat(message, [chain, figa], language)
    if warned:
        assert result.startswith(message) and result != message
        assert models.CAVEAT[language] in result
    else:
        assert result == message


def test_el_aviso_lo_pone_el_codigo_y_no_el_prompt() -> None:
    """Ni la herramienta ni el catálogo indexado le piden al modelo el aviso: si lo escribiera,
    quedaría aunque después se verifique el precio. Tampoco puede calcular un descuento."""
    [figa] = _items(_figa_json())
    figa["price_check"] = catalog.LIST_PRICE
    line = service.product_line(figa, "es").lower()
    assert "verific" not in line and "descuento" not in line
    note = shop.PRICE_NOTE.lower()
    assert "verify the final price" not in note and "add" not in note.split()
    assert "never calculate" in note


# -- 4b. el aviso solo si ese precio no se pudo verificar; el precio exacto de la página ---------
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        # El modelo puso el aviso y la página se pudo leer: se saca.
        (
            "La cadena sale USD 2,142. Verificá el precio final en la web: puede tener descuento.",
            "La cadena sale USD 1,499.40 (antes 2,142).",
        ),
        (
            "La cadena sale USD 2,142. Te sugiero verificar el precio final en la web, ya que "
            "puede tener descuento. ¿Te la reservo?",
            "La cadena sale USD 1,499.40 (antes 2,142). ¿Te la reservo?",
        ),
        # Calculado por el modelo con el porcentaje: el exacto de la página, sin aviso.
        ("El dije sale USD 162.07 (antes 231.53).", "El dije sale USD 162.08 (antes 231.53)."),
        ("The Figa is $162.07.", "The Figa is $162.08."),
    ],
)
def test_con_los_precios_verificados_no_va_el_aviso(message: str, expected: str) -> None:
    language = "en" if message.startswith("The") else "es"
    said, _ = prices.confirm(message, _listed(), prices.PriceBook(), _Store(), NOW, language)
    assert said == expected


def test_un_precio_calculado_que_no_se_pudo_verificar_lleva_el_aviso() -> None:
    store = _Store(dije_figa=prices.PageRead(None, 429, None))
    said, _ = prices.confirm("El dije sale USD 162.07.", _listed(), prices.PriceBook(), store,
                             NOW, "es")  # fmt: skip
    assert said == f"El dije sale USD 162.07. {models.CAVEAT['es']}"


def test_el_aviso_va_solo_si_algun_precio_de_la_respuesta_no_se_verifico() -> None:
    """Dos productos: la cadena se verificó y el dije no (429). El aviso va, una sola vez."""
    store = _Store(dije_figa=prices.PageRead(None, 429, None))
    said, _ = prices.confirm(
        "Cadena: USD 2,142. Dije: USD 231.53.", _listed(), prices.PriceBook(), store, NOW, "es"
    )
    assert said == f"Cadena: USD 1,499.40 (antes 2,142). Dije: USD 231.53. {models.CAVEAT['es']}"


def test_un_precio_de_lista_del_catalogo_que_no_salio_de_la_busqueda_lleva_el_aviso() -> None:
    """Un precio que el agente sacó del catálogo indexado: no se lee la página (no está en la
    búsqueda), pero nunca sale sin aviso."""
    items, store = _listed(), _Store()
    said, _ = prices.confirm(
        "Sale USD 231.53.", items[:1], prices.PriceBook(), store, NOW, "es", catalog=items
    )
    assert said == f"Sale USD 231.53. {models.CAVEAT['es']}" and store.read == []


# -- 4c. sin códigos internos de producto en la respuesta -----------------------------------------
@pytest.mark.parametrize(
    ("message", "expected"),
    [
        ("Te recomiendo el *Dije Figa* (P001) a USD 162.08.",
         "Te recomiendo el *Dije Figa* a USD 162.08."),
        ("P001 – Dije Figa: USD 162.08", "Dije Figa: USD 162.08"),
        ("El dije (código P001, SKU DEMO-P001-14K) sale USD 162.08.", "El dije sale USD 162.08."),
        ("1. *Dije Figa* (P001)\n2. *Cadena* (código: P000)", "1. *Dije Figa*\n2. *Cadena*"),
        ("The pendant (code P001) is $162.08.", "The pendant is $162.08."),
        # Un código que no es de un producto mostrado (parte de un nombre real): no se toca.
        ("El reloj Casio P450 sale USD 90.", "El reloj Casio P450 sale USD 90."),
    ],
)  # fmt: skip
def test_la_respuesta_no_muestra_los_codigos_internos(message: str, expected: str) -> None:
    assert shop.hide_codes(message, {"P000", "P001"}) == expected


def test_la_respuesta_del_agente_sale_sin_codigos_y_con_el_precio_de_la_pagina() -> None:
    """De punta a punta en la API simulada: la búsqueda y después la respuesta."""
    items = _listed()
    sandbox = service.offline_sandbox(items, prices.PriceBook())
    sandbox.page_reader = _Store()
    sandbox.clock = lambda: NOW
    found = sandbox.get("/products", params={"query": "figa"}).json()["products"]
    assert found[0]["code"] == "P002"  # la herramienta lo necesita; el cliente no lo ve
    said, changes = sandbox.polish("El *Dije Figa* (P002) sale USD 231.53.", "es")
    assert said == "El *Dije Figa* sale USD 162.08 (antes 231.53)."
    assert FIGA_URL in changes.entries


# -- 5. clientes pagos: los descuentos automáticos de Shopify (Admin API) ------------------------
GOLD = "gid://shopify/Collection/77"


def _basic(**over: Any) -> dict[str, Any]:
    found: dict[str, Any] = {
        "__typename": "DiscountAutomaticBasic",
        "title": "30% OFF oro",
        "context": {"__typename": "DiscountBuyerSelectionAll"},
        "minimumRequirement": None,
        "customerGets": {
            "value": {"__typename": "DiscountPercentage", "percentage": 0.3},
            "items": {
                "__typename": "DiscountCollections",
                "collections": {"nodes": [{"id": GOLD}]},
            },
        },
    }
    found.update(over)
    return found


def _ring(collections: list[str] | None = None, compare: str | None = None) -> dict[str, Any]:
    item = product(title="Anillo de oro 14K", variants=[variant(501, "AN-7", "7", 3)])
    item["variants"]["nodes"][0]["compareAtPrice"] = compare
    item["collections"] = {"nodes": [{"id": c} for c in collections or [GOLD]]}
    return item


def _search(store: FakeShopify) -> dict[str, Any]:
    runtime = ToolRuntime(shopify.client("mitienda", "shpat_123", store.transport))
    found = runtime.call("GET", "/products", {"query": "anillo"})
    assert found.status_code == 200
    [item] = found.data["products"]
    return dict(item)


def test_un_descuento_automatico_baja_el_precio_y_el_de_lista_queda_como_antes() -> None:
    item = _search(FakeShopify(products=[_ring()], discounts=[_basic()]))
    assert item["price"] == 59500.0 and item["list_price"] == 85000.0
    assert item["discount"] == "30% OFF oro"
    [sku] = item["variants"]
    assert (sku["price"], sku["list_price"]) == (59500.0, 85000.0)
    assert "price_note" not in item


def test_un_descuento_de_otra_coleccion_no_cambia_el_precio() -> None:
    item = _search(
        FakeShopify(products=[_ring(["gid://shopify/Collection/1"])], discounts=[_basic()])
    )
    assert item["price"] == 85000.0 and "list_price" not in item and "price_note" not in item


def test_un_monto_fijo_por_producto_tambien_se_aplica() -> None:
    fixed = _basic(
        customerGets={
            "value": {
                "__typename": "DiscountAmount",
                "amount": {"amount": "5000.0"},
                "appliesOnEachItem": True,
            },
            "items": {"__typename": "AllDiscountItems", "allItems": True},
        }
    )
    assert _search(FakeShopify(products=[_ring()], discounts=[fixed]))["price"] == 80000.0


@pytest.mark.parametrize(
    "discount",
    [
        _basic(minimumRequirement={"__typename": "DiscountMinimumSubtotal"}),
        _basic(context={"__typename": "DiscountCustomerSegments"}),
        {"__typename": "DiscountAutomaticApp", "title": "Descuentos por volumen"},
        {"__typename": "DiscountAutomaticBxgy", "title": "2x1"},
        # Más colecciones de las leídas: la del producto puede estar entre las que faltan.
        _basic(
            customerGets={
                "value": {"__typename": "DiscountPercentage", "percentage": 0.3},
                "items": {
                    "__typename": "DiscountCollections",
                    "collections": {"pageInfo": {"hasNextPage": True}, "nodes": []},
                },
            }
        ),
    ],
)
def test_un_descuento_que_no_se_puede_calcular_se_avisa(discount: dict[str, Any]) -> None:
    """Depende del carrito o del cliente: el precio es el de lista, con el aviso."""
    item = _search(FakeShopify(products=[_ring()], discounts=[discount]))
    assert item["price"] == 85000.0
    assert "discount" in item["price_note"]


def test_el_precio_tachado_de_shopify_se_muestra_como_antes() -> None:
    item = _search(FakeShopify(products=[_ring(compare="99000.00")]))
    assert item["price"] == 85000.0 and item["compare_at"] == 99000.0


def test_sin_permiso_para_leer_descuentos_se_avisa() -> None:
    store = FakeShopify(products=[_ring()], scopes=["read_products", "read_customers"])
    item = _search(store)
    assert item["price"] == 85000.0 and "discount" in item["price_note"]


# -- 6. Northwind (evals y tienda de demo): un descuento automático en los Canvas Field Pants ----
def test_la_api_de_northwind_da_el_precio_con_el_descuento_automatico() -> None:
    from fastapi.testclient import TestClient

    from northwind_api import create_app

    api = TestClient(create_app())
    [pants] = api.get("/products", params={"query": "field pants"}).json()["products"]
    assert pants["price"] == 55.5 and pants["list_price"] == 74.0
    assert pants["discount"] == "25% off pants"
    [jacket] = api.get("/products", params={"query": "rain jacket"}).json()["products"]
    assert jacket["price"] == 149.0 and "list_price" not in jacket


def test_la_tienda_de_demo_muestra_el_precio_con_descuento_y_el_de_lista_tachado() -> None:
    from app.demo import store

    page = store._shelf()
    assert "<s>$74</s> $55.50" in page
    assert "$149" in page and "<s>$149</s>" not in page
