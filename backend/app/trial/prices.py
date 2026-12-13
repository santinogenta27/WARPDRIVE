"""El precio que se paga en la prueba gratis, leído de la página del producto (decisión 117).

- La búsqueda no le pide nada a la tienda: usa el precio ya verificado si está vigente (12 h).
- Después de que el agente responde, se leen solo las páginas de los productos cuyo precio de
  lista da la respuesta, y se corrige el monto: "USD 1,499.40 (antes 2,142)".
- Lo verificado se guarda en la prueba: cada página se lee como mucho una vez cada 12 horas.
- Si la tienda responde 429, no se le piden páginas por 15 minutos (o lo que diga Retry-After,
  si es más). Mientras tanto queda el precio de lista con el aviso.
- Nunca un precio de lista sin aviso: si la respuesta lo da y no lo aclara, se agrega en código.
"""

import copy
import re
from collections.abc import Callable
from concurrent.futures import ThreadPoolExecutor, wait
from dataclasses import dataclass, field
from datetime import datetime, timedelta
from threading import Event
from typing import Any

from app.trial import catalog

FRESH = timedelta(hours=12)  # lo que vale un precio leído de la página
PAUSE = timedelta(minutes=15)  # sin pedir páginas después de un 429
WORKERS = 3  # páginas a la vez, para no cargar la tienda
SECONDS = 6.0  # lo más que espera la respuesta los precios de las páginas

