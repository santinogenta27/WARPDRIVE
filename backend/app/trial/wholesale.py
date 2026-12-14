"""Prueba de prospecto mayorista: el agente nunca da precios (decisión 121).

Solo en las pruebas con la casilla "Mayorista: sin precios" de Prospect trials. Se aplica en
código, no en el prompt:

- el catálogo que ve el modelo va sin precios: el documento que indexa el RAG, el resultado de
  la búsqueda (`without_prices`) y lo que traen las páginas del sitio (`documents`);
- cualquier monto de la respuesta se saca (`reply`) y, si se sacó uno o el cliente preguntó el
  precio, la respuesta dice que los precios mayoristas se ven al registrarse, con el link.
"""

import re
from dataclasses import replace
from typing import TYPE_CHECKING, Any
from urllib.parse import urlsplit

from app.rag.search import SearchResult

if TYPE_CHECKING:
    from app.trial.service import Trial

# Lo que dice un precio en el resultado de la herramienta. El total y el monto de un pedido de
# ejemplo quedan: los usa el reembolso (y la respuesta igual sale sin montos).
PRICE_KEYS = frozenset(
    {
        "price", "price_max", "on_sale_was", "price_note", "same_variant_price_difference",
        "unit_price", "price_difference", "was", "list_price", "compare_at",
    }
)  # fmt: skip

_CODES = r"US\$|U\$S|AR\$|R\$|USD|ARS|EUR|MXN|CAD|AUD|NZD|GBP|BRL|CLP|COP|UYU|PEN"
_SYMBOL = r"[$€£]"
_NUMBER = r"\d+(?:[.,]\d{3})*(?:[.,]\d{1,2})?"
_WORDS = r"d[oó]lar(?:es)?|dollars?|bucks|pesos?|euros?|reais|reales"
_PRICE_WORD = r"prices?|pricing|precios?|costs?|cuestan?|valen?|total"
_AMOUNT = (
    rf"(?:(?<![\w$])(?:{_CODES})\s?{_SYMBOL}?\s?{_NUMBER}"
    rf"|{_SYMBOL}\s?{_NUMBER}(?:\s?[kK]\b)?"
    rf"|\b{_NUMBER}\s?(?:(?:{_CODES})(?!\w)|{_SYMBOL}|(?:{_WORDS})\b)"
    rf"|\b(?:{_PRICE_WORD})\b\s*(?:is|es|of|de|:)?\s*{_NUMBER}(?!\d)"
    r"(?!\s?(?:k|kt|mm|cm|in|g|gr|oz)\b))"
)
# Un monto. Cuenta solo con moneda o con una palabra de precio al lado: "14K", "5mm", "talle 7"
# o "stock: 3" no son montos.
MONEY = re.compile(_AMOUNT, re.IGNORECASE)
# El monto con lo que lo presenta ("sale", "desde", "entre … y …", ": ", "—") y lo que lo sigue
# ("c/u", "each"): se va todo junto.
_LEAD = (
    r"prices?|precios?|total|costs?|costo|cuestan?|salen?|valen?|it's|is|are|es|son|from|desde"
    r"|between|entre|for|por|at|a|of|de|under|below|over|above|up to|hasta|around|about"
    r"|approx\.?|aprox\.?|menos de|m[aá]s de|only|solo|just|was|antes|now|ahora|on sale"
    r"|en oferta"
)
_CLAUSE = re.compile(
    rf"[ \t]*(?:[:\-–—·|,=][ \t]*)?(?:\b(?:{_LEAD})\b[ \t]*:?[ \t]*)*{_AMOUNT}"
    rf"(?:[ \t]*(?:-|–|—|/|to|a|hasta|and|y|or|o)[ \t]*{_AMOUNT})*"
    r"(?:[ \t]*(?:each|c/u|cada uno|per unit|por unidad)\b)?",
    re.IGNORECASE,
)
_PAREN = re.compile(rf"[ \t]*\([^()\n]*?{_AMOUNT}[^()\n]*?\)", re.IGNORECASE)
_SENTENCE = re.compile(r"(?<=[.!?])[ \t]+")
_WORD = re.compile(r"[^\W\d_]{2,}")

ASKS_PRICE = re.compile(
    r"\b(?:prices?|pricing|costs?|how much|cheap\w*|expensive|budget|precios?|valor|tarifas?"
    r"|cotiz\w*|presupuesto|barat\w*|car[oa]s?|econ[oó]mic\w*"
    r"|cu[aá]nto (?:me )?(?:sale|salen|cuesta|cuestan|vale|valen|est[aá]n?|cobran))\b",
    re.IGNORECASE,
)

