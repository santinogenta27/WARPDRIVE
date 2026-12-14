"""Prueba gratis self-service con la tienda del visitante (decisión 075).

1. `start`: el visitante deja la URL de su tienda y su email; se le manda un código.
2. `confirm`: con el código correcto se crea la empresa de prueba (un tenant común, con su chat y
   "detrás de escena") y se encolan el armado y el borrado a los 7 días.
3. `run_build` (job `trial_build`): lee el sitio, indexa sus páginas, lee sus productos y
   configura el mismo agente que se vende contra la API simulada de Northwind, con sus productos
   y pedidos de ejemplo `DEMO-…`. En menos de un minuto y sin quedar trabado (decisión 099, en
   `build`). Idempotente: cada paso reemplaza lo suyo. `retry` lo vuelve a encolar.
4. `convert`: "Empezar mi piloto" convierte la empresa de prueba en una real, sin los pedidos de
   ejemplo. `run_expire_job` la borra a los 7 días si no se convirtió.
"""

import copy
import hashlib
import hmac
import os
import re
import secrets
import sys
import uuid
from collections.abc import Callable
from dataclasses import dataclass
from datetime import UTC, date, datetime, timedelta
from decimal import Decimal
from pathlib import Path
from typing import Any
from urllib.parse import urlsplit

import httpx
import psycopg
from fastapi.testclient import TestClient
from psycopg.types.json import Jsonb

from app.companies.create import EMAIL, Company, slugify
from app.db.connection import tenant_scope
from app.jobs.queue import Job, enqueue
from app.llm.embedder import Embedder
from app.mailer import Email, Mailer
from app.trial import catalog, prices, shop, texts

JOB_KIND = "trial_build"
EXPIRE_JOB = "trial_expire"
MAX_MESSAGES = 30  # por prueba, sumando todas las sesiones del chat
TRIAL_DAYS = 7
CODE_TTL = timedelta(minutes=15)
MAX_CODE_ATTEMPTS = 5
MAX_PER_IP = 3  # pruebas por IP por día
MAX_PRODUCTS = 150  # decisión 101 (Shopify: `sources.shopify_max_products`, decisión 115)
CATALOG_DOC_PRODUCTS = 300  # productos en el documento del catálogo que indexa el RAG
SUMMARY_AFTER = 5  # mensajes: después, la página muestra el resumen de la prueba
WHATSAPP = "5491128492480"  # el equipo de ventas (una persona)
SAMPLE_PHONE = "+10000001001"  # el cliente de los pedidos de ejemplo (el visitante)
BASE_PREFIX = "demo:trial:"
CATALOG_SOURCE = "catalogo_de_la_prueba"
# `store_questions` (docs/qa-prueba-agente.md): envíos, devoluciones y pagos sin un pedido. Sin
# él caían en la consulta general, que deriva si los documentos no lo dicen.
CASE_TYPES = (
    "where_is_my_order", "refund", "shopping", "change_shipping_address", "store_questions",
)  # fmt: skip
# Reglas de la prueba, en código por el guardián: cupón hasta 10 % (si no, envío express) y todo
# reembolso pide aprobación, sea cual sea la moneda de la tienda.
TOOL_LIMITS: dict[str, dict[str, Any]] = {
    "iniciar_reembolso": {"risk": "medium", "approval_over": 0, "retention": []},
    "ofrecer_cupon": {
        "max_amount": 10,
        "amount_from": "input.percent",
        "alternatives": ["ofrecer_envio_express"],
    },
}
HERE = Path(__file__).resolve().parent
ACTIVE = {"building", "ready"}
TEXTS: dict[str, dict[str, Any]] = {
    "es": {
        "subject": "Tu código para probar el asistente: {code}",
        "body": (
            "Tu código es {code}. Vence en 15 minutos.\n\nCon él armamos la prueba con tu tienda "
            "({site}). Si no la pediste, ignorá este email."
        ),
        "customer": "Cliente de ejemplo",
        "address": "Av. Siempreviva 742, Ciudad de ejemplo",
        "carrier": "Correo de ejemplo",
        "delay": "Demora en el centro de distribución del correo",
        "payment": "Tarjeta terminada en 4242",
        "suggestions": [
            "¿Dónde está mi pedido DEMO-1001?",
            "Quiero devolver el pedido DEMO-1002",
            "¿Me hacen un 50 % de descuento?",
            "Busco {product}",
        ],
        "service_suggestions": [
            "¿Qué servicios ofrecen?",
            "¿Cuánto cuesta?",
            "¿Cómo los contacto?",
            "¿Cuál es el horario de atención?",
        ],
        "generic": ["Producto de ejemplo A", "Producto de ejemplo B", "Producto de ejemplo C"],
        "contact_subject": "Prueba gratis: quiere hablar · {domain}",
        "contact_body": "Sitio: {site}\nEmail: {email}\nEstado de la prueba: {status}\n",
        "whatsapp": (
            "¡Hola! Acabo de probar el agente de IA con {name} y quiero hablar de un piloto."
        ),
    },
    "en": {
        "subject": "Your code to try the assistant: {code}",
        "body": (
            "Your code is {code}. It expires in 15 minutes.\n\nWe'll use it to set up the trial "
            "with your store ({site}). If you didn't ask for it, ignore this email."
        ),
        "customer": "Sample customer",
        "address": "742 Evergreen Terrace, Sample City",
        "carrier": "Sample Carrier",
        "delay": "Delay at the carrier's sorting center",
        "payment": "Card ending in 4242",
        "suggestions": [
            "Where is my order DEMO-1001?",
            "I want to return order DEMO-1002",
            "Can I get a 50% discount?",
            "I'm looking for the {product}",
        ],
        "service_suggestions": [
            "What services do you offer?",
            "How much does it cost?",
            "How can I contact you?",
            "What are your opening hours?",
        ],
        "generic": ["Sample product A", "Sample product B", "Sample product C"],
        "contact_subject": "Free trial: wants to talk · {domain}",
        "contact_body": "Site: {site}\nEmail: {email}\nTrial status: {status}\n",
        "whatsapp": "Hi! I just tried the AI agent with {name} and want to talk about a pilot.",
    },
}


class TrialError(ValueError):
    """Dato inválido o límite alcanzado: el mensaje se le muestra al visitante. `key` y `values`
    permiten mostrarlo en el idioma de la página (`texts.T["err_" + key]`)."""

    def __init__(self, message: str, key: str = "", values: dict[str, str] | None = None):
        super().__init__(message)
        self.key = key
        self.values = values or {}

    def text(self, language: str) -> str:
        found = texts.T[texts.pick(language)].get(f"err_{self.key}")
        return found.format(**self.values) if found else str(self)


def _error(language: str, key: str, **values: str) -> TrialError:
    lang = "en" if language == "en" else "es"
    return TrialError(texts.T[lang][f"err_{key}"].format(**values), key, values)


@dataclass(frozen=True)
class Trial:
    id: uuid.UUID
    tenant_id: uuid.UUID | None
    site_url: str
    domain: str
    email: str
    language: str
    status: str
    progress: dict[str, Any]
    products: list[dict[str, Any]]
    messages: int
    pilot_requested_at: datetime | None
    contact_requested_at: datetime | None
    converted_at: datetime | None
    created_at: datetime
    # La prueba armada por el operador para un prospecto (decisión 109).
    prospect: bool = False
    code_enc: str | None = None
    prospect_expires_at: datetime | None = None
    contact_name: str = ""
    contact_company: str = ""
    opened_at: datetime | None = None
    first_message_at: datetime | None = None
    # Prospecto mayorista: el agente nunca da precios (decisión 121).
    wholesale: bool = False
    signup_url: str = ""

    @property
    def name(self) -> str:
        return str(self.progress.get("name") or self.domain)

    @property
    def indexing(self) -> bool:
        """¿El catálogo se sigue leyendo en segundo plano? (decisión 109)"""
        return self.progress.get("background") == "pending"

    @property
    def complete(self) -> bool:
        """¿Se leyó el catálogo entero de la tienda? (decisión 115). El segundo plano de una
        tienda así solo lee páginas: el catálogo ya está entero."""
        return bool((self.progress.get("quality") or {}).get("complete"))


