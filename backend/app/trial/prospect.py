"""Prueba armada por el operador para un prospecto (decisión 109).

1. `create`: el operador pega la URL de la tienda (y, si quiere, nombre, empresa y email del
   contacto). Se arma igual que `/try`, sin email ni código: la empresa de prueba se crea ya y
   se encolan el armado y el borrado a los 14 días.
2. El link `/try/p/{código}`: un código al azar de 192 bits. En la base va su hash (como `/try`)
   y, para volver a copiarlo, cifrado con la clave de la empresa.
3. `run_questions` (fase `questions` del job de armado): al quedar lista, le hace 3 preguntas al
   agente de la prueba por el mismo camino que el chat y guarda lo que respondió, tal cual.
4. Avisos al operador, una sola vez cada uno: cuando el prospecto abre el link y cuando manda su
   primer mensaje. Se marcan con `update … where … is null` y el email sale por un job con clave
   idempotente.
5. `delete`: la borra (como el vencimiento) y el link deja de andar.
"""

import hashlib
import hmac
import logging
import os
import secrets
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import psycopg
from psycopg.types.json import Jsonb

from app.companies.create import EMAIL
from app.db.connection import tenant_scope
from app.jobs.queue import enqueue
from app.mailer import Email, Mailer
from app.trial import service

logger = logging.getLogger(__name__)

PROSPECT_DAYS = 14
QUESTIONS_PHASE = "questions"
NOTIFY_PHASE = "notify"
PATH = "/try/p/"
QUESTIONS: dict[str, dict[str, str]] = {
    "en": {
        "price": "How much is the {product}?",
        "link": "Can you send me a link to buy the {product}?",
        "returns": "What's your return policy?",
        "shipping": "How long does shipping take?",
    },
    "es": {
        "price": "¿Cuánto sale {product}?",
        "link": "¿Me pasás el link para comprar {product}?",
        "returns": "¿Cómo son las devoluciones?",
        "shipping": "¿Cuánto tarda el envío?",
    },
}
NOTICES = {
    "opened": ("El prospecto abrió la prueba", "abrió el link de la prueba"),
    "first_message": ("El prospecto escribió en la prueba", "mandó su primer mensaje"),
}


class ProspectError(ValueError):
    """Dato inválido: el mensaje se le muestra al operador."""


def public_base() -> str:
    return (os.environ.get("PUBLIC_BASE_URL") or "http://localhost:8000").rstrip("/")


def link(code: str) -> str:
    return f"{public_base()}{PATH}{code}"


# -- armado -----------------------------------------------------------------------------------
def create(
    conn: psycopg.Connection,
    *,
    site: str,
    name: str = "",
    company: str = "",
    email: str = "",
    language: str = "en",
    wholesale: bool = False,
    signup_url: str = "",
) -> tuple[service.Trial, str]:
    """Arma la prueba para un prospecto. Devuelve la prueba y el código del link.
    `wholesale`: la casilla "Mayorista: sin precios" (decisión 121); `signup_url`, el link de
    registro de la tienda (opcional)."""
    from app import net
    from app.crypto import encrypt_for
    from app.trial import wholesale as sales

    signup_url = sales.clean_signup(signup_url) if wholesale else ""
    language = "es" if language == "es" else "en"
    url, domain = service.normalize_site(site, language)
    try:  # una dirección interna no llega ni a guardarse (decisión 076)
        net.check_url(url)
    except net.UnsafeURL as error:
        if "resolver" in str(error):
            raise ProspectError(f"No encontramos el sitio {domain}.") from error
        raise ProspectError("La dirección de la tienda no es válida.") from error
    email = email.strip().lower()
    if email and (not EMAIL.match(email) or len(email) > 200):
        raise ProspectError("El email del contacto no es válido.")
    name, company = name.strip()[:80], company.strip()[:80]
    code = secrets.token_urlsafe(24)
    row = conn.execute(
        "insert into trials (prospect, site_url, domain, email, language, token_hash, status,"
        " ip_hash, contact_name, contact_company, prospect_expires_at, wholesale, signup_url)"
        " values (true, %s, %s, %s, %s, %s, 'building', 'operador', %s, %s, now() + %s, %s, %s)"
        " returning id",
        (url, domain, email, language, service._hash(code), name, company,
         timedelta(days=PROSPECT_DAYS), wholesale, signup_url),
    ).fetchone()  # fmt: skip
    assert row is not None
    trial = service.get(conn, row[0])
    assert trial is not None
    tenant_id = service._new_tenant(conn, trial)
    conn.execute(
        "update trials set company_id = %s, code_enc = %s,"
        " progress = jsonb_build_object('step', 'crawl', 'attempt', 1, 'started_at', now(),"
        " 'at', now()) where id = %s",
        (tenant_id, encrypt_for(tenant_id, code), trial.id),
    )
    enqueue(
        conn,
        service.JOB_KIND,
        service._build_payload(trial.id, tenant_id, code, 1),
        idempotency_key=f"trial-build-{trial.id}",
        max_attempts=3,
    )
    enqueue(
        conn,
        service.EXPIRE_JOB,
        {"trial_id": str(trial.id)},
        idempotency_key=f"trial-expire-{trial.id}",
        run_after=datetime.now(UTC) + timedelta(days=PROSPECT_DAYS),
    )
    created = service.get(conn, trial.id)
    assert created is not None
    return created, code


