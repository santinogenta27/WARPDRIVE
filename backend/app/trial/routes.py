"""Páginas públicas de la prueba gratis (decisión 075).

- `GET /probar` (o `/try`, en inglés): la URL de la tienda y el email.
- `POST /probar`: valida, aplica los límites y manda el código.
- `GET /probar/{token}`: según el estado, el código, el avance o la prueba lista: el chat con
  "detrás de escena", los pedidos de ejemplo, sugerencias, el mini panel de aprobaciones y los
  botones para pasar a piloto o hablar con el operador.
- `GET /probar/{token}/estado`, `/aprobaciones`: lo que la página consulta.

El token del enlace es la credencial de la prueba: solo se guarda su hash.
"""

import hmac
import html
import json
import logging
import os
import time
import uuid
from collections.abc import Callable
from datetime import date
from typing import Any
from urllib.parse import urlencode

from fastapi import APIRouter, Request
from fastapi.responses import HTMLResponse, JSONResponse, RedirectResponse, Response

from app import i18n
from app.channels.web.routes import _ip_hash, client_ip
from app.db.connection import tenant_scope
from app.panel import auth, english
from app.panel.notify import notify_customer
from app.panel.routes import Deps, Form
from app.policy.approvals import ApprovalError, decide
from app.trial import service
from app.trial.texts import LANGUAGES, T, pick

router = APIRouter(include_in_schema=False)
logger = logging.getLogger(__name__)
MIN_FORM_SECONDS = 3  # un bot completa el formulario en menos
MAX_FORM_SECONDS = 2 * 3600

CSS = """
:root{color-scheme:dark;--bg:#0a0a0b;--card:#141416;--raised:#1b1b1f;--ink:#f4f4f5;
--muted:#a1a1aa;--line:#27272a;--accent:#f97316;--accent-hover:#fb923c;--accent-ink:#0a0a0b;
--accent-soft:rgba(249,115,22,.12);--warn:#fbbf24;--ok:#4ade80;--bad:#f87171}
*{box-sizing:border-box}
html{-webkit-text-size-adjust:100%}
body{margin:0;background:var(--bg);color:var(--ink);font:16px/1.55 Inter,ui-sans-serif,
system-ui,-apple-system,"Segoe UI",Roboto,sans-serif;overflow-x:hidden}
a{color:var(--accent)}
:focus-visible{outline:2px solid var(--accent);outline-offset:2px}
.topbar{max-width:1240px;margin:0 auto;padding:16px;display:flex;align-items:center;
justify-content:space-between;gap:12px;flex-wrap:wrap}
.logo{display:inline-flex;align-items:center;gap:10px;color:var(--ink);text-decoration:none;
font-weight:700;letter-spacing:-.01em;font-size:17px;min-width:0}
.logo .mark{width:26px;height:26px;border-radius:8px;flex:none;
background:linear-gradient(135deg,#fb923c,#ea580c);box-shadow:0 0 0 1px rgba(255,255,255,.08) inset}
.langs{display:inline-flex;align-items:center;gap:2px;padding:3px;border:1px solid var(--line);
border-radius:999px;background:var(--card);font-size:13px;font-weight:600}
.langs a{color:var(--muted);text-decoration:none;padding:4px 10px;border-radius:999px;
min-width:36px;text-align:center}
.langs a[aria-current="true"]{background:var(--accent);color:var(--accent-ink)}
.langs a:not([aria-current="true"]):hover{color:var(--ink)}
.langs span{color:var(--line)}
main{max-width:1240px;margin:0 auto;padding:8px 16px 56px}
.narrow{max-width:480px;margin:32px auto}
h1{font-size:clamp(26px,5vw,40px);line-height:1.12;letter-spacing:-.025em;margin:10px 0 10px}
h2{font-size:17px;letter-spacing:-.01em;margin:0 0 10px}
.lead{color:var(--muted);margin:0 0 20px}
.top .lead{max-width:760px;margin:0}
.card{background:var(--card);border:1px solid var(--line);border-radius:16px;padding:20px;
margin-bottom:16px;min-width:0}
label{display:block;font-weight:600;font-size:14px;margin:14px 0 6px}
input{width:100%;padding:12px 14px;border:1px solid var(--line);border-radius:12px;
background:var(--bg);color:var(--ink);font:inherit;min-width:0}
input:focus{border-color:var(--accent);outline:none;box-shadow:0 0 0 3px var(--accent-soft)}
button,.button{display:inline-block;padding:11px 20px;border-radius:999px;border:1px solid
var(--accent);background:var(--accent);color:var(--accent-ink);font:inherit;font-weight:600;
cursor:pointer;text-decoration:none;text-align:center;max-width:100%}
button:hover,.button:hover{background:var(--accent-hover);border-color:var(--accent-hover)}
.ghost,button.ghost{background:transparent;color:var(--accent)}
.ghost:hover,button.ghost:hover{background:var(--accent-soft);color:var(--accent)}
.full{width:100%;margin-top:18px}
.muted{color:var(--muted)}.small{font-size:14px}
.error{color:var(--warn);font-weight:600}
.trap{position:absolute;left:-10000px;width:1px;height:1px;overflow:hidden}
.top{display:flex;flex-wrap:wrap;gap:12px;align-items:flex-end;justify-content:space-between;
margin-bottom:16px}
.top>div{min-width:0}
.actions{display:flex;flex-wrap:wrap;gap:8px}
.grid{display:grid;grid-template-columns:minmax(0,1fr) 340px;gap:16px;align-items:start}
@media (max-width:900px){.grid{grid-template-columns:minmax(0,1fr)}}
@media (max-width:700px){main iframe{height:1180px}}
iframe{width:100%;height:780px;border:1px solid var(--line);border-radius:16px;
background:var(--card);display:block}
.tag{display:inline-block;font-size:12px;font-weight:700;letter-spacing:.06em;
text-transform:uppercase;color:var(--accent);background:var(--accent-soft);border-radius:999px;
padding:3px 10px}
.order{border-top:1px solid var(--line);padding:10px 0;overflow-wrap:anywhere}
.order:first-of-type{border-top:0}
.row{display:flex;justify-content:space-between;gap:8px}
ul.tries{list-style:none;padding:0;margin:0}
ul.tries li{margin:0 0 6px}
ul.tries button{width:100%;text-align:left;background:var(--raised);color:var(--ink);
border-color:var(--line);border-radius:12px;font-weight:500}
ul.tries button:hover{border-color:var(--accent)}
.products{display:flex;gap:8px;overflow-x:auto;padding-bottom:4px}
.products figure{margin:0;min-width:96px;max-width:96px;font-size:12px}
.products img{width:96px;height:96px;object-fit:cover;border-radius:12px;
border:1px solid var(--line);background:var(--raised)}
.approval{display:flex;flex-direction:column;gap:8px;border-top:1px solid var(--line);
padding:10px 0}
.approval .actions button{padding:7px 14px}
.speed{margin:0 0 10px;padding:10px 14px;border:1px solid var(--line);
border-left:3px solid var(--accent);border-radius:12px;background:var(--card);font-size:14px;
color:var(--muted)}
.summary{border-color:var(--accent)}
.summary ul{margin:8px 0 12px;padding-left:18px}.summary li{margin:2px 0}
.summary .quote{color:var(--muted);font-style:italic}
.note{font-size:13px;color:var(--muted);margin:6px 0 0}
.hero{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,440px);gap:40px;
align-items:center;margin-top:12px}
.hero .card{padding:24px}
.gets{list-style:none;margin:16px 0 0;padding:0;display:grid;gap:12px}
.gets li{display:grid;grid-template-columns:32px minmax(0,1fr);gap:12px;align-items:start;
color:var(--muted)}
.gets .num{width:32px;height:32px;border-radius:10px;display:grid;place-items:center;
background:var(--accent-soft);color:var(--accent);font-weight:700;font-size:14px}
.below{display:grid;grid-template-columns:minmax(0,1fr) minmax(0,440px);gap:40px;
align-items:start;margin-top:32px}
.phone{background:var(--card);border:1px solid var(--line);border-radius:20px;overflow:hidden;
box-shadow:0 20px 60px rgba(0,0,0,.45)}
.chat-head{display:flex;align-items:center;gap:10px;padding:14px 16px;
border-bottom:1px solid var(--line);background:var(--raised)}
.chat-head .avatar{width:34px;height:34px;border-radius:50%;flex:none;
background:linear-gradient(135deg,#fb923c,#ea580c)}
.chat-head b{display:block;font-size:15px}.chat-head small{color:var(--ok);font-size:12px}
.msgs{display:flex;flex-direction:column;gap:10px;padding:16px}
.msg{max-width:85%;padding:10px 14px;border-radius:16px;font-size:15px;margin:0;
overflow-wrap:anywhere}
.msg.me{align-self:flex-end;background:var(--accent);color:var(--accent-ink);
border-bottom-right-radius:6px}
.msg.bot{align-self:flex-start;background:var(--raised);border:1px solid var(--line);
border-bottom-left-radius:6px}
.msg.bot p{margin:0 0 10px}
.buy{display:inline-block;padding:8px 14px;border-radius:999px;background:var(--accent);
color:var(--accent-ink);font-weight:600;font-size:14px}
@media (max-width:900px){.hero,.below{grid-template-columns:minmax(0,1fr);gap:24px}}
@media (max-width:420px){main{padding:4px 12px 40px}.card,.hero .card{padding:16px}
.topbar{padding:12px}.logo{font-size:15px}.msg{max-width:92%}}
"""

