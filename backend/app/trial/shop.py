"""La tienda de ejemplo de la prueba vista por el agente de ventas (docs/qa-prueba-agente.md).

La prueba sigue usando la API simulada de Northwind con los productos leídos de la web (decisión
075). Esto agrega lo que un vendedor necesita y la API simulada no tiene:

- **Búsqueda** sin tildes ni palabras vacías en castellano o inglés, ordenada por coincidencia, con
  tope de precio (`max_price`) y orden por precio (`sort`): "el más barato" y "hasta $50" salen
  del catálogo entero, no de los primeros resultados.
- **Variantes reales** (`skus` del catálogo): cada color y talle con su precio y su stock, sin
  unidades inventadas. Los SKU de ejemplo codifican color y talle por posición (`DEMO-P001-C2-S5`)
  porque la API simulada arma el SKU con las tres primeras letras del color y "Natural Black
  (Natural White Sole)" y "Natural Black (Blizzard Sole)" chocaban.
- **Carrito**: el precio de la variante elegida (una bolsa de 2 no cuesta lo que una de 1) y, en
  Shopify, el id de esa variante (color Y talle).

Todo sale de los datos de la tienda: nada se inventa ni se completa.
"""

import re
import unicodedata
from typing import Any

from app.trial.catalog import LIST_PRICE

SEARCH_RESULTS = 8  # productos por búsqueda
SHOWN_VARIANTS = 8  # variantes con SKU por producto en un resultado (Allbirds tiene ~200)
MAX_DESCRIPTION = 180
STANDARD, ONE_SIZE = "Standard", "One size"
_WORD = re.compile(r"[a-z0-9]+")
_STOP = {
    # inglés
    "a", "an", "the", "do", "you", "have", "any", "in", "for", "of", "and", "or", "with", "to",
    "some", "my", "me", "i", "is", "are", "it", "on", "your", "what", "which", "one", "s",
    # castellano
    "de", "del", "la", "el", "los", "las", "un", "una", "unos", "unas", "y", "o", "con", "para",
    "por", "en", "que", "tenes", "tienen", "hay", "algo", "mi", "busco", "quiero",
}  # fmt: skip
_SKU = re.compile(r"^DEMO-P(\d{3,4})-(C\d+|STA)-(S\d+|OS)$", re.IGNORECASE)
_PRODUCT_CODE = re.compile(r"-P\d{3,4}-")  # P001…P2000: hasta 2000 productos (decisión 115)
SORTS = ("relevance", "price_asc", "price_desc")


def words(text: Any) -> set[str]:
    """Las palabras sin tildes, en minúscula y en singular ("fútbol" = "futbol", "medias" =
    "media", "velas" = "vela")."""
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
    # "Diamond-cut" es un acabado del metal, no diamantes (decisión 115): una sola palabra, así
    # "diamond" no lo encuentra.
    plain = _DIAMOND_CUT.sub("diamondcut", plain)
    found = set()
    for word in _WORD.findall(plain):
        if word in _STOP:
            continue
        if len(word) > 4 and word.endswith("es") and not word.endswith(("ees", "oes")):
            word = word[:-2]
        elif len(word) > 3 and word.endswith("s") and not word.endswith("ss"):
            word = word[:-1]
        found.add(word)
    return found


# -- medidas: quilates, ancho y largo (decisión 115) ---------------------------------------------
_DIAMOND_CUT = re.compile(r"diamond[\s\-–—]*cut")
_KARAT = re.compile(r"\b(8|9|10|14|18|22|24)\s*(?:k|kt|karat|karats|quilates?|kilates?)\b", re.I)
_MM = re.compile(r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:mm|millimet(?:er|re)s?|mil[ií]metros?)\b", re.I)
_INCH = re.compile(
    r"(\d{1,2}(?:[.,]\d{1,2})?)\s*(?:\"|”|''|in\b|inch(?:es)?\b|pulgadas?\b|pulg\b)", re.I
)
_UNITS = (("karat", _KARAT), ("mm", _MM), ("in", _INCH))
Measures = dict[str, set[float]]


