"""Guardián de políticas: ninguna herramienta se ejecuta sin pasar por acá.

Los permisos se aplican en código, nunca en el prompt. Orden de controles:
  1. La herramienta está habilitada para el tipo de caso y aprobada por el cliente.
  2. La entrada valida contra el esquema estricto del manifiesto.
  3. Identidad: si el manifiesto lo pide, el contacto está verificado.
  4. Dueño: el recurso (p. ej. el pedido) pertenece al contacto. Si no existe o es de otro, la
     respuesta es la misma, para no revelar que existe.
  5. Monto y riesgo: sobre `max_amount` se rechaza (con las alternativas de la política, si las
     tiene); riesgo alto o monto sobre `approval_over` crea una aprobación humana y no se
     ejecuta.
  6. Ejecución contra la API del cliente.
"""

import re
import uuid
from dataclasses import dataclass, field
from typing import Any, Literal

import psycopg
from jsonschema import Draft202012Validator
from psycopg.types.json import Jsonb

from app.contacts import hash_phone
from app.db.connection import tenant_scope
from app.sales import attribution, upsell
from app.tools.runtime import ToolRuntime, UpstreamResult, idempotency_key

DecisionStatus = Literal["executed", "denied", "approval_required", "failed"]
NOT_FOUND_FOR_CONTACT = "No hay un recurso con ese identificador entre los del contacto."
UNVERIFIED_REASON = "El contacto no está verificado."  # el agente pide la verificación
ALREADY_PENDING_REASON = "Ya hay una solicitud pendiente de aprobación para el mismo recurso."
# Cambio de idea (decisión 040): con una solicitud pendiente en el caso, otra acción sobre el
# mismo recurso espera a que se cancele la pendiente con esta herramienta interna.
CANCEL_PENDING = "cancelar_pendiente"
CHANGED_MIND_REASON = "Hay una solicitud pendiente para el mismo recurso en este caso."
_HIDDEN_FIELDS = {"customer_phone"}  # el modelo no necesita el teléfono en claro
ONE_OFFER_REASON = "Ya hubo una oferta en esta conversación."  # decisión 061
RETENTION_REASON = "Primero se ofrecen las alternativas de la política (retención)."  # 062


# Cómo se nombra cada alternativa de retención en una respuesta (decisión 107).
_ALTERNATIVE_WORDS = {
    "iniciar_cambio": re.compile(r"exchang|swap|\bcambi|otro talle|another size", re.I),
    "ofrecer_cupon": re.compile(r"coupon|cup[oó]n|descuento|discount", re.I),
    "ofrecer_envio_express": re.compile(r"express", re.I),
    "ofrecer_credito": re.compile(r"store credit|cr[eé]dito|nota de cr", re.I),
}


def _offered_in_text(text: str, offered: list[str], key: str = "") -> bool:
    """La respuesta nombra una alternativa aprobada y habla del mismo recurso: una oferta sobre
    otro pedido de la conversación no cuenta (visto en la demo de Northwind)."""
    number = re.sub(r"\D", "", key.split("=", 1)[-1]) if key else ""
    if not number or number not in re.sub(r"[^\d\s]", " ", text).split():
        return False
    return any(
        pattern.search(text) for name, pattern in _ALTERNATIVE_WORDS.items() if name in offered
    )


def _resource_key(manifest: dict[str, Any], tool_input: dict[str, Any]) -> str | None:
    """Recurso sobre el que actúa la herramienta: los campos de la clave de idempotencia del
    manifiesto, sin el caso (`"case_id + order_id"` -> `"order_id=1005"`)."""
    names = [part.strip() for part in str(manifest.get("idempotency_key") or "").split("+")]
    fields = [n for n in names if n and n != "case_id" and n in tool_input]
    return "&".join(f"{n}={tool_input[n]}" for n in fields) if fields else None


@dataclass(frozen=True)
class ContactContext:
    id: uuid.UUID
    phone_hash: str  # del cliente verificado por email si lo hay; si no, del contacto
    verified: bool


@dataclass
class GuardDecision:
    status: DecisionStatus
    result: dict[str, Any]  # lo que ve el modelo como resultado de la herramienta
    reason: str = ""
    side_effect: bool = False  # la herramienta modifica datos del cliente
    approval_id: uuid.UUID | None = None
    resources: dict[str, Any] = field(default_factory=dict)