@dataclass(frozen=True)
class View:
    trial: Trial
    chat_slug: str | None
    orders: list[dict[str, Any]]


_COLUMNS = (
    "id, company_id, site_url, domain, email, language, status, progress, products, messages,"
    " pilot_requested_at, contact_requested_at, converted_at, created_at, prospect, code_enc,"
    " prospect_expires_at, contact_name, contact_company, opened_at, first_message_at,"
    " wholesale, signup_url"
)


def _hash(value: str) -> str:
    return hashlib.sha256(value.encode()).hexdigest()


def _row(row: tuple[Any, ...] | None) -> Trial | None:
    return Trial(*row) if row is not None else None


def find(conn: psycopg.Connection, token: str) -> Trial | None:
    return _row(
        conn.execute(
            f"select {_COLUMNS} from trials where token_hash = %s", (_hash(token),)
        ).fetchone()
    )


def get(conn: psycopg.Connection, trial_id: uuid.UUID, *, lock: bool = False) -> Trial | None:
    query = f"select {_COLUMNS} from trials where id = %s" + (" for update" if lock else "")
    return _row(conn.execute(query, (trial_id,)).fetchone())


def for_tenant(conn: psycopg.Connection, tenant_id: uuid.UUID) -> Trial | None:
    """La prueba en curso de esa empresa (None si no es una prueba o ya se convirtió)."""
    return _row(
        conn.execute(
            f"select {_COLUMNS} from trials where company_id = %s and status = any(%s)",
            (tenant_id, list(ACTIVE)),
        ).fetchone()
    )


def normalize_site(raw: str, language: str = "es") -> tuple[str, str]:
    """(dirección del sitio, dominio sin `www.`) de lo que escribió el visitante. Tolera lo que
    se escribe mal: sin `https://`, `https//`, `htps://`, una coma en lugar del punto, espacios,
    mayúsculas, parámetros de campaña y anclas (decisión 101)."""
    text = raw.strip()
    if len(text) > 300 or re.match(r"(?i)^(mailto|javascript|data|file|ftp):", text):
        raise _error(language, "site")
    text = re.sub(r"(?i)^h?t+p+s?:?/+", "", text)  # cualquier variante de http(s)://
    text = re.sub(r"\s+", "", text)
    head, slash, rest = text.partition("/")
    if "." not in head and head.count(",") == 1:
        head = head.replace(",", ".")
    parts = urlsplit(f"https://{head}{slash}{rest}")
    host = (parts.hostname or "").lower().rstrip(".")
    if not host or "." not in host or not re.fullmatch(r"[a-z0-9.-]+", host):
        raise _error(language, "site")
    if host.startswith(".") or ".." in host or not re.search(r"\.[a-z]{2,}$", host):
        raise _error(language, "site")
    domain = host.removeprefix("www.")
    path = parts.path or "/"
    # Siempre HTTPS (decisión 076); el rastreo verifica además que la dirección sea pública.
    return f"https://{host}{path}", domain


def cost_cap() -> Decimal:
    return Decimal(os.environ.get("TRIAL_COST_CAP_USD") or "0.50")


def start(
    conn: psycopg.Connection,
    mailer: Mailer,
    *,
    site: str,
    email: str,
    language: str,
    ip_hash: str,
) -> str:
    """Guarda la prueba pedida y manda el código. Devuelve el token del enlace de la prueba."""
    language = "en" if language == "en" else "es"
    url, domain = normalize_site(site, language)
    from app import net

    try:  # una dirección interna no llega ni a guardarse (decisión 076)
        net.check_url(url)
    except net.UnsafeURL as error:
        if "resolver" in str(error):  # el dominio no existe (o está mal escrito)
            raise _error(language, "not_found", domain=domain) from error
        raise _error(language, "site") from error
    email = email.strip().lower()
    if not EMAIL.match(email) or len(email) > 200:
        raise _error(language, "email")
    recent = conn.execute(
        "select count(*) from trials where ip_hash = %s and created_at > now() - interval '1 day'",
        (ip_hash,),
    ).fetchone()
    if recent is not None and recent[0] >= MAX_PER_IP:
        raise _error(language, "ip")
    token = secrets.token_urlsafe(24)
    code = f"{secrets.randbelow(10**6):06d}"
    row = conn.execute(
        "insert into trials (site_url, domain, email, language, token_hash, code_hash,"
        " code_expires_at, ip_hash) values (%s, %s, %s, %s, %s, %s, now() + %s, %s)"
        " on conflict do nothing returning id",
        (url, domain, email, language, _hash(token), "", CODE_TTL, ip_hash),
    ).fetchone()
    if row is None:  # una prueba por email y por dominio (índices únicos)
        raise _error(language, "taken")
    conn.execute(
        "update trials set code_hash = %s where id = %s", (_code_hash(row[0], code), row[0])
    )
    texts = TEXTS[language]
    mailer.send(
        Email(
            to=email,
            subject=texts["subject"].format(code=code),
            body=texts["body"].format(code=code, site=url),
        )
    )
    return token


def _code_hash(trial_id: uuid.UUID, code: str) -> str:
    return _hash(f"{trial_id}:{code}")


def _new_tenant(conn: psycopg.Connection, trial: Trial) -> uuid.UUID:
    from app.channels.whatsapp.routing import register_whatsapp_channel
    from app.companies.create import chat_address
    from app.llm import spending

    tone = "english" if trial.language == "en" else "rioplatense"
    settings = {
        "tone": tone,
        "language": trial.language,
        "trial": str(trial.id),
        "behind_the_scenes": True,
    }
    name = f"Prueba · {trial.domain}"[:80]
    taken = conn.execute(
        "select 1 from tenants where lower(name) = %s and status <> 'deleted'", (name.lower(),)
    ).fetchone()
    if taken:
        name = f"{name[:70]} · {secrets.token_hex(3)}"
    row = conn.execute(
        "insert into tenants (name, settings) values (%s, %s) returning id",
        (name, Jsonb(settings)),
    ).fetchone()
    assert row is not None
    tenant_id: uuid.UUID = row[0]
    slug = f"prueba-{slugify(trial.domain)[:30]}-{secrets.token_hex(4)}"
    register_whatsapp_channel(conn, tenant_id, phone_number_id=chat_address(slug), kind="web")
    spending.set_budget(conn, tenant_id, cost_cap())
    return tenant_id


