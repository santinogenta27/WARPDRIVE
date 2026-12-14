"""Pruebas gratis en el panel del operador (decisión 075): para hacer el seguimiento de quién
probó, cuánto lo usó y si pidió el piloto o hablar."""

import uuid
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, RedirectResponse, Response

from app.panel.html import esc, local_time, page
from app.panel.routes import Deps, Form, _forbidden, enter
from app.trial import service

router = APIRouter(prefix="/panel", include_in_schema=False)
STATUSES = {
    "code_sent": "Esperando el código",
    "building": "Armándose",
    "ready": "Lista",
    "failed": "No se pudo leer el sitio",
    "converted": "Convertida",
    "expired": "Borrada (venció)",
}


def _when(value: object) -> str:
    return local_time(value, "%d/%m %H:%M") if value else "—"  # type: ignore[arg-type]


def _asked(label: str, value: object) -> str:
    return f"{label} · {_when(value)}" if value else "—"


@router.get("/operator/trials", response_class=HTMLResponse)
def trials_page(request: Request, deps: Deps) -> Response:
    ctx = enter(request, deps)
    if isinstance(ctx, Response):
        return ctx
    if not ctx.session.admin:
        return _forbidden("Solo el operador de la plataforma ve las pruebas.")
    with deps.connection() as conn:
        trials = service.operator_rows(conn)
    rows = "".join(
        f"<tr><td><b>{esc(t.domain)}</b><br><span class='muted small'>{esc(t.site_url)}</span>"
        f"</td><td>{esc(t.email)}</td><td>{esc(STATUSES.get(t.status, t.status))}</td>"
        f"<td>{t.messages}/{service.MAX_MESSAGES}</td>"
        f"<td>{_asked('Pidió el piloto', t.pilot_requested_at)}</td>"
        f"<td>{_asked('Pidió hablar', t.contact_requested_at)}</td>"
        f"<td>{_when(t.created_at)}</td></tr>"
        for t in trials
    )
    table = (
        "<table><tr><th>Sitio</th><th>Email</th><th>Estado</th><th>Mensajes</th>"
        f"<th>Piloto</th><th>Hablar con Santino</th><th>Pedida</th></tr>{rows}</table>"
        if rows
        else '<p class="muted">Todavía nadie pidió una prueba.</p>'
    )
    body = f"""<h1>Pruebas gratis</h1><p class="lead">Quién probó el agente con su tienda en
<span class="mono">/probar</span>. Una prueba que no pasa a piloto se borra a los
{service.TRIAL_DAYS} días; esta lista queda para el seguimiento.</p>
<p><a class="btn" href="/panel/operator/prospects">Prospect trials</a></p>
<div class="card" style="overflow-x:auto">{table}</div>"""
    return HTMLResponse(page("Pruebas", body, active="operator/trials", session=ctx.session))


# -- pruebas armadas para un prospecto (decisión 109) -----------------------------------------
PROSPECT_STATUS = {
    "building": "Building",
    "ready": "Ready",
    "failed": "Couldn't read the site",
    "expired": "Deleted",
    "converted": "Pilot",
}
PROSPECT_JS = """(function(){
document.querySelectorAll('button[data-copy]').forEach(function(b){
b.addEventListener('click',function(){var t=document.getElementById(b.getAttribute('data-copy'));
var text=t.value!==undefined?t.value:t.textContent;
(navigator.clipboard?navigator.clipboard.writeText(text):Promise.reject()).then(function(){
var old=b.textContent;b.textContent='Copied';setTimeout(function(){b.textContent=old},1500)},
function(){if(t.select)t.select()})})});
if(document.querySelector('[data-pending]'))setTimeout(function(){location.reload()},8000);
})();"""


def _prospect_questions(trial: service.Trial) -> str:
    """Las 3 preguntas con lo que respondió el agente, tal cual, listas para copiar."""
    found = trial.progress.get("questions") or []
    if trial.status != "ready":
        return ""
    if not found:
        return (
            '<p class="muted small" data-pending>When the catalog finishes indexing, the agent '
            "answers the 3 questions here (a few minutes).</p>"
        )
    items, plain = [], []
    for item in found:
        answer = item.get("answer")
        flag = ""
        if answer is None:
            flag = ' <span class="badge">no answer</span>'
        elif item.get("escalated"):
            flag = ' <span class="badge">handed off</span>'
        items.append(
            f"<li><b>{esc(item.get('question'))}</b>{flag}"
            f'<div class="small" style="white-space:pre-wrap">{esc(answer or "—")}</div></li>'
        )
        plain.append(f"Q: {item.get('question')}\nA: {answer or '(no answer)'}")
    copy_id = f"q-{trial.id}"
    text = "\n\n".join(plain)
    return f"""<details open><summary class="small">The 3 questions, with the agent's real
answers</summary><ol class="small">{"".join(items)}</ol>
<textarea id="{copy_id}" readonly hidden>{esc(text)}</textarea>
<button type="button" data-copy="{copy_id}">Copy questions and answers</button></details>"""


