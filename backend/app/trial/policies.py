"""Las políticas de la tienda en la conversación de la prueba gratis (decisión 118).

La búsqueda híbrida sola falla en la prueba cuando faltan vectores (el segundo plano que los
completa no corrió o el embedder no respondió): la búsqueda por texto no une "¿Hacen envíos?"
con una "Shipping policy" en inglés. Acá, una pregunta de envíos, devoluciones, pagos o
garantía trae los fragmentos de las políticas de ese tipo que hablan del tema, por palabras en
castellano y en inglés, sin vectores.

Si ninguna política habla del tema (por ejemplo, los medios de pago), no trae nada: el agente no
tiene qué citar, no inventa y ofrece pasar con una persona. Solo para la prueba: en la versión
paga, las políticas son las que carga la empresa.
"""

import re
import uuid

import psycopg

from app.db.connection import tenant_scope
from app.rag.search import SearchResult

# El tema de la pregunta, en castellano o en inglés.
QUESTION = {
    "shipping": re.compile(
        r"env[ií]o|env[ií]a[ns]?\b|mand[aá]n|despach|entreg|lleg[ae]n?\b|demora|tarda"
        r"|\bship|deliver|arriv",
        re.I,
    ),
    "returns": re.compile(
        r"devol|devuelv|reembols|\bcambi(?:o|ar|an)\b|refund|\breturn|exchange", re.I
    ),
    "payments": re.compile(
        r"\bpag(?:o|os|ar|an|ue)\b|medios? de pago|tarjeta|cuotas|transferencia|efectivo"
        r"|mercado ?pago|paypal|payment|\bpay\b|credit|debit|installment|cash",
        re.I,
    ),
    "warranty": re.compile(r"garant|warrant", re.I),
}
# Lo mismo en el texto de la política: un fragmento que no habla del tema no se trae.
TEXT = {
    "shipping": re.compile(r"env[ií]o|entrega|despach|correo|\bship|deliver|courier", re.I),
    "returns": re.compile(r"devol|reembols|\bcambio|refund|\breturn|exchange", re.I),
    "payments": QUESTION["payments"],
    "warranty": QUESTION["warranty"],
}
# Las páginas que responden cada tema, en orden (el tipo, de `build.policy_kind`).
KINDS = {
    "shipping": ("shipping", "faq", "terms"),
    "returns": ("returns", "faq", "warranty", "terms"),
    # Sin términos: la plantilla de Shopify nombra "credit card" en un párrafo de facturación sin
    # decir qué medios acepta la tienda, y el modelo lo tomaba como respuesta.
    "payments": ("payments", "faq"),
    "warranty": ("warranty", "returns", "faq", "terms"),
}
_URL = re.compile(r"https?://[^\s()]+")
LIMIT = 4  # fragmentos de políticas que se suman a la búsqueda
PER_DOCUMENT = 2


def topics(question: str) -> list[str]:
    return [name for name, pattern in QUESTION.items() if pattern.search(question)]


def _kind(source: str, title: str) -> str | None:
    from app.trial.build import policy_kind

    found = _URL.search(title)
    return policy_kind(found.group(0) if found else "/" + source.replace("_", "-"), title)


def for_question(
    conn: psycopg.Connection, tenant_id: uuid.UUID, question: str, limit: int = LIMIT
) -> list[SearchResult]:
    """Los fragmentos de las políticas que hablan del tema de la pregunta (con el link de la
    página en el título), o [] si no es una pregunta de políticas o ninguna lo dice."""
    wanted = topics(question)
    if not wanted:
        return []
    with tenant_scope(conn, tenant_id):
        rows = conn.execute(
            "select c.id, c.document_id, d.title, d.source, c.text from chunks c"
            " join documents d on d.tenant_id = c.tenant_id and d.id = c.document_id"
            " order by d.source, c.id"
        ).fetchall()
    scored: list[tuple[int, int, int, SearchResult]] = []
    for chunk_id, document_id, title, source, text in rows:
        kind = _kind(str(source), str(title))
        for topic in wanted:
            if kind not in KINDS[topic]:
                continue
            hits = len(TEXT[topic].findall(str(text)))
            if hits:
                rank = KINDS[topic].index(kind)
                result = SearchResult(chunk_id, document_id, title, source, text, 0.0)
                scored.append((wanted.index(topic), rank, -hits, result))
                break
    scored.sort(key=lambda item: item[:3])
    chosen: list[SearchResult] = []
    per_document: dict[uuid.UUID, int] = {}
    for *_, result in scored:
        if per_document.get(result.document_id, 0) >= PER_DOCUMENT:
            continue
        per_document[result.document_id] = per_document.get(result.document_id, 0) + 1
        chosen.append(result)
        if len(chosen) == limit:
            break
    return [
        SearchResult(r.chunk_id, r.document_id, r.title, r.source, r.text, 1.0 / (n + 1))
        for n, r in enumerate(chosen)
    ]


def merge(searched: list[SearchResult], found: list[SearchResult]) -> list[SearchResult]:
    """Las políticas primero y después lo que trajo la búsqueda, sin repetir fragmentos."""
    taken = {r.chunk_id for r in found}
    return [*found, *(r for r in searched if r.chunk_id not in taken)]