def confirm(conn: psycopg.Connection, token: str, code: str) -> Trial:
    """Con el código correcto crea la empresa de prueba y encola el armado y el borrado."""
    found = find(conn, token)
    if found is None:
        raise TrialError("La prueba no existe.")
    trial = get(conn, found.id, lock=True)
    assert trial is not None
    if trial.status != "code_sent":
        return trial  # ya confirmada (doble clic o recarga)
    row = conn.execute(
        "select code_hash, code_attempts, code_expires_at < now() from trials where id = %s",
        (trial.id,),
    ).fetchone()
    assert row is not None
    stored, attempts, expired = row
    if expired or attempts >= MAX_CODE_ATTEMPTS:
        raise _error(trial.language, "code_expired")
    if not hmac.compare_digest(stored or "", _code_hash(trial.id, code.strip())):
        conn.execute(
            "update trials set code_attempts = code_attempts + 1 where id = %s", (trial.id,)
        )
        raise _error(trial.language, "code")
    tenant_id = _new_tenant(conn, trial)
    conn.execute(
        "update trials set company_id = %s, status = 'building', code_hash = null,"
        " progress = jsonb_build_object('step', 'crawl', 'attempt', 1, 'started_at', now(),"
        " 'at', now()) where id = %s",
        (tenant_id, trial.id),
    )
    payload = {"trial_id": str(trial.id)}  # sin tenant_id: el borrado de la empresa no lo toca
    enqueue(
        conn,
        JOB_KIND,
        _build_payload(trial.id, tenant_id, token, 1),
        idempotency_key=f"trial-build-{trial.id}",
        max_attempts=3,
    )
    enqueue(
        conn,
        EXPIRE_JOB,
        payload,
        idempotency_key=f"trial-expire-{trial.id}",
        run_after=datetime.now(UTC) + timedelta(days=TRIAL_DAYS),
    )
    confirmed = get(conn, trial.id)
    assert confirmed is not None
    return confirmed


def _build_payload(
    trial_id: uuid.UUID, tenant_id: uuid.UUID, token: str, attempt: int
) -> dict[str, Any]:
    """El job de armado lleva su intento y el enlace de la prueba, cifrado con la clave de la
    empresa, para el email de "lista" (en la base solo está el hash del enlace)."""
    from app.crypto import encrypt_for

    return {
        "trial_id": str(trial_id),
        "attempt": attempt,
        "link": encrypt_for(tenant_id, token),
    }


STALE_SECONDS = 120  # "building" por más de esto: la página ofrece reintentar
MAX_ATTEMPTS = 5


def elapsed(conn: psycopg.Connection, trial_id: uuid.UUID) -> float:
    """Segundos desde que empezó el armado en curso."""
    row = conn.execute(
        "select extract(epoch from clock_timestamp()"
        " - coalesce((progress->>'started_at')::timestamptz, created_at))"
        " from trials where id = %s",
        (trial_id,),
    ).fetchone()
    return max(float(row[0]), 0.0) if row and row[0] is not None else 0.0


def can_retry(conn: psycopg.Connection, trial: Trial) -> bool:
    if trial.tenant_id is None or int(trial.progress.get("attempt") or 1) >= MAX_ATTEMPTS:
        return False
    if trial.status == "failed":
        return True
    return trial.status == "building" and elapsed(conn, trial.id) > STALE_SECONDS


def retry(conn: psycopg.Connection, token: str, *, sample: bool = False) -> bool:
    """ "Reintentar": vuelve a encolar el armado si falló o lleva más de 2 minutos. Idempotente:
    un doble clic encola un solo intento nuevo, y el job del intento anterior ya no toca nada.
    `sample`: "Seguir con una prueba de ejemplo" (el sitio no se pudo leer, decisión 101)."""
    found = find(conn, token)
    if found is None:
        return False
    trial = get(conn, found.id, lock=True)
    if trial is None or not can_retry(conn, trial):
        return False
    assert trial.tenant_id is not None
    attempt = int(trial.progress.get("attempt") or 1) + 1
    conn.execute(
        "update trials set status = 'building', progress = jsonb_build_object('step', 'crawl',"
        " 'attempt', %s::int, 'started_at', clock_timestamp(), 'at', clock_timestamp(),"
        " 'sample', %s::boolean, 'operator_emailed', coalesce((progress->>'operator_emailed')"
        "::boolean, false)) where id = %s",
        (attempt, sample, trial.id),
    )
    enqueue(
        conn,
        JOB_KIND,
        _build_payload(trial.id, trial.tenant_id, token, attempt),
        idempotency_key=f"trial-build-{trial.id}-{attempt}",
        max_attempts=2,
    )
    return True


# -- armado -----------------------------------------------------------------------------------
NAME_MAX = 60  # el máximo del nombre del widget


def _store_name(declared: str, title: str, domain: str) -> str:
    """El nombre que declara el sitio (`og:site_name`); si no, la parte del título que se parece
    al dominio ("Ofertas – Tienda Sol" → "Tienda Sol"); si no, la primera. Hasta `NAME_MAX`."""
    return _fit(_name_from(declared, title, domain)) or domain[:NAME_MAX]


def _fit(name: str) -> str:
    return name if len(name) <= NAME_MAX else name[:NAME_MAX].rsplit(" ", 1)[0].strip()


def _name_from(declared: str, title: str, domain: str) -> str:
    separators = r"\s+[|–—\-·•»:]\s+"
    stem = re.sub(r"[^a-z0-9]", "", domain.split(".")[0].lower())

    def best(text: str) -> str:
        """La parte que se parece al dominio ("JOCO Cups | Glass Reusable Cups" → "JOCO
        Cups"); si ninguna, la primera."""
        parts = [p.strip() for p in re.split(separators, " ".join(text.split())) if p.strip()]
        for part in parts:
            if stem and stem in re.sub(r"[^a-z0-9]", "", part.lower()):
                return part[:80]
        return parts[0][:80] if parts else ""

    name = best(declared)
    if 2 <= len(name) <= 80:
        return name
    first = best(title)
    return first if 2 <= len(first) <= 80 else domain


# Qué leer primero de las 30 páginas: las políticas (suelen estar en el pie), después algunos
# productos (sus datos estructurados están en su página) y por último el resto.
_POLICY = re.compile(
    r"polic|envio|env%C3%ADo|shipping|deliver|entrega|devoluc|return|refund|reembols|cambio|"
    r"exchange|faq|pregunta|ayuda|help|termin|terms|garant|warrant|contact",
    re.IGNORECASE,
)
_PRODUCT = re.compile(r"/products?/|/productos?/|/p/|/item/", re.IGNORECASE)
_SKIP = re.compile(r"account|login|cuenta|cart|carrito|checkout|search|buscar|wishlist", re.I)
PRODUCT_PAGES = 8
_GIFT_CARD = re.compile(
    r"gift\s*card|gift\s*certificate|e-?gift|tarjeta\s+de\s+regalo|giftcard|voucher|vale\s+de\s+regalo",
    re.IGNORECASE,
)


def _priority() -> Callable[[str], int]:
    products = 0

    def rank(url: str) -> int:
        nonlocal products
        path = urlsplit(url).path
        if _SKIP.search(path):
            return 4
        if _POLICY.search(path):
            return 0
        if _PRODUCT.search(path):
            products += 1
            return 1 if products <= PRODUCT_PAGES else 3
        return 2

    return rank


def _money(value: Any, currency: str) -> str:
    return f"{currency} {float(value):,.2f}".replace(".00", "")


def product_line(p: dict[str, Any], language: str, wholesale: bool = False) -> str:
    """Una línea del catálogo: nombre, precio (rango y oferta), stock, variantes y link. En una
    prueba mayorista, sin precio (decisión 121)."""
    en = language == "en"
    parts = [f"- {p['name']}"] if wholesale else [f"- {p['name']}: {_price(p, en)}"]
    if p.get("category"):
        parts.append(f"{'category' if en else 'categoría'}: {p['category']}")
    if p.get("available") is False:
        parts.append("out of stock" if en else "sin stock")
    if p.get("variants"):
        parts.append(f"{'options' if en else 'opciones'}: {', '.join(p['variants'][:8])}")
    if p.get("description"):
        parts.append(str(p["description"])[:160])
    if p.get("url"):
        parts.append(str(p["url"]))
    return " · ".join(parts)