NOTE = {
    "en": "Wholesale prices are shown once you sign up with the store: {link}",
    "es": "Los precios mayoristas se ven al registrarte en la tienda: {link}",
}


def asks_price(text: str) -> bool:
    return bool(ASKS_PRICE.search(text))


def note(language: str, link: str) -> str:
    return NOTE["en" if language == "en" else "es"].format(link=link)


def _clean_sentence(sentence: str) -> str:
    text = _PAREN.sub("", sentence)
    text = _CLAUSE.sub("", text)
    text = re.sub(r"[ \t]+([,.;:!?])", r"\1", text)  # "stock ." -> "stock."
    text = re.sub(r"([,;:])(?=[,;:.!?])", "", text)  # ",." -> "."
    text = re.sub(r"^[ \t]*[,;:.\-–—·|][ \t]*", "", text)  # lo que quedó al principio
    text = re.sub(r"[ \t]{2,}", " ", text).strip()
    if not _WORD.search(text) and "://" not in text:
        return ""  # era solo el precio
    if sentence.lstrip()[:1].isupper() and text[:1].islower():
        text = text[0].upper() + text[1:]  # se sacó el principio de la frase
    return text


def _clean_line(line: str) -> str:
    if not MONEY.search(line):
        return line
    bullet = re.match(r"^\s*(?:[-*•]|\d+[.)])\s+", line)
    head = bullet.group(0) if bullet else ""
    body = line[len(head) :]
    sentences = [_clean_sentence(s) if MONEY.search(s) else s for s in _SENTENCE.split(body)]
    kept = " ".join(s for s in sentences if s)
    return f"{head}{kept}" if kept else ""


def strip(message: str) -> tuple[str, bool]:
    """La respuesta sin montos, y si había alguno."""
    if not MONEY.search(message):
        return message, False
    lines: list[str | None] = [
        (_clean_line(line) or None) if MONEY.search(line) else line for line in message.split("\n")
    ]
    text = "\n".join(line for line in lines if line is not None)  # sin las que eran solo precio
    text = re.sub(r"\n{3,}", "\n\n", text).strip()
    while MONEY.search(text):  # lo que la limpieza no reconoció como frase: el monto solo
        text = MONEY.sub("", text)
    return text, True


def reply(customer_text: str, message: str, language: str, link: str) -> str:
    """La respuesta del agente para una prueba mayorista: sin montos y, si se sacó un monto o el
    cliente preguntó el precio, con la nota y el link de registro (una vez)."""
    text, removed = strip(message)
    if (removed or asks_price(customer_text)) and link not in text:
        line = note(language, link)
        text = f"{text}\n\n{line}" if text else line
    return text


def documents(found: list[SearchResult]) -> list[SearchResult]:
    """Los documentos que ve el modelo (páginas del sitio, catálogo) sin montos."""
    return [replace(r, text=MONEY.sub("", r.text)) if MONEY.search(r.text) else r for r in found]


def without_prices(value: Any) -> Any:
    """El resultado de una herramienta sin los precios de los productos."""
    if isinstance(value, dict):
        return {k: without_prices(v) for k, v in value.items() if k not in PRICE_KEYS}
    if isinstance(value, list):
        return [without_prices(v) for v in value]
    return value


def signup_link(trial: "Trial") -> str:
    """El link de registro de la tienda: el que cargó el operador o, si no, el de la plataforma
    de la tienda (Shopify, WooCommerce) o su portada."""
    if trial.signup_url:
        return trial.signup_url
    parts = urlsplit(trial.site_url)
    origin = f"{parts.scheme or 'https'}://{parts.netloc or trial.domain}"
    found = {str(p.get("source") or "") for p in trial.products or []}
    if "shopify_json" in found:
        return f"{origin}/account/register"
    if "woocommerce" in found:
        return f"{origin}/my-account/"
    return f"{origin}/"


def clean_signup(raw: str) -> str:
    """El link de registro del formulario: vacío, o un link http(s) válido."""
    from app.trial.prospect import ProspectError

    value = raw.strip()
    if not value:
        return ""
    if not re.match(r"^https?://", value, re.IGNORECASE):
        if re.match(r"^[a-z][a-z0-9+.\-]*:", value, re.IGNORECASE):
            raise ProspectError("El link de registro tiene que empezar con https://.")
        value = f"https://{value}"
    try:
        parts = urlsplit(value)
        host = parts.hostname or ""
        parts.port  # noqa: B018 — un puerto inválido levanta ValueError
    except ValueError as error:
        raise ProspectError("El link de registro no es válido.") from error
    if re.search(r"\s", value) or "." not in host:
        raise ProspectError("El link de registro no es válido.")
    return value
