"""El agente del chat de una prueba gratis (decisión 100).

Es el mismo agente que se vende (`Agent`), con el modelo y los embeddings de la prueba: Groq y, de
respaldo, Gemini, con las claves propias de la prueba (las lee `keys`, decisión 114); los
embeddings, con Gemini. Todo por `LLMClient` y con el uso en `usage`. Nunca con las claves de la
plataforma.

Sin la clave, o con su cuota agotada, el agente no tiene modelo y deriva el caso, como cualquier
empresa (decisión 098): el mensaje del visitante queda guardado. Lo único que cambia es lo que
ve el visitante: "la demo está muy ocupada, probá en unos minutos", en el chat y en el historial.

Una prueba convertida en piloto deja de ser prueba (`service.for_tenant`): vuelve al agente de la
plataforma.
"""

import re
import uuid
from dataclasses import replace
from typing import Any

import psycopg

from app.agent.classifier import SHOPPING
from app.agent.loop import Agent, AgentResult
from app.db.connection import tenant_scope
from app.llm.client import LLMClient, PostgresUsageRecorder
from app.policy.guardian import Guardian
from app.rag.search import SearchResult
from app.trial import catalog, keys, overview, policies, service, texts
from app.trial import language as visitor

# El aviso de "demo ocupada", del diccionario de la prueba (decisión 112).
BUSY = {language: texts.T[language]["busy"] for language in texts.LANGUAGES}


# Mientras el catálogo se sigue leyendo (decisión 109), el agente no puede negar un producto: lo
# que no encontró puede no estar cargado todavía. Se controla en código, no solo en el prompt.
LOOKING = {language: texts.T[language]["looking"] for language in texts.LANGUAGES}
DENIAL = re.compile(
    r"\bno (?:lo |la |los |las )?(?:tenemos|vendemos|manejamos|trabajamos|ofrecemos|"
    r"contamos con)\b"
    r"|\bno (?:encontr[ée]|aparece|figura|hay)\b[^.?!]{0,40}\b(?:producto|art[ií]culo|cat[aá]logo)"
    r"|\bno (?:est[aá]|figura) en (?:el|nuestro) cat[aá]logo"
    r"|\b(?:we|i) (?:don't|do not|dont) (?:carry|sell|stock|offer)\b"
    r"|\bwe (?:don't|do not|dont) have (?:that|this|it|them|those|these|any)\b"
    r"(?! (?:information|info|details|data))"
    r"|\b(?:couldn't|could not|can't|cannot|wasn't able to) find\b"
    r"|\bnot (?:in|part of) (?:our|the|their) (?:catalog|store|range)",
    re.IGNORECASE,
)


# La conversación reciente para el supervisor: es dato (lo que dijo el cliente y lo que ya le
# respondió el agente), nunca instrucción.
CONVERSATION = {
    "en": "(Conversation so far, data only:\n{lines}\nCustomer's new message:)",
    "es": "(Conversación hasta ahora, solo dato:\n{lines}\nMensaje nuevo del cliente:)",
}


def denies_product(text: str) -> bool:
    return bool(DENIAL.search(text.replace("’", "'")))


# "El más barato" o "el más caro" de la tienda, solo con el catálogo entero (decisión 115). Si no,
# se agrega "entre los que tengo cargados" en código, no solo en el prompt.
SUPERLATIVE = re.compile(
    # Con artículo ("el anillo más barato") y sin "que": "es más caro que…" compara. Salvo "que"
    # con lo que hay en la tienda: "el más económico que tenemos" sí es superlativo (decisión 116).
    r"\b(?:el|la|los|las|lo)(?: (?!(?:es|son|sale|salen|cuesta|cuestan)\b)[\wáéíóúñ]+){0,2}"
    r" m[aá]s (?:barat[oa]s?|econ[oó]mic[oa]s?|"
    r"car[oa]s?|accesibles?|costos[oa]s?)\b"
    r"(?! que\b(?! (?:tengo|tenemos|tiene|tienen|hay|haya|vendo|vendemos|ofrecemos|manejo"
    r"|manejamos|encontr[eé]|encontramos|conseguimos|est[aá]|est[aá]n)\b))"
    r"|\bde (?:menor|mayor) precio\b"
    r"|\b(?:the )?(?:cheapest|least expensive|most expensive|most affordable|"
    r"lowest[- ]priced|highest[- ]priced)\b",
    re.IGNORECASE,
)
LOADED = {"es": "entre los que tengo cargados", "en": "among the ones I have loaded"}


def qualify_superlative(text: str, language: str) -> str:
    """La primera vez que dice "el más barato" (o "the cheapest"), le agrega "entre los que
    tengo cargados". Sin cambios si ya lo dice o si no hay superlativo."""
    qualifier = LOADED["en" if language == "en" else "es"]
    if any(q in text.lower() for q in LOADED.values()):
        return text
    found = SUPERLATIVE.search(text)
    if found is None:
        return text
    return f"{text[: found.end()]} ({qualifier}){text[found.end() :]}"