def measures(text: Any) -> Measures:
    """Los quilates, los milímetros y las pulgadas de un texto ("10K", "5 mm", '22"', "22
    pulgadas", "22 INCHES"). Un rango ("3–11 mm") no es una medida: no dice cuál."""
    source = str(text or "")
    found: Measures = {}
    for unit, pattern in _UNITS:
        for match in pattern.finditer(source):
            before = source[max(0, match.start() - 3) : match.start()]
            after = source[match.end() : match.end() + 3]
            if re.search(r"\d\s*[–—-]\s*$", before) or re.match(r"\s*[–—-]\s*\d", after):
                continue
            value = float(match.group(1).replace(",", "."))
            found.setdefault(unit, set()).add(value)
    return found


def _without_measures(text: str) -> str:
    """El texto sin milímetros ni pulgadas (para buscar palabras: "5", "mm" y "22" están en
    casi todas las cadenas). Los quilates quedan: van en el nombre ("10K Solid…")."""
    return _INCH.sub(" ", _MM.sub(" ", text))


def sku_measures(product: dict[str, Any], sku: dict[str, Any]) -> Measures:
    """Las medidas de una variante: las de sus opciones y, si no las dicen, las del nombre del
    producto cuando dice una sola ("10K Solid Gold… – 22 in": todas sus variantes son de 10K)."""
    own = measures(f"{sku.get('color', '')} / {sku.get('size', '')}")
    named = measures(product.get("name"))
    for unit, values in named.items():
        if unit not in own and len(values) == 1:
            own[unit] = set(values)
    return own


def product_measures(product: dict[str, Any]) -> Measures:
    found = measures(product.get("name"))
    for sku in product.get("skus") or []:
        for unit, values in sku_measures(product, sku).items():
            found.setdefault(unit, set()).update(values)
    return found


def _fit(have: Measures, wanted: Measures) -> tuple[int, float]:
    """(medidas pedidas que coinciden, distancia relativa de las que no)."""
    hits, distance = 0, 0.0
    for unit, values in wanted.items():
        own = have.get(unit)
        if own and own & values:
            hits += 1
        elif own:
            distance += min(abs(a - b) / max(b, 1.0) for a in own for b in values)
        else:
            distance += 1.0
    return hits, distance


def match_variants(
    product: dict[str, Any], wanted: Measures
) -> tuple[list[dict[str, Any]], list[dict[str, Any]]]:
    """(las variantes con todas las medidas pedidas, las más cercanas si no hay ninguna)."""
    skus = product.get("skus") or []
    if not wanted or not skus:
        return [], []
    scored = []
    for sku in skus:
        hits, distance = _fit(sku_measures(product, sku), wanted)
        scored.append((hits, distance, sku))
    exact = [sku for hits, _, sku in scored if hits == len(wanted)]
    if exact:
        exact.sort(key=lambda s: s.get("available") is False)
        return exact, []
    scored.sort(key=lambda x: (-x[0], x[1], x[2].get("available") is False))
    return [], [sku for _, _, sku in scored[:CLOSEST_VARIANTS]]


CLOSEST_VARIANTS = 3


def variant_url(product: dict[str, Any], sku: dict[str, Any]) -> str:
    """El link al producto con esa variante elegida (Shopify: `?variant=ID`)."""
    url = str(product.get("url") or "")
    if url and sku.get("id") and product.get("source") == "shopify_json":
        return f"{url}{'&' if '?' in url else '?'}variant={sku['id']}"
    return url


def _variant_entry(product: dict[str, Any], sku: dict[str, Any]) -> dict[str, Any]:
    entry: dict[str, Any] = {}
    labels = [str(sku.get("color") or ""), str(sku.get("size") or "")]
    entry["options"] = " / ".join(label for label in labels if label)
    entry["price"] = sku.get("price")
    if sku.get("list_price"):
        entry["was"] = sku["list_price"]
    entry["available"] = sku.get("available") is not False
    if sku.get("grams"):
        entry["weight_grams"] = sku["grams"]
    url = variant_url(product, sku)
    if url:
        entry["url"] = url
    return entry


# -- la API simulada: colores y talles por posición -------------------------------------------
def options(product: dict[str, Any]) -> tuple[list[str], list[str]]:
    """Los colores y talles reales de un producto, en el orden de la tienda."""
    skus = product.get("skus") or []
    colors = list(dict.fromkeys(str(s.get("color") or "") for s in skus if s.get("color")))
    sizes = list(dict.fromkeys(str(s.get("size") or "") for s in skus if s.get("size")))
    return colors, sizes