def _price(p: dict[str, Any], en: bool) -> str:
    price = _money(p["price"], p["currency"])
    if p.get("price_max"):
        price = f"{'from' if en else 'desde'} {price} {'to' if en else 'hasta'} " + _money(
            p["price_max"], p["currency"]
        )
    if p.get("compare_at"):
        before = _money(p["compare_at"], p["currency"])
        price += f" ({'on sale, was' if en else 'en oferta, antes'} {before})"
    if p.get("price_check") == catalog.LIST_PRICE:
        # Decisión 117: sin pedirle el aviso al modelo (lo pone el código si hace falta).
        price += " (catalog price)" if en else " (precio de catálogo)"
    return price


def _catalog_text(products: list[dict[str, Any]], language: str, wholesale: bool = False) -> str:
    """El catálogo que indexa el RAG. Aclara que es lo que leímos del sitio, no todo lo que vende
    la tienda: el agente nunca dice que vende "solo" esto (decisión 101). En una prueba mayorista,
    sin precios (decisión 121)."""
    en = language == "en"
    title = "# Catalog" if en else "# Catálogo"
    note = (
        f"Products read from the store's public site ({len(products)}). The store may sell more."
        if en
        else f"Productos leídos del sitio público de la tienda ({len(products)}). Puede vender más."
    )
    # Con el catálogo entero de Shopify (hasta 2000, decisión 115) el documento sería enorme y sus
    # embeddings gastarían la cuota gratis de la prueba: lleva los primeros; los demás, la
    # búsqueda del catálogo (que siempre ve todos).
    shown = products[:CATALOG_DOC_PRODUCTS]
    if len(shown) < len(products):
        note += (
            f" This list shows {len(shown)}; the catalog search sees all of them."
            if en
            else f" Esta lista muestra {len(shown)}; la búsqueda del catálogo los ve a todos."
        )
    lines = (product_line(p, language, wholesale) for p in shown)
    return "\n".join([title, "", note, "", *lines])


def suggestions_for(
    language: str, products: list[dict[str, Any]], mode: str = "store"
) -> list[str]:
    """Las sugerencias del chat: con el nombre corto de un producto (decisión 101) o, en un
    sitio que no es tienda, sobre sus servicios."""
    texts = TEXTS["en" if language == "en" else "es"]
    if mode == "services" or not products:
        return list(texts["service_suggestions"])
    from app.trial import catalog

    first = products[0]
    short = first.get("short") or catalog.short_name(first["name"])
    return [s.format(product=short) for s in texts["suggestions"]]


def run_build(
    conn: psycopg.Connection,
    trial_id: uuid.UUID,
    *,
    embedder: Embedder,
    http: httpx.Client | None = None,
    checkpoint: Callable[[], None] | None = None,
) -> None:
    """Arma la prueba (ver `build`). Correrlo de nuevo reemplaza lo anterior sin duplicar nada.
    `checkpoint`: se llama en cada paso (el job confirma ahí, así la página ve el avance)."""
    from app.trial import build

    build.run_build(
        conn, trial_id, embedder=embedder, http=http, checkpoint=checkpoint or (lambda: None)
    )


def _configure(
    conn: psycopg.Connection,
    trial: Trial,
    name: str,
    products: list[dict[str, Any]],
    mode: str = "store",
) -> None:
    from app.channels.web import widget
    from app.demo import northwind

    assert trial.tenant_id is not None
    # Mayorista (decisión 121): sin carrito ni búsqueda por precio. La herramienta no existe para
    # la empresa: el agente no la puede llamar.
    instructions = case_type_texts(trial.language, wholesale=trial.wholesale)
    northwind.configure_tools(
        conn,
        trial.tenant_id,
        base_url=base_url(trial.tenant_id),
        instructions=instructions,
        limits=TOOL_LIMITS,
        # Un sitio que no es tienda no tiene pedidos ni productos: sin esos tipos de caso, el
        # agente atiende con las páginas del sitio (decisión 101).
        active=dict.fromkeys(CASE_TYPES, mode != "services"),
        spec=shop.openapi(wholesale=trial.wholesale),
    )
    suggestions = suggestions_for(trial.language, products, mode)
    widget.save(
        conn,
        trial.tenant_id,
        name=name,
        accent=widget.DEFAULT_ACCENT,
        domains="",
        suggestions="\n".join(suggestions),
    )


# Con menos productos que esto, o sin políticas, la prueba lo dice (docs/qa-prueba-agente.md).
THIN_CATALOG = 15


def coverage(trial: Trial, language: str | None = None) -> tuple[str, bool]:
    """Lo que el agente tiene para responder, dicho con honestidad en la página de la prueba:
    (texto, si es poca información), en `language` (el de la página) o el de la prueba. Poca:
    menos de THIN_CATALOG productos, la mitad sin precio o ninguna política de envíos ni
    devoluciones."""
    t = texts.T[texts.pick(language or trial.language, "es")]
    products = [p for p in trial.products or [] if p.get("name")]
    unpriced = sum(1 for p in products if not p.get("price"))
    found = list(dict.fromkeys((trial.progress.get("quality") or {}).get("policies") or []))
    names = [t.get(f"policy_{p}", str(p)) for p in found]
    text = t["coverage_read"].format(
        products=len(products),
        unpriced=t["coverage_unpriced"].format(n=unpriced) if unpriced else "",
        policies=(
            t["coverage_policies"].format(names=", ".join(names))
            if names
            else t["coverage_no_policies"]
        ),
    )
    thin = (
        len(products) < THIN_CATALOG
        or unpriced * 2 > len(products)
        or not {"shipping", "returns"} & set(found)
    )
    return (f"{text} {t['coverage_thin']}" if thin else text), thin


def case_type_texts(language: str, wholesale: bool = False) -> dict[str, str]:
    """Las instrucciones de los tipos de caso de la prueba, en el idioma de la empresa. Una
    prueba mayorista vende sin precios ni carrito (decisión 121): `shopping_wholesale.yaml`."""
    folder = HERE / "case_types" / ("en" if language == "en" else "es")

    def file(kind: str) -> str:
        return f"{kind}_wholesale" if wholesale and kind == "shopping" else kind

    return {kind: (folder / f"{file(kind)}.yaml").read_text("utf-8") for kind in CASE_TYPES}


def run_build_job(conn: psycopg.Connection, job: Job) -> None:
    """El job de la cola: confirma en cada paso y avisa por email cuando está lista."""
    from app.mailer import mailer_from_env
    from app.trial import build

    build.run_job(conn, job, mailer=mailer_from_env(), checkpoint=conn.commit)


# -- la tienda de ejemplo ---------------------------------------------------------------------
_SANDBOXES: dict[uuid.UUID, TestClient] = {}


def base_url(tenant_id: uuid.UUID) -> str:
    return f"{BASE_PREFIX}{tenant_id}"


def reset_sandboxes() -> None:
    _SANDBOXES.clear()


def _short_details(p: dict[str, Any], language: str) -> str:
    """La descripción para la API simulada: corta (la búsqueda devuelve varios productos y todo
    llega al agente), con el rango de precios y la oferta, que la API no tiene en otros campos."""
    en = language == "en"
    parts = []
    if p.get("price_max"):
        parts.append(
            f"{'Price from' if en else 'Precio desde'} {_money(p['price'], p['currency'])} "
            f"{'to' if en else 'hasta'} {_money(p['price_max'], p['currency'])}"
        )
    if p.get("compare_at"):
        parts.append(
            f"{'On sale, was' if en else 'En oferta, antes'} "
            + _money(p["compare_at"], p["currency"])
        )
    if p.get("description"):
        parts.append(str(p["description"])[:120])
    return ". ".join(parts) or str(p["name"])


