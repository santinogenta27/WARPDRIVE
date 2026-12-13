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
        return None if limited.is_set() else reader(url)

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
            limited.set()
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


def _rewrite(message: str, fixed: dict[float, float | None], language: str) -> tuple[str, bool]:
    """Cada monto de lista que cambió, por el que se paga con el de antes al lado. Devuelve si
    quedó alguno sin poder corregir (dos precios nuevos posibles)."""
    word = WAS["en" if language == "en" else "es"]
    unresolved = False

    def swap(match: re.Match[str]) -> str:
        nonlocal unresolved
        token = match.group(0)
        old = round(catalog.parse_price(token) or 0, 2)
        if old not in fixed:
            return token
        new = fixed[old]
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


def price_caveat(message: str, products: list[dict[str, Any]], language: str) -> str:
    """La respuesta con el aviso "verificá el precio final en la web" si da el precio de un
    producto que es de lista sin verificar y no lo aclara. Sin cambios si no."""
    if _CAVEAT_SAID.search(message) or not mentioned(message, products):
        return message
    return f"{message.rstrip()} {CAVEAT['en' if language == 'en' else 'es']}"


def confirm(
    message: str,
    products: list[dict[str, Any]],
    book: PriceBook,
    reader: Reader,
    now: datetime,
    language: str,
) -> tuple[str, Changes]:
    """La respuesta con el precio que se paga en los productos cuyo precio de lista da: lee esas
    páginas (o usa lo guardado), las reprecia en el lugar y corrige los montos. Lo que no se pudo
    verificar lleva el aviso. Devuelve también lo nuevo para guardar en la prueba."""
    shown = mentioned(message, products)
    if not shown:
        return message, Changes()
    changes = _read_all(shown, book, reader, now)
    fixed: dict[float, float | None] = {}
    for product in shown:
        page = book.fresh(str(product["url"]), now)
        if page is None:
            continue
        before = copy.deepcopy(product)
        known(product, before, book, now)
        for old, new in _pairs(before, product):
            if old == new:
                continue
            fixed[old] = new if fixed.get(old, new) == new else None
    message, unresolved = _rewrite(message, fixed, language)
    if unresolved and not _CAVEAT_SAID.search(message):
        message = f"{message.rstrip()} {CAVEAT['en' if language == 'en' else 'es']}"
    return price_caveat(message, products, language), changes
