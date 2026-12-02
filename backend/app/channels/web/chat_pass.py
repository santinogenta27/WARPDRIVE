"""El chat antes de salir en vivo (decisión 108).

Hasta que la empresa sale en vivo, su página `/c/…` y el widget no atienden al público: muestran
un aviso amable. El dueño lo prueba desde el panel (Test, la vista previa y "Open your chat
page"), que le da un **pase**: una firma con su empresa y un vencimiento. Con el pase se abre
una sesión del chat; sin él, `POST /chat/session` responde 403.

Atienden siempre al público: las empresas en vivo o en pausa (en pausa responde una persona,
decisión 090), las de demo (Acme y Northwind) y las pruebas gratis (decisión 075).
"""

import hmac
import time
import uuid

import psycopg

from app.db.connection import tenant_scope

PASS_SECONDS = 12 * 3600  # como la sesión del panel


def _signature(tenant_id: uuid.UUID, expires: int) -> str:
    from app.panel import auth

    return auth._sign(f"chat-pase:{tenant_id}:{expires}")


def issue(tenant_id: uuid.UUID, now: float | None = None) -> str:
    """Un pase para probar el chat de la empresa antes de salir en vivo."""
    expires = int(now if now is not None else time.time()) + PASS_SECONDS
    return f"{expires}.{_signature(tenant_id, expires)}"


def valid(tenant_id: uuid.UUID, value: str, now: float | None = None) -> bool:
    expires, _, signature = (value or "").partition(".")
    if not expires.isdigit() or not signature:
        return False
    if int(expires) < (now if now is not None else time.time()):
        return False
    return hmac.compare_digest(signature, _signature(tenant_id, int(expires)))


def is_public(conn: psycopg.Connection, tenant_id: uuid.UUID) -> bool:
    """¿El chat atiende a cualquiera? En vivo, en pausa, de demo o una prueba gratis."""
    from app.companies import go_live

    if go_live.is_live(conn, tenant_id) or go_live.is_paused(conn, tenant_id):
        return True
    with tenant_scope(conn, tenant_id):
        row = conn.execute(
            "select settings ? 'trial' or settings ? 'demo' from tenants where id = %s",
            (tenant_id,),
        ).fetchone()
    return bool(row and row[0])


def allowed(conn: psycopg.Connection, tenant_id: uuid.UUID, value: str) -> bool:
    return is_public(conn, tenant_id) or valid(tenant_id, value)