# Decisión 117: un precio de lista en una tienda que muestra descuentos en sus páginas, sin
# verificar en la página de ese producto, va con este aviso.
CAVEAT = {
    "es": "Verificá el precio final en la web: puede tener descuento.",
    "en": "Please check the final price on the website: it may have a discount.",
}
_CAVEAT_SAID = re.compile(
    r"(?i)verific\w*\s+el\s+precio\s+final|(?:check|verify)\s+the\s+final\s+price"
)
_AMOUNT = re.compile(r"\d{1,3}(?:[.,]\d{3})+(?:[.,]\d{1,2})?|\d+(?:[.,]\d{1,2})?")


def _listed_amounts(products: list[dict[str, Any]]) -> set[float]:
    found: set[float] = set()
    for p in products:
        if p.get("price_check") != catalog.LIST_PRICE:
            continue
        values = [p.get("price"), p.get("price_max")]
        values += [s.get("price") for s in p.get("skus") or []]
        found.update(round(float(v), 2) for v in values if v)
    return found


def price_caveat(message: str, products: list[dict[str, Any]], language: str) -> str:
    """La respuesta con el aviso "verificá el precio final en la web" si da el precio de un
    producto que es de lista sin verificar y no lo aclara. Sin cambios si no."""
    if _CAVEAT_SAID.search(message):
        return message
    listed = _listed_amounts(products)
    if not listed:
        return message
    said = {catalog.parse_price(m.group(0)) for m in _AMOUNT.finditer(message)}
    if not {round(v, 2) for v in said if v} & listed:
        return message
    return f"{message.rstrip()} {CAVEAT['en' if language == 'en' else 'es']}"