# La pantalla de armado y la de falla (decisiones 089 y 099), con la marca del sitio (decisión 112).
BUILD_CSS = """
.build{--brand:var(--accent);--brand-soft:var(--accent-soft);--on-brand:var(--accent-ink);
--sunken:var(--raised);--ink-2:#d4d4d8;--bad-soft:rgba(248,113,113,.12);max-width:680px;
margin:16px auto}
.build .card{padding:24px}
.build h1{font-size:clamp(22px,4vw,28px)}.build h2{font-size:15px;margin:22px 0 8px}
.build .site{color:var(--muted);font-size:14px;margin:0;overflow-wrap:anywhere}
.bar{height:8px;border-radius:999px;background:var(--sunken);overflow:hidden;margin:18px 0 6px}
.bar>span{display:block;height:100%;width:3%;background:var(--brand);border-radius:inherit;
transition:width .5s ease}
.meta{display:flex;justify-content:space-between;gap:8px;font-size:13px;color:var(--muted);
font-variant-numeric:tabular-nums}
.plan{list-style:none;margin:14px 0 0;padding:0}
.plan li{display:grid;grid-template-columns:28px minmax(0,1fr) auto;gap:10px;
align-items:start;padding:10px 0;border-top:1px solid var(--line)}
.plan li:first-child{border-top:0}
.dot{width:24px;height:24px;border-radius:50%;display:grid;place-items:center;font-size:13px;
font-weight:700;border:2px solid var(--line);color:var(--muted);box-sizing:border-box}
.plan li.on .dot{border-color:var(--brand);border-top-color:transparent;
animation:spin 1s linear infinite}
.plan li.done .dot{background:var(--ok);border-color:var(--ok);color:var(--on-brand)}
.what{font-weight:600}.plan li:not(.on):not(.done) .what{color:var(--muted)}
.detail{font-size:13px;color:var(--muted);overflow:hidden;text-overflow:ellipsis;
white-space:nowrap}
.took{font-size:13px;color:var(--muted);font-variant-numeric:tabular-nums}
@keyframes spin{to{transform:rotate(360deg)}}
@media (prefers-reduced-motion:reduce){.plan li.on .dot{animation:none;
border-top-color:var(--brand)}.bar>span{transition:none}}
.chips{display:flex;flex-wrap:wrap;gap:6px;margin:0;padding:0;list-style:none}
.chips li{font-size:13px;padding:3px 10px;border-radius:999px;background:var(--brand-soft)}
.found{display:grid;grid-template-columns:repeat(auto-fill,minmax(118px,1fr));gap:12px}
.found figure{margin:0;font-size:13px;line-height:1.3;min-width:0}
.found .ph,.found img{display:block;width:100%;aspect-ratio:1;object-fit:cover;
border-radius:12px;border:1px solid var(--line);background:var(--sunken)}
.found figcaption{margin-top:6px;overflow-wrap:anywhere}.found .price{color:var(--muted)}
@media (max-width:480px){.build{margin:8px auto}.build .card{padding:16px}
.found{grid-template-columns:repeat(2,minmax(0,1fr))}}
.calm{margin:20px 0 0;padding:12px 14px;border-radius:12px;background:var(--accent-soft);
border:1px solid rgba(249,115,22,.3);font-size:14px;color:var(--ink-2)}
.notice{margin:16px 0 0;padding:12px 14px;border-radius:12px;background:var(--bad-soft);
font-size:14px}
.notice .actions{margin-top:10px}
"""