def mock_options(product: dict[str, Any]) -> tuple[list[str], list[str], dict[str, Any]] | None:
    """Colores, talles y stock para la API simulada, o None sin variantes reales (se usa lo de
    siempre). El stock es 99 o 0: la API exige unidades, pero el agente nunca las ve."""
    skus = product.get("skus") or []
    if not skus:
        return None
    colors, sizes = options(product)
    color_codes = [f"C{n}" for n in range(1, len(colors) + 1)] or [STANDARD]
    size_codes = [f"S{n}" for n in range(1, len(sizes) + 1)] or [ONE_SIZE]
    stock: dict[str, dict[str, int]] = {c: dict.fromkeys(size_codes, 0) for c in color_codes}
    for sku in skus:
        c = color_codes[colors.index(sku["color"])] if sku.get("color") else color_codes[0]
        s = size_codes[sizes.index(sku["size"])] if sku.get("size") else size_codes[0]
        stock[c][s] = 0 if sku.get("available") is False else 99
    return color_codes, size_codes, stock


def find_sku(products: list[dict[str, Any]], sku: str) -> tuple[int, dict[str, Any] | None]:
    """El producto (por posición) y su variante real de un SKU de ejemplo."""
    found = _SKU.match(sku.strip())
    if not found:
        return -1, None
    index = int(found.group(1)) - 1
    if not 0 <= index < len(products):
        return -1, None
    product = products[index]
    colors, sizes = options(product)
    color_code, size_code = found.group(2).upper(), found.group(3).upper()
    color = colors[int(color_code[1:]) - 1] if color_code.startswith("C") else ""
    size = sizes[int(size_code[1:]) - 1] if size_code.startswith("S") else ""
    if (color_code.startswith("C") and int(color_code[1:]) > len(colors)) or (
        size_code.startswith("S") and int(size_code[1:]) > len(sizes)
    ):
        return index, None
    for item in product.get("skus") or []:
        if str(item.get("color") or "") == color and str(item.get("size") or "") == size:
            return index, item
    return index, None


# -- el OpenAPI de la prueba -------------------------------------------------------------------
SEARCH_SUMMARY = (
    "Searches the store's catalog: each product with its real price (and price range and sale "
    "price), whether it's in stock, its real colors and sizes, and each variant with its SKU, "
    "price and stock. Use it for any question about products, prices, sizes, colors, stock, the "
    "cheapest one or what fits a budget. Results are ranked: the best matches first. With a "
    "karat, width or length in the query (10K, 5mm, 22in), each product says whether that exact "
    "variant exists (requested_variant, with its price, stock and link) or which are the "
    "closest (closest_variants)"
)
# Mayorista (decisión 121): la misma búsqueda, sin precios.
WHOLESALE_SEARCH_SUMMARY = (
    "Searches the store's catalog: each product with whether it's in stock, its real colors and "
    "sizes, its specs and its link, and each variant with its SKU and stock. Use it for any "
    "question about products, sizes, colors, stock or variants. Results are ranked: the best "
    "matches first. With a karat, width or length in the query (10K, 5mm, 22in), each product "
    "says whether that exact variant exists (requested_variant, with its stock and link) or "
    "which are the closest (closest_variants)"
)


def openapi(wholesale: bool = False) -> dict[str, Any]:
    """El OpenAPI de la API simulada con la búsqueda de la prueba: tope de precio y orden por
    precio. La de Northwind no cambia. Mayorista (decisión 121): sin precios en la búsqueda, ni
    tope ni orden por precio."""
    from app.demo import northwind

    spec = northwind.openapi()
    operation = spec["paths"]["/products"]["get"]
    operation["summary"] = WHOLESALE_SEARCH_SUMMARY if wholesale else SEARCH_SUMMARY
    for param in operation["parameters"]:
        if param["name"] == "query":
            param["description"] = (
                "Words of what the customer is looking for, in the catalog's language "
                '("rain jacket", "dark roast", "vela"), with the karat, width and length they '
                'asked for ("10K solid cuban chain 5mm 22in"); empty for the whole catalog (with '
                "sort, the cheapest of everything)"
            )
            if wholesale:
                param["description"] = param["description"].split("; empty")[0]
    if wholesale:
        return spec
    operation["parameters"] += [
        {
            "name": "max_price",
            "in": "query",
            "required": False,
            "description": "Only products with a price up to this amount (the customer's budget)",
            "schema": {"type": "number"},
        },
        {
            "name": "sort",
            "in": "query",
            "required": False,
            "description": (
                "relevance (default), price_asc (cheapest first) or price_desc (most expensive "
                "first)"
            ),
            "schema": {"type": "string", "enum": list(SORTS)},
        },
    ]
    return spec


