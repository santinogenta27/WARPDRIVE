"""Las categorías de la tienda ante una pregunta general por el catálogo (decisión 113).

"¿Qué productos tenés?" o "what do you sell?" se responde con las categorías principales del
catálogo leído (hasta 6, sin precios) y una pregunta por lo que busca. Si la conversación venía de
una colección, la menciona antes en una línea. Sin dependencias del agente: lo usa `TrialAgent`.
"""

import re
import unicodedata
from collections import Counter
from typing import Any

from app.trial import catalog, texts

MAX = 6  # categorías que se muestran
FLOOR = 2  # con menos, la pregunta sigue por el camino de siempre (el modelo)

_FILLER = (
    r"(?:hola|hi|hello|hey|ok|okay|bueno|dale|genial|perfecto|great|cool|nice|thanks|gracias|"
    r"y|and|so)"
)
_PLACE = (
    r"(?:aca|aqui|here|ahi|en\s+la\s+tienda|en\s+tu\s+tienda|en\s+la\s+web|en\s+general|ustedes|"
    r"in\s+(?:the|your)\s+(?:store|shop)|on\s+(?:the|your)\s+(?:site|website)|in\s+general|then|"
    r"entonces|you\s+guys)"
)
_ASKS = re.compile(
    rf"^(?:{_FILLER}[\s,!.]+)*"
    r"(?:"
    # castellano: "qué productos tenés", "qué venden", "qué más venden", "qué otras cosas tienen"
    r"(?:y\s+)?que\s+(?:mas\s+|otr[oa]s\s+)?(?:productos|cosas|articulos)?\s*(?:mas\s+)?"
    r"(?:tenes|tienen|tienes|venden|vendes|vende|hay|ofrecen|manejan)(?:\s+mas)?"
    # inglés: "what do you sell", "what products do you have", "what else does the store sell"
    r"|what\s+(?:else\s+|other\s+)?(?:kinds?\s+of\s+|types?\s+of\s+|sort\s+of\s+)?"
    r"(?:products|items|things|stuff)?\s*(?:else\s+)?(?:do|does|can)\s+"
    r"(?:you|you\s+guys|y'?all|the\s+store|this\s+store|your\s+store|it)\s+"
    r"(?:have|sell|carry|offer|stock)(?:\s+else)?"
    r")"
    rf"(?:\s+{_PLACE})*\s*[?!.]*$"
)


def plain(text: str) -> str:
    text = unicodedata.normalize("NFKD", text.lower().replace("’", "'"))
    return "".join(c for c in text if not unicodedata.combining(c))


def asks(text: str) -> bool:
    """¿El mensaje entero es una pregunta general por el catálogo?"""
    cleaned = re.sub(r"[¿¡]", "", plain(text)).strip()
    return bool(_ASKS.match(re.sub(r"\s+", " ", cleaned)))


def _sold(p: dict[str, Any]) -> bool:
    """Lo que no se vende (tarjetas de regalo, protección de envío) no es una categoría."""
    name, category = str(p.get("name") or ""), str(p.get("category") or "")
    return bool(name) and not (
        catalog.GIFT_CARD.search(name)
        or catalog.GIFT_CARD.search(category)
        or catalog.NOT_FOR_SALE.search(name)
        or "package_protection" in category.lower()
    )


def _category(p: dict[str, Any]) -> str:
    value = re.sub(r"\s+", " ", str(p.get("category") or "")).strip()
    if not value or "," in value or "_" in value or len(value) > 40:
        return ""
    return value[0].upper() + value[1:]


# Primeras palabras que no son una categoría ("Pack x 10", "Set de regalo"): se descartan.
_GENERIC = frozenset(
    "pack set kit combo bundle box boxe caja mini new nuevo nueva promo promocion oferta sale "
    "gift regalo lote surtido variedad assorted deal special especial edicion edition limited "
    "limitada sample muestra outlet liquidacion descuento discount duo trio item articulo "
    "producto product super mega mix".split()
)


