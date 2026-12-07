"""Cargar todo desde la web de la empresa (Hito QA 3, decisión 104).

El primer paso del asistente "Go live": la empresa pega la dirección de su web y se cargan solos
sus productos, sus páginas y sus políticas, como en la prueba gratis (decisión 101):

1. Se abre el sitio con el cliente seguro (decisión 076) y se detecta la plataforma.
2. El catálogo se lee por la fuente pública de la plataforma y se indexa como un documento con
   nombre, precio, stock y link de cada producto.
3. Las páginas se leen con Knowledge (`knowledge.sync`): primero las de ayuda y políticas.
4. El dominio, con y sin `www.`, pasa a los permitidos del chat: el cliente no lo escribe.

Correrlo de nuevo reemplaza lo anterior sin duplicar nada. No manda nada a un modelo salvo los
embeddings (no usa el modelo de respaldo de la prueba).
"""

import re
import time
import uuid
from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

import httpx
import psycopg
from psycopg.types.json import Jsonb

from app.channels.web import widget
from app.companies import knowledge
from app.db.connection import tenant_scope
from app.llm.embedder import Embedder
from app.onboarding import ingest
from app.rag.indexer import index_document
from app.trial import service, sources
from app.trial.sources import SiteError

CATALOG_SOURCE = "catalogo_del_sitio"
PASTED_PREFIX = "pegado:"
CATALOG_SECONDS = 90.0  # en segundo plano (job): alcanza para 150 páginas de producto
SETTINGS_KEY = "site"
PLATFORM_NAMES = {
    "shopify": "Shopify",
    "tiendanube": "Tiendanube",
    "woocommerce": "WooCommerce",
    "wix": "Wix",
    "squarespace": "Squarespace",
    "bigcommerce": "BigCommerce",
    "magento": "Magento",
    "vtex": "VTEX",
    "prestashop": "PrestaShop",
}
# Lo que más preguntan los clientes (decisión 104): (clave, nombre en el panel, cómo reconocerlo).
TOPICS = (
    (
        "shipping",
        "Shipping",
        re.compile(r"env[ií]os?|shipping|deliver|entrega|despacho", re.I),
    ),
    (
        "returns",
        "Returns and exchanges",
        re.compile(r"devoluc|return|refund|reembols|cambios?\b|exchange", re.I),
    ),
    ("payments", "Payment methods", re.compile(r"pagos?\b|payment|cuotas|medios de pago", re.I)),
    (
        "contact",
        "Hours and contact",
        re.compile(r"contact|horario|hours|sucursal|locales|store locat", re.I),
    ),
    (
        "faq",
        "Frequently asked questions",
        re.compile(r"faq|preguntas|frequently asked|ayuda|help", re.I),
    ),
)
TOPIC_NAMES = {key: name for key, name, _ in TOPICS}


class ImportError_(ValueError):  # noqa: N801 — no pisa el ImportError de Python
    """La web no se pudo leer. El mensaje es para el cliente, en palabras simples."""


@dataclass(frozen=True)
class Imported:
    url: str
    domain: str
    platform: str  # shopify, tiendanube, woocommerce, wix, … u "other"
    products: int
    pages: int
    shop: str = ""  # la dirección *.myshopify.com, para conectar con un clic (decisión 105)

    @property
    def platform_name(self) -> str:
        return PLATFORM_NAMES.get(self.platform, "")


def _client() -> httpx.Client:
    from app.trial import build

    return build.safe_client()


MESSAGES = {
    "site": "We couldn't open that address. Check that it's your website's address, like "
    "yourstore.com.",
    "unreachable": "We couldn't open your website. Check that it's online and try again.",
    "not_found": "We couldn't find that website. Check the address and try again.",
    "blocked": "Your website didn't let us in (it blocks automatic visits). Our team can load it "
    "for you.",
    "password": "Your store is password protected. Remove the password or ask our team to load "
    "it for you.",
    "empty": "We opened your website but found no text or products to read. Our team can load "
    "it for you.",
    "slow": "Reading your website took too long. Try again, or our team can load it for you.",
}


def _message(code: str) -> str:
    return MESSAGES.get(code, MESSAGES["unreachable"])