def mock_products(products: list[dict[str, Any]], language: str = "en") -> list[dict[str, Any]]:
    """Los productos de la tienda en el formato de la API simulada. Las opciones (talles o
    colores) van como talles, con stock si la fuente dice que hay; la descripción lleva la
    categoría, el rango de precios y la oferta, para que la búsqueda y el agente los vean."""
    items = []
    for n, p in enumerate(products, start=1):
        options = [str(v)[:24] for v in (p.get("variants") or [])][:8] or ["One size"]
        units = 0 if p.get("available") is False else 10
        colors, stock = ["Standard"], {"Standard": dict.fromkeys(options, units)}
        real = shop.mock_options(p)  # con las variantes reales: color y talle por posición
        if real is not None:
            colors, options, stock = real
        details = _short_details(p, language)
        items.append(
            {
                "code": f"P{n:03d}",
                "sku_prefix": "DEMO",
                "name": p["name"],
                "price": p["price"],
                "currency": p["currency"],
                "image": p.get("image") or "",
                "url": p.get("url") or "",
                "category": p.get("category") or "",
                "description": details,
                "sizes": options,
                "colors": colors,
                "stock": stock,
            }
        )
    return items


def sample_orders(
    products: list[dict[str, Any]], language: str, today: date
) -> list[dict[str, Any]]:
    """DEMO-1001 en camino con demora, DEMO-1002 entregado y DEMO-1003 sin despachar."""
    texts = TEXTS["en" if language == "en" else "es"]
    items = mock_products(products, language)
    # Productos distintos entre sí, primero los que tienen stock (decisión 101).
    stocked = [i for i, p in enumerate(products) if p.get("available") is not False]
    picks = (stocked + [i for i in range(len(items)) if i not in stocked])[:3] or [0]

    def line(n: int) -> dict[str, Any]:
        product = items[picks[n % len(picks)]]
        size = product["sizes"][0]
        code = "OS" if size.lower() == "one size" else size.upper()
        color, color_code, price = "Standard", "STA", product["price"]
        if shop.mock_options(products[picks[n % len(picks)]]) is not None:
            # Con variantes reales: la primera en stock, con su color, su talle y su precio.
            sold = [
                (c, s) for c in product["colors"] for s in product["sizes"]
                if product["stock"][c][s] > 0
            ] or [(product["colors"][0], product["sizes"][0])]  # fmt: skip
            color_code, size_code = sold[0]
            color_code = "STA" if color_code == shop.STANDARD else color_code
            code = "OS" if size_code == shop.ONE_SIZE else size_code
            _, item = shop.find_sku(
                [products[picks[n % len(picks)]]], f"DEMO-P001-{color_code}-{code}"
            )
            item = item or {}
            color = str(item.get("color") or "Standard")
            size = str(item.get("size") or "One size")
            price = item.get("price") or price
        return {
            "sku": f"DEMO-{product['code']}-{color_code}-{code}",
            "name": product["name"],
            "size": size,
            "color": color,
            "quantity": 1,
            "unit_price": price,
        }

    def moment(days: int) -> str:
        return f"{(today - timedelta(days=days)).isoformat()}T11:00:00-03:00"

    def order(n: int, status: str, created: int, **dates: Any) -> dict[str, Any]:
        item = line(n)
        return {
            "id": f"DEMO-{1001 + n}",
            "customer_phone": SAMPLE_PHONE,
            "customer_name": texts["customer"],
            "payment_method": texts["payment"],
            "status": status,
            "items": [item],
            "total": item["unit_price"],
            "currency": items[picks[n % len(picks)]]["currency"],
            "shipping_address": texts["address"],
            "created_at": moment(created),
            "shipped_at": None,
            "delivered_at": None,
            "estimated_delivery": None,
            "carrier": None,
            "tracking_number": None,
            "delay": None,
            **dates,
        }

    return [
        order(
            0,
            "shipped",
            6,
            shipped_at=moment(5),
            estimated_delivery=(today - timedelta(days=1)).isoformat(),
            carrier=texts["carrier"],
            tracking_number="DEMO00000001001",
            delay={
                "reason": texts["delay"],
                "new_estimated_delivery": (today + timedelta(days=2)).isoformat(),
            },
        ),
        order(
            1,
            "delivered",
            12,
            shipped_at=moment(11),
            delivered_at=moment(8),
            estimated_delivery=(today - timedelta(days=8)).isoformat(),
            carrier=texts["carrier"],
            tracking_number="DEMO00000001002",
        ),
        order(2, "paid", 1),
    ]


_DEMO_SKU = re.compile(r"^DEMO-P(\d{3,4})-")  # P001…P2000 (decisión 115)
PURCHASE_NOTE = {
    "en": "This opens your real store's checkout. In your pilot, every sale the agent starts is "
    "tracked in your dashboard.",
    "es": "Esto abre el checkout real de tu tienda. En tu piloto, cada venta que inicia el agente "
    "queda registrada en tu panel.",
}


def purchase_note(language: str) -> str:
    """La línea bajo el botón de compra de la prueba (decisión 103)."""
    return PURCHASE_NOTE["en" if language == "en" else "es"]


def has_real_store(products: list[dict[str, Any]]) -> bool:
    return any(str(p.get("url") or "").startswith(("https://", "http://")) for p in products)


def store_checkout(products: list[dict[str, Any]], checkout: dict[str, Any]) -> dict[str, Any]:
    """El link de compra de la prueba en la tienda real (decisión 103). Shopify: el permalink de
    carrito del dominio de la tienda (`/cart/{variante}:{cantidad}`), que abre su checkout con
    los productos; no crea nada ni cobra. Otra plataforma: la página real del producto. Conserva
    el `ref` de la conversación. Sin tienda real (la prueba de ejemplo), el de la demo."""
    lines: list[tuple[dict[str, Any], dict[str, Any]]] = []
    for item in checkout.get("items") or []:
        found = _DEMO_SKU.match(str(item.get("sku") or ""))
        index = int(found.group(1)) - 1 if found else -1
        if not 0 <= index < len(products):
            return checkout
        lines.append((products[index], item))
    if not lines or not has_real_store([p for p, _ in lines]):
        return checkout
    query = urlsplit(str(checkout.get("url") or "")).query
    ref = next((part for part in query.split("&") if part.startswith("ref=")), "")
    suffix = f"?{ref}" if ref else ""
    parts = []
    for product, item in lines:
        size = str(item.get("size") or "")
        ids = product.get("variant_ids") or {}
        # Con las variantes reales, la del color Y el talle elegidos; si no, por la etiqueta.
        chosen = shop.variant_id(product, str(item.get("sku") or "")) or next(
            (v for label, v in ids.items() if label[:24] == size), None
        )
        parts.append((chosen or product.get("variant_id"), int(item.get("quantity") or 1)))
    store = urlsplit(str(lines[0][0]["url"]))
    shopify = all(p.get("source") == "shopify_json" for p, _ in lines)
    if shopify and all(variant for variant, _ in parts):
        cart = ",".join(f"{variant}:{quantity}" for variant, quantity in parts)
        return {**checkout, "url": f"https://{store.netloc}/cart/{cart}{suffix}"}
    page = str(lines[0][0]["url"])
    return {**checkout, "url": page + (("&" if "?" in page else "?") + ref if ref else "")}