FONTS = (
    '<link rel="preconnect" href="https://fonts.googleapis.com">'
    '<link rel="preconnect" href="https://fonts.gstatic.com" crossorigin>'
    '<link rel="stylesheet" href="https://fonts.googleapis.com/css2?family=Inter:wght@400;500;600;'
    '700&amp;display=swap">'
)
COOKIE = "edai_lang"  # el idioma elegido para la interfaz (decisión 112)
COOKIE_SECONDS = 365 * 24 * 3600


def _lang(value: str | None) -> str:
    """El idioma de un formulario enviado: el del input oculto (castellano si falta, como hoy)."""
    return "en" if value == "en" else "es"


def esc(value: object) -> str:
    return html.escape("" if value is None else str(value), quote=True)


def _ui(request: Request | None, fallback: str) -> tuple[str, bool]:
    """El idioma de la interfaz: `?lang` > cookie `edai_lang` > `fallback`. El segundo valor dice
    si vino de `?lang` (y hay que guardarlo en la cookie). Nunca cambia el idioma de la prueba."""
    if request is not None:
        asked = request.query_params.get("lang")
        if asked in LANGUAGES:
            return asked, True
        saved = request.cookies.get(COOKIE)
        if saved in LANGUAGES:
            return saved, False
    return pick(fallback), False


def _remember(request: Request | None, response: Response, language: str, chosen: bool) -> Response:
    if chosen:
        response.set_cookie(
            COOKIE,
            language,
            max_age=COOKIE_SECONDS,
            path="/",
            samesite="lax",
            secure=request is not None and request.url.scheme == "https",
        )
    return response


def _switch(language: str, href: Callable[[str], str], keep: bool = False) -> str:
    """El selector EN | ES. `keep`: en el formulario, el clic suma lo ya escrito."""
    t = T[language]
    links = [
        f'<a href="{esc(href(code))}" hreflang="{code}" lang="{code}"'
        f' title="{esc(t["lang_" + code])}"'
        + (' aria-current="true"' if code == language else "")
        + (" data-keep" if keep else "")
        + f">{code.upper()}</a>"
        for code in LANGUAGES
    ]
    return (
        f'<nav class="langs" aria-label="{esc(t["lang_label"])}">'
        + '<span aria-hidden="true">|</span>'.join(links)
        + "</nav>"
    )


def _here(path: str) -> Callable[[str], str]:
    return lambda code: f"{path}?{urlencode({'lang': code})}"


def _layout(
    title: str,
    body: str,
    language: str,
    status: int = 200,
    extra_css: str = "",
    switch: str = "",
) -> HTMLResponse:
    t = T[language]
    header = (
        f'<header class="topbar"><a class="logo" href="{esc(t["home_url"])}"'
        f' aria-label="{esc(t["home_label"])}"><span class="mark" aria-hidden="true"></span>'
        f"{esc(t['brand'])}</a>{switch}</header>"
    )
    markup = (
        f'<!doctype html><html lang="{language}"><head><meta charset="utf-8">'
        '<meta name="viewport" content="width=device-width,initial-scale=1">'
        f'<meta name="color-scheme" content="dark"><title>{esc(title)}</title>{FONTS}'
        f"<style>{CSS}{extra_css}</style></head><body>{header}<main>{body}</main></body></html>"
    )
    return HTMLResponse(markup, status_code=status, headers={"Cache-Control": "no-store"})


def form_stamp(moment: float) -> str:
    """La hora en que se abrió el formulario, firmada: así se sabe cuánto tardó en enviarse."""
    seconds = str(int(moment))
    return f"{seconds}.{auth._sign('probar:' + seconds)[:24]}"


def _human(stamp: str) -> bool:
    seconds, _, signature = stamp.partition(".")
    if not seconds.isdigit() or not hmac.compare_digest(
        signature, auth._sign("probar:" + seconds)[:24]
    ):
        return False
    elapsed = time.time() - int(seconds)
    return MIN_FORM_SECONDS <= elapsed <= MAX_FORM_SECONDS


# El selector del formulario suma a la query string lo que ya se escribió en sitio y email.
FORM_JS = """
document.querySelectorAll("a[data-keep]").forEach(function(a){
  a.addEventListener("click",function(){
    var u=new URL(a.href,location.href);
    ["sitio","email"].forEach(function(k){
      var v=(document.getElementById(k)||{}).value||"";
      if(v)u.searchParams.set(k,v);else u.searchParams.delete(k);
    });
    a.href=u.toString();
  });
});
"""


def _form_path(language: str) -> str:
    return "/try" if language == "en" else "/probar"


def _form_page(
    language: str,
    error: str = "",
    values: dict[str, str] | None = None,
    path: str = "",
) -> HTMLResponse:
    t = T[language]
    v = values or {}
    path = path or _form_path(language)

    def href(code: str) -> str:
        query = {"lang": code, **{k: v[k] for k in ("sitio", "email") if v.get(k)}}
        return f"{path}?{urlencode(query)}"

    alert = f'<p class="error" role="alert">{esc(error)}</p>' if error else ""
    gets = "".join(
        f'<li><span class="num" aria-hidden="true">{n}</span><span>{esc(t[f"get_{n}"])}</span></li>'
        for n in (1, 2, 3)
    )
    body = f"""<div class="hero"><div>
<span class="tag">{esc(t["trial_tag"])}</span>
<h1>{esc(t["title"])}</h1><p class="lead">{esc(t["lead"])}</p></div>
<div class="card">{alert}
<form method="post" action="/probar">
<input type="hidden" name="t" value="{esc(form_stamp(time.time()))}">
<input type="hidden" name="lang" value="{language}">
<div class="trap" aria-hidden="true"><label for="web">{esc(t["trap"])}</label>
<input id="web" name="web" tabindex="-1" autocomplete="off"></div>
<label for="sitio">{esc(t["site"])}</label>
<input id="sitio" name="sitio" required maxlength="300" placeholder="{esc(t["placeholder"])}"
 value="{esc(v.get("sitio", ""))}" autocomplete="url">
<label for="email">{esc(t["email"])}</label>
<input id="email" name="email" type="email" required maxlength="200"
 value="{esc(v.get("email", ""))}" autocomplete="email">
<button class="full" type="submit">{esc(t["start"])}</button></form>
<p class="muted small">{esc(t["fine"])}</p></div></div>
<div class="below">
<section aria-labelledby="gets"><h2 id="gets">{esc(t["get_title"])}</h2>
<ol class="gets">{gets}</ol></section>
<section aria-label="{esc(t["preview_label"])}"><div class="phone">
<div class="chat-head"><span class="avatar" aria-hidden="true"></span><div>
<b>{esc(t["preview_store"])}</b><small>{esc(t["preview_online"])}</small></div></div>
<div class="msgs"><p class="msg me">{esc(t["preview_q"])}</p>
<div class="msg bot"><p>{esc(t["preview_a"])}</p>
<span class="buy">{esc(t["preview_link"])}</span></div></div></div>
<p class="note">{esc(t["preview_note"])}</p></section></div>
<script>{FORM_JS}</script>"""
    return _layout(
        t["title"],
        body,
        language,
        400 if error else 200,
        switch=_switch(language, href, keep=True),
    )


