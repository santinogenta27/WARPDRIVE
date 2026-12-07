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
_SKU = re.compile(r"^DEMO-P(\d{3})-(C\d+|STA)-(S\d+|OS)$", re.IGNORECASE)
SORTS = ("relevance", "price_asc", "price_desc")


def words(text: Any) -> set[str]:
    """Las palabras sin tildes, en minúscula y en singular ("fútbol" = "futbol", "medias" =
    "media", "velas" = "vela")."""
    plain = unicodedata.normalize("NFKD", str(text or "").lower())
    plain = "".join(c for c in plain if not unicodedata.combining(c))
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
    "cheapest one or what fits a budget. Results are ranked: the best matches first"
)


def openapi() -> dict[str, Any]:
    """El OpenAPI de la API simulada con la búsqueda de la prueba: tope de precio y orden por
    precio. La de Northwind no cambia."""
    from app.demo import northwind

    spec = northwind.openapi()
    operation = spec["paths"]["/products"]["get"]
    operation["summary"] = SEARCH_SUMMARY
    for param in operation["parameters"]:
        if param["name"] == "query":
            param["description"] = (
                "Words of what the customer is looking for, in the catalog's language "
                '("rain jacket", "dark roast", "vela"); empty for the whole catalog (with sort, '
                "the cheapest of everything)"
            )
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
    if phrase and phrase in name:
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
    menos; con `size`, solo los que tienen ese talle."""
    wanted = words(query)
    phrase = " ".join(sorted(wanted))
    scored: list[tuple[float, int]] = []
    for n, product in enumerate(products):
        points = _score(product, wanted, phrase)
        if wanted and points <= 0:
            continue
        if max_price is not None and float(product.get("price") or 0) > max_price:
            continue
        if size and not _has_size(product, size):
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


def _has_size(product: dict[str, Any], size: str) -> bool:
    wanted = size.strip().lower()
    labels = [str(s.get("size") or "") for s in product.get("skus") or []]
    labels += [str(v) for v in product.get("variants") or []]
    return any(
        label.strip().lower() == wanted or wanted in label.lower().split() for label in labels
    )


# -- lo que ve el agente ---------------------------------------------------------------------------
def present(
    view: dict[str, Any],
    product: dict[str, Any],
    query: str = "",
    size: str = "",
    max_price: float | None = None,
) -> dict[str, Any]:
    """Un producto de la búsqueda como lo necesita un vendedor: precio (y rango y oferta), stock,
    sus colores y talles reales, y cada variante con su SKU, su precio y si hay stock. Sin
    unidades (la API simulada las inventa) ni la imagen."""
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
    if product.get("category"):
        found["category"] = product["category"]
    if product.get("description"):
        found["description"] = str(product["description"])[:MAX_DESCRIPTION]
    if product.get("url"):
        found["url"] = product["url"]
    if product.get("image"):  # el chat la muestra con el producto
        found["image"] = product["image"]
    if colors:
        found["colors"] = colors
    if sizes:
        found["sizes"] = sizes
    variants = _variants(view, product)
    if not variants:
        return found
    wanted = words(query)
    target = size.strip().lower()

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
        for item in product.get("skus") or []:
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
            "Search with the product name, the color and the size (size=) to get the SKU to buy."
        )
    return found


def _variants(view: dict[str, Any], product: dict[str, Any]) -> list[dict[str, Any]]:
    """Las variantes con su SKU de ejemplo: las reales (con su precio) o, sin `skus`, las de la
    API simulada con el precio del producto."""
    found = []
    real = bool(product.get("skus"))
    for variant in view.get("variants") or []:
        sku = str(variant.get("sku") or "")
        if real:
            _, item = find_sku([product], re.sub(r"-P\d{3}-", "-P001-", sku))
            if item is None:
                continue  # una combinación que la tienda no vende
            entry: dict[str, Any] = {"sku": sku}
            if item.get("color"):
                entry["color"] = item["color"]
            if item.get("size"):
                entry["size"] = item["size"]
            entry["price"] = item.get("price")
            entry["available"] = item.get("available") is not False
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
    _, item = find_sku([product], re.sub(r"-P\d{3}-", "-P001-", sku.strip()))
    if item is None:
        return None
    return str(item.get("id") or "") or None