def _sanitize(data: Any) -> Any:
    if isinstance(data, dict):
        return {k: _sanitize(v) for k, v in data.items() if k not in _HIDDEN_FIELDS}
    if isinstance(data, list):
        return [_sanitize(v) for v in data]
    return data


def _denied(reason: str, message: str | None = None) -> GuardDecision:
    return GuardDecision("denied", {"error": message or reason}, reason=reason)


def _over_max(manifest: dict[str, Any], max_amount: float) -> GuardDecision:
    """Sobre el máximo se rechaza siempre. Si la política tiene alternativas (decisión 039), el
    rechazo las trae: la misma herramienta hasta el máximo y las otras que permite. Así el agente
    ofrece lo permitido en lugar de solo negarse."""
    decision = _denied("El monto supera el máximo permitido para esta herramienta.")
    alternatives = manifest.get("alternatives")
    if alternatives:
        decision.result.update(
            {
                "maximo_permitido": max_amount,
                "alternativas": [
                    {"herramienta": manifest["name"], "maximo": max_amount},
                    *({"herramienta": name} for name in alternatives),
                ],
            }
        )
    return decision


def _amount(
    manifest: dict[str, Any], tool_input: dict[str, Any], resources: dict[str, Any]
) -> float | None:
    source = manifest.get("amount_from", "input.amount")
    scope, _, name = source.partition(".")
    value = tool_input.get(name) if scope == "input" else (resources.get(scope) or {}).get(name)
    return float(value) if isinstance(value, int | float) else None


