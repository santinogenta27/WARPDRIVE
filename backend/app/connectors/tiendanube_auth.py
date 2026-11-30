"""Conectar Tiendanube con un clic, por OAuth (Hito QA 3, decisión 105).

La app de la plataforma (`TIENDANUBE_APP_ID` y `TIENDANUBE_CLIENT_SECRET`) se instala en la tienda
del cliente: Tiendanube le pide aprobar los permisos y vuelve al panel con un código, que se cambia
por el token de acceso y el número de la tienda (`user_id`). El state se firma y se ata a una
cookie, igual que en Shopify (decisión 067).
"""

import os
import uuid
from typing import Any
from urllib.parse import urlencode

import httpx

from app.connectors import shopify_auth

AUTHORIZE = "https://www.tiendanube.com/apps/{app_id}/authorize"
TOKEN_URL = "https://www.tiendanube.com/apps/authorize/token"
STATE_SUBJECT = "tiendanube"  # la "tienda" del state: todavía no se sabe el número
STATE_SECONDS = shopify_auth.STATE_SECONDS


class TokenError(ValueError):
    pass


def app_credentials() -> tuple[str, str] | None:
    app_id = (os.environ.get("TIENDANUBE_APP_ID") or "").strip()
    secret = (os.environ.get("TIENDANUBE_CLIENT_SECRET") or "").strip()
    return (app_id, secret) if app_id and secret else None


def make_state(tenant_id: uuid.UUID) -> str:
    return shopify_auth.make_state(tenant_id, STATE_SUBJECT)


def read_state(state: str) -> dict[str, Any] | None:
    return shopify_auth.read_state(state, STATE_SUBJECT)


def authorize_url(app_id: str, state: str) -> str:
    return f"{AUTHORIZE.format(app_id=app_id)}?{urlencode({'state': state})}"


def exchange_code(
    code: str, app_id: str, secret: str, *, transport: httpx.BaseTransport | None = None
) -> tuple[str, str]:
    """(número de tienda, token de acceso) a cambio del código de la vuelta."""
    if not code.strip():
        raise TokenError("Tiendanube didn't send the authorization.")
    with httpx.Client(transport=transport, timeout=15.0) as client:
        response = client.post(
            TOKEN_URL,
            json={
                "client_id": app_id,
                "client_secret": secret,
                "grant_type": "authorization_code",
                "code": code,
            },
        )
    try:
        body = response.json()
    except ValueError:
        body = {}
    token = str(body.get("access_token") or "") if isinstance(body, dict) else ""
    store = str(body.get("user_id") or "") if isinstance(body, dict) else ""
    if response.status_code != 200 or not token or not store.isdigit():
        raise TokenError("Tiendanube didn't accept the connection. Try again.")
    return store, token