def _prospect_row(trial: service.Trial, csrf: str) -> str:
    from app.trial import prospect

    code = prospect.code_of(trial) if prospect.usable(trial) else None
    status = PROSPECT_STATUS.get(trial.status, trial.status)
    if trial.status in service.ACTIVE and not prospect.usable(trial):
        status = "Expired"
    pending = " data-pending" if trial.status == "building" else ""
    link_cell = "—"
    if code:
        url = prospect.link(code)
        own = f"{url}?op={prospect.operator_signature(trial.id)}"
        link_cell = (
            f'<input id="l-{trial.id}" class="mono small" readonly value="{esc(url)}"'
            ' style="min-width:260px">'
            f'<button type="button" data-copy="l-{trial.id}">Copy link</button> '
            f'<a class="small" href="{esc(own)}" target="_blank" rel="noopener">'
            "Open (no notice)</a>"
        )
    contact = " · ".join(
        esc(v) for v in (trial.contact_name, trial.contact_company, trial.email) if v
    )
    delete = (
        f'<form method="post" action="/panel/operator/prospects/{trial.id}/borrar"'
        ' data-confirm="Delete this trial? The link stops working.">'
        f'<input type="hidden" name="csrf" value="{csrf}">'
        '<button type="submit" class="danger">Delete</button></form>'
        if trial.status in service.ACTIVE | {"failed"}
        else ""
    )
    opened = _when(trial.opened_at) if trial.opened_at else "No"
    pilot = _when(trial.pilot_requested_at) if trial.pilot_requested_at else "No"
    return f"""<tr{pending}><td><b>{esc(trial.name)}</b><br><span class="muted small">
{esc(trial.domain)}</span>{f'<br><span class="small">{contact}</span>' if contact else ""}
{' <span class="badge">Mayorista</span>' if trial.wholesale else ""}</td>
<td>{_when(trial.created_at)}</td><td>{esc(status)}</td><td>{opened}</td>
<td>{trial.messages}/{service.MAX_MESSAGES}</td><td>{pilot}</td><td>{link_cell}</td>
<td>{delete}</td></tr>
<tr><td colspan="8">{_prospect_questions(trial)}</td></tr>"""


@router.get("/operator/prospects", response_class=HTMLResponse)
def prospects_page(request: Request, deps: Deps, error: str = "") -> Response:
    ctx = enter(request, deps)
    if isinstance(ctx, Response):
        return ctx
    if not ctx.session.admin:
        return _forbidden("Solo el operador de la plataforma ve las pruebas.")
    from app.trial import prospect

    with deps.connection() as conn:
        trials = prospect.rows(conn)
    rows = "".join(_prospect_row(t, ctx.csrf) for t in trials)
    table = (
        "<table><tr><th>Store</th><th>Created</th><th>Status</th><th>Opened</th>"
        f"<th>Messages</th><th>Asked for a pilot</th><th>Link</th><th></th></tr>{rows}</table>"
        if rows
        else '<p class="muted">No prospect trials yet.</p>'
    )
    alert = f'<div class="note" role="alert">{esc(error)}</div>' if error else ""
    body = f"""<h1>Prospect trials</h1><p class="lead">Paste a store's address and send the prospect
a link to chat with their own agent: no email, no code, no login. The link expires in
{prospect.PROSPECT_DAYS} days.</p>{alert}
<div class="card"><form method="post" action="/panel/operator/prospects">
<input type="hidden" name="csrf" value="{ctx.csrf}">
<label for="sitio">Store address</label>
<input id="sitio" name="sitio" required placeholder="www.theirstore.com">
<div class="row"><div class="grow"><label for="nombre">Contact name (optional)</label>
<input id="nombre" name="nombre"></div>
<div class="grow"><label for="empresa">Company (optional)</label>
<input id="empresa" name="empresa"></div>
<div class="grow"><label for="email">Contact email (optional)</label>
<input id="email" name="email" type="email"></div>
<div><label for="idioma">Agent language</label><select id="idioma" name="idioma">
<option value="en">English</option><option value="es">Español</option></select></div></div>
<p><label><input type="checkbox" name="mayorista" value="1"> Mayorista: sin precios</label>
<span class="muted small">The agent never gives prices or offers a cart: it sends the product
link, and for prices, the store's sign-up link.</span></p>
<label for="registro">Wholesale sign-up link (optional, only with Mayorista)</label>
<input id="registro" name="registro" placeholder="www.theirstore.com/account/register">
<p><button class="primary" type="submit">Create the trial</button></p></form></div>
<div class="card" style="overflow-x:auto">{table}</div><script>{PROSPECT_JS}</script>"""
    return HTMLResponse(
        page("Prospect trials", body, active="operator/prospects", session=ctx.session)
    )


@router.post("/operator/prospects")
def prospects_create(request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    if not ctx.session.admin:
        return _forbidden("Solo el operador de la plataforma arma pruebas.")
    from app.trial import prospect

    try:
        with deps.connection() as conn:
            prospect.create(
                conn,
                site=form.get("sitio", ""),
                name=form.get("nombre", ""),
                company=form.get("empresa", ""),
                email=form.get("email", ""),
                language=form.get("idioma", "en"),
                wholesale=form.get("mayorista", "") == "1",
                signup_url=form.get("registro", ""),
            )
    except (prospect.ProspectError, service.TrialError) as error:
        return RedirectResponse(
            f"/panel/operator/prospects?{urlencode({'error': str(error)})}", status_code=303
        )
    deps.kick_worker()
    return RedirectResponse("/panel/operator/prospects", status_code=303)


@router.post("/operator/prospects/{trial_id}/borrar")
def prospects_delete(trial_id: uuid.UUID, request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    if not ctx.session.admin:
        return _forbidden("Solo el operador de la plataforma borra pruebas.")
    from app.trial import prospect

    with deps.connection() as conn:
        prospect.delete(conn, trial_id)
    return RedirectResponse("/panel/operator/prospects", status_code=303)