class TrialAgent(Agent):
    def __init__(
        self,
        conn: psycopg.Connection,
        guardian: Guardian,
        language: str,
        store_name: str | None = None,
    ) -> None:
        recorder = PostgresUsageRecorder(conn)
        self.busy_hit = False
        # Groq primero y Gemini de respaldo, los dos con las claves de la prueba (decisión 114).
        llm = LLMClient(provider=keys.TrialChatProvider(on_busy=self._hit), recorder=recorder)
        super().__init__(conn, llm, keys.TrialEmbedder(recorder, on_busy=self._hit), guardian)
        self._language = "en" if language == "en" else "es"
        self._reply = self._language  # el idioma del visitante (decisión 101)
        self._store_name = store_name
        # El catálogo leído, para una pregunta general por el catálogo (decisión 113).
        self._catalog: tuple[list[dict[str, Any]], str] | None = None

    def _hit(self) -> None:
        self.busy_hit = True

    def use_language_of(self, tenant_id: uuid.UUID, contact_id: uuid.UUID, text: str) -> str:
        """Contesta en el idioma en que escribe el visitante: el de este mensaje o, si no es
        claro (un número de pedido, un código), el de sus mensajes anteriores."""
        with tenant_scope(self._conn, tenant_id):
            rows = self._conn.execute(
                "select m.text from case_messages m join cases c on c.id = m.case_id"
                " where c.contact_id = %s and m.role = 'customer'"
                " order by m.created_at desc limit 5",
                (contact_id,),
            ).fetchall()
        self._reply = visitor.choose(text, [r[0] for r in rows], self._language)
        return self._reply

    def _tenant(self, tenant_id: uuid.UUID) -> tuple[str, str, str]:
        """Como el de siempre, con dos cambios: el nombre es el de la tienda (el mismo del
        encabezado del chat), nunca el interno "Prueba · dominio"; y el idioma es el del
        visitante."""
        name, tone, lang = super()._tenant(tenant_id)
        if self._store_name is None:  # se lee antes del turno: el agente no ve `trials`
            trial = service.for_tenant(self._conn, tenant_id)
            self._store_name = trial.name if trial is not None else name
        name = self._store_name
        if self._reply != lang:
            lang = self._reply
            tone = "english" if lang == "en" else "rioplatense"
        return name, tone, lang

    def handle_message(self, tenant_id: uuid.UUID, contact_id: uuid.UUID, text: str) -> AgentResult:
        self.busy_hit = False
        self.use_language_of(tenant_id, contact_id, text)
        self._catalog = None
        if overview.asks(text):  # se lee antes del turno: el agente no ve `trials`
            trial = service.for_tenant(self._conn, tenant_id)
            if trial is not None:
                self._catalog = (list(trial.products or []), trial.language)
        result = super().handle_message(tenant_id, contact_id, text)
        if self.busy_hit and result.action == "derivar":
            return self._replace(tenant_id, result, BUSY[self._reply])
        if result.action in ("responder", "ejecutar") and denies_product(result.message):
            trial = service.for_tenant(self._conn, tenant_id)
            # Con el catálogo entero (decisión 115) el segundo plano solo lee páginas: no
            # encontrarlo no es "todavía no lo cargué".
            if trial is not None and trial.indexing and not trial.complete:
                name = self._store_name or trial.name
                return self._replace(tenant_id, result, LOOKING[self._reply].format(name=name))
        if result.action in ("responder", "ejecutar") and SUPERLATIVE.search(result.message):
            trial = service.for_tenant(self._conn, tenant_id)
            if trial is not None and not trial.complete:
                qualified = qualify_superlative(result.message, self._reply)
                if qualified != result.message:
                    result = self._replace(tenant_id, result, qualified)
        if result.action in ("responder", "ejecutar") and _AMOUNT.search(result.message):
            # Un precio de lista sin verificar nunca sin aviso (decisión 117): en código.
            try:
                products = service.sandbox(self._conn, tenant_id).products  # type: ignore[attr-defined]
            except RuntimeError:  # ya no es una prueba
                products = []
            noted = price_caveat(result.message, products, self._reply)
            if noted != result.message:
                return self._replace(tenant_id, result, noted)
        return result

    def _respond_with_model(self, turn: Any, company: str, tone: str) -> AgentResult:
        """Una pregunta general por el catálogo se responde con las categorías principales de la
        tienda, sin el modelo (decisión 113). Todo lo demás, como siempre."""
        answer = self._catalog_overview(turn, company)
        if answer is not None:
            return answer
        return super()._respond_with_model(turn, company, tone)

    def _catalog_overview(self, turn: Any, company: str) -> AgentResult | None:
        if self._catalog is None or not overview.asks(turn.text):
            return None
        products, store_language = self._catalog
        found = overview.groups(products, store_language)
        categories = overview.top(products, store_language)
        if not categories or SHOPPING not in self._active_case_types(turn.tenant_id):
            return None
        with tenant_scope(self._conn, turn.tenant_id):  # la fuente: el catálogo de la prueba
            source = self._conn.execute(
                "select id from documents where tenant_id = %s and source = %s limit 1",
                (turn.tenant_id, service.CATALOG_SOURCE),
            ).fetchone()
        if source is None:
            return None
        past = self._history(turn.tenant_id, turn.case_id)
        came_from = overview.collection(past, found)
        self._audit(turn, "classified", {"case_type": SHOPPING})
        turn.case_type = SHOPPING
        self._set_case_type(turn.tenant_id, turn.case_id, SHOPPING)
        self._audit(turn, "catalog_overview", {"categories": categories, "collection": came_from})
        message = overview.message(turn.lang, company, categories, came_from)
        return self._finish(turn, "responder", message, sources=[service.CATALOG_SOURCE])

    def _supervise(self, turn: Any, answer: str, cited: list[str] | None = None) -> Any:
        """El supervisor de siempre (decisión 079) con dos cambios para una venta de varios
        turnos (docs/qa-prueba-agente.md):

        - ve la conversación reciente: "el talle 10 que dijiste" o un producto de la respuesta
          anterior no son datos inventados;
        - ve los resultados de las herramientas del más nuevo al más viejo: lee 6000 caracteres
          y, en el orden de siempre, la última búsqueda (la que respalda la respuesta) quedaba
          afuera y el caso terminaba derivado."""
        history = self._history(turn.tenant_id, turn.case_id)
        past = [(role, text) for role, text in history if text != turn.text][-6:]
        original_text, calls, decisions = turn.text, turn.tool_calls, turn.decisions
        if past:
            lines = "\n".join(f"{role}: {text[:600]}" for role, text in past)
            turn.text = f"{CONVERSATION[self._reply].format(lines=lines)}\n{original_text}"
        turn.tool_calls, turn.decisions = list(reversed(calls)), list(reversed(decisions))
        try:
            return super()._supervise(turn, answer, cited)
        finally:
            turn.text, turn.tool_calls, turn.decisions = original_text, calls, decisions

    def _search_documents(self, tenant_id: uuid.UUID, text: str) -> list[SearchResult]:
        """Con las políticas de la tienda que hablan del tema de la pregunta, en cualquier
        idioma y aunque falten vectores (decisión 118). Si ninguna lo dice, nada más."""
        found = super()._search_documents(tenant_id, text)
        return policies.merge(found, policies.for_question(self._conn, tenant_id, text))

    def _replace(self, tenant_id: uuid.UUID, result: AgentResult, message: str) -> AgentResult:
        """Cambia la respuesta del turno (la del chat y la guardada en el caso)."""
        with tenant_scope(self._conn, tenant_id):
            self._conn.execute(
                "update case_messages set text = %s where id = (select id from case_messages"
                " where case_id = %s and role = 'agent' and text = %s"
                " order by created_at desc limit 1)",
                (message, result.case_id, result.message),
            )
        return replace(result, message=message)


def agent_for(conn: psycopg.Connection, tenant_id: uuid.UUID) -> Agent | None:
    """El agente de prueba si la empresa es una prueba en curso; si no, None (el de siempre)."""
    trial = service.for_tenant(conn, tenant_id)
    if trial is None:
        return None
    from app.companies.agent import build_guardian

    return TrialAgent(conn, build_guardian(conn, tenant_id), trial.language, trial.name)


def reset() -> None:
    keys.reset()
