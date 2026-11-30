"""Go live: el asistente paso a paso para un cliente no técnico (Hito QA 3, decisión 104).

Cinco pasos, siempre en el mismo orden, con un check verde en cada uno, en qué paso está,
cuánto falta y qué sigue:

1. Tu tienda o tu web: pega la dirección y se cargan solos productos, páginas y políticas.
2. Lo que el agente sabe: qué encontramos de lo que más preguntan y pegar lo que falta.
3. Reglas: horario del equipo y a quién avisar.
4. Probarlo: el chat de prueba y el chequeo antes de salir (una simulación corta).
5. Instalarlo: el código, la guía de su plataforma, comprobar la instalación y salir en vivo.

Sin jerga: donde hace falta un término, un "What's this?" de una línea. Si algo falla, el aviso
lo dice en simple y ofrece hablar con el equipo por WhatsApp. Cada paso se marca solo, con lo que
la empresa ya hizo; nunca con una casilla a mano.
"""

import uuid
from dataclasses import dataclass

from fastapi import APIRouter, Request
from fastapi.concurrency import run_in_threadpool
from fastapi.responses import HTMLResponse, Response

from app import i18n
from app.channels.web import widget
from app.channels.whatsapp import selfservice as whatsapp
from app.companies import connection as system
from app.companies import deploy, first_steps, go_live, knowledge, rules, site_import
from app.companies.create import chat_slug
from app.connectors import platforms, shopify_auth, tiendanube_auth
from app.db.connection import tenant_scope
from app.panel import golive_guides as guides
from app.panel.agent_forms import FORM_CSS, rules_html
from app.panel.company_routes import _back, _csrf, _public_url, head
from app.panel.html import esc, page, toast_text
from app.panel.live_routes import check_reason
from app.panel.routes import Ctx, Deps, Form, PanelDeps, enter
from app.simulation import runner as simulation

router = APIRouter(prefix="/panel", include_in_schema=False)

WHATSAPP_TEAM = "https://wa.me/5491128492480"
CHECK_SIZE = 6  # clientes del chequeo antes de salir (3 corridas cada uno)
# (clave, título, qué se hace, minutos estimados)
STEPS = [
    ("site", "Your store or website", "Paste your website's address. We load the rest.", 2),
    ("knows", "What your agent knows", "Check what we found and add what's missing.", 3),
    ("rules", "Rules", "Your team's hours and who gets notified.", 2),
    ("try", "Try it", "Chat with your agent like a customer would.", 4),
    ("install", "Install", "Add the chat to your website and go live.", 5),
]
TITLES = {key: title for key, title, _, _ in STEPS}

CSS = """<style>
.gprogress{display:flex;gap:6px;margin:4px 0 6px}.gprogress span{flex:1;height:6px;
border-radius:4px;background:var(--sunken)}.gprogress span.done{background:var(--ok)}
.gprogress span.current{background:var(--accent)}
.gsum{display:flex;gap:14px;flex-wrap:wrap;align-items:baseline;margin-bottom:14px}
.gstep{padding:0;overflow:hidden}.gstep>header{display:flex;gap:12px;align-items:center;
padding:16px 18px}.gstep>header .num{width:30px;height:30px;border-radius:50%;flex:none;
display:grid;place-items:center;font-weight:700;font-size:14px;background:var(--sunken);
color:var(--muted)}.gstep.done>header .num{background:var(--ok);color:#fff}
.gstep.current{border-color:var(--accent);box-shadow:0 0 0 1px var(--accent)}
.gstep.current>header .num{background:var(--accent);color:#fff}
.gstep>header h2{margin:0;font-size:16px}.gstep>header p{margin:2px 0 0}
.gstep>.body{padding:0 18px 18px 60px}.gstep.done>.body.closed{display:none}
@media (max-width:640px){.gstep>.body{padding:0 16px 16px}}
.topics{list-style:none;padding:0;margin:8px 0}.topics>li{padding:8px 0;
border-top:1px solid var(--line)}.mark{display:inline-grid;place-items:center;width:20px;
height:20px;border-radius:50%;font-size:12px;font-weight:700;margin-right:6px}
.mark.ok{background:var(--ok);color:#fff}.mark.miss{background:var(--warn-soft,#fdecc8);
color:var(--warn,#8a5a00)}
details.whatis{display:inline-block;margin-left:6px}details.whatis>summary{display:inline;
cursor:pointer;color:var(--accent);font-size:13px}details.whatis>p{margin:6px 0;font-size:13px}
.snippet{display:flex;gap:8px;align-items:stretch;flex-wrap:wrap}.snippet pre{flex:1;margin:0;
min-width:0;white-space:pre-wrap;word-break:break-all}
ol.guide{padding-left:22px;margin:8px 0}ol.guide li{margin:8px 0}
ol.clicks{list-style:none;display:flex;flex-wrap:wrap;gap:6px 22px;padding:0;margin:6px 0 10px}
ol.clicks li{position:relative;display:flex;align-items:center;gap:6px;padding:6px 10px;
border:1px solid var(--line);border-radius:8px;background:var(--surface);font-weight:600;
font-size:13px}ol.clicks li+li::before{content:"→";position:absolute;left:-17px;
color:var(--muted);font-weight:400}ol.clicks .n{display:inline-grid;place-items:center;width:20px;
height:20px;border-radius:50%;background:var(--accent);color:#fff;font-size:11px}
.choice{border:1px solid var(--line);border-radius:10px;margin-top:8px}.choice>summary{
padding:10px 14px;font-weight:600;cursor:pointer}.choice>.inner{padding:0 14px 12px}
.help-team{margin-top:8px}
</style>"""
COPY_JS = (
    "(function(){var b=document.getElementById('copy-snippet');if(!b)return;"
    "b.addEventListener('click',function(){var p=document.getElementById('snippet');"
    "(navigator.clipboard?navigator.clipboard.writeText(p.textContent):Promise.reject())"
    ".then(function(){b.textContent=b.getAttribute('data-done')},function(){"
    "var r=document.createRange();r.selectNodeContents(p);var s=getSelection();"
    "s.removeAllRanges();s.addRange(r)})})})();"
)