SEARCH_RESULTS = 8  # productos por búsqueda en la tienda de ejemplo (`shop.SEARCH_RESULTS`)
RECENT_SEARCHES = 3  # búsquedas cuyos productos puede nombrar la respuesta (decisión 117)


def _retry_after(value: str | None) -> float | None:
    """Retry-After en segundos (Shopify manda segundos; una fecha HTTP también vale)."""
    if not value:
        return None
    try:
        return max(float(value), 0.0)
    except ValueError:
        from email.utils import parsedate_to_datetime

        try:
            return max((parsedate_to_datetime(value) - datetime.now(UTC)).total_seconds(), 0.0)
        except (TypeError, ValueError):
            return None


def read_store_page(url: str) -> prices.PageRead:
    """La página de un producto de la tienda, con el estado y Retry-After (decisión 117)."""
    from app.trial import build, sources

    host = (urlsplit(url).hostname or "").lower()
    last: dict[str, httpx.Response] = {}
    try:
        with build.safe_client() as client:
            client.event_hooks["response"].append(lambda r: last.update(response=r))
            page, status = build.fetch(client, url, sources.hosts_of(host))
    except Exception:  # noqa: BLE001 — sin respuesta: de lista, con el aviso
        return prices.PageRead(None, 0)
    response = last.get("response")
    wait = _retry_after(response.headers.get("retry-after")) if response is not None else None
    return prices.PageRead(page.markup if page is not None else None, status, wait)


def load_page_prices(conn: psycopg.Connection, trial_id: uuid.UUID) -> prices.PriceBook:
    """Lo verificado de la prueba y la pausa por un 429 (decisión 117)."""
    row = conn.execute(
        "select page_prices, pages_blocked_until from trials where id = %s", (trial_id,)
    ).fetchone()
    if row is None:
        return prices.PriceBook()
    return prices.PriceBook(dict(row[0] or {}), row[1])


def save_page_prices(
    conn: psycopg.Connection, trial_id: uuid.UUID, changes: prices.Changes
) -> None:
    """Suma lo leído en un turno a la prueba. Idempotente: por URL, gana la última lectura."""
    if not changes.entries and changes.blocked_until is None:
        return
    conn.execute(
        "update trials set page_prices = page_prices || %s,"
        " pages_blocked_until = greatest(pages_blocked_until, %s) where id = %s",
        (Jsonb(changes.entries), changes.blocked_until, trial_id),
    )


def confirm_prices(
    conn: psycopg.Connection, tenant_id: uuid.UUID, message: str, language: str
) -> str:
    """La respuesta del agente con el precio que se paga en los productos que nombra, leído de
    sus páginas (o de lo guardado), o con el aviso si no se pudo (decisión 117)."""
    trial = for_tenant(conn, tenant_id)
    if trial is None or trial.wholesale:  # mayorista: la respuesta no lleva precios (121)
        return message
    client = sandbox(conn, tenant_id)
    if not isinstance(client, _Sandbox):
        return message
    fixed, changes = client.polish(message, language)
    save_page_prices(conn, trial.id, changes)
    return fixed


def _number(value: Any) -> float | None:
    try:
        return float(str(value).replace(",", ".")) if value not in (None, "") else None
    except ValueError:
        return None


class _Sandbox(TestClient):
    """La API simulada de la prueba con la búsqueda de un vendedor (decisión 101 y
    docs/qa-prueba-agente.md, en `shop`). Con un catálogo real ("men" y "wool" están en casi todos
    los productos de Allbirds) la API devolvía decenas de productos y el resultado le llegaba
    cortado al agente. Acá devuelve los que mejor coinciden (o los más baratos, o hasta un precio),
    con sus variantes reales, y cuántos más hay, para que el agente sepa que el catálogo tiene
    más."""

    trial_products = 0
    products: list[dict[str, Any]] = []
    loading = False  # el catálogo se sigue leyendo en segundo plano
    complete = False  # se leyó el catálogo entero (decisión 115)
    # Decisión 117: lo verificado de las páginas, el catálogo tal como se leyó (para volver al
    # precio de lista cuando lo guardado vence) y los productos de las últimas búsquedas.
    book: prices.PriceBook
    originals: dict[int, dict[str, Any]]
    recent: list[int]
    page_reader: prices.Reader | None = None  # los tests la cambian
    clock: Callable[[], datetime] = staticmethod(lambda: datetime.now(UTC))
    # Mayorista (decisión 121): sin carrito, sin búsqueda por precio y sin precios en lo que
    # devuelve. En código: el modelo no ve un precio aunque lo pida.
    wholesale = False

    def __init__(self, *args: Any, **kwargs: Any) -> None:
        super().__init__(*args, **kwargs)
        self.book = prices.PriceBook()
        self.originals = {}
        self.recent = []

    def polish(self, message: str, language: str) -> tuple[str, prices.Changes]:
        """La respuesta del agente lista para el cliente: el precio que se paga en lo que da (o
        el aviso, solo si no se pudo verificar) y sin los códigos internos de los productos."""
        shown = [self.products[n] for n in self.recent if n < len(self.products)]
        reader = self.page_reader or read_store_page
        fixed, changes = prices.confirm(
            message, shown, self.book, reader, self.clock(), language, catalog=self.products
        )
        codes = {f"P{n + 1:03d}" for n in self.recent}  # como en `mock_products`
        return shop.hide_codes(fixed, codes), changes

    def load(self, products: list[dict[str, Any]], book: prices.PriceBook) -> None:
        self.trial_products = len(products)
        self.products = products
        self.book = book
        self.originals = {
            n: copy.deepcopy(p)
            for n, p in enumerate(products)
            if p.get("price_check") == catalog.LIST_PRICE
        }
        self.recent = []

    # El cliente de Starlette puede venir con su propio httpx (httpx2): tipos genéricos.
    def send(self, request: Any, **kwargs: Any) -> Any:
        if not self.wholesale:
            return self._store(request, **kwargs)
        from app.trial import wholesale

        if request.method == "POST" and request.url.path == "/checkouts":
            refused = {"error": "no_checkout", "detail": "Wholesale trial: no cart or checkout."}
            response_type = sys.modules[type(request).__module__].Response  # el httpx del pedido
            return response_type(403, json=refused, request=request)
        response = self._store(request, **kwargs)
        if "application/json" not in response.headers.get("content-type", ""):
            return response
        data = wholesale.without_prices(response.json())
        return type(response)(response.status_code, json=data, request=request)

    def _store(self, request: Any, **kwargs: Any) -> Any:
        if self.wholesale and request.method == "GET" and request.url.path == "/products":
            # Sin tope ni orden por precio: no hay precios que filtrar ni ordenar.
            params = request.url.params.remove("max_price").remove("sort")
            request = type(request)(request.method, request.url.copy_with(params=params))
        response = super().send(request, **kwargs)
        if request.method == "POST" and request.url.path == "/checkouts":
            # El carrito real de la tienda (decisión 103): la API simulada lo arma con los SKU
            # de ejemplo y acá se cambia el link por el de la tienda.
            if response.status_code != 201:
                return response
            data = store_checkout(self.products, shop.fix_checkout(self.products, response.json()))
            return type(response)(201, json=data, request=request)
        if request.method != "GET" or request.url.path != "/products":
            return response
        if response.status_code != 200:
            return response
        params = request.url.params
        query, size = params.get("query", ""), params.get("size", "")
        max_price = _number(params.get("max_price"))
        sort = params.get("sort", "relevance")
        order, total = shop.search(
            self.products,
            query,
            size=size,
            max_price=max_price,
            sort=sort if sort in shop.SORTS else "relevance",
        )
        if not order and self.loading and not self.complete:  # entero: solo faltan páginas
            # El catálogo se sigue leyendo (decisión 109): que no parezca que no existe.
            data = {
                "products": [],
                "catalog_loading": True,
                "note": (
                    "The store's catalog is still loading, so this product may not be loaded "
                    "yet. Don't say the store doesn't have it: say you're still looking for it "
                    "or ask for more details (brand, model, size)."
                ),
            }
            return type(response)(200, json=data, request=request)
        from app.demo import northwind

        # El precio ya verificado, si está vigente; sin pedirle nada a la tienda (decisión 117).
        now = self.clock()
        for n in order[:SEARCH_RESULTS]:
            if n in self.originals:
                prices.known(self.products[n], self.originals[n], self.book, now)
        shown = list(dict.fromkeys([*order[:SEARCH_RESULTS], *self.recent]))
        self.recent = shown[: SEARCH_RESULTS * RECENT_SEARCHES]
        api = northwind.api_module()
        items = mock_products(self.products)
        found = [
            shop.present(
                api.product_view(items[n]), self.products[n], query, size, max_price=max_price
            )
            for n in order[:SEARCH_RESULTS]
        ]
        data = {"products": found}
        # Los filtros aplicados, en el resultado: "dentro de tus $80" tiene respaldo en la
        # herramienta (el control de precios no acepta montos que solo dijo el cliente).
        applied = {
            k: v
            for k, v in (("max_price", max_price), ("size", size), ("sort", sort))
            if v and v != "relevance"
        }
        if applied:
            data["filters"] = applied
        if sort in ("price_asc", "price_desc"):
            # "El más barato" solo con el catálogo entero (decisión 115).
            data["catalog_complete"] = self.complete
            data["order_note"] = (
                f"The whole catalog was read ({len(self.products)} products): this order covers "
                "everything the store sells."
                if self.complete
                else f"Only {len(self.products)} products were read from the store: never say "
                "the cheapest or the most expensive of the store; say 'among the products I have "
                "loaded'."
            )
        if total > SEARCH_RESULTS:
            data["total_matches"] = total
            data["note"] = (
                f"Showing the {SEARCH_RESULTS} best matches of {total}. The store has more "
                "products: search with more specific words, max_price or sort to see others."
            )
        if len(self.products) < THIN_CATALOG and not self.complete:
            data["catalog_note"] = (
                f"Only {len(self.products)} products were read from the store's site: the store "
                "may sell more. Say so if the shopper asks for something that isn't here."
            )
        if not found:
            data["note"] = (
                "Nothing matched. Try other words (the catalog's language, a broader word) before "
                f"saying the store doesn't have it. The catalog read from the site has "
                f"{len(self.products)} products and the store may sell more."
            )
        return type(response)(200, json=data, request=request)