def _prefill(sitio: str, email: str) -> dict[str, str]:
    """Datos que llegan del formulario del sitio web (enterprisedataai.com): solo completan los
    campos. El envío sigue pasando por este formulario, con su sello de tiempo y su trampa."""
    return {"sitio": sitio.strip()[:300], "email": email.strip()[:200]}


@router.get("/probar", response_class=HTMLResponse)
def trial_form(lang: str = "", sitio: str = "", email: str = "") -> HTMLResponse:
    return _form_page(pick(lang, "es"), values=_prefill(sitio, email), path="/probar")


@router.get("/try", response_class=HTMLResponse)
def trial_form_en(lang: str = "", sitio: str = "", email: str = "") -> HTMLResponse:
    """En inglés salvo que se elija otro idioma con el selector (`?lang=es`)."""
    return _form_page(pick(lang, "en"), values=_prefill(sitio, email), path="/try")


@router.post("/probar")
def trial_start(request: Request, form: Form, deps: Deps) -> Response:
    language = _lang(form.get("lang"))
    values = {k: form.get(k, "") for k in ("sitio", "email")}
    if form.get("web") or not _human(form.get("t", "")):
        # Un bot: la misma respuesta de error, sin decir por qué.
        return _form_page(language, T[language]["err_site"], values)
    peer = request.client.host if request.client else None
    mode = os.environ.get("WEB_CHAT_CLIENT_IP") or "direct"
    ip_hash = _ip_hash(client_ip(mode, request.headers, peer))
    try:
        with deps.connection() as conn:
            token = service.start(
                conn,
                deps.mailer(),
                site=values["sitio"],
                email=values["email"],
                language=language,
                ip_hash=ip_hash,
            )
    except service.TrialError as error:
        return _form_page(language, error.text(language), values)
    return RedirectResponse(f"/probar/{token}", status_code=303)


def _code_page(trial: service.Trial, token: str, ui: str, error: str = "") -> HTMLResponse:
    t = T[ui]
    alert = f'<p class="error" role="alert">{esc(error)}</p>' if error else ""
    body = f"""<div class="narrow"><div class="card">
<h1>{esc(t["code_title"])}</h1><p class="lead">{esc(t["code_lead"].format(email=trial.email))}</p>
{alert}<form method="post" action="/probar/{esc(token)}/codigo">
<label for="codigo">{esc(t["code"])}</label>
<input id="codigo" name="codigo" required inputmode="numeric" pattern="[0-9]{{6}}" maxlength="6"
 autocomplete="one-time-code">
<button class="full" type="submit">{esc(t["confirm"])}</button></form></div></div>"""
    return _layout(
        t["code_title"],
        body,
        ui,
        400 if error else 200,
        switch=_switch(ui, _here(f"/probar/{token}")),
    )


# Los pasos que ve el visitante: leyendo tu sitio → leyendo productos → configurando el agente →
# listo. Los tres primeros son los pasos del armado (`progress.step`).
STEPS = ("crawl", "index", "agent", "done")

# La pantalla de armado: consulta el estado cada 1,5 s y pinta todo con textContent (lo que
# viene del sitio del visitante es dato, nunca HTML).
BUILD_JS = """
(function(){
  var c=JSON.parse(document.getElementById("cfg").textContent), t=c.t;
  var $=function(id){return document.getElementById(id)};
  var base=0, at=Date.now(), steps=["crawl","index","agent","done"];
  function fill(s,v){return s.replace(/\\{(\\w+)\\}/g,function(_,k){return v[k]})}
  function clock(n){n=Math.max(0,Math.floor(n));return Math.floor(n/60)+":"+("0"+n%60).slice(-2)}
  function money(v,cur){
    try{return new Intl.NumberFormat(c.lang==="en"?"en-US":"es-AR",{style:"currency",
      currency:cur||"USD",maximumFractionDigits:v%1?2:0}).format(v)}
    catch(e){return (cur||"")+" "+v}
  }
  function path(u){try{var p=new URL(u).pathname;return p==="/"?new URL(u).host:p}
    catch(e){return u}}
  function tick(){$("elapsed").textContent=clock(base+(Date.now()-at)/1000)}
  function paint(s){
    base=s.elapsed||0;at=Date.now();tick();
    var pct=Math.max(3,Math.min(100,s.progress_percent||0));
    $("bar").style.width=pct+"%";$("barwrap").setAttribute("aria-valuenow",pct);
    $("pct").textContent=pct+"%";
    var at_=steps.indexOf(s.step);if(at_<0)at_=0;
    var times=s.times||{};
    steps.forEach(function(k,i){
      var li=$("step-"+k);li.className=i<at_?"done":(i===at_?"on":"");
      li.querySelector(".dot").textContent=i<at_?"\\u2713":(i===at_?"":String(i+1));
      li.querySelector(".took").textContent=times[k]!=null?fill(t.seconds,{n:Math.max(1,
        Math.round(times[k]))}):"";
    });
    var d=$("step-crawl").querySelector(".detail");
    if(at_===0&&s.pages_total){d.textContent=fill(t.read_of,{read:s.pages_read||0,
      total:s.pages_total});}
    else if(at_>0&&s.pages_total){d.textContent=fill(t.read_done,{n:s.pages_total})}
    $("now").textContent=at_===0&&s.current?fill(t.reading,{page:path(s.current)}):"";
    var pol=s.policies||[];$("policies").hidden=!pol.length;
    var ul=$("policy-list");ul.textContent="";
    pol.forEach(function(p){var li=document.createElement("li");li.textContent=p.label;
      ul.appendChild(li)});
    var prods=s.products||[];$("products").hidden=!prods.length;
    var grid=$("product-list");grid.textContent="";
    prods.forEach(function(p){
      var f=document.createElement("figure");
      if(/^https?:\\/\\//.test(p.image||"")){var img=document.createElement("img");
        img.src=p.image;img.alt="";img.loading="lazy";img.referrerPolicy="no-referrer";
        img.onerror=function(){img.replaceWith(Object.assign(document.createElement("div"),
          {className:"ph"}))};f.appendChild(img)}
      else{var ph=document.createElement("div");ph.className="ph";f.appendChild(ph)}
      var cap=document.createElement("figcaption");cap.textContent=p.name;
      var pr=document.createElement("div");pr.className="price";
      pr.textContent=money(p.price,p.currency);cap.appendChild(pr);f.appendChild(cap);
      grid.appendChild(f);
    });
    $("stale").hidden=!(s.stale&&s.can_retry);
  }
  function poll(){
    fetch(c.state,{cache:"no-store"}).then(function(r){return r.json()}).then(function(s){
      if(s.status!=="building"){location.reload();return}
      paint(s);setTimeout(poll,1500);
    }).catch(function(){setTimeout(poll,4000)});
  }
  setInterval(tick,1000);poll();
})();
"""