def whatis(text: str) -> str:
    """Un término técnico explicado en una línea, solo si el cliente lo pide."""
    return f'<details class="whatis"><summary>What\'s this?</summary><p>{text}</p></details>'


def team_link() -> str:
    return (
        f'<a class="btn" href="{WHATSAPP_TEAM}" target="_blank" rel="noopener">'
        "Talk to our team on WhatsApp</a>"
    )


def notice(request: Request) -> str:
    """El aviso del último cambio. Un error dice qué pasó en simple y ofrece hablar con el
    equipo (decisión 104)."""
    ok, error = request.query_params.get("ok"), request.query_params.get("error")
    if error:
        lines = "".join(f"<div>{esc(line)}</div>" for line in error[:600].split("\n") if line)
        return (
            f'<div class="card alert" role="alert">{lines}<div class="help-team">'
            f'<span class="muted small">Stuck? We help you for free.</span> {team_link()}'
            "</div></div>"
        )
    warning = request.query_params.get("aviso")
    shown = toast_text(ok[:400]) if ok else ""
    return shown + (f'<div class="card alert">{esc(warning[:1200])}</div>' if warning else "")


# -- el estado de cada paso ----------------------------------------------------------------------
@dataclass(frozen=True)
class State:
    imported: site_import.Imported | None
    has_site: bool
    documents: int
    topics: dict[str, bool]
    rules_saved: bool
    tried: bool
    readiness: go_live.Readiness
    check: simulation.Run | None
    slug: str
    installed: str
    language: str
    loading: site_import.Progress = site_import.Progress("")

    @property
    def done(self) -> dict[str, bool]:
        reading = self.loading.status == "loading"
        return {
            "site": not reading and (self.imported is not None or self.has_site),
            "knows": self.documents > 0,
            "rules": self.rules_saved,
            "try": self.tried and self.readiness.ready,
            "install": self.readiness.live,
        }

    @property
    def current(self) -> str:
        return next((key for key, *_ in STEPS if not self.done[key]), "")


def load_state(conn: object, tenant_id: uuid.UUID) -> State:
    import psycopg

    assert isinstance(conn, psycopg.Connection)
    flags = {s.key: s.done for s in first_steps.steps(conn, tenant_id)}
    with tenant_scope(conn, tenant_id):
        row = conn.execute("select count(*) from documents where status = 'ready'").fetchone()
    return State(
        imported=site_import.load(conn, tenant_id),
        has_site=knowledge.site(conn, tenant_id) is not None,
        documents=int(row[0]) if row else 0,
        topics=site_import.topics(conn, tenant_id),
        rules_saved=flags.get("reglas", False),
        tried=flags.get("playground", False),
        readiness=go_live.readiness(conn, tenant_id),
        check=simulation.latest(conn, tenant_id),
        slug=chat_slug(conn, tenant_id) or "",
        installed=first_steps.widget_seen(conn, tenant_id),
        language=i18n.tenant_language(conn, tenant_id),
        loading=site_import.progress(conn, tenant_id),
    )