def _generic(word: str) -> bool:
    word = plain(word)
    singular = word[:-1] if word.endswith("s") and len(word) > 3 else word
    return word in _GENERIC or singular in _GENERIC


def _head(p: dict[str, Any], language: str) -> str:
    """La primera palabra del nombre corto, en plural ("Estampita" → "Estampitas"). Si es una
    palabra genérica ("Pack", "Set", "Kit"), el producto no aporta una categoría."""
    short = str(p.get("short") or catalog.short_name(str(p.get("name") or "")))
    word = next((w for w in re.findall(r"[^\W\d_]+", short) if len(w) >= 3), "")
    if not word or _generic(word):
        return ""
    word = word[0].upper() + word[1:]
    if language == "en":
        return word if word.lower().endswith("s") else f"{word}s"
    last = word[-1].lower()
    if last in "aeiou":
        return f"{word}s"
    return f"{word}es" if last in "nlrd" else word  # "Invitacion" → "Invitaciones"


def groups(products: list[dict[str, Any]], language: str) -> list[tuple[str, list[dict[str, Any]]]]:
    """(categoría, productos), de la que más tiene a la que menos. Las del catálogo; si más de la
    mitad de los productos no tiene categoría, las primeras palabras de los nombres."""
    items = [p for p in products if _sold(p)]
    by_category = sum(1 for p in items if _category(p)) * 2 >= len(items)
    found: dict[str, list[dict[str, Any]]] = {}
    labels: dict[str, Counter[str]] = {}
    for p in items:
        label = _category(p) if by_category else _head(p, language)
        if not label:
            continue
        key = plain(label)
        found.setdefault(key, []).append(p)
        labels.setdefault(key, Counter())[label] += 1
    minimum = 1 if by_category else 2  # un nombre suelto no es un grupo
    ordered = sorted(found.items(), key=lambda kv: -len(kv[1]))  # estable: empata por orden
    return [
        (labels[key].most_common(1)[0][0], members)
        for key, members in ordered
        if len(members) >= minimum
    ]


def top(products: list[dict[str, Any]], language: str) -> list[str]:
    """Las categorías principales (hasta MAX). Menos de FLOOR: ninguna."""
    found = [label for label, _ in groups(products, language)][:MAX]
    return found if len(found) >= FLOOR else []


def _stem(label: str) -> str:
    word = plain(label)
    return word[:-1] if word.endswith("s") and len(word) > 3 else word


def collection(
    past: list[tuple[str, str]], found: list[tuple[str, list[dict[str, Any]]]]
) -> str | None:
    """La colección de la que venía la conversación: la categoría de los productos que nombró la
    última respuesta del agente, o la que se nombró en los últimos mensajes."""
    last_agent = next((plain(t) for role, t in reversed(past) if role == "asistente"), "")
    # Solo lo que escribió el cliente: una respuesta con todas las categorías no es una colección.
    recent = [plain(t) for role, t in past[-4:] if role == "cliente"]
    votes: Counter[str] = Counter()
    for label, members in found:
        for p in members:
            name = plain(str(p.get("short") or p.get("name") or ""))
            if len(name) >= 4 and name in last_agent:
                votes[label] += 2
        stem = re.escape(_stem(label))
        if stem and any(re.search(rf"\b{stem}", text) for text in recent):
            votes[label] += 1
    ranked = votes.most_common(2)
    if not ranked or (len(ranked) == 2 and ranked[0][1] == ranked[1][1]):
        return None  # sin una colección clara, no se menciona ninguna
    return ranked[0][0]


def message(
    language: str, store: str, categories: list[str], from_collection: str | None = None
) -> str:
    t = texts.T["en" if language == "en" else "es"]
    lines = []
    if from_collection:
        lines.append(t["overview_collection"].format(collection=from_collection, store=store))
    lines.append(t["overview_intro"].format(store=store))
    lines += [f"- {c}" for c in categories]
    lines.append(t["overview_ask"])
    return "\n".join(lines)