def code_of(trial: service.Trial) -> str | None:
    """El código del link, para el botón "Copy link"."""
    from app.crypto import decrypt_for

    if not trial.code_enc or trial.tenant_id is None:
        return None
    try:
        return decrypt_for(trial.tenant_id, trial.code_enc)
    except Exception:  # noqa: BLE001 — sin la clave no se muestra el link
        logger.warning("No se pudo leer el link de la prueba %s", trial.id)
        return None


def usable(trial: service.Trial | None) -> bool:
    """¿El link sigue andando? Una prueba de prospecto que no venció ni se borró."""
    if trial is None or not trial.prospect or trial.status not in service.ACTIVE | {"failed"}:
        return False
    expires = trial.prospect_expires_at
    return expires is None or expires > datetime.now(UTC)


def rows(conn: psycopg.Connection) -> list[service.Trial]:
    found = conn.execute(
        f"select {service._COLUMNS} from trials where prospect order by created_at desc limit 200"
    ).fetchall()
    return [service.Trial(*row) for row in found]


def delete(conn: psycopg.Connection, trial_id: uuid.UUID) -> bool:
    """Borra la prueba (la empresa y sus datos) y desactiva el link. Idempotente."""
    trial = service.get(conn, trial_id)
    if trial is None or not trial.prospect:
        return False
    conn.execute(
        "update trials set prospect_expires_at = least(prospect_expires_at, now()) where id = %s",
        (trial_id,),
    )
    service.expire(conn, trial_id)
    return True


# -- vista del operador sin aviso -------------------------------------------------------------
def operator_signature(trial_id: uuid.UUID) -> str:
    """La firma que lleva el link desde la lista del operador: abrirlo no cuenta como apertura."""
    from app.panel import auth

    return auth._sign(f"prospect-op:{trial_id}")[:32]


def is_operator(trial_id: uuid.UUID, value: str) -> bool:
    return bool(value) and hmac.compare_digest(value, operator_signature(trial_id))


# -- avisos, una sola vez ---------------------------------------------------------------------
def note_opened(conn: psycopg.Connection, trial: service.Trial) -> bool:
    """El prospecto abrió el link: marca la apertura y encola un solo aviso."""
    row = conn.execute(
        "update trials set opened_at = now() where id = %s and prospect and opened_at is null"
        " returning id",
        (trial.id,),
    ).fetchone()
    if row is None:
        return False
    _enqueue_notice(conn, trial.id, "opened")
    return True


def note_first_message(conn: psycopg.Connection, tenant_id: uuid.UUID) -> bool:
    """El primer mensaje del prospecto en el chat (lo llama `count_message`)."""
    row = conn.execute(
        "update trials set first_message_at = now() where company_id = %s and prospect"
        " and first_message_at is null and status = any(%s) returning id",
        (tenant_id, list(service.ACTIVE)),
    ).fetchone()
    if row is None:
        return False
    _enqueue_notice(conn, row[0], "first_message")
    return True


def _enqueue_notice(conn: psycopg.Connection, trial_id: uuid.UUID, event: str) -> None:
    enqueue(
        conn,
        service.JOB_KIND,
        {"trial_id": str(trial_id), "phase": NOTIFY_PHASE, "event": event},
        idempotency_key=f"prospect-{event}-{trial_id}",
        max_attempts=3,
    )