# -- cada paso ------------------------------------------------------------------------------------
# Mientras se lee la web, la página pregunta cada 5 s y se recarga cuando termina.
POLL_JS = (
    "(function(){var t=setInterval(function(){fetch('/panel/go-live/site/status',"
    "{credentials:'same-origin'}).then(function(r){return r.json()}).then(function(d){"
    "if(d.status!=='loading'){clearInterval(t);"
    # Cambiar solo el #ancla no recarga: la consulta nueva sí (visto en la auditoría QA 3).
    "location.href='/panel/go-live?leida='+Date.now()+'#site'}})"
    ".catch(function(){})},5000)})();"
)


def _site_body(ctx: Ctx, state: State) -> str:
    found = state.imported
    loading = state.loading
    address = found.url if found else loading.url
    form = f"""<form method="post" action="/panel/go-live/site" class="row"
 style="align-items:flex-end">{_csrf(ctx)}<div class="grow"><label for="sitio">Your website's
 address</label><input id="sitio" name="sitio" required placeholder="yourstore.com"
 value="{esc(address)}" autocomplete="url"></div>
<button class="primary" type="submit">{"Load it again" if found else "Load my website"}</button>
</form>
<p class="help">We read your products, prices, policies and pages. It takes a few minutes.
You don't need to upload anything.</p>"""
    if loading.status == "loading":
        return f"""<p role="status"><span class="badge warn">Reading</span> We're reading
<span class="mono">{esc(loading.url)}</span>: your products, prices, policies and pages.</p>
<p class="muted small">It takes 1 to 5 minutes. Meanwhile, you can set your rules in step 3:
this page updates by itself.</p><script>{POLL_JS}</script>"""
    if loading.status == "failed":
        return f"""<div class="card alert" role="alert"><div>{esc(loading.error)}</div>
<div class="help-team">{team_link()}</div></div>{form}"""
    if found is None:
        return form
    kind = f"We found your {found.platform_name} store" if found.platform_name else "Your website"
    return f"""<p><b>{esc(kind)}</b> · <span class="mono">{esc(found.domain)}</span></p>
<p>{found.products} products · {found.pages} pages</p>
<p class="muted small">Your agent learned them. We read your website again every week so it
stays up to date.</p>
<details class="choice"><summary>Use another address</summary><div class="inner">{form}
</div></details>"""


def _knows_body(ctx: Ctx, state: State) -> str:
    if not state.documents:
        return """<p class="muted">Load your website in step 1 and you'll see here what your
agent learned. You can also <a href="/panel/knowledge">upload files</a> (policies, FAQs, a price
list).</p>"""
    items = []
    for key, name, _ in site_import.TOPICS:
        if state.topics.get(key):
            items.append(f'<li><span class="mark ok" aria-label="Found">✓</span>{esc(name)}</li>')
            continue
        items.append(
            f"""<li><span class="mark miss" aria-label="Missing">!</span>{esc(name)}
<span class="muted small">— we didn't find it. Customers ask about this often.</span>
<details class="choice"><summary>Paste it here</summary><div class="inner">
<form method="post" action="/panel/go-live/knowledge">{_csrf(ctx)}
<input type="hidden" name="tema" value="{key}">
<label for="texto-{key}">Your {esc(name.lower())} in your own words</label>
<textarea id="texto-{key}" name="texto" required minlength="20"
 placeholder="{esc(guides.PASTE_EXAMPLES[key])}"></textarea>
<button class="primary" type="submit">Save</button></form></div></details></li>"""
        )
    products = (
        f"{state.imported.products} products and {state.imported.pages} pages from your website"
        if state.imported
        else f"{state.documents} documents"
    )
    return f"""<p>Your agent knows {esc(products)}. It only answers with this: if something
isn't here, it says so and passes the customer to your team.</p>
<p class="small"><b>What customers ask about most:</b></p><ul class="topics">{"".join(items)}</ul>
<p class="small"><a href="/panel/knowledge">See everything it knows or upload files</a></p>"""


def _rules_body(ctx: Ctx, conn: object) -> str:
    import psycopg

    assert isinstance(conn, psycopg.Connection)
    form = rules_html(ctx.csrf, rules.load(conn, ctx.tenant_id))
    form = form.replace('<div class="card"><form', "<div><form", 1).replace(
        '<input type="hidden" name="csrf"',
        '<input type="hidden" name="volver" value="go-live"><input type="hidden" name="csrf"',
        1,
    )
    return FORM_CSS + form