# -- la búsqueda -----------------------------------------------------------------------------
def _score(product: dict[str, Any], wanted: set[str], phrase: str) -> float:
    if not wanted:
        return 0.0
    labels = " ".join(
        [*(str(v) for v in product.get("variants") or []),
         *(f"{s.get('color', '')} {s.get('size', '')}" for s in product.get("skus") or [])]
    )  # fmt: skip
    points = 3.0 * len(wanted & words(product.get("name")))
    points += 1.0 * len(wanted & words(product.get("category")))
    points += 1.0 * len(wanted & words(labels))
    points += 0.5 * len(wanted & words(product.get("description")))
    name = " ".join(sorted(words(product.get("name"))))
    if phrase and f" {phrase} " in f" {name} ":  # palabras enteras: "diamond" no es "diamondcut"
        points += 3.0
    if wanted <= words(product.get("name")):
        points += 2.0  # todas las palabras en el nombre
    return points


def search(
    products: list[dict[str, Any]],
    query: str = "",
    *,
    size: str = "",
    max_price: float | None = None,
    sort: str = "relevance",
) -> tuple[list[int], int]:
    """Las posiciones de los productos que coinciden, los mejores primero, y cuántos coinciden.
    Coincide un producto con alguna palabra de la búsqueda en su nombre, categoría, opciones o
    descripción (todos sin búsqueda). Con `max_price`, solo los que tienen algo a ese precio o
    menos; con `size`, solo los que tienen ese talle.

    Las medidas de la búsqueda o de `size` (quilates, milímetros, pulgadas: "10K 5mm 22in",
    decisión 115) no se buscan como palabras: primero van los productos que tienen esa variante
    exacta, y los de otros quilates quedan al final."""
    target = measures(f"{query} {size}")
    wanted = words(_without_measures(query))
    phrase = " ".join(sorted(wanted))
    by_label = bool(size) and not measures(size)  # un talle como "M" o "10": por etiqueta
    scored: list[tuple[float, int]] = []
    for n, product in enumerate(products):
        points = _score(product, wanted, phrase)
        if target:
            points += _measure_points(product, target)
        if (wanted or target) and points <= 0:
            continue
        if max_price is not None and float(product.get("price") or 0) > max_price:
            continue
        if by_label and not _has_size(product, size):
            continue
        scored.append((points, n))

    def in_stock(n: int) -> int:
        return 0 if products[n].get("available") is False else 1

    def price(n: int) -> float:
        return float(products[n].get("price") or 0)

    if sort == "price_asc":
        scored.sort(key=lambda x: (-in_stock(x[1]), price(x[1]), -x[0]))
    elif sort == "price_desc":
        scored.sort(key=lambda x: (-in_stock(x[1]), -price(x[1]), -x[0]))
    else:
        scored.sort(key=lambda x: (-x[0], -in_stock(x[1]), x[1]))
    return [n for _, n in scored], len(scored)


def _measure_points(product: dict[str, Any], target: Measures) -> float:
    """Más puntos con la variante exacta; menos con otros quilates (un anillo de 10K no es el
    de 14K que buscan)."""
    have = product_measures(product)
    points = 0.0
    if product.get("skus"):
        exact, _ = match_variants(product, target)
        hits = len(target) if exact else 0
    else:
        hits, _ = _fit(have, target)
    if hits == len(target):
        points += 4.0
    elif hits:
        points += 1.0 * hits
    karats = have.get("karat")
    if "karat" in target and karats and not karats & target["karat"]:
        points -= 4.0
    return points


def _has_size(product: dict[str, Any], size: str) -> bool:
    wanted = size.strip().lower()
    labels = [str(s.get("size") or "") for s in product.get("skus") or []]
    labels += [str(v) for v in product.get("variants") or []]
    return any(
        label.strip().lower() == wanted or wanted in label.lower().split() for label in labels
    )