def _first_message(conn: psycopg.Connection, trial: service.Trial) -> str:
    if trial.tenant_id is None:
        return ""
    with tenant_scope(conn, trial.tenant_id):
        row = conn.execute(
            "select m.text from case_messages m join cases c on c.id = m.case_id"
            " where m.role = 'customer' and c.archived_at is null order by m.created_at limit 1"
        ).fetchone()
    return " ".join(str(row[0]).split())[:300] if row else ""


def notice(conn: psycopg.Connection, trial: service.Trial, event: str) -> tuple[str, str]:
    """(asunto, cuerpo) del aviso al operador."""
    title, verb = NOTICES[event]
    who = trial.contact_name or trial.contact_company or trial.email or "El prospecto"
    lines = [
        f"{who} {verb}.",
        "",
        f"Tienda: {trial.name} ({trial.site_url})",
        f"Contacto: {trial.contact_name or '-'} · {trial.contact_company or '-'}"
        f" · {trial.email or '-'}",
        f"Mensajes: {trial.messages}/{service.MAX_MESSAGES}",
    ]
    if event == "first_message":
        lines.append(f"Primer mensaje: {_first_message(conn, trial) or '-'}")
    lines.append(f"Panel: {public_base()}/panel/operator/prospects")
    return f"{title}: {trial.name} · {trial.domain}", "\n".join(lines) + "\n"


def send_notice(conn: psycopg.Connection, trial_id: uuid.UUID, event: str, mailer: Mailer) -> None:
    """El job del aviso. La clave idempotente del job asegura uno solo por evento."""
    from app.panel import auth

    operator = auth.operator_email()
    trial = service.get(conn, trial_id)
    if not operator or trial is None or event not in NOTICES:
        return
    subject, body = notice(conn, trial, event)
    mailer.send(Email(to=operator, subject=subject, body=body))


# -- las 3 preguntas --------------------------------------------------------------------------
def _short(product: dict[str, Any]) -> str:
    from app.trial import catalog

    return str(product.get("short") or catalog.short_name(str(product.get("name") or "")))


def questions_for(trial: service.Trial) -> list[tuple[str, str]]:
    """(tipo, pregunta) de las 3 preguntas: un producto con su precio, el link para comprar otro
    y devoluciones (o envíos). Un sitio sin productos: las sugerencias de servicios."""
    texts = QUESTIONS[trial.language if trial.language in QUESTIONS else "en"]
    products = [p for p in trial.products or [] if p.get("name")]
    priced = [p for p in products if p.get("price")] or products
    if not priced:
        suggestions = service.suggestions_for(trial.language, [], "services")
        return [("service", q) for q in suggestions[:3]]
    stocked = [p for p in priced if p.get("in_stock", True)] or priced
    first = stocked[0]
    others = [p for p in stocked if _short(p) != _short(first)]
    second = others[0] if others else first
    policies = ((trial.progress.get("quality") or {}).get("policies")) or []
    third = "shipping" if "shipping" in policies and "returns" not in policies else "returns"
    return [
        ("price", texts["price"].format(product=_short(first))),
        ("link", texts["link"].format(product=_short(second))),
        (third, texts[third]),
    ]


def _session_sender(trial_id: uuid.UUID, n: int) -> str:
    from app.contacts import WEB_PREFIX

    digest = hashlib.sha256(f"prospect-q:{trial_id}:{n}".encode()).hexdigest()
    return f"{WEB_PREFIX}{digest}"


WAIT = timedelta(minutes=1)  # entre una espera y otra a que termine de indexar
# Desde que se armó; después pregunta igual: el operador no se queda sin las preguntas. Es por
# tiempo y no por cantidad de esperas: el worker puede tardar varios minutos en despertar.
MAX_WAIT = timedelta(minutes=20)
OTHER_POLICY = {"returns": "shipping", "shipping": "returns"}