def _building_page(trial: service.Trial, token: str, ui: str, path: str) -> HTMLResponse:
    t = T[ui]
    steps = "".join(
        f'<li id="step-{key}"{" class=on" if n == 0 else ""}><span class="dot" aria-hidden="true">'
        f'{"" if n == 0 else n + 1}</span><div><div class="what">{esc(t["step_" + key])}</div>'
        f'<div class="detail"></div></div><span class="took"></span></li>'
        for n, key in enumerate(STEPS)
    )
    keys = ("read_of", "read_done", "reading", "seconds")
    config = {
        "lang": ui,
        "state": f"/probar/{token}/estado",
        "t": {k: t[k] for k in keys},
    }
    data = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
    body = f"""<div class="build"><div class="card">
<span class="tag">{esc(t["trial_tag"])}</span>
<h1>{esc(t["building"])}</h1><p class="site">{esc(trial.domain)}</p>
<p class="calm" role="note">{esc(t["calm"])}</p>
<div class="bar" id="barwrap" role="progressbar" aria-label="{esc(t["building"])}"
 aria-valuemin="0" aria-valuemax="100" aria-valuenow="3"><span id="bar"></span></div>
<div class="meta"><span id="pct">3%</span>
<span>{esc(t["elapsed"])} <b id="elapsed">0:00</b></span></div>
<ol class="plan" aria-live="polite">{steps}</ol>
<p class="detail" id="now"></p>
<section id="policies" hidden><h2>{esc(t["found_policies"])}</h2>
<ul class="chips" id="policy-list"></ul></section>
<section id="products" hidden><h2>{esc(t["found_products"])}</h2>
<div class="found" id="product-list"></div></section>
<p class="note">{esc(t["build_note"])}</p>
<div class="notice" id="stale" role="status" hidden>{esc(t["stale"])}
<form method="post" action="/probar/{esc(token)}/reintentar" class="actions">
<button type="submit">{esc(t["retry"])}</button></form></div>
</div></div>
<script id="cfg" type="application/json">{data}</script>
<script>{BUILD_JS}</script>"""
    return _layout(t["building"], body, ui, extra_css=BUILD_CSS, switch=_switch(ui, _here(path)))


def _failed_page(conn: Any, trial: service.Trial, token: str, ui: str, path: str) -> HTMLResponse:
    t = T[ui]
    retry = sample = ""
    if service.can_retry(conn, trial):
        retry = (
            f'<form method="post" action="/probar/{esc(token)}/reintentar" style="margin:0">'
            f'<button type="submit">{esc(t["retry"])}</button></form>'
        )
        if str(trial.progress.get("error_code")) not in ("unsafe", "not_found"):
            sample = (
                f'<form method="post" action="/probar/{esc(token)}/ejemplo" style="margin:0">'
                f'<button class="ghost" type="submit">{esc(t["sample"])}</button></form>'
            )
    body = f"""<div class="build"><div class="card">
<span class="tag">{esc(t["trial_tag"])}</span>
<h1>{esc(t["failed"])}</h1><p class="site">{esc(trial.domain)}</p>
<p class="lead" role="alert" style="margin-top:14px">{esc(_failure(trial, ui))}</p>
<div class="actions">{retry}{sample}
<a class="button ghost" href="/probar/{esc(token)}/whatsapp" target="_blank"
 rel="noopener">{esc(t["talk"])}</a></div>
<p class="note">{esc(t["talk_note"])}</p>
</div></div>"""
    return _layout(t["failed"], body, ui, extra_css=BUILD_CSS, switch=_switch(ui, _here(path)))


def _failure(trial: service.Trial, ui: str) -> str:
    """El mensaje para el visitante según por qué falló (el detalle técnico queda guardado)."""
    t = T[ui]
    code = str(trial.progress.get("error_code") or "unreachable")
    return t.get(f"error_{code}", t["error_internal"]).format(domain=trial.domain)


def _percent(trial: service.Trial) -> int:
    if trial.status == "ready":
        return 100
    progress = trial.progress
    step = progress.get("step")
    if step == "agent":
        return 88
    if step == "index":
        return 70
    read = int(progress.get("pages_read") or 0)
    total = max(int(progress.get("pages_total") or 1), 1)
    return 5 + int(55 * min(read, total) / total)


def _date(value: object, language: str) -> str:
    """ "2026-11-22" como lo lee el visitante: "22 de noviembre" o "November 22"."""
    try:
        day = date.fromisoformat(str(value)[:10])
    except ValueError:
        return str(value or "")
    month = json.loads(T[language]["months"])[day.month - 1]
    return T[language]["date"].format(month=month, day=day.day)


def _order_card(order: dict[str, Any], t: dict[str, str], language: str) -> str:
    statuses = json.loads(t["statuses"])
    item = (order.get("items") or [{}])[0]
    delay = order.get("delay") or {}
    extra = ""
    if delay:
        extra += (
            f'<div class="small"><b>{esc(t["delay"])}:</b> {esc(delay.get("reason"))} · '
            f"{esc(_date(delay.get('new_estimated_delivery'), language))}</div>"
        )
    if order.get("tracking_number"):
        extra += (
            f'<div class="small muted">{esc(t["tracking"])}: {esc(order.get("carrier"))} '
            f"{esc(order['tracking_number'])}</div>"
        )
    return (
        f'<div class="order"><div class="row"><b>{esc(order["id"])}</b>'
        f'<span class="small">{esc(statuses.get(order["status"], order["status"]))}</span></div>'
        f'<div class="small">{esc(item.get("name"))} · '
        f"{esc(i18n.money(order.get('total'), language))}</div>{extra}</div>"
    )