# -- lo que ve el agente ---------------------------------------------------------------------------
MAX_SPECS = 6
MAX_SPEC_CHARS = 80
MAX_OPTION_VALUES = 12
# Decisión 117: la tienda muestra en sus páginas otros precios que su catálogo (un descuento) y
# la página de este producto todavía no se leyó. El aviso al cliente lo pone el código después de
# la respuesta, solo si el precio no se pudo verificar: el modelo no lo escribe.
PRICE_NOTE = (
    "This is the store's catalog price; the final price is checked on the product page after "
    "you answer. Give exactly this price. Never calculate a discounted price yourself (from a "
    "percentage, a banner or a promotion): the system replaces it with the website's price."
)


def hide_codes(message: str, codes: set[str]) -> str:
    """La respuesta sin los códigos internos de los productos mostrados ("P446",
    "DEMO-P446-14K"): son de la API simulada de la prueba y el cliente no los conoce. Solo esos
    códigos: un "P450" que es parte de un nombre real no se toca."""
    if not codes:
        return message
    names = "|".join(re.escape(c) for c in sorted(codes, key=len, reverse=True))
    ref = rf"\b(?:DEMO-)?(?:{names})(?:-[A-Za-z0-9]+)*\b"
    label = r"(?:c[oó]digo|code|sku|ref(?:erencia)?\.?)\s*:?\s*"
    text = re.sub(rf"[ \t]*\((?:\s*(?:{label})?{ref}\s*[,;/]?)+\)", "", message, flags=re.I)
    text = re.sub(rf"(?:{label})?{ref}[ \t]*[–—:|·-]?[ \t]*", "", text, flags=re.I)
    return re.sub(r"[ \t]{2,}", " ", text)


# Lo que la ficha cuenta y no es del producto (la política de la tienda está en sus documentos).
_POLICY_SPEC = re.compile(r"return|refund|shipping|warrant|devoluc|env[ií]o|garant", re.I)