class Guardian:
    def __init__(self, conn: psycopg.Connection, runtime: ToolRuntime) -> None:
        self._conn = conn
        self._runtime = runtime

    def manifests(self, tenant_id: uuid.UUID, names: list[str]) -> list[dict[str, Any]]:
        """Manifiestos aprobados del tenant, en el orden pedido."""
        if not names:
            return []
        with tenant_scope(self._conn, tenant_id):
            rows = self._conn.execute(
                "select name, manifest from tools where approved and name = any(%s)", (names,)
            ).fetchall()
        found = {row[0]: row[1] for row in rows}
        return [found[n] for n in names if n in found]

    def customer_phone(self, tenant_id: uuid.UUID, email: str) -> str | None:
        """Teléfono del cliente con ese email en el sistema de la empresa, para verificar la
        identidad por código. Usa `settings.identity_lookup` del tenant; None si no está
        configurado, si no hay un único cliente o si la API falla."""
        with tenant_scope(self._conn, tenant_id):
            row = self._conn.execute(
                "select settings -> 'identity_lookup' from tenants where id = %s", (tenant_id,)
            ).fetchone()
        lookup = row[0] if row else None
        if not isinstance(lookup, dict):
            return None
        try:
            found = self._runtime.call(
                lookup["method"], lookup["path"], {lookup.get("email_param", "email"): email}
            )
        except RuntimeError:
            return None
        if not found.ok or not isinstance(found.data, dict):
            return None
        matches = found.data.get(lookup.get("list_field", "customers")) or []
        phones = [m.get(lookup.get("phone_field", "phone")) for m in matches]
        return phones[0] if len(phones) == 1 and isinstance(phones[0], str) else None

    def execute(
        self,
        *,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        contact: ContactContext,
        tool_name: str,
        tool_input: dict[str, Any],
        allowed: set[str],
    ) -> GuardDecision:
        checked = self._precheck(tenant_id, contact, tool_name, tool_input, allowed)
        if isinstance(checked, GuardDecision):
            return checked
        manifest, resources = checked
        waiting = self._pending_in_case(tenant_id, case_id, manifest, tool_input)
        if waiting is not None:
            return waiting
        if tool_input.get("discount_percent"):
            unoffered = self._discount_without_offer(tenant_id, case_id, tool_input)
            if unoffered is not None:
                return unoffered
        retained = self._retention(tenant_id, case_id, manifest, tool_input, resources)
        if retained is not None:
            return retained
        decision = self._apply_risk_policy(
            tenant_id=tenant_id,
            case_id=case_id,
            manifest=manifest,
            tool_input=tool_input,
            resources=resources,
            approved_by_human=False,
        )
        if decision is not None:
            return decision
        return self._run(manifest, tool_input, case_id, resources, tenant_id)

    def execute_approved(
        self,
        *,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        contact: ContactContext,
        tool_name: str,
        tool_input: dict[str, Any],
    ) -> GuardDecision:
        """Ejecuta una acción ya aprobada por un humano: repite todos los controles salvo la
        aprobación (la herramienta pudo desaprobarse o el pedido cambiar de dueño o estado)."""
        checked = self._precheck(tenant_id, contact, tool_name, tool_input, {tool_name})
        if isinstance(checked, GuardDecision):
            return checked
        manifest, resources = checked
        decision = self._apply_risk_policy(
            tenant_id=tenant_id,
            case_id=case_id,
            manifest=manifest,
            tool_input=tool_input,
            resources=resources,
            approved_by_human=True,
        )
        if decision is not None:
            return decision
        return self._run(manifest, tool_input, case_id, resources, tenant_id)

    def _pending_in_case(
        self,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        manifest: dict[str, Any],
        tool_input: dict[str, Any],
    ) -> GuardDecision | None:
        """Cambio de idea: si el caso tiene una solicitud pendiente sobre el mismo recurso (el
        pedido) y la acción nueva es otra herramienta, no se hace hasta cancelar la pendiente.
        La misma herramienta sigue como antes: reusa la aprobación pendiente del caso."""
        if manifest["upstream"]["method"] == "GET":
            return None
        key = _resource_key(manifest, tool_input)
        if key is None:
            return None
        with tenant_scope(self._conn, tenant_id):
            row = self._conn.execute(
                "select t.name, a.params from approvals a join tools t on t.id = a.tool_id"
                " where a.case_id = %s and a.resource_key = %s and a.status = 'pending'"
                " and t.name <> %s limit 1",
                (case_id, key, manifest["name"]),
            ).fetchone()
        if row is None:
            return None
        return GuardDecision(
            "denied",
            {
                "error": (
                    f"Hay una solicitud pendiente de aprobación para el mismo pedido ({row[0]}). "
                    f"Si el cliente cambió de idea, cancelala primero con {CANCEL_PENDING} y "
                    "después hacé lo nuevo; si no, preguntale qué prefiere."
                ),
                "pendiente": {"herramienta": row[0], "parametros": row[1]},
            },
            reason=CHANGED_MIND_REASON,
        )

    def checkout_status(self, ref: str) -> dict[str, Any] | None:
        """Si la compra de una conversación se completó en la tienda (decisión 063). Solo
        lectura; None si la tienda no lo informa o no responde."""
        try:
            found = self._runtime.call("GET", "/checkouts/{ref}", {"ref": ref})
        except RuntimeError:
            return None
        return found.data if found.ok and isinstance(found.data, dict) else None

    # -- retención (decisión 062) ----------------------------------------------------------
    def _retention(
        self,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        manifest: dict[str, Any],
        tool_input: dict[str, Any],
        resources: dict[str, Any],
    ) -> GuardDecision | None:
        """Antes de cancelar o reembolsar, las alternativas que la política permite (cambio,
        crédito, cupón), una sola vez por caso y pedido. La primera llamada no se hace y trae las
        alternativas; si el cliente insiste, la próxima sigue sin volver a ofrecer. Solo las
        alternativas aprobadas cuentan: sin ninguna, no hay retención."""
        wanted = [str(name) for name in manifest.get("retention") or []]
        offered = [m["name"] for m in self.manifests(tenant_id, wanted)] if wanted else []
        if not offered:
            return None
        key = _resource_key(manifest, tool_input) or ""
        # El pedido como lo devuelve la tienda ("NW-4528"), no como lo escribió el modelo
        # ("4528"): si no, insistir con otra forma del número volvía a ofrecer (decisión 066).
        found = next((r for r in resources.values() if isinstance(r, dict) and r.get("id")), None)
        if found is not None and key.startswith("order_id="):
            key = f"order_id={found['id']}"
        with tenant_scope(self._conn, tenant_id):
            made = self._conn.execute(
                "insert into retention_offers (tenant_id, case_id, tool, resource_key,"
                " alternatives) values (%s, %s, %s, %s, %s)"
                " on conflict (tenant_id, case_id, tool, resource_key) do nothing returning id",
                (tenant_id, case_id, manifest["name"], key, offered),
            ).fetchone()
            last = self._conn.execute(
                "select text from case_messages where case_id = %s and role = 'agent'"
                " order by created_at desc limit 1",
                (case_id,),
            ).fetchone()
        if made is None:
            return None  # ya se ofrecieron y el cliente insiste: sigue
        # El agente ya las ofreció en su respuesta anterior y el cliente igual insiste: no se le
        # pregunta dos veces (Hito QA 3, decisión 107). Queda registrada como ofrecida.
        if last and _offered_in_text(str(last[0]), offered, key):
            return None
        return GuardDecision(
            "denied",
            {
                "retencion": True,
                "mensaje": (
                    "Todavía no se hizo. Primero ofrecé estas alternativas de la política. Si el "
                    "cliente insiste, en su próximo mensaje volvé a llamar esta herramienta y se "
                    "hace, sin volver a ofrecer."
                ),
                "alternativas": [{"herramienta": name} for name in offered],
            },
            reason=RETENTION_REASON,
            resources=resources,
        )

    # -- ventas cruzadas (decisión 061) -----------------------------------------------------
    def _discount_without_offer(
        self, tenant_id: uuid.UUID, case_id: uuid.UUID, tool_input: dict[str, Any]
    ) -> GuardDecision | None:
        """Un descuento en el link de compra sale solo de la oferta de esta conversación: hasta
        su porcentaje y para los productos ofrecidos."""
        with tenant_scope(self._conn, tenant_id):
            row = self._conn.execute(
                "select discount, skus from upsell_offers where case_id = %s", (case_id,)
            ).fetchone()
        wanted = float(tool_input["discount_percent"])
        skus = {str(item.get("sku")) for item in tool_input.get("items") or []}
        if row is None or wanted > float(row[0]) or not skus <= set(row[1] or []):
            return _denied(
                "Descuento sin una oferta en la conversación.",
                "Ese descuento no sale de una oferta de esta conversación: armá el link sin "
                "descuento.",
            )
        return None

    def offer_product(
        self,
        *,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        message: str,
        tool_input: dict[str, Any],
    ) -> GuardDecision:
        """Una venta cruzada: un producto de una regla activa del tipo de caso, hasta su
        descuento máximo, una vez por conversación y nunca en mal momento. Trae el producto de
        la tienda (precio y stock reales) y no lo ofrece sin stock."""
        product = str(tool_input.get("product") or "").strip()
        discount = tool_input.get("discount_percent", 0)
        if not product or not isinstance(discount, int | float) or discount < 0:
            return _denied("Parámetros inválidos.")
        with tenant_scope(self._conn, tenant_id):
            row = self._conn.execute(
                "select t.name from cases c join case_types t on t.id = c.case_type_id"
                " where c.id = %s",
                (case_id,),
            ).fetchone()
        kind = row[0] if row else None
        rule = next(
            (
                r
                for r in upsell.load(self._conn, tenant_id, active_only=True)
                if r.product.lower() == product.lower() and kind in r.case_types
            ),
            None,
        )
        if rule is None:
            return _denied("No hay una regla para ofrecer ese producto en este tipo de caso.")
        if discount > rule.max_discount:
            decision = _denied("El descuento supera el máximo de la regla.")
            decision.result["maximo_permitido"] = rule.max_discount
            return decision
        moment = upsell.bad_moment(self._conn, tenant_id, case_id, message)
        if moment is not None:
            return _denied(f"No es momento de ofrecer: {moment}")
        if upsell.offered(self._conn, tenant_id, case_id):
            return _denied(ONE_OFFER_REASON)
        try:
            found = self._runtime.call("GET", "/products", {"query": rule.product})
        except RuntimeError as exc:
            return GuardDecision("failed", {"error": "La API no respondió."}, str(exc))
        products = (found.data or {}).get("products") or [] if found.ok else []
        view = next((p for p in products if str(p.get("name")).lower() == product.lower()), None)
        if view is None or not view.get("in_stock"):
            return _denied("El producto no está disponible en la tienda.")
        skus = [str(v["sku"]) for v in view.get("variants") or []]
        with tenant_scope(self._conn, tenant_id):
            made = self._conn.execute(
                "insert into upsell_offers (tenant_id, case_id, rule_id, product, discount, skus)"
                " values (%s, %s, %s, %s, %s, %s) on conflict (tenant_id, case_id) do nothing"
                " returning id",
                (tenant_id, case_id, rule.id, view["name"], discount, skus),
            ).fetchone()
        if made is None:
            return _denied(ONE_OFFER_REASON)
        return GuardDecision(
            "executed",
            {"ok": True, "data": {"product": _sanitize(view), "discount_percent": discount}},
        )

    def cancel_pending(
        self, tenant_id: uuid.UUID, case_id: uuid.UUID, tool_input: dict[str, Any]
    ) -> GuardDecision:
        """El cliente cambió de idea: cancela las solicitudes pendientes de aprobación del caso
        (las de un pedido si viene `order_id`). Quedan rechazadas, así nadie las ejecuta
        después, y el caso vuelve a abierto. Solo toca las de este caso."""
        order = tool_input.get("order_id")
        with tenant_scope(self._conn, tenant_id):
            rows = self._conn.execute(
                "update approvals a set status = 'rejected', decided_at = now() from tools t"
                " where t.id = a.tool_id and a.case_id = %s and a.status = 'pending'"
                " and (%s::text is null or a.params ->> 'order_id' = %s::text)"
                " returning a.id, t.name, a.params",
                (case_id, order, order),
            ).fetchall()
            if rows:
                self._conn.execute(
                    "update cases set status = 'open', updated_at = now()"
                    " where id = %s and status = 'waiting_approval'",
                    (case_id,),
                )
        cancelled = [
            {"aprobacion": str(r[0]), "herramienta": r[1], "parametros": r[2]} for r in rows
        ]
        return GuardDecision(
            "executed",
            {"ok": True, "canceladas": cancelled},
            reason="Cancelada por el cliente." if rows else "No había nada pendiente.",
            side_effect=bool(rows),
        )

    def _precheck(
        self,
        tenant_id: uuid.UUID,
        contact: ContactContext,
        tool_name: str,
        tool_input: dict[str, Any],
        allowed: set[str],
    ) -> tuple[dict[str, Any], dict[str, Any]] | GuardDecision:
        if tool_name not in allowed:
            return _denied("Herramienta no habilitada para este tipo de caso.")
        found = self.manifests(tenant_id, [tool_name])
        if not found:
            return _denied("Herramienta inexistente o no aprobada por el cliente.")
        manifest = found[0]

        errors = sorted(
            Draft202012Validator(manifest["input_schema"]).iter_errors(tool_input), key=str
        )
        if errors:
            return _denied("Parámetros inválidos.", f"Parámetros inválidos: {errors[0].message}")

        if manifest["requires_verified_contact"] and not contact.verified:
            return _denied(UNVERIFIED_REASON)

        resources: dict[str, Any] = {}
        if manifest.get("owner_check"):
            owner = self._check_owner(manifest, tool_input, contact)
            if owner is None:
                return _denied("El recurso no pertenece al contacto.", NOT_FOUND_FOR_CONTACT)
            resources.update(owner)
        return manifest, resources

    def _apply_risk_policy(
        self,
        *,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        manifest: dict[str, Any],
        tool_input: dict[str, Any],
        resources: dict[str, Any],
        approved_by_human: bool,
    ) -> GuardDecision | None:
        """Riesgo bajo: se ejecuta. Riesgo alto o monto sobre `approval_over`: aprobación humana.
        Monto sobre `max_amount`: se rechaza siempre, aun con aprobación."""
        amount = _amount(manifest, tool_input, resources)
        max_amount = manifest.get("max_amount")
        if max_amount is not None and amount is not None and amount > max_amount:
            return _over_max(manifest, max_amount)
        if approved_by_human:
            return None
        approval_over = manifest.get("approval_over")
        needs_approval = manifest["risk"] == "high" or (
            approval_over is not None and amount is not None and amount > approval_over
        )
        if not needs_approval:
            return None
        approval_id = self._request_approval(tenant_id, case_id, manifest, tool_input)
        if approval_id is None:
            return GuardDecision(
                "denied",
                {
                    "status": "already_pending",
                    "mensaje": "Ya hay una solicitud igual en revisión. No se creó otra.",
                },
                reason=ALREADY_PENDING_REASON,
                resources=resources,
            )
        return GuardDecision(
            "approval_required",
            {
                "status": "approval_required",
                "mensaje": "La acción quedó pendiente de aprobación de una persona del equipo.",
            },
            reason="Requiere aprobación humana.",
            side_effect=True,
            approval_id=approval_id,
            resources=resources,
        )

    def _request_approval(
        self,
        tenant_id: uuid.UUID,
        case_id: uuid.UUID,
        manifest: dict[str, Any],
        params: dict[str, Any],
    ) -> uuid.UUID | None:
        """Crea la aprobación pendiente y pausa el caso. Una sola pendiente por recurso (el
        pedido): si ya hay una en este caso, se reusa; si está en otro caso, devuelve None y no
        crea nada. Sin clave de recurso, se reusa la idéntica del mismo caso."""
        tool_name = manifest["name"]
        key = _resource_key(manifest, params)
        with tenant_scope(self._conn, tenant_id):
            if key is not None:
                # Dos conversaciones a la vez por el mismo pedido: de a una (y el índice único
                # parcial de la migración 0014 lo garantiza en la base).
                self._conn.execute(
                    "select pg_advisory_xact_lock(hashtext(%s))",
                    (f"{tenant_id}:{tool_name}:{key}",),
                )
                row = self._conn.execute(
                    "select a.id, a.case_id from approvals a join tools t on t.id = a.tool_id"
                    " where t.name = %s and a.resource_key = %s and a.status = 'pending'",
                    (tool_name, key),
                ).fetchone()
                if row is not None and row[1] != case_id:
                    return None
            else:
                row = self._conn.execute(
                    "select a.id from approvals a join tools t on t.id = a.tool_id where"
                    " a.case_id = %s and t.name = %s and a.params = %s and a.status = 'pending'",
                    (case_id, tool_name, Jsonb(params)),
                ).fetchone()
            if row is None:
                row = self._conn.execute(
                    "insert into approvals (tenant_id, case_id, tool_id, params, resource_key)"
                    " select %s, %s, id, %s, %s from tools where name = %s returning id",
                    (tenant_id, case_id, Jsonb(params), key, tool_name),
                ).fetchone()
            self._conn.execute(
                "update cases set status = 'waiting_approval', updated_at = now() where id = %s",
                (case_id,),
            )
        assert row is not None
        approval_id: uuid.UUID = row[0]
        return approval_id

    def _check_owner(
        self, manifest: dict[str, Any], tool_input: dict[str, Any], contact: ContactContext
    ) -> dict[str, Any] | None:
        left, _, right = (part.strip() for part in manifest["owner_check"].partition("=="))
        resource_name, _, field_name = left.partition(".")
        if right != "contact.phone" or not field_name or "owner_lookup" not in manifest:
            return None  # expresión no soportada: se niega por seguridad
        lookup = manifest["owner_lookup"]
        found = self._runtime.call(lookup["method"], lookup["path"], tool_input)
        if not found.ok or not isinstance(found.data, dict):
            return None
        owner_value = found.data.get(field_name)
        if not isinstance(owner_value, str) or hash_phone(owner_value) != contact.phone_hash:
            return None
        return {resource_name: found.data}

    def _run(
        self,
        manifest: dict[str, Any],
        tool_input: dict[str, Any],
        case_id: uuid.UUID,
        resources: dict[str, Any],
        tenant_id: uuid.UUID,
    ) -> GuardDecision:
        upstream = manifest["upstream"]
        key = idempotency_key(manifest.get("idempotency_key"), {"case_id": case_id, **tool_input})
        side_effect = upstream["method"] != "GET"
        # El identificador de la conversación (decisión 063) lo pone el código, no el modelo.
        ref_field = manifest.get("conversation_ref")
        ref = attribution.conversation_ref(case_id)
        params = {**tool_input, ref_field: ref} if ref_field else tool_input
        try:
            outcome: UpstreamResult = self._runtime.call(
                upstream["method"], upstream["path"], params, key=key
            )
        except RuntimeError as exc:
            return GuardDecision(
                "failed", {"error": "La API no respondió."}, str(exc), side_effect=side_effect
            )
        if outcome.ok and ref_field and isinstance(outcome.data, dict):
            attribution.record(self._conn, tenant_id, case_id, ref, outcome.data)
        if outcome.ok:
            return GuardDecision(
                "executed",
                {"ok": True, "data": _sanitize(outcome.data)},
                side_effect=side_effect,
                resources=resources,
            )
        message = outcome.data.get("message") if isinstance(outcome.data, dict) else None
        return GuardDecision(
            "failed",
            {"error": message or f"La API respondió {outcome.status_code}."},
            reason=f"upstream {outcome.status_code}",
            side_effect=side_effect,
            resources=resources,
        )