# La página de la prueba lista: aprobaciones, resumen (decisión 101) y el "Typing…" del widget.
# Todo lo que viene del sitio o del visitante se pinta con textContent: es dato, nunca HTML.
READY_JS = """
(function(){
  var c=JSON.parse(document.getElementById("cfg").textContent), t=c.t, base=c.base;
  var $=function(id){return document.getElementById(id)};
  function fill(s,v){return s.replace(/\\{(\\w+)\\}/g,function(_,k){return v[k]})}
  document.querySelectorAll("[data-copy]").forEach(function(b){
    b.addEventListener("click",function(){
      if(navigator.clipboard)navigator.clipboard.writeText(b.dataset.copy);
    });
  });
  function render(list){
    var box=$("approvals");
    if(!list.length){box.textContent=t.none;return}
    box.textContent="";
    list.forEach(function(a){
      var row=document.createElement("div");row.className="approval";
      var text=document.createElement("span");text.textContent=a.label;row.appendChild(text);
      var acts=document.createElement("div");acts.className="actions";
      [["aprobar",t.approve,""],["rechazar",t.reject,"ghost"]].forEach(function(d){
        var b=document.createElement("button");b.type="button";b.textContent=d[1];
        b.className=d[2];
        b.addEventListener("click",function(){
          b.disabled=true;
          fetch(base+"/aprobaciones/"+a.id,{method:"POST",
            headers:{"Content-Type":"application/x-www-form-urlencoded"},
            body:"decision="+d[0]}).then(load);
        });
        acts.appendChild(b);
      });
      row.appendChild(acts);box.appendChild(row);
    });
  }
  function load(){
    fetch(base+"/aprobaciones",{cache:"no-store"}).then(function(r){return r.json()})
    .then(function(d){render(d.approvals||[])}).catch(function(){});
  }
  load();setInterval(load,3000);

  // El resumen: después de 5 mensajes o con los 30 usados. Solo datos reales de la prueba.
  function line(ul,text){var li=document.createElement("li");li.textContent=text;ul.appendChild(li)}
  function summary(){
    fetch(c.summary,{cache:"no-store"}).then(function(r){return r.json()}).then(function(s){
      $("left").textContent=fill(t.left,{left:s.left,total:c.total});
      if(!s.show)return;
      var box=$("summary");box.hidden=false;
      var ul=$("summary-list");ul.textContent="";
      line(ul,fill(t.resolved,{n:s.resolved.length}));
      var quotes=$("summary-quotes");quotes.textContent="";
      s.resolved.forEach(function(q){line(quotes,"\\u201c"+q+"\\u201d")});
      line(ul,fill(t.escalated,{n:s.escalated}));
      var a=s.actions||{};
      if(a.verified)line(ul,fill(t.verified,{n:a.verified}));
      if(a.offer_denied)line(ul,fill(t.denied,{n:a.offer_denied}));
      if(a.refund_pending)line(ul,fill(t.refunds,{n:a.refund_pending}));
    }).catch(function(){});
  }
  summary();setInterval(summary,5000);

  // "Typing…" mientras el agente piensa y, pasados 8 s, la nota del modelo compartido. El chat
  // es el widget de siempre en un iframe del mismo origen: se lee su indicador (.typing .label)
  // sin cambiar el widget. Si no se puede leer, el chat sigue igual.
  var frame=$("chat"), host=null, since=0;
  function shadow(){
    try{
      var d=frame.contentDocument;if(!d)return null;
      if(host&&host.isConnected&&host.shadowRoot)return host.shadowRoot;
      var all=d.querySelectorAll("*");
      for(var i=0;i<all.length;i++){if(all[i].shadowRoot){host=all[i];return host.shadowRoot}}
    }catch(e){}
    return null;
  }
  setInterval(function(){
    var root=shadow();if(!root)return;
    var row=root.querySelector(".typing:not(.out)");
    if(!row){since=0;return}
    if(!since)since=Date.now();
    var label=row.querySelector(".label");
    if(label&&label.textContent!==t.typing)label.textContent=t.typing;
    if(Date.now()-since>8000&&!row.querySelector(".edai-still")){
      var note=row.ownerDocument.createElement("small");note.className="edai-still";
      note.textContent=t.still;
      note.style.cssText="display:block;font-size:12px;line-height:1.3;opacity:.85;margin-left:4px";
      row.appendChild(note);
    }
  },400);
})();
"""


def _ready_page(view: service.View, token: str, ui: str, path: str) -> HTMLResponse:
    trial = view.trial
    t = T[ui]
    mode = str(trial.progress.get("mode") or "store")
    orders = "".join(_order_card(o, t, ui) for o in view.orders)
    products = "".join(
        "<figure>"
        + (f'<img src="{esc(p["image"])}" alt="" loading="lazy">' if p.get("image") else "")
        + f"<figcaption>{esc(p['name'])}</figcaption></figure>"
        for p in trial.products[:24]
    )
    generic = f'<p class="small muted">{esc(t["generic"])}</p>' if mode == "sample" else ""
    if mode == "store" and trial.products:
        read, _ = service.coverage(trial, ui)  # lo que leyó, sin prometer de más
        generic = f'<p class="small muted" id="coverage">{esc(read)}</p>'
    left = max(service.MAX_MESSAGES - trial.messages, 0)
    tries = "".join(
        f'<li><button type="button" data-copy="{esc(s)}">{esc(s)}</button></li>'
        for s in _suggestions(trial, ui)
    )
    talk = (
        f'<a class="button ghost" href="/probar/{esc(token)}/whatsapp" target="_blank"'
        f' rel="noopener">{esc(t["talk"])}</a>'
    )
    pilot = f'<a class="button" href="/probar/{esc(token)}/piloto">{esc(t["pilot"])}</a>'
    orders_note = t["orders_note"].format(email=trial.email)
    if trial.prospect and not trial.email:  # sin email no le llega el código (decisión 109)
        orders_note = t["orders_no_email"]
    orders_card = (
        f'<div class="card"><h2>{esc(t["orders"])} <span class="tag">{esc(t["demo_tag"])}</span>'
        f'</h2><p class="small muted">{esc(orders_note)}</p>'
        f"{orders}</div>"
        if view.orders
        else ""
    )
    products_card = (
        f'<div class="card"><h2>{esc(t["products"])}</h2>{generic}'
        f'<div class="products">{products}</div></div>'
        if trial.products
        else ""
    )
    lead = t["services_lead"] if mode == "services" else t["ready_lead"]
    keys = ("none", "approve", "reject", "left", "typing", "still")
    config = {
        "base": f"/probar/{token}",
        "summary": f"/probar/{token}/resumen",
        "total": service.MAX_MESSAGES,
        "t": {
            **{k: t[k] for k in keys},
            "resolved": t["summary_resolved"],
            "escalated": t["summary_escalated"],
            "verified": t["summary_verified"],
            "denied": t["summary_denied"],
            "refunds": t["summary_refunds"],
        },
    }
    data = json.dumps(config, ensure_ascii=False).replace("</", "<\\/")
    body = f"""<div class="top"><div><span class="tag">{esc(t["trial_tag"])}</span>
<h1>{esc(trial.name)}</h1><p class="lead">{esc(lead)}</p></div>
<div class="actions">{pilot}{talk}</div></div>
<div class="grid"><div>
<p class="speed" role="note">{esc(t["speed"])}</p>
<iframe id="chat" src="/demo/{esc(view.chat_slug)}" title="{esc(trial.name)}"></iframe>
<p class="small muted" id="left">{esc(t["left"].format(left=left, total=service.MAX_MESSAGES))}</p>
<section class="card summary" id="summary" hidden aria-live="polite">
<h2>{esc(t["summary"])}</h2><p class="small muted">{esc(t["summary_lead"])}</p>
<ul id="summary-list"></ul><ul class="small quote" id="summary-quotes"></ul>
<p class="small">{esc(t["summary_next"])}</p>
<div class="actions">{pilot}{talk}</div><p class="note">{esc(t["talk_note"])}</p></section>
</div>
<aside>
{orders_card}
<div class="card"><h2>{esc(t["tries"])}</h2><ul class="tries">{tries}</ul></div>
<div class="card"><h2>{esc(t["approvals"])}</h2>
<p class="small muted">{esc(t["approvals_note"])}</p><div id="approvals"
 class="small muted">{esc(t["none"])}</div></div>
{products_card}
</aside></div>
<script id="cfg" type="application/json">{data}</script>
<script>{READY_JS}</script>"""
    return _layout(trial.name, body, ui, switch=_switch(ui, _here(path)))