def _check_html(ctx: Ctx, state: State) -> str:
    run = state.check
    ready = state.readiness
    status = ""
    if run is not None and run.status in ("queued", "running"):
        status = (
            '<p class="small"><span class="badge warn">Running</span> We\'re chatting with '
            f"{run.size} pretend customers. It takes about 5 minutes: you can keep going.</p>"
        )
    elif ready.ready:
        status = (
            '<p class="small"><span class="badge ok">Passed</span> '
            f"{(ready.resolution or 0):.0%} of the conversations went well.</p>"
        )
    elif run is not None and run.status == "failed":
        status = (
            '<p class="small"><span class="badge bad">Didn\'t finish</span> The check '
            "stopped before the end. Run it again.</p>"
        )
    reasons = ""
    if not ready.ready and ready.resolution is not None:
        reason = check_reason(ready) if ready.source == "check" else (
            f"Your readiness report estimates {ready.resolution:.0%} and the minimum is "
            f"{ready.threshold:.0%}: check it in Test → Readiness."
        )  # fmt: skip
        reasons = f"<li>{esc(reason)}</li>"
    busy = run is not None and run.status in ("queued", "running")
    button = (
        ""
        if busy
        else f"""<form method="post" action="/panel/go-live/check">{_csrf(ctx)}
<button class="{"" if ready.ready else "primary"}" type="submit">Run the pre-launch check</button>
</form>"""
    )
    return f"""<h3>Pre-launch check</h3>
<p class="small">Before your agent talks to real customers, we test it with {CHECK_SIZE} pretend
customers built from what it knows, three times each. To go live, at least
{ready.threshold:.0%} of them must go well.{
        whatis(
            "A simulation: our system plays upset, confused or hurried customers and a reviewer "
            "grades every answer. Nothing reaches your real customers or your store."
        )
    }</p>{status}{f'<ul class="small">{reasons}</ul>' if reasons else ""}{button}
<p class="small"><a href="/panel/test/simulations">See each conversation</a></p>"""


def _try_body(ctx: Ctx, state: State) -> str:
    if not state.documents:
        return '<p class="muted">First load your website in step 1.</p>'
    asks = guides.try_questions(state)
    return f"""<p class="small">Write to your agent like a customer. Try these:</p>
<ul class="small">{"".join(f"<li>{esc(q)}</li>" for q in asks)}</ul>
<iframe src="/panel/probar" title="Try your agent" loading="lazy" style="width:100%;height:520px;
border:1px solid var(--line);border-radius:12px;background:var(--surface)"></iframe>
{_check_html(ctx, state)}"""


def _install_body(ctx: Ctx, request: Request, state: State) -> str:
    if not state.slug:
        return '<p class="muted">This company has no website chat.</p>'
    code = widget.snippet(_public_url(request), state.slug)
    chat_link = f"{_public_url(request)}/c/{state.slug}"
    platform = state.imported.platform if state.imported else ""
    first = guides.guide_key(platform)
    ordered = [first] + [k for k, _ in guides.NAMES if k != first]
    names = dict(guides.NAMES)
    tabs = "".join(
        f"""<details class="choice"{" open" if key == first else ""}><summary>{esc(names[key])}
</summary><div class="inner">{guides.guide(key, chat_link)}</div></details>"""
        for key in ordered
    )
    developer = f"""<details class="choice"><summary>Send these instructions to my developer
</summary><div class="inner"><form method="post" action="/panel/go-live/developer">{_csrf(ctx)}
<label for="dev-email">Your developer's email</label>
<input id="dev-email" name="email" type="email" required placeholder="name@agency.com">
<p class="help">We send them your code and the exact steps for your store, with a copy to
you.</p><button type="submit">Send instructions</button></form></div></details>"""
    if state.installed:
        installed = (
            f'<p><span class="mark ok">✓</span><b>Installed:</b> the chat showed up on '
            f"{esc(state.installed)}.</p>"
        )
    else:
        installed = ""
    ready = state.readiness
    if ready.live:
        live = """<p><span class="badge ok">Live</span> Your agent is answering customers on
your website. You can pause it any time in <a href="/panel/deploy#live">Deploy</a>.</p>"""
    else:
        disabled = "" if ready.ready else " disabled"
        why = (
            ""
            if ready.ready
            else '<p class="muted small">Go live opens when the pre-launch check in step 4 '
            "passes.</p>"
        )
        live = f"""<form method="post" action="/panel/salir-en-vivo">{_csrf(ctx)}
<input type="hidden" name="activo" value="si"><input type="hidden" name="volver"
 value="/panel/go-live"><button class="primary" type="submit"{disabled}>Go live</button></form>
{why}<p class="muted small">Until you go live, the chat stays hidden on your website: only you
see it here.</p>"""
    return f"""<h3>1. Copy your code</h3>
<div class="snippet"><pre id="snippet" class="mono">{esc(code)}</pre>
<button type="button" id="copy-snippet" data-done="Copied">Copy code</button></div>
<p class="help">It's one line. It only adds the chat bubble: it doesn't change anything else on
your website.</p>
<h3>2. Paste it in your store</h3>{tabs}{developer}
<h3>3. Check it</h3>{installed}
<form method="post" action="/panel/go-live/check-install" class="row">{_csrf(ctx)}
<button type="submit">Check my installation</button></form>
<h3>4. Go live</h3>{live}<script>{COPY_JS}</script>"""