def present(
    view: dict[str, Any],
    product: dict[str, Any],
    query: str = "",
    size: str = "",
    max_price: float | None = None,
) -> dict[str, Any]:
    """Un producto de la búsqueda como lo necesita un vendedor: precio (y rango y oferta), stock,
    sus colores y talles reales, y cada variante con su SKU, su precio y si hay stock. Sin
    unidades (la API simulada las inventa).

    Con medidas en la búsqueda (decisión 115), primero la variante pedida (`requested_variant`)
    o las más cercanas (`closest_variants`), con su SKU, su precio, su stock y su link. Todo
    corto: ocho productos tienen que entrar en el turno del agente (y en los 8000 tokens por
    minuto de Groq) y en los 6000 caracteres que lee el supervisor."""
    colors, sizes = options(product)
    found: dict[str, Any] = {
        "code": view.get("code"),
        "name": product.get("name"),
        "price": product.get("price"),
        "currency": product.get("currency"),
        "in_stock": product.get("available") is not False and bool(view.get("in_stock", True)),
    }
    if product.get("price_max"):
        found["price_max"] = product["price_max"]
    if product.get("compare_at"):
        found["on_sale_was"] = product["compare_at"]
    if product.get("price_check") == LIST_PRICE:  # decisión 117
        found["price_note"] = PRICE_NOTE
    variants = _variants(view, product)
    measured = measures(f"{query} {size}")
    exact, closest = match_variants(product, measured)
    skus = product.get("skus") or []
    comparison = _comparison(product, measured)
    if comparison:  # "10K y 14K": la misma variante en cada uno, con su precio
        found["same_variant_comparison"] = comparison
        prices = [float(v["price"]) for v in comparison if v.get("price") is not None]
        if len(prices) == 2:  # la diferencia, de la herramienta: el agente no hace cuentas
            found["same_variant_price_difference"] = round(abs(prices[1] - prices[0]), 2)
    if exact and len(exact) == len(skus) > 1:
        exact = []  # todas lo son ("14K" en el nombre): no dice nada de una variante
    if exact or closest:
        codes = {(str(v.get("color") or ""), str(v.get("size") or "")): v["sku"] for v in variants}
        entries = []
        for item in exact[:CLOSEST_VARIANTS] or closest:
            entry = _variant_entry(product, item)
            code = codes.get((str(item.get("color") or ""), str(item.get("size") or "")))
            entries.append({"sku": code, **entry} if code else entry)
        if exact:
            found["requested_variant"] = entries
        else:
            found["requested_variant_exists"] = False
            found["closest_variants"] = entries
    if product.get("url"):
        found["url"] = product["url"]
    if product.get("category"):
        found["category"] = product["category"]
    specs = _specs(product)
    if specs:  # la ficha: peso, material, medidas (decisión 115)
        found["specs"] = specs
    if product.get("description"):
        found["description"] = str(product["description"])[: 100 if specs else MAX_DESCRIPTION]
    if product.get("image"):  # el chat la muestra con el producto
        found["image"] = product["image"]
    if colors:
        found["colors"] = _capped(colors)
    by_option = _by_option(product, sizes)
    if by_option:
        found["options"] = by_option  # cada opción con sus valores, no el producto cartesiano
    elif sizes:
        found["sizes"] = sizes if len(sizes) <= SHOWN_VARIANTS * 3 else _capped(sizes)
    if not variants or exact or closest:
        return found  # con la variante pedida, su SKU ya está arriba
    target = "" if measured else size.strip().lower()
    labels = [words(f"{v.get('color', '')} {v.get('size', '')}") for v in variants]
    # Una palabra que tienen todas las variantes ("14K" en "Yellow / 7 / 14K") no elige ninguna.
    shared = set.intersection(*labels) if len(labels) > 1 else set()
    wanted = words(_without_measures(query)) - shared

    def hits(v: dict[str, Any]) -> int:
        return len(wanted & words(f"{v.get('color', '')} {v.get('size', '')}"))

    if max_price is not None:
        variants = [v for v in variants if float(v.get("price") or 0) <= max_price] or variants
    if target:
        variants = [v for v in variants if str(v.get("size") or "").lower() == target] or variants
    if len(variants) <= SHOWN_VARIANTS:
        found["variants"] = sorted(variants, key=lambda v: (-hits(v), not v["available"]))
        return found
    # Muchas variantes (Allbirds: ~200 por modelo): el stock por color en pocas líneas y, con
    # SKU, solo las del color o talle pedidos. Todo entero no le entra al agente ni al supervisor
    # (que lee 6000 caracteres de herramientas por turno).
    if colors and sizes:
        by_color: dict[str, list[str]] = {}
        for item in skus:
            if item.get("available") is not False:
                by_color.setdefault(str(item.get("color") or ""), []).append(str(item["size"]))
        found["sizes_in_stock_by_color"] = {
            c: ", ".join(by_color[c]) if c in by_color else "out of stock" for c in colors
        }
    chosen = sorted(
        (v for v in variants if hits(v) or target), key=lambda v: (-hits(v), not v["available"])
    )
    if chosen:
        found["variants"] = chosen[:SHOWN_VARIANTS]
    else:
        found["variants_note"] = (
            "Search with the product name and the options (karat, width, length, size, color) "
            "to get the SKU and the link of a variant."
        )
    return found


def _comparison(product: dict[str, Any], wanted: Measures) -> list[dict[str, Any]]:
    """Con dos valores pedidos de una medida ("rope chain 10K y 14K") y un producto que tiene
    los dos, la misma variante (el resto de las opciones igual) en cada valor, con su precio: la
    diferencia de precio es entre variantes comparables (decisión 115). Vacío si no aplica."""
    unit = next((u for u, values in wanted.items() if len(values) >= 2), None)
    skus = product.get("skus") or []
    if unit is None or not skus:
        return []
    groups: dict[str, dict[float, dict[str, Any]]] = {}
    for sku in skus:
        own = sku_measures(product, sku).get(unit) or set()
        value = next(iter(own & wanted[unit]), None)
        if value is None or len(own) != 1:
            continue
        rest = " / ".join(
            part
            for part in f"{sku.get('color') or ''} / {sku.get('size') or ''}".split(" / ")
            if part and not measures(part).get(unit)
        )
        groups.setdefault(rest, {}).setdefault(value, sku)
    for _, by_value in groups.items():
        if set(by_value) >= wanted[unit]:
            return [_variant_entry(product, by_value[v]) for v in sorted(wanted[unit])]
    return []