def _suggestions(trial: service.Trial, ui: str) -> list[str]:
    """Las sugerencias, en el idioma de la interfaz: el agente contesta en el idioma en que le
    escriben (decisión 101)."""
    mode = str(trial.progress.get("mode") or "store")
    return service.suggestions_for(ui, trial.products or [], mode)


def _message_page(
    ui: str, title: str, lead: str, path: str, link: str = "", status: int = 200
) -> HTMLResponse:
    t = T[ui]
    action = f'<a class="button" href="{esc(link)}">{esc(t["login"])}</a>' if link else ""
    body = f"""<div class="narrow"><div class="card"><h1>{esc(title)}</h1>
<p class="lead">{esc(lead)}</p>{action}</div></div>"""
    return _layout(title, body, ui, status, switch=_switch(ui, _here(path)))


def _not_found(request: Request | None, path: str) -> Response:
    """Un token que no existe. Sin prueba no hay idioma: `?lang`, la cookie o el inglés."""
    ui, chosen = _ui(request, "en")
    t = T[ui]
    page = _message_page(ui, t["not_found_title"], t["not_found_lead"], path, status=404)
    return _remember(request, page, ui, chosen)


# -- la prueba de un prospecto (decisión 109) ---------------------------------------------------
def _prospect_gone(request: Request, path: str) -> Response:
    """Un código inválido, vencido o borrado: una página amable, sin decir cuál de los tres."""
    ui, chosen = _ui(request, "en")
    t = T[ui]
    whatsapp = f"https://wa.me/{service.WHATSAPP}"
    body = f"""<div class="narrow"><div class="card"><h1>{esc(t["gone_title"])}</h1>
<p class="lead">{esc(t["gone_lead"])}</p><a class="button" href="{esc(whatsapp)}" target="_blank"
 rel="noopener">{esc(t["gone_action"])}</a></div></div>"""
    page = _layout(t["gone_title"], body, ui, 404, switch=_switch(ui, _here(path)))
    return _remember(request, page, ui, chosen)


@router.get("/try/p/{code}", response_class=HTMLResponse)
def prospect_page(code: str, request: Request, deps: Deps, op: str = "") -> Response:
    """La prueba armada por el operador: se chatea sin email ni login. Abrirla avisa al operador
    una vez (salvo que la abra él, desde su lista). En inglés salvo que se elija otro idioma."""
    from app.trial import prospect

    path = f"/try/p/{code}"
    if not code or len(code) > 64:
        return _prospect_gone(request, path)
    with deps.connection() as conn:
        trial = service.find(conn, code)
        if trial is None or not trial.prospect or not prospect.usable(trial):
            return _prospect_gone(request, path)
        if not prospect.is_operator(trial.id, op) and prospect.note_opened(conn, trial):
            deps.kick_worker()
        ui, chosen = _ui(request, "en")
        page: Response
        if trial.status == "building":
            page = _building_page(trial, code, ui, path)
        elif trial.status == "failed":
            page = _failed_page(conn, trial, code, ui, path)
        else:
            page = _ready_page(service.view(conn, trial), code, ui, path)
    return _remember(request, page, ui, chosen)


@router.get("/probar/{token}", response_class=HTMLResponse)
def trial_page(token: str, request: Request, deps: Deps) -> Response:
    path = f"/probar/{token}"
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return _not_found(request, path)
        if trial.prospect:  # el link de un prospecto vive en /try/p/… (vencimiento y avisos)
            keep = {
                k: request.query_params[k] for k in ("aviso", "lang") if k in request.query_params
            }
            query = f"?{urlencode(keep)}" if keep else ""
            return RedirectResponse(f"/try/p/{token}{query}", status_code=303)
        # La interfaz: ?lang > cookie > idioma de la prueba. La prueba y el agente no cambian.
        ui, chosen = _ui(request, trial.language)
        t = T[ui]
        page: Response
        if trial.status == "code_sent":
            page = _code_page(trial, token, ui)
        elif trial.status == "building":
            page = _building_page(trial, token, ui, path)
        elif trial.status == "failed":
            page = _failed_page(conn, trial, token, ui, path)
        elif trial.status == "converted":
            page = _message_page(ui, t["converted"], t["converted_lead"], path, "/panel/login")
        elif trial.status == "expired":
            page = _message_page(ui, t["expired"], "", path, status=410)
        else:
            page = _ready_page(service.view(conn, trial), token, ui, path)
    return _remember(request, page, ui, chosen)


@router.post("/probar/{token}/codigo")
def trial_code(token: str, request: Request, form: Form, deps: Deps) -> Response:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return _not_found(request, f"/probar/{token}")
        try:
            service.confirm(conn, token, form.get("codigo", ""))
        except service.TrialError as error:
            ui, _ = _ui(request, trial.language)
            return _code_page(trial, token, ui, error.text(ui))
    deps.kick_worker()  # el armado corre en el worker del onboarding
    return RedirectResponse(f"/probar/{token}", status_code=303)