def _section(number: int, key: str, state: State, body: str) -> str:
    _, title, lead, minutes = STEPS[number - 1]
    done = state.done[key]
    kind = "done" if done else "current" if key == state.current else "todo"
    mark = "✓" if done else str(number)
    badge = (
        '<span class="badge ok">Done</span>'
        if done
        else '<span class="badge warn">You are here</span>'
        if kind == "current"
        else f'<span class="muted small">About {minutes} min</span>'
    )
    # Un paso hecho queda cerrado; se abre para cambiarlo.
    if done and key != state.current:
        content = f"""<details><summary class="small">See or change</summary>{body}</details>"""
    else:
        content = body
    return f"""<section class="card gstep {kind}" id="{key}" aria-labelledby="{key}-title">
<header><span class="num" aria-hidden="true">{mark}</span><div class="grow">
<h2 id="{key}-title"><span class="muted">{number}.</span> {esc(title)}</h2>
<p class="muted small">{esc(lead)}</p></div>{badge}</header>
<div class="body">{content}</div></section>"""


def _summary(state: State) -> str:
    done = state.done
    left = sum(minutes for key, _, _, minutes in STEPS if not done[key])
    bars = "".join(
        f'<span class="{"done" if done[key] else "current" if key == state.current else ""}">'
        "</span>"
        for key, *_ in STEPS
    )
    current = state.current
    if not current:
        where = "<b>All done: your agent is live.</b>"
    else:
        number = [key for key, *_ in STEPS].index(current) + 1
        after = [key for key, *_ in STEPS][number:]
        upcoming = next((k for k in after if not done[k]), "")
        following = f" · Next: {TITLES[upcoming]}" if upcoming else ""
        where = (
            f"<b>Step {number} of 5</b> · {TITLES[current]} · About {left} minutes left{following}"
        )
    return f"""<div class="gprogress" aria-hidden="true">{bars}</div>
<p class="gsum">{where}</p>"""


@router.get("/go-live", response_class=HTMLResponse)
def golive_page(request: Request, deps: Deps) -> Response:
    ctx = enter(request, deps)
    if isinstance(ctx, Response):
        return ctx
    with deps.connection() as conn:
        state = load_state(conn, ctx.tenant_id)
        rules_body = _rules_body(ctx, conn)
        store = system.load(conn, ctx.tenant_id)
        connected = deploy.platform_of(store) if store and store.base_url else ""
        setup = whatsapp.load(conn, ctx.tenant_id)
        whatsapp_on = bool(setup and setup.status == "active")
    bodies = {
        "site": _site_body(ctx, state),
        "knows": _knows_body(ctx, state),
        "rules": rules_body,
        "try": _try_body(ctx, state),
        "install": _install_body(ctx, request, state),
    }
    steps = "".join(
        _section(number, key, state, bodies[key]) for number, (key, *_) in enumerate(STEPS, 1)
    )
    lead = "Five steps to have your agent answering on your website. We guide you through each one."
    body = f"""{CSS}{head("Go live", lead)}{_summary(state)}{notice(request)}{steps}
{_extras(ctx, state, connected, whatsapp_on)}
<p class="muted small">Stuck on any step? {team_link()}</p>"""
    return HTMLResponse(page("Go live", body, active="golive", session=ctx.session))