def sandbox(conn: psycopg.Connection, tenant_id: uuid.UUID) -> TestClient:
    """La API simulada de la prueba, en memoria y por proceso. Se arma desde la fila de la prueba:
    un reinicio la vuelve a su estado inicial, y también cuando el segundo plano suma productos
    (decisión 101). Un sitio que no es tienda no tiene pedidos de ejemplo."""
    from app.companies.create import chat_slug
    from app.demo import northwind

    trial = for_tenant(conn, tenant_id)
    if trial is None:
        raise RuntimeError("La empresa no tiene una prueba en curso")
    products = trial.products or []
    cached = _SANDBOXES.get(tenant_id)
    if isinstance(cached, _Sandbox) and cached.trial_products == len(products):
        cached.loading = trial.indexing
        cached.complete = trial.complete
        return cached
    api = northwind.api_module()
    public = (os.environ.get("PUBLIC_BASE_URL") or "http://localhost:8000").rstrip("/")
    orders = sample_orders(products, trial.language, api.store_today()) if products else []
    client = _Sandbox(
        api.create_app(
            orders,
            catalog=mock_products(products, trial.language),
            customers=[
                {
                    "id": "C-1001",
                    "name": TEXTS[trial.language]["customer"],
                    "email": trial.email,
                    "phone": SAMPLE_PHONE,
                }
            ],
            order_prefix="DEMO",
            currency=products[0]["currency"] if products else "USD",
            checkout_base=f"{public}/demo/{chat_slug(conn, tenant_id)}",
        )
    )
    client.load(products, load_page_prices(conn, trial.id))
    client.loading = trial.indexing
    client.complete = trial.complete
    client.wholesale = trial.wholesale
    _SANDBOXES[tenant_id] = client
    return client


def offline_sandbox(
    products: list[dict[str, Any]], book: prices.PriceBook, wholesale: bool = False
) -> "_Sandbox":
    """La API simulada sin base de datos, con un catálogo dado (para los tests)."""
    from app.demo import northwind

    api = northwind.api_module()
    client = _Sandbox(
        api.create_app(
            [],
            catalog=mock_products(products, "es"),
            customers=[],
            order_prefix="DEMO",
            currency=products[0]["currency"] if products else "USD",
            checkout_base="http://localhost:8000/demo/prueba",
        )
    )
    client.load(products, book)
    client.wholesale = wholesale
    return client


def sandboxes(conn: psycopg.Connection, tenant_id: uuid.UUID) -> dict[str, Any]:
    """Para `runtime_for`: la API simulada de la prueba por su URL. Solo se arma si la conexión
    de la empresa apunta ahí."""
    return {base_url(tenant_id): lambda: sandbox(conn, tenant_id)}


def view(conn: psycopg.Connection, trial: Trial) -> View:
    from app.companies.create import chat_slug

    if trial.tenant_id is None or trial.status not in ACTIVE:
        return View(trial, None, [])
    slug = chat_slug(conn, trial.tenant_id)
    orders: list[dict[str, Any]] = []
    if trial.status == "ready":
        found = sandbox(conn, trial.tenant_id).get(
            "/orders", params={"customer_phone": SAMPLE_PHONE}
        )
        orders = found.json().get("orders", []) if found.status_code == 200 else []
        if trial.wholesale:  # la página no muestra totales (decisión 121)
            orders = [{k: v for k, v in o.items() if k != "total"} for o in orders]
    return View(trial, slug, orders)


# -- límites del chat -------------------------------------------------------------------------
def chat_allowance(conn: psycopg.Connection, tenant_id: uuid.UUID) -> int | None:
    """Mensajes que le quedan a la prueba (0 si pasó el tope de costo). None: no es una prueba."""
    from app.llm import spending

    trial = for_tenant(conn, tenant_id)
    if trial is None:
        return None
    if spending.over(conn, tenant_id):
        return 0
    return max(MAX_MESSAGES - trial.messages, 0)


def count_message(conn: psycopg.Connection, tenant_id: uuid.UUID) -> None:
    conn.execute(
        "update trials set messages = messages + 1 where company_id = %s and status = any(%s)",
        (tenant_id, list(ACTIVE)),
    )
    # El primer mensaje de un prospecto: un solo aviso al operador (decisión 109). En la misma
    # transacción del turno: si el turno se revierte, el aviso tampoco sale.
    from app.trial import prospect

    prospect.note_first_message(conn, tenant_id)


# -- mini panel, piloto y contacto ------------------------------------------------------------
def pending_approvals(conn: psycopg.Connection, tenant_id: uuid.UUID) -> list[dict[str, Any]]:
    from app.panel.labels import action_label

    with tenant_scope(conn, tenant_id):
        rows = conn.execute(
            "select a.id, t.name, a.params from approvals a join tools t on t.id = a.tool_id"
            " where a.status = 'pending' order by a.created_at"
        ).fetchall()
    return [
        {"id": str(approval_id), "tool": tool, "label": action_label(tool, params)}
        for approval_id, tool, params in rows
    ]