@router.get("/probar/{token}/estado")
def trial_state(token: str, request: Request, deps: Deps) -> JSONResponse:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        view = service.view(conn, trial)
        seconds = service.elapsed(conn, trial.id)
        retry = service.can_retry(conn, trial)
    progress = trial.progress
    ui, _ = _ui(request, trial.language)  # la página lo pide con la cookie del visitante
    t = T[ui]
    building = trial.status == "building"
    data = {
        "status": trial.status,
        "step": progress.get("step"),
        "pages": progress.get("pages", 0),
        "name": trial.name,
        "error": progress.get("error"),
        "generic": bool(progress.get("generic")),
        "mode": progress.get("mode") or "",
        # Mientras se arma, los productos que va encontrando (nombre, precio y foto).
        "products": trial.products if trial.status == "ready" else progress.get("found") or [],
        "orders": view.orders,
        "chat_slug": view.chat_slug,
        "messages_left": max(service.MAX_MESSAGES - trial.messages, 0),
        # El avance en vivo (decisión 099).
        "pages_read": progress.get("pages_read", 0),
        "pages_total": progress.get("pages_total", 0),
        "current": progress.get("current") or "",
        "policies": [
            {"kind": k, "label": t[f"policy_{k}"]}
            for k in progress.get("policies") or []
            if f"policy_{k}" in t
        ],
        "times": progress.get("times") or {},
        "progress_percent": _percent(trial),
        "elapsed": round(seconds, 1),
        "stale": building and seconds > service.STALE_SECONDS,
        "can_retry": retry,
        "text_only": bool(progress.get("text_only")),
        "message": _failure(trial, ui) if trial.status == "failed" else "",
    }
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/probar/{token}/reintentar")
def trial_retry(token: str, request: Request, deps: Deps) -> Response:
    """ "Reintentar" (si falló o lleva más de 2 minutos). Un doble clic arma una sola vez."""
    with deps.connection() as conn:
        if service.find(conn, token) is None:
            return _not_found(request, f"/probar/{token}")
        retried = service.retry(conn, token)
    if retried:
        deps.kick_worker()
    return RedirectResponse(f"/probar/{token}", status_code=303)


@router.get("/probar/{token}/aprobaciones")
def trial_approvals(token: str, request: Request, deps: Deps) -> JSONResponse:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None or trial.status != "ready" or trial.tenant_id is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        # Las etiquetas ("Reembolso · Pedido 1005") en el idioma de la interfaz.
        english.set_language(_ui(request, trial.language)[0])
        found = service.pending_approvals(conn, trial.tenant_id)
    return JSONResponse({"approvals": found}, headers={"Cache-Control": "no-store"})


@router.post("/probar/{token}/aprobaciones/{approval_id}")
def trial_decide(token: str, approval_id: uuid.UUID, form: Form, deps: Deps) -> JSONResponse:
    """El mini panel: el visitante aprueba o rechaza, con el mismo `decide` del panel (se ejecuta
    por el guardián) y el mismo aviso al cliente en el chat."""
    approve = form.get("decision") == "aprobar"
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None or trial.status != "ready" or trial.tenant_id is None:
            return JSONResponse({"error": "not_found"}, status_code=404)
        tenant_id = trial.tenant_id
        with tenant_scope(conn, tenant_id):
            row = conn.execute(
                "select a.case_id, t.name, a.params from approvals a"
                " join tools t on t.id = a.tool_id where a.id = %s",
                (approval_id,),
            ).fetchone()
        if row is None:  # no existe o es de otra empresa: la misma respuesta
            return JSONResponse({"error": "not_found"}, status_code=404)
        case_id, tool, params = row
        try:
            outcome = decide(
                conn, deps.guardian(conn, tenant_id), tenant_id, approval_id, approve=approve
            )
        except ApprovalError:
            return JSONResponse({"error": "already_decided"}, status_code=409)
        language = i18n.tenant_language(conn, tenant_id)
        notify_customer(
            conn,
            tenant_id,
            case_id,
            i18n.approval_message(language, tool, params, outcome.status),
            kind="approval_decided",
            detail={
                "approval_id": str(approval_id),
                "decision": "aprobar" if approve else "rechazar",
                "status": outcome.status,
                "decided_by": "prueba-gratis",
            },
        )
    return JSONResponse({"status": outcome.status})


@router.post("/probar/{token}/contacto")
def trial_contact(token: str, request: Request, deps: Deps) -> Response:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return _not_found(request, f"/probar/{token}")
        service.contact_operator(conn, deps.mailer(), trial)
    return RedirectResponse(f"/probar/{token}?aviso=contacto", status_code=303)


@router.get("/probar/{token}/whatsapp")
def trial_whatsapp(token: str, request: Request, deps: Deps) -> Response:
    """ "Hablá con nuestro equipo por WhatsApp": anota el contacto, avisa al operador (una vez) y
    abre WhatsApp con un mensaje que nombra la tienda (decisión 101)."""
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return _not_found(request, f"/probar/{token}")
        try:
            service.contact_operator(conn, deps.mailer(), trial)
        except Exception:  # noqa: BLE001 — el visitante llega a WhatsApp aunque falle el aviso
            logger.exception("No se pudo avisar al operador del contacto de la prueba %s", trial.id)
    return RedirectResponse(service.whatsapp_url(trial), status_code=303)


@router.get("/probar/{token}/resumen")
def trial_summary(token: str, deps: Deps) -> JSONResponse:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None or trial.status != "ready":
            return JSONResponse({"error": "not_found"}, status_code=404)
        data = service.summary(conn, trial)
    return JSONResponse(data, headers={"Cache-Control": "no-store"})


@router.post("/probar/{token}/ejemplo")
def trial_sample(token: str, request: Request, deps: Deps) -> Response:
    """ "Seguir con una prueba de ejemplo": el sitio no se pudo leer (decisión 101)."""
    with deps.connection() as conn:
        if service.find(conn, token) is None:
            return _not_found(request, f"/probar/{token}")
        retried = service.retry(conn, token, sample=True)
    if retried:
        deps.kick_worker()
    return RedirectResponse(f"/probar/{token}", status_code=303)


@router.get("/probar/{token}/piloto")
def trial_pilot(token: str, request: Request, deps: Deps) -> Response:
    with deps.connection() as conn:
        trial = service.find(conn, token)
        if trial is None:
            return _not_found(request, f"/probar/{token}")
        service.request_pilot(conn, trial.id)
    return RedirectResponse(f"/registro?prueba={token}", status_code=303)