# -- acciones -------------------------------------------------------------------------------------
@router.post("/go-live/site")
async def load_site(request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    address = form.get("sitio", "")
    # La lectura va en segundo plano (decisión 104): indexar una tienda grande lleva minutos.
    try:
        with deps.connection() as conn:
            language = i18n.tenant_language(conn, ctx.tenant_id)
            site_import.start(conn, ctx.tenant_id, address, language=language)
    except site_import.ImportError_ as error:
        return _back("go-live", error=str(error))
    deps.kick_worker()
    return _back("go-live", ok="We're reading your website. It takes 1 to 5 minutes.")


@router.get("/go-live/site/status")
def site_status(request: Request, deps: Deps) -> Response:
    from fastapi.responses import JSONResponse

    ctx = enter(request, deps)
    if isinstance(ctx, Response):
        return ctx
    with deps.connection() as conn:
        found = site_import.progress(conn, ctx.tenant_id)
    return JSONResponse({"status": found.status})


@router.post("/go-live/knowledge")
async def paste_knowledge(request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx

    def run() -> None:
        with deps.connection() as conn:
            site_import.paste(
                conn, ctx.tenant_id, form.get("tema", ""), form.get("texto", ""),
                deps.embedder(conn),
            )  # fmt: skip

    try:
        await run_in_threadpool(run)
    except site_import.ImportError_ as error:
        return _back("go-live", error=str(error))
    return _back("go-live", ok="Saved. Your agent knows it now.")


@router.post("/go-live/check")
def run_check(request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    _start_check(deps, ctx)
    return _back("go-live", ok="The pre-launch check started. It takes about 5 minutes.")


def _start_check(deps: PanelDeps, ctx: Ctx) -> None:
    with deps.connection() as conn:
        latest = simulation.latest(conn, ctx.tenant_id)
        if latest is None or latest.status not in ("queued", "running"):
            simulation.request(conn, ctx.tenant_id, requested_by=ctx.session.email, size=CHECK_SIZE)
    deps.kick_worker()


DEVELOPER_DAILY = 5  # emails al programador por empresa y por día


def developer_email(company: str, platform: str, code: str, chat_link: str, check: str) -> str:
    """Las instrucciones en texto plano, para el que le maneja la web a la empresa."""
    import re

    steps = re.sub(
        r"<li>", "\n- ", guides.guide(guides.guide_key(platform), chat_link, language="en")
    )
    steps = re.sub(r"<[^>]+>", "", steps)
    steps = re.sub(r"\n\s*\n+", "\n\n", steps).strip()
    return f"""Hi,

{company} is adding its customer support chat to its website and asked us to send you the
instructions.

1. Add this line at the end of every page of the website, right before the closing body tag
(it loads the chat bubble asynchronously and doesn't change anything else):

{code}

2. The steps for their platform:

{steps}

3. The chat only loads on the company's website domains. If the site is on a domain that is not
{chat_link.split("/c/")[0]} or the store's own domain, ask them to add it in Deploy → Allowed
domains.

4. When it's done, they can confirm it from their dashboard ({check}) with "Check my
installation".

The chat page, if you prefer a link instead of the bubble: {chat_link}

Thanks!
Enterprise Data AI
"""


@router.post("/go-live/developer")
def send_developer(request: Request, form: Form, deps: Deps) -> Response:
    import re
    import time

    from psycopg.types.json import Jsonb

    from app.mailer import Email

    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    to = form.get("email", "").strip().lower()
    if not re.fullmatch(r"[^@\s]+@[^@\s]+\.[a-z]{2,}", to) or len(to) > 200:
        return _back("go-live", error="That email doesn't look right. Check it and try again.")
    now = time.time()
    with deps.connection() as conn, tenant_scope(conn, ctx.tenant_id):
        row = conn.execute(
            "select name, coalesce(settings -> 'developer_sent', '[]') from tenants where id = %s",
            (ctx.tenant_id,),
        ).fetchone()
        assert row is not None
        recent = [t for t in row[1] if isinstance(t, (int, float)) and now - t < 86400]
        if len(recent) >= DEVELOPER_DAILY:
            return _back(
                "go-live",
                error="You already sent the instructions 5 times today. Try again tomorrow.",
            )
        conn.execute(
            "update tenants set settings = settings || jsonb_build_object('developer_sent',"
            " %s::jsonb) where id = %s",
            (Jsonb([*recent, now]), ctx.tenant_id),
        )
        state = load_state(conn, ctx.tenant_id)
    base = _public_url(request)
    body = developer_email(
        str(row[0]),
        state.imported.platform if state.imported else "",
        widget.snippet(base, state.slug),
        f"{base}/c/{state.slug}",
        f"{base}/panel/go-live",
    )
    subject = f"How to add the {row[0]} chat to the website"
    mailer = deps.mailer()
    mailer.send(Email(to=to, subject=subject, body=body))
    if ctx.session.email and ctx.session.email != to:
        mailer.send(Email(to=ctx.session.email, subject=f"Copy: {subject}", body=body))
    return _back("go-live", ok=f"Sent to {to}, with a copy to you.")


INSTALL = {
    # "loaded" depende de si salió en vivo (decisión 106): ver `check_install`.
    "loaded": ("ok", "Done! Your chat shows up on {domain} and answers your customers."),
    "loaded_hidden": (
        "ok",
        "Your chat is installed on {domain}. It stays hidden for customers until you go live "
        "(step 4 below).",
    ),
    "linked": ("ok", "Done! Your Chat with us link is on {domain}."),
    "password": (
        "error",
        "Your store on {domain} is password protected, so customers (and we) can't see it yet.\n"
        "Remove the password when you open your store and check again.",
    ),
    "found": (
        "warning",
        "We found your code on {domain}, but the chat hasn't opened there yet. Open your website "
        "once in your browser and check again.",
    ),
    "missing": (
        "error",
        "We opened {domain} but your code isn't there yet.\nFollow the steps for your store, "
        "click Save or Publish, and check again.",
    ),
    "unreachable": ("error", "We couldn't open {domain}.\nCheck that your website is online."),
    "no_domains": ("error", "First load your website in step 1."),
}


@router.post("/go-live/check-install")
async def check_install(request: Request, form: Form, deps: Deps) -> Response:
    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx

    def run() -> tuple[deploy.InstallCheck, bool]:
        with deps.connection() as conn:
            found = deploy.check_install(conn, ctx.tenant_id, chat_slug(conn, ctx.tenant_id) or "")
            return found, go_live.is_live(conn, ctx.tenant_id)

    result, live = await run_in_threadpool(run)
    status = "loaded_hidden" if result.status == "loaded" and not live else result.status
    kind, text = INSTALL[status]
    return _back("go-live", **{kind: text.format(domain=result.domain)})


# -- extras: pedidos y WhatsApp (decisión 105) ----------------------------------------------------
HELP_TOPICS = {
    "store": "connect their store for orders and sales",
    "whatsapp": "connect WhatsApp",
    "install": "install the chat on their website",
}


def _extras(ctx: Ctx, state: State, connected: str, whatsapp_on: bool) -> str:
    platform = state.imported.platform if state.imported else ""

    def ask(topic: str, label: str) -> str:
        return f"""<form method="post" action="/panel/go-live/help">{_csrf(ctx)}
<input type="hidden" name="tema" value="{topic}"><button type="submit">{label}</button></form>"""

    if connected:
        name = {"shopify": "Shopify", "tiendanube": "Tiendanube"}.get(connected, "Your system")
        store = f"""<p><span class="mark ok">✓</span><b>{name} is connected.</b> Choose what your
agent can do in <a href="/panel/agent/actions">Agent → Actions</a>.</p>"""
    elif platform == "shopify" and shopify_auth.app_credentials():
        shop = state.imported.shop if state.imported else ""
        field = (
            f'<input type="hidden" name="tienda" value="{esc(shop)}">'
            if shop
            else '<label for="shop">Your Shopify address</label><input id="shop" name="tienda" '
            'required placeholder="yourstore.myshopify.com">'
        )
        store = f"""<form method="post" action="/panel/configuracion/sistema/shopify/instalar">
{_csrf(ctx)}<input type="hidden" name="volver" value="go-live">{field}
<button class="primary" type="submit">Connect with one click</button></form>
<p class="help">Shopify asks you to approve our app and brings you back here, connected.</p>"""
    elif tiendanube_auth.app_credentials() and platform in ("tiendanube", "other", ""):
        store = f"""<form method="post" action="/panel/go-live/tiendanube">{_csrf(ctx)}
<button class="primary" type="submit">Connect Tiendanube with one click</button></form>
<p class="help">Tiendanube asks you to approve our app and brings you back here, connected.</p>"""
    else:
        store = f"""<p class="small">Our team connects it for you: it takes us a few minutes and
you only approve it once in your store.</p>{ask("store", "Our team connects it for you")}"""
    if whatsapp_on:
        chat = '<p><span class="mark ok">✓</span><b>WhatsApp is connected.</b></p>'
    else:
        chat = f"""<p class="small">In your pilot, our team connects WhatsApp for you. Meta (the
company behind WhatsApp) asks for a few technical steps; we do them with you.</p>
{ask("whatsapp", "Ask our team to connect WhatsApp")}
<p class="small"><a href="/panel/deploy#whatsapp">I'll do it myself</a> (technical).</p>"""
    return f"""<section class="card" id="extras" aria-labelledby="extras-title">
<h2 id="extras-title" style="margin-top:0">Optional extras</h2>
<h3>Orders and sales</h3><p class="small">So your agent can tell customers where their order
is and apply your offers. Without it, your agent still answers about products and policies.</p>
{store}<h3>WhatsApp</h3><p class="small">The same agent answers on your WhatsApp number.</p>
{chat}</section>"""


HELP_SECONDS = 86400  # un aviso por tema cada 24 h


@router.post("/go-live/help")
def ask_team(request: Request, form: Form, deps: Deps) -> Response:
    """Avisa al operador por email que la empresa pide ayuda con un tema (decisión 105)."""
    import time

    from psycopg.types.json import Jsonb

    from app.mailer import Email
    from app.panel import auth

    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    topic = form.get("tema", "")
    if topic not in HELP_TOPICS:
        return _back("go-live", error="Choose what you need help with.")
    now = time.time()
    with deps.connection() as conn:
        with tenant_scope(conn, ctx.tenant_id):
            row = conn.execute(
                "select name, coalesce(settings -> 'help_requests', '{}') from tenants"
                " where id = %s",
                (ctx.tenant_id,),
            ).fetchone()
            assert row is not None
            asked = dict(row[1])
            fresh = now - float(asked.get(topic) or 0) >= HELP_SECONDS
            if fresh:
                asked[topic] = now
                conn.execute(
                    "update tenants set settings = settings || jsonb_build_object("
                    "'help_requests', %s::jsonb) where id = %s",
                    (Jsonb(asked), ctx.tenant_id),
                )
        state = load_state(conn, ctx.tenant_id)
    operator = auth.operator_email()
    if fresh and operator:
        site = state.imported
        body = (
            f"{row[0]} asks our team to {HELP_TOPICS[topic]}.\n\n"
            f"Who asked: {ctx.session.email}\n"
            f"Website: {site.url if site else '(not loaded yet)'}\n"
            f"Platform: {(site.platform_name or site.platform) if site else '-'}\n"
            f"Shopify address: {(site.shop or '-') if site else '-'}\n\n"
            "Reply to them within the day. Guides: docs/instalacion.md and docs/whatsapp.md.\n"
        )
        subject = f"{row[0]} asks for help: {HELP_TOPICS[topic]}"
        if topic == "whatsapp":
            subject = f"{row[0]} asks our team to connect WhatsApp"
        deps.mailer().send(Email(to=operator, subject=subject, body=body))
    return _back(
        "go-live",
        ok=f"We let our team know. We'll write to you within the day at {ctx.session.email}.",
    )


TN_COOKIE = "tiendanube_oauth"
TN_PATH = "/panel/configuracion/sistema/tiendanube"


@router.post("/go-live/tiendanube")
def tiendanube_start(request: Request, form: Form, deps: Deps) -> Response:
    """Lleva a Tiendanube para aprobar la app de la plataforma (decisión 105)."""
    from fastapi.responses import RedirectResponse

    ctx = enter(request, deps, form)
    if isinstance(ctx, Response):
        return ctx
    keys = tiendanube_auth.app_credentials()
    if keys is None:
        return _back("go-live", error="Connecting Tiendanube with one click isn't ready yet.")
    state = tiendanube_auth.make_state(ctx.tenant_id)
    response = RedirectResponse(tiendanube_auth.authorize_url(keys[0], state), status_code=303)
    response.set_cookie(
        TN_COOKIE, state, max_age=tiendanube_auth.STATE_SECONDS, path=TN_PATH, httponly=True,
        secure=_public_url(request).startswith("https"), samesite="lax",
    )  # fmt: skip
    return response


@router.get("/configuracion/sistema/tiendanube/callback")
def tiendanube_callback(request: Request, deps: Deps) -> Response:
    """La vuelta de Tiendanube: el state firmado, de esta empresa y el mismo de la cookie. Recién
    ahí se cambia el código por el token, se conecta y se prueba."""
    import hmac

    from app.panel.company_routes import _tested

    ctx = enter(request, deps)
    if isinstance(ctx, Response):
        return ctx
    keys = tiendanube_auth.app_credentials()
    state = request.query_params.get("state", "")
    claims = tiendanube_auth.read_state(state)
    cookie = request.cookies.get(TN_COOKIE, "")
    if (
        keys is None
        or claims is None
        or claims.get("t") != str(ctx.tenant_id)
        or not cookie
        or not hmac.compare_digest(cookie, state)
    ):
        # Una vuelta falsa no borra la cookie: no corta una conexión en curso.
        return _back("go-live", error="The connection expired or didn't start here. Try again.")
    try:
        store, token = tiendanube_auth.exchange_code(
            request.query_params.get("code", ""), *keys, transport=platforms.UPSTREAM
        )
        with deps.connection() as conn:
            platforms.connect(conn, ctx.tenant_id, "tiendanube", store, token)
            response = _tested(conn, ctx, deps, connected=True, back="go-live")
    except (ValueError, Exception) as error:  # noqa: BLE001 — se informa en simple
        message = str(error) if isinstance(error, tiendanube_auth.TokenError) else (
            "Tiendanube didn't answer. Try again in a minute."
        )  # fmt: skip
        response = _back("go-live", error=message)
    response.delete_cookie(TN_COOKIE, path=TN_PATH)
    return response