def run(
    conn: psycopg.Connection,
    tenant_id: uuid.UUID,
    raw: str,
    embedder: Embedder,
    *,
    language: str = "en",
) -> Imported:
    """Lee la web, guarda sus páginas y su catálogo, y suma el dominio al chat."""
    try:
        url, domain = service.normalize_site(raw, language)
    except service.TrialError as error:
        raise ImportError_(_message("site")) from error
    client = _client()
    site: sources.Site | None = None
    try:
        try:
            site = sources.open_site(client, url)
        except SiteError as error:
            if error.code != "blocked":
                raise ImportError_(_message(error.code)) from error
        # Ya corre en segundo plano: por sitemap se leen todos, no solo los primeros 10 que la
        # prueba gratis muestra mientras arma (visto con una Tiendanube en la auditoría QA 3).
        found = sources.read_catalog(
            client,
            url,
            site=site,
            deadline=time.monotonic() + CATALOG_SECONDS,
            first=sources.MAX_PRODUCTS,
        )
    finally:
        client.close()
    start = site.url if site else url
    pages = 0
    try:
        knowledge.sync(conn, tenant_id, start, embedder)
        current = knowledge.site(conn, tenant_id)
        pages = len(knowledge.pages(conn, tenant_id, current.id)) if current else 0
    except Exception:  # noqa: BLE001 — con el catálogo alcanza; sin nada, se informa abajo
        pages = 0
    products = [p.as_dict() for p in found.products]
    if not products and not pages:
        raise ImportError_(_message("blocked" if site is None else "empty"))
    ingest.remove_source(conn, tenant_id, CATALOG_SOURCE)
    if products:
        index_document(
            conn,
            tenant_id,
            embedder,
            title="Catalog" if language == "en" else "Catálogo",
            source=CATALOG_SOURCE,
            text=service._catalog_text(products, language),
        )
    host = urlsplit(start).hostname or domain
    widget.add_domains(conn, tenant_id, sorted(sources.hosts_of(host)))
    platform = found.platform if found.platform != "other" else (site.platform if site else "")
    shop = shopify_shop(site.markup) if site else ""
    imported = Imported(start, domain, platform or "other", len(products), pages, shop)
    with tenant_scope(conn, tenant_id):
        conn.execute(
            "update tenants set settings = settings || jsonb_build_object(%s::text, %s::jsonb)"
            " where id = %s",
            (
                SETTINGS_KEY,
                Jsonb(
                    {
                        "status": "done",
                        "url": imported.url,
                        "domain": imported.domain,
                        "platform": imported.platform,
                        "products": imported.products,
                        "pages": imported.pages,
                        "shop": imported.shop,
                        "at": time.time(),
                    }
                ),
                tenant_id,
            ),
        )
    return imported


def load(conn: psycopg.Connection, tenant_id: uuid.UUID) -> Imported | None:
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "select settings -> %s from tenants where id = %s", (SETTINGS_KEY, tenant_id)
        ).fetchone()
    data: dict[str, Any] | None = row[0] if row else None
    if not data or data.get("status") in ("loading", "failed"):
        return None
    return Imported(
        str(data.get("url") or ""),
        str(data.get("domain") or ""),
        str(data.get("platform") or "other"),
        int(data.get("products") or 0),
        int(data.get("pages") or 0),
        str(data.get("shop") or ""),
    )


# -- en segundo plano --------------------------------------------------------------------------
# Leer una tienda lleva unos 20 s, pero indexar 150 productos y 30 páginas puede llevar minutos con
# los límites de los embeddings: un pedido web tan largo se corta. Se encola como un job del
# worker de la API y la pantalla muestra el avance (decisión 104).
JOB_KIND = "site_import"
STALE_SECONDS = 20 * 60  # una carga "leyendo" hace más que esto se da por fallida


@dataclass(frozen=True)
class Progress:
    status: str  # "", "loading", "failed" o "done"
    url: str = ""
    error: str = ""
    seconds: float = 0.0


def _save(conn: psycopg.Connection, tenant_id: uuid.UUID, data: dict[str, Any]) -> None:
    with tenant_scope(conn, tenant_id):
        conn.execute(
            "update tenants set settings = settings || jsonb_build_object(%s::text, %s::jsonb)"
            " where id = %s",
            (SETTINGS_KEY, Jsonb(data), tenant_id),
        )