def _specs(product: dict[str, Any]) -> dict[str, str]:
    """La ficha, corta y sin lo que es política de la tienda."""
    found: dict[str, str] = {}
    for label, value in (product.get("specs") or {}).items():
        if _POLICY_SPEC.search(str(label)):
            continue
        text = str(value)
        found[str(label)] = text if len(text) <= MAX_SPEC_CHARS else text[:MAX_SPEC_CHARS] + "…"
        if len(found) >= MAX_SPECS:
            break
    return found


def _capped(values: list[str]) -> list[str]:
    if len(values) <= MAX_OPTION_VALUES:
        return values
    return [*values[:MAX_OPTION_VALUES], f"(+{len(values) - MAX_OPTION_VALUES} more)"]


def _by_option(product: dict[str, Any], sizes: list[str]) -> dict[str, list[str]]:
    """Con muchas variantes de varias opciones (11 anchos × 6 largos), cada opción con sus valores
    ("Chain Width": 3 MM… 11 MM), en lugar de las 66 combinaciones. Vacío si no aplica."""
    names = [str(n) for n in product.get("option_names") or []]
    if len(names) < 2 or len(sizes) <= SHOWN_VARIANTS:
        return {}
    parts = [s.split(" / ") for s in sizes]
    if any(len(p) != len(names) for p in parts):
        return {}
    return {name: _capped(list(dict.fromkeys(p[n] for p in parts))) for n, name in enumerate(names)}


def _variants(view: dict[str, Any], product: dict[str, Any]) -> list[dict[str, Any]]:
    """Las variantes con su SKU de ejemplo: las reales (con su precio) o, sin `skus`, las de la
    API simulada con el precio del producto."""
    found = []
    real = bool(product.get("skus"))
    for variant in view.get("variants") or []:
        sku = str(variant.get("sku") or "")
        if real:
            _, item = find_sku([product], _PRODUCT_CODE.sub("-P001-", sku))
            if item is None:
                continue  # una combinación que la tienda no vende
            entry: dict[str, Any] = {"sku": sku}
            if item.get("color"):
                entry["color"] = item["color"]
            if item.get("size"):
                entry["size"] = item["size"]
            entry["price"] = item.get("price")
            if item.get("list_price"):
                entry["was"] = item["list_price"]
            entry["available"] = item.get("available") is not False
            if item.get("grams"):
                entry["weight_grams"] = item["grams"]
        else:
            entry = {"sku": sku}
            if variant.get("color") and variant["color"] != STANDARD:
                entry["color"] = variant["color"]
            if variant.get("size") and variant["size"] != ONE_SIZE:
                entry["size"] = variant["size"]
            entry["price"] = product.get("price")
            entry["available"] = int(variant.get("stock") or 0) > 0
        found.append(entry)
    return found


# -- el carrito ----------------------------------------------------------------------------------
def fix_checkout(products: list[dict[str, Any]], checkout: dict[str, Any]) -> dict[str, Any]:
    """El carrito de la API simulada con el color, el talle y el precio reales de cada variante,
    y el total con esos precios (con el descuento, si hubo)."""
    lines = []
    changed = False
    for line in checkout.get("items") or []:
        _, item = find_sku(products, str(line.get("sku") or ""))
        if item is None:
            lines.append(line)
            continue
        changed = True
        fixed = {**line, "unit_price": item.get("price", line.get("unit_price"))}
        fixed["color"] = item.get("color") or line.get("color")
        fixed["size"] = item.get("size") or ONE_SIZE
        if not item.get("color"):
            fixed.pop("color", None)
        lines.append(fixed)
    if not changed:
        return checkout
    total = sum(float(x.get("unit_price") or 0) * int(x.get("quantity") or 1) for x in lines)
    if checkout.get("discount_percent"):
        total *= 1 - float(checkout["discount_percent"]) / 100
    return {**checkout, "items": lines, "total": round(total, 2)}


def variant_id(product: dict[str, Any], sku: str) -> str | None:
    """El id de Shopify de la variante de un SKU de ejemplo (color y talle), si se conoce."""
    _, item = find_sku([product], _PRODUCT_CODE.sub("-P001-", sku.strip()))
    if item is None:
        return None
    return str(item.get("id") or "") or None