CAVEAT = {
    "es": "Verificá el precio final en la web: puede tener descuento.",
    "en": "Please check the final price on the website: it may have a discount.",
}
WAS = {"es": "antes", "en": "was"}
_CAVEAT_SAID = re.compile(
    r"(?i)verific\w*\s+el\s+precio\s+final|(?:check|verify)\s+the\s+final\s+price"
)
AMOUNT = re.compile(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?")


@dataclass(frozen=True)
class PageRead:
    """Lo que respondió la tienda: la página (o None), el estado HTTP (0: sin respuesta) y
    Retry-After en segundos, si vino."""

    markup: str | None
    status: int = 200
    retry_after: float | None = None


Reader = Callable[[str], PageRead]


def entry(page: catalog.PagePrices, at: datetime) -> dict[str, Any]:
    """Un precio leído, como se guarda en la prueba (`trials.page_prices`, por URL)."""
    return {"prices": page.prices, "currency": page.currency, "at": at.isoformat()}


@dataclass
class PriceBook:
    """Lo verificado de una prueba, por URL de producto, y hasta cuándo no se piden páginas."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    blocked_until: datetime | None = None

    def fresh(self, url: str, now: datetime) -> catalog.PagePrices | None:
        found = self.entries.get(url)
        if not found or now - datetime.fromisoformat(str(found["at"])) >= FRESH:
            return None
        return catalog.PagePrices(dict(found.get("prices") or {}), str(found.get("currency", "")))

    def blocked(self, now: datetime) -> bool:
        return self.blocked_until is not None and now < self.blocked_until


@dataclass
class Changes:
    """Lo nuevo de un turno, para guardar en la prueba."""

    entries: dict[str, dict[str, Any]] = field(default_factory=dict)
    blocked_until: datetime | None = None


def known(
    product: dict[str, Any], original: dict[str, Any], book: PriceBook, now: datetime
) -> None:
    """El producto con el precio guardado si está vigente, o el de lista (el original) si no. En
    el lugar: la búsqueda, el carrito y el aviso usan ese mismo producto."""
    page = book.fresh(str(original.get("url") or ""), now)
    fixed = catalog.reprice(original, page) if page else copy.deepcopy(original)
    product.clear()
    product.update(fixed)


def _amounts(product: dict[str, Any]) -> set[float]:
    values = [product.get("price"), product.get("price_max")]
    values += [s.get("price") for s in product.get("skus") or []]
    return {round(float(v), 2) for v in values if v}


def _said(message: str) -> set[float]:
    found = (catalog.parse_price(m.group(0)) for m in AMOUNT.finditer(message))
    return {round(v, 2) for v in found if v}


def mentioned(message: str, products: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Los productos a precio de lista cuyo precio da la respuesta: los únicos que se verifican."""
    said = _said(message)
    return [
        p
        for p in products
        if p.get("price_check") == catalog.LIST_PRICE and p.get("url") and _amounts(p) & said
    ]


def _read_all(
    products: list[dict[str, Any]], book: PriceBook, reader: Reader, now: datetime
) -> Changes:
    """Lee las páginas que faltan, de a `WORKERS`. Tras un 429 no se pide ninguna más."""
    changes = Changes()
    urls = list(dict.fromkeys(str(p["url"]) for p in products if not book.fresh(p["url"], now)))
    if not urls or book.blocked(now):
        return changes
    limited = Event()

    def read(url: str) -> PageRead | None:
        if limited.is_set():  # otra ya dio 429: las que esperan no se piden
            return None
        page = reader(url)
        if page.status == 429:
            limited.set()
        return page

    pool = ThreadPoolExecutor(max_workers=WORKERS, thread_name_prefix="trial-prices")
    try:
        futures = {pool.submit(read, url): url for url in urls}
        done, _ = wait(futures, timeout=SECONDS)
    finally:
        pool.shutdown(wait=False, cancel_futures=True)
    for future in done:
        try:
            page = future.result()
        except Exception:  # noqa: BLE001 — sin respuesta: de lista, con el aviso
            continue
        if page is None or page.status == 0:
            continue
        if page.status == 429:
            pause = max(PAUSE, timedelta(seconds=page.retry_after or 0))
            until = now + pause
            if changes.blocked_until is None or until > changes.blocked_until:
                changes.blocked_until = until
            continue
        url = futures[future]
        # Cualquier respuesta cuenta como leída: sin precio en la página, sigue de lista.
        found = catalog.page_prices(page.markup or "", url) if page.status == 200 else None
        changes.entries[url] = entry(found or catalog.PagePrices({}), now)
    book.entries.update(changes.entries)
    if changes.blocked_until:
        book.blocked_until = changes.blocked_until
    return changes


def _style(token: str) -> str:
    """ "es" si el monto usa coma decimal o punto de miles ("231,53", "2.142"); si no, "en"."""
    if re.search(r",\d{1,2}$", token) or re.search(r"\.\d{3}(?:\D|$)", token):
        return "es"
    return "en"


def _money(value: float, style: str) -> str:
    text = f"{value:,.2f}".removesuffix(".00")
    if style == "es":
        text = text.translate(str.maketrans(",.", ".,"))
    return text


# El monto de antes que la respuesta ya aclara ("antes USD 2,142", "was $231.53"): no se toca.
_BEFORE = re.compile(
    r"(?i)(?:antes|was|before|regular|de lista|list price|tachado|en lugar de|instead of)"
    r"\W{0,8}(?:USD|US\$|U\$S|ARS|MXN|EUR|\$|€|£)?\s*$"
)
# La frase con el aviso, la escriba el código o el modelo ("Te sugiero verificar el precio final
# en la web, ya que puede tener descuento."): se saca si todos los precios están verificados.
_CAVEAT_SENTENCE = re.compile(
    r"(?:^|(?<=[.!?]))(?!\d)\s*[^.!?\n]*?(?:verific\w*\s+el\s+precio\s+final"
    r"|(?:check|verify)\w*\s+the\s+final\s+price|puede\s+tener\s+(?:un\s+)?descuento"
    r"|may\s+have\s+a\s+discount)[^.!?\n]*[.!?]?",
    re.IGNORECASE,
)
# Los descuentos con que un modelo calcula un precio (5% a 70%): un monto así de un producto sin
# verificar hace leer su página.
_PERCENTS = tuple(k / 100 for k in range(5, 75, 5))
LIST = catalog.LIST_PRICE
NEAR = 0.01  # un monto a menos del 1% del de la página es ese precio mal calculado o redondeado


def _all_amounts(product: dict[str, Any]) -> set[float]:
    """Todos los montos de un producto: los de ahora y los de antes."""
    values = [product.get("price"), product.get("price_max"), product.get("compare_at")]
    for sku in product.get("skus") or []:
        values += [sku.get("price"), sku.get("list_price")]
    return {round(float(v), 2) for v in values if v}


def _computed(amount: float, product: dict[str, Any]) -> bool:
    """Si el monto parece el precio de lista de ese producto con un descuento calculado."""
    return any(
        abs(listed * (1 - k) - amount) <= NEAR * amount
        for listed in _amounts(product)
        for k in _PERCENTS
    )


def _rewrite(
    message: str, fixed: dict[float, float | None], exact: dict[float, float], language: str
) -> tuple[str, bool]:
    """Cada monto de lista que cambió, por el que se paga con el de antes al lado; cada monto mal
    calculado, por el exacto de la página. Devuelve si quedó alguno sin poder corregir (dos
    precios nuevos posibles para el mismo monto de lista)."""
    word = WAS["en" if language == "en" else "es"]
    unresolved = False

    def swap(match: re.Match[str]) -> str:
        nonlocal unresolved
        token = match.group(0)
        value = round(catalog.parse_price(token) or 0, 2)
        if value in exact:
            return _money(exact[value], _style(token))
        if value not in fixed or _BEFORE.search(message[: match.start()]):
            return token
        new = fixed[value]
        if new is None:
            unresolved = True
            return token
        return f"{_money(new, _style(token))} ({word} {token})"

    return AMOUNT.sub(swap, message), unresolved


def _pairs(before: dict[str, Any], after: dict[str, Any]) -> list[tuple[float, float]]:
    pairs = [(before.get("price"), after.get("price"))]
    pairs.append((before.get("price_max"), after.get("price_max")))
    skus = {s.get("id"): s for s in after.get("skus") or []}
    for sku in before.get("skus") or []:
        pairs.append((sku.get("price"), (skus.get(sku.get("id")) or {}).get("price")))
    return [(round(float(a), 2), round(float(b), 2)) for a, b in pairs if a and b]


def _with_caveat(message: str, language: str) -> str:
    if _CAVEAT_SAID.search(message):
        return message
    return f"{message.rstrip()} {CAVEAT['en' if language == 'en' else 'es']}"


def without_caveat(message: str) -> str:
    """La respuesta sin el aviso, para cuando todos sus precios están verificados."""
    return _CAVEAT_SENTENCE.sub("", message).strip()


def price_caveat(message: str, products: list[dict[str, Any]], language: str) -> str:
    """La respuesta con el aviso "verificá el precio final en la web" si da el precio de un
    producto que es de lista sin verificar y no lo aclara. Sin cambios si no."""
    return _with_caveat(message, language) if mentioned(message, products) else message


def confirm(
    message: str,
    products: list[dict[str, Any]],
    book: PriceBook,
    reader: Reader,
    now: datetime,
    language: str,
    catalog: list[dict[str, Any]] | None = None,
) -> tuple[str, Changes]:
    """La respuesta con el precio que se paga en los productos que da (`products`: los de las
    últimas búsquedas). Lee esas páginas (o usa lo guardado), las reprecia en el lugar y corrige
    los montos: el de lista por el de la página, y uno calculado por el modelo por el exacto.

    El aviso va solo si algún precio de la respuesta no se pudo verificar (también uno del resto
    del `catalog`, que no se lee); si están todos verificados, se saca aunque lo haya escrito el
    modelo. Devuelve también lo nuevo para guardar en la prueba."""
    said = _said(message)
    listed = mentioned(message, products)
    known_amounts = set().union(*(_all_amounts(p) for p in products)) if products else set()
    loose = {a for a in said if a not in known_amounts}
    computed = [
        p
        for p in products
        if p.get("price_check") == LIST and p.get("url") and p not in listed
        and any(_computed(a, p) for a in loose)
    ]  # fmt: skip
    candidates = listed + computed
    changes = _read_all(candidates, book, reader, now) if candidates else Changes()
    fixed: dict[float, float | None] = {}
    for product in candidates:
        if book.fresh(str(product["url"]), now) is None:
            continue
        before = copy.deepcopy(product)
        known(product, before, book, now)
        for old, new in _pairs(before, product):
            if old != new:
                fixed[old] = new if fixed.get(old, new) == new else None
    exact: dict[float, float] = {}
    for amount in loose:
        verified = [
            v
            for p in products
            if p.get("price_check") != LIST
            for v in _amounts(p)
            if v != amount and abs(v - amount) <= NEAR * v
        ]
        if len(set(verified)) == 1:
            exact[amount] = verified[0]
    message, unresolved = _rewrite(message, fixed, exact, language)
    pending = {a for a in loose if a not in exact}
    unverified = (
        unresolved
        or bool(mentioned(message, products))
        or bool(mentioned(message, catalog or []))
        or any(p.get("price_check") == LIST and _computed(a, p) for p in computed for a in pending)
    )
    if unverified:
        return _with_caveat(message, language), changes
    return without_caveat(message), changes