def run_questions(conn: psycopg.Connection, trial_id: uuid.UUID, wait: int = 0) -> None:
    """Le hace las 3 preguntas al agente de la prueba y guarda sus respuestas tal cual (texto de
    `case_messages`). Idempotente: con las respuestas ya guardadas no hace nada. Los casos quedan
    archivados: no son del prospecto ni cuentan para sus 30 mensajes.

    Espera a que el catálogo y las páginas terminen de indexarse: con la mitad de los vectores el
    agente deriva preguntas que sí puede responder (pasó con Death Wish). Si la de la política
    deriva, prueba con la otra (devoluciones o envíos): las dos son respuestas reales."""
    trial = service.get(conn, trial_id)
    if trial is None or not trial.prospect or trial.status != "ready" or trial.tenant_id is None:
        return
    if trial.progress.get("questions"):
        return
    if trial.indexing and datetime.now(UTC) - trial.created_at < MAX_WAIT:
        enqueue(
            conn,
            service.JOB_KIND,
            {"trial_id": str(trial_id), "phase": QUESTIONS_PHASE, "wait": wait + 1},
            idempotency_key=f"prospect-questions-{trial_id}-w{wait + 1}",
            run_after=datetime.now(UTC) + WAIT,
            max_attempts=2,
        )
        return
    asked = questions_for(trial)
    answers = [_ask(conn, trial, n, kind, question) for n, (kind, question) in enumerate(asked)]
    last = answers[-1]
    other = OTHER_POLICY.get(str(last["kind"]))
    if other and (last.get("answer") is None or last.get("escalated")):
        texts = QUESTIONS[trial.language if trial.language in QUESTIONS else "en"]
        retry = _ask(conn, trial, len(asked), other, texts[other])
        if retry.get("answer") is not None and not retry.get("escalated"):
            answers[-1], retry = retry, last
        _archive(conn, trial.tenant_id, [retry])
    _archive(conn, trial.tenant_id, answers)
    conn.execute(
        "update trials set progress = progress || %s where id = %s",
        (Jsonb({"questions": answers}), trial_id),
    )


def _ask(
    conn: psycopg.Connection, trial: service.Trial, n: int, kind: str, question: str
) -> dict[str, Any]:
    """Una pregunta al agente de la prueba, por el mismo camino que el chat, con su respuesta tal
    cual quedó en el caso. Si el turno falla, sin respuesta (nunca una inventada)."""
    import time

    from app.channels.base import InboundMessage
    from app.channels.inbound import handle_inbound
    from app.channels.web.channel import WebChannel
    from app.companies.agent import build_agent
    from app.companies.create import chat_address, chat_slug

    tenant_id = trial.tenant_id
    assert tenant_id is not None
    address = chat_address(chat_slug(conn, tenant_id) or "")
    sender = _session_sender(trial.id, n)
    message = InboundMessage(
        phone_number_id=address,
        wamid=f"web.prospect.{trial.id.hex}.{n}",
        sender=sender,
        timestamp=int(time.time()),
        type="text",
        text=question,
    )
    try:
        with conn.transaction():
            handle_inbound(
                conn,
                message,
                channel=WebChannel(address),
                agent=lambda c: build_agent(c, tenant_id),
            )
    except Exception as error:  # noqa: BLE001 — se informa: nunca se inventa una respuesta
        logger.warning("Prueba %s: la pregunta %s falló: %s", trial.id, n, error)
        return {"kind": kind, "question": question, "answer": None, "error": True}
    return {"kind": kind, "question": question, **_answer(conn, tenant_id, sender)}


def _archive(
    conn: psycopg.Connection, tenant_id: uuid.UUID | None, answers: list[dict[str, Any]]
) -> None:
    from app.audit import log as audit_log

    assert tenant_id is not None
    with tenant_scope(conn, tenant_id):
        cases = [str(a["case_id"]) for a in answers if a.get("case_id")]
        archived = conn.execute(
            "update cases set archived_at = now() where id = any(%s::uuid[])"
            " and archived_at is null returning id",
            (cases,),
        ).fetchall()
    for (case_id,) in archived:
        audit_log.record(
            conn, tenant_id, case_id, "case_archived", {"motivo": "Preguntas para el prospecto"}
        )


def _answer(conn: psycopg.Connection, tenant_id: uuid.UUID, sender: str) -> dict[str, Any]:
    """Lo que el agente le mandó a ese contacto, tal cual quedó en el caso."""
    from app.contacts import hash_address

    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "select c.id, m.text, c.status = 'escalated' from cases c"
            " join contacts k on k.id = c.contact_id"
            " join case_messages m on m.case_id = c.id and m.role = 'agent'"
            " where k.phone_hash = %s order by m.created_at desc limit 1",
            (hash_address(sender),),
        ).fetchone()
    if row is None:
        return {"answer": None, "error": True}
    return {"case_id": str(row[0]), "answer": row[1], "escalated": bool(row[2])}


def enqueue_questions(conn: psycopg.Connection, trial_id: uuid.UUID) -> None:
    enqueue(
        conn,
        service.JOB_KIND,
        {"trial_id": str(trial_id), "phase": QUESTIONS_PHASE},
        idempotency_key=f"prospect-questions-{trial_id}",
        max_attempts=2,
    )