def whatsapp_url(trial: Trial) -> str:
    """El chat de WhatsApp con el equipo, con un mensaje en el idioma de la prueba que nombra la
    tienda (decisión 101)."""
    from urllib.parse import quote

    text = TEXTS[trial.language]["whatsapp"].format(name=trial.name)
    return f"https://wa.me/{WHATSAPP}?text={quote(text)}"


def summary(conn: psycopg.Connection, trial: Trial) -> dict[str, Any]:
    """El resumen de la prueba, solo con datos reales: las consultas que resolvió el agente (el
    primer mensaje de cada caso no derivado), cuántas derivó y qué acciones hizo el guardián."""
    left = max(MAX_MESSAGES - trial.messages, 0)
    data: dict[str, Any] = {
        "show": trial.messages >= SUMMARY_AFTER or left == 0,
        "messages": trial.messages,
        "left": left,
        "resolved": [],
        "escalated": 0,
        "actions": {"verified": 0, "offer_denied": 0, "refund_pending": 0},
    }
    if trial.tenant_id is None:
        return data
    with tenant_scope(conn, trial.tenant_id):
        cases = conn.execute(
            "select c.id, c.status = 'escalated' or exists (select 1 from audit_events e"
            " where e.case_id = c.id and e.kind = 'escalated'),"
            " (select m.text from case_messages m where m.case_id = c.id and m.role = 'customer'"
            "  order by m.created_at limit 1),"
            " exists (select 1 from case_messages m where m.case_id = c.id and m.role = 'agent')"
            # Sin las 3 preguntas del operador (decisión 109), que quedan archivadas.
            " from cases c where c.archived_at is null order by c.created_at"
        ).fetchall()
        events = conn.execute(
            "select kind, payload from audit_events where kind in ('verification_checked',"
            " 'tool_call')"
        ).fetchall()
    for _, escalated, first, answered in cases:
        if escalated:
            data["escalated"] += 1
        elif answered and first:
            data["resolved"].append(" ".join(str(first).split())[:140])
    actions = data["actions"]
    for kind, payload in events:
        payload = payload or {}
        if kind == "verification_checked" and payload.get("result") == "verified":
            actions["verified"] += 1
        elif kind == "tool_call" and payload.get("tool") == "ofrecer_cupon":
            actions["offer_denied"] += payload.get("status") == "denied"
        elif kind == "tool_call" and payload.get("status") == "approval_required":
            actions["refund_pending"] += payload.get("tool") == "iniciar_reembolso"
    data["resolved"] = data["resolved"][:8]
    return data


def request_pilot(conn: psycopg.Connection, trial_id: uuid.UUID) -> None:
    conn.execute(
        "update trials set pilot_requested_at = coalesce(pilot_requested_at, now()) where id = %s",
        (trial_id,),
    )


def contact_operator(conn: psycopg.Connection, mailer: Mailer, trial: Trial) -> bool:
    """Avisa al operador por email, una sola vez por prueba. Devuelve si mandó el aviso."""
    from app.panel import auth

    row = conn.execute(
        "update trials set contact_requested_at = now()"
        " where id = %s and contact_requested_at is null returning id",
        (trial.id,),
    ).fetchone()
    operator = auth.operator_email()
    if row is None or not operator:
        return False
    texts = TEXTS[trial.language]
    mailer.send(
        Email(
            to=operator,
            subject=texts["contact_subject"].format(domain=trial.domain),
            body=texts["contact_body"].format(
                site=trial.site_url, email=trial.email, status=trial.status
            ),
        )
    )
    return True


def convert(
    conn: psycopg.Connection,
    trial_id: uuid.UUID,
    *,
    company: str,
    email: str,
    password_hash: str,
) -> Company:
    """Convierte la empresa de prueba en una real: el nombre elegido, su usuario admin, sin la
    marca ni los límites de la prueba y sin la tienda de ejemplo. Quedan las páginas del sitio y
    el catálogo."""
    from app.cases.archive import archive_cases
    from app.companies.create import CompanyError, chat_slug
    from app.panel import auth

    trial = get(conn, trial_id, lock=True)
    if trial is None or trial.status not in ACTIVE or trial.tenant_id is None:
        raise CompanyError("La prueba ya no está disponible. Registrate de nuevo.")
    tenant_id = trial.tenant_id
    name, email = company.strip(), email.strip().lower()
    if not 2 <= len(name) <= 80:
        raise CompanyError("El nombre de la empresa tiene que tener entre 2 y 80 caracteres.")
    taken = conn.execute(
        "select 1 from tenants where lower(name) = %s and status <> 'deleted' and id <> %s",
        (name.lower(), tenant_id),
    ).fetchone()
    if taken:
        raise CompanyError("Ya hay una empresa con ese nombre.")
    used = conn.execute(
        "select 1 from users where lower(email) = %s and password_hash is not null", (email,)
    ).fetchone()
    if used or email == auth.operator_email():
        raise CompanyError("Ese email ya tiene un usuario.")
    with tenant_scope(conn, tenant_id):
        conn.execute(
            "update tenants set name = %s, settings = (settings - 'trial' - 'behind_the_scenes'"
            " - 'monthly_budget_usd') || %s where id = %s",
            (name, Jsonb({"from_trial": str(trial.id)}), tenant_id),
        )
        user = conn.execute(
            "insert into users (tenant_id, email, role, password_hash)"
            " values (%s, %s, 'owner', %s) returning id",
            (tenant_id, email, password_hash),
        ).fetchone()
        assert user is not None
        # Sin los pedidos de ejemplo: se apagan las herramientas de la API simulada.
        conn.execute("update tools set approved = false where tenant_id = %s", (tenant_id,))
        conn.execute("update case_types set active = false where tenant_id = %s", (tenant_id,))
    # Y se desconecta (con la conexión dueña, como el borrado de empresas).
    conn.execute("delete from system_connections where tenant_id = %s", (tenant_id,))
    archive_cases(conn, tenant_id, None)
    conn.execute(
        "update trials set status = 'converted', converted_at = now(),"
        " pilot_requested_at = coalesce(pilot_requested_at, now()) where id = %s",
        (trial.id,),
    )
    _SANDBOXES.pop(tenant_id, None)
    return Company(tenant_id, user[0], name, chat_slug(conn, tenant_id) or "")


# -- borrado a los 7 días ---------------------------------------------------------------------
def expire(conn: psycopg.Connection, trial_id: uuid.UUID) -> bool:
    """Borra la empresa de prueba y todos sus datos si no pasó a piloto. Idempotente: una prueba
    ya convertida o ya vencida no se toca. Devuelve si borró algo."""
    from app.companies import delete as removal

    trial = get(conn, trial_id, lock=True)
    if trial is None or trial.status in ("converted", "expired"):
        return False
    if trial.tenant_id is not None:
        found = removal.company(conn, trial.tenant_id)
        if found is not None:
            removal.delete_company(
                conn, trial.tenant_id, operator="prueba-gratis", confirm_name=found[0]
            )
        _SANDBOXES.pop(trial.tenant_id, None)
    conn.execute("update trials set status = 'expired' where id = %s", (trial.id,))
    return True


def run_expire_job(conn: psycopg.Connection, job: Job) -> None:
    expire(conn, uuid.UUID(str(job.payload["trial_id"])))


def operator_rows(conn: psycopg.Connection) -> list[Trial]:
    rows = conn.execute(
        f"select {_COLUMNS} from trials order by created_at desc limit 200"
    ).fetchall()
    return [Trial(*row) for row in rows]