def progress(conn: psycopg.Connection, tenant_id: uuid.UUID) -> Progress:
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "select settings -> %s from tenants where id = %s", (SETTINGS_KEY, tenant_id)
        ).fetchone()
    data: dict[str, Any] = (row[0] if row else None) or {}
    if not data:
        return Progress("")
    status = str(data.get("status") or "done")
    started = float(data.get("started") or data.get("at") or 0)
    elapsed = max(0.0, time.time() - started) if started else 0.0
    if status == "loading" and elapsed > STALE_SECONDS:
        return Progress("failed", str(data.get("url") or ""), _message("slow"), elapsed)
    return Progress(status, str(data.get("url") or ""), str(data.get("error") or ""), elapsed)


def start(conn: psycopg.Connection, tenant_id: uuid.UUID, raw: str, *, language: str = "en") -> str:
    """Valida la dirección y encola la carga. Devuelve la dirección normalizada."""
    from app.jobs.queue import enqueue

    try:
        url, domain = service.normalize_site(raw, language)
    except service.TrialError as error:
        raise ImportError_(_message("site")) from error
    now = time.time()
    _save(
        conn,
        tenant_id,
        {"status": "loading", "url": url, "domain": domain, "language": language, "started": now},
    )
    enqueue(
        conn,
        JOB_KIND,
        {"tenant_id": str(tenant_id), "url": url, "language": language},
        idempotency_key=f"{JOB_KIND}:{tenant_id}:{now}",
        max_attempts=1,
    )
    return url


def process(
    conn: psycopg.Connection, tenant_id: uuid.UUID, url: str, embedder: Embedder, language: str
) -> None:
    """La carga encolada. Nunca lanza: termina "done" o "failed" con el motivo en simple."""
    try:
        run(conn, tenant_id, url, embedder, language=language)
    except Exception as error:  # noqa: BLE001 — se informa en la pantalla
        if conn.info.transaction_status == psycopg.pq.TransactionStatus.INERROR:
            conn.rollback()
        message = str(error) if isinstance(error, ImportError_) else _message("unreachable")
        _save(conn, tenant_id, {"status": "failed", "url": url, "error": message})


def run_job(conn: psycopg.Connection, job: Any) -> None:
    from app.llm.client import PostgresUsageRecorder
    from app.llm.factory import embedder_from_env

    payload = job.payload
    tenant_id = uuid.UUID(str(payload["tenant_id"]))
    embedder = embedder_from_env(PostgresUsageRecorder(conn))
    process(conn, tenant_id, str(payload["url"]), embedder, str(payload.get("language") or "en"))


SHOPIFY_SHOP = re.compile(
    r"""(?:Shopify\.shop\s*=\s*|["']myshopify_domain["']\s*:\s*)["']([a-z0-9][a-z0-9-]*\.myshopify\.com)["']""",
    re.I,
)


def shopify_shop(markup: str) -> str:
    """La dirección *.myshopify.com que publican los temas de Shopify en la portada."""
    found = SHOPIFY_SHOP.search(markup[:400_000])
    return found.group(1).lower() if found else ""


def topics(conn: psycopg.Connection, tenant_id: uuid.UUID) -> dict[str, bool]:
    """Qué temas de los que más preguntan los clientes ya están en el conocimiento: por el título,
    la dirección de la página o el tema que eligió al pegarlo."""
    with tenant_scope(conn, tenant_id):
        rows = conn.execute(
            "select coalesce(title, ''), coalesce(file_name, ''), coalesce(source, '')"
            " from documents where status = 'ready'"
        ).fetchall()
    found = dict.fromkeys(TOPIC_NAMES, False)
    for title, address, source in rows:
        text = f"{title} {urlsplit(address).path if '://' in address else address}"
        for key, _, pattern in TOPICS:
            if source == f"{PASTED_PREFIX}{key}" or pattern.search(text):
                found[key] = True
    return found


def paste(
    conn: psycopg.Connection,
    tenant_id: uuid.UUID,
    topic: str,
    text: str,
    embedder: Embedder,
) -> uuid.UUID:
    """Lo que falta, pegado como texto: un documento con el nombre del tema. Pegarlo de nuevo lo
    reemplaza."""
    if topic not in TOPIC_NAMES:
        raise ImportError_("Choose what this text is about.")
    body = text.strip()
    if len(body) < 20:
        raise ImportError_("Paste a bit more text: at least one full sentence.")
    if len(body) > 50_000:
        raise ImportError_("That's too long to paste. Upload it as a file in Knowledge instead.")
    source = f"{PASTED_PREFIX}{topic}"
    ingest.remove_source(conn, tenant_id, source)
    return index_document(
        conn, tenant_id, embedder, title=TOPIC_NAMES[topic], source=source, text=body
    )
