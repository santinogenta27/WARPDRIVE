"""Guías del asistente "Go live" en palabras simples (Hito QA 3, decisiones 104 y 106).

Para alguien que no programa: dónde hacer clic en cada plataforma, numerado, sin jerga. Los
nombres de los menús de cada plataforma se muestran tal cual aparecen en ella. Las fuentes y lo
que no se pudo verificar están en la decisión 106.
"""

from typing import Any

# (clave, nombre visible), en el orden en que se muestran si no se detectó la plataforma.
NAMES = [
    ("shopify", "Shopify"),
    ("tiendanube", "Tiendanube"),
    ("wordpress", "WordPress or WooCommerce"),
    ("wix", "Wix"),
    ("squarespace", "Squarespace"),
    ("other", "Any other website"),
]
BY_PLATFORM = {
    "shopify": "shopify",
    "tiendanube": "tiendanube",
    "woocommerce": "wordpress",
    "wordpress": "wordpress",
    "wix": "wix",
    "squarespace": "squarespace",
}

PASTE_EXAMPLES = {
    "shipping": "We ship to the whole country in 3 to 5 business days. Shipping is free on "
    "orders over $50.",
    "returns": "You have 30 days to return or exchange an unused product. Exchanges are free.",
    "payments": "We accept credit and debit cards, bank transfer and cash on pickup.",
    "contact": "Our team answers Monday to Friday, 9 am to 6 pm. Store: 123 Main St.",
    "faq": "Do you have a store? Yes, at 123 Main St. Do you ship abroad? Not yet.",
}


def guide_key(platform: str) -> str:
    return BY_PLATFORM.get(platform, "other")


GUIDES = {
    "shopify": """<ol class="guide">
<li>In your Shopify admin, click <b>Online Store</b> and then <b>Themes</b>.</li>
<li>Next to your current theme, click <b>Customize</b>.</li>
<li>On the left, scroll down to <b>Footer</b> and click <b>Add section</b>. Choose
<b>Custom Liquid</b>.</li>
<li>Paste your code in the box and click <b>Save</b> (top right).</li>
<li>Come back here and click <b>Check my installation</b>.</li></ol>
<p class="help">If we don't find the chat after that, some themes need it in a different place:
use <b>Send these instructions to my developer</b> or talk to our team and we do it with you.</p>
<p class="help">If you change your theme some day, paste the code again in the new one.</p>""",
    "tiendanube": """<p>Tiendanube doesn't have a box to paste chat code on every page in every
plan. The simplest way works in all plans and needs no code: a <b>Chat with us</b> button in your
menu.</p><ol class="guide">
<li>In your Tiendanube admin, open <b>Tienda online</b> and then <b>Menús</b>.</li>
<li>In <b>Menú principal</b>, click <b>+ Agregar link</b>.</li>
<li>In <b>Nombre</b>, write <i>Chat with us</i> (or <i>Chateá con nosotros</i>).</li>
<li>In <b>Apunta a</b>, choose <b>URL</b> and paste this link: <span class="mono"
 translate="no">{chat_link}</span></li>
<li>Click <b>Guardar</b>, then come back here and click <b>Check my installation</b>.</li>
</ol>
<p class="help">Want the chat bubble on every page instead? That needs a small change to your
store's design: use <b>Send these instructions to my developer</b> or talk to our team.</p>""",
    "wordpress": """<ol class="guide">
<li>In your WordPress admin, go to <b>Appearance</b> and then <b>Editor</b>.</li>
<li>Click <b>Patterns</b> and open <b>Footer</b>.</li>
<li>Click the <b>+</b> button, search for <b>Custom HTML</b> and add it.</li>
<li>Paste your code in it and click <b>Save</b>.</li>
<li>Come back here and click <b>Check my installation</b>.</li></ol>
<p class="help">Don't see <b>Editor</b> under Appearance? Your theme is an older kind: go to
<b>Appearance</b> → <b>Widgets</b>, add a <b>Custom HTML</b> block to the footer, paste the
code and click <b>Update</b>.</p>""",
    "wix": """<ol class="guide">
<li>In your Wix dashboard, click <b>Settings</b>.</li>
<li>Scroll down to <b>Advanced</b> and click <b>Custom Code</b>.</li>
<li>Click <b>+ Add Custom Code</b> and paste your code.</li>
<li>Under <b>Add Code to Pages</b>, choose <b>All pages</b>. Under <b>Place Code in</b>, choose
<b>Body - end</b>. Click <b>Apply</b>.</li>
<li>Come back here and click <b>Check my installation</b>.</li></ol>
<p class="help">Wix only allows this on sites with a paid plan and your own domain.</p>""",
    "squarespace": """<ol class="guide">
<li>In Squarespace, open <b>Settings</b> → <b>Advanced</b> → <b>Code Injection</b>.</li>
<li>Paste your code in the <b>Footer</b> box and click <b>Save</b>.</li>
<li>Come back here and click <b>Check my installation</b>.</li></ol>
<p class="help">Squarespace allows this on its Core plan and higher.</p>""",
    "other": """<ol class="guide">
<li>Your code goes at the end of every page of your website, usually in a shared footer.</li>
<li>If someone else manages your website, click <b>Send these instructions to my
developer</b>: we email them exactly what to do.</li>
<li>No website builder or developer? Share your chat page instead, for example in your social
profiles: <span class="mono" translate="no">{chat_link}</span></li>
<li>When it's done, come back here and click <b>Check my installation</b>.</li></ol>""",
}


# "Where to click" (decisión 106): los botones que hay que tocar, en orden, con el nombre que
# muestra cada plataforma.
CLICKS = {
    "shopify": ["Online Store", "Themes", "Customize", "Add section", "Custom Liquid", "Save"],
    "tiendanube": ["Tienda online", "Menús", "+ Agregar link", "URL", "Guardar"],
    "wordpress": ["Appearance", "Editor", "Patterns", "Footer", "Custom HTML", "Save"],
    "wix": ["Settings", "Custom Code", "+ Add Custom Code", "Body - end", "Apply"],
    "squarespace": ["Settings", "Advanced", "Code Injection", "Footer", "Save"],
    "other": ["Copy your code", "Footer of every page", "Publish"],
}


def clicks(key: str) -> str:
    items = "".join(
        f'<li><span class="n">{n}</span>{label}</li>'
        for n, label in enumerate(CLICKS.get(key, CLICKS["other"]), 1)
    )
    return f'<p class="small"><b>Where to click</b></p><ol class="clicks">{items}</ol>'


GUIDES_ES = {
    "shopify": """<ol class="guide">
<li>En el admin de Shopify, tocá <b>Online Store</b> y después <b>Themes</b>.</li>
<li>Al lado de tu tema actual, tocá <b>Customize</b>.</li>
<li>A la izquierda, bajá hasta <b>Footer</b> y tocá <b>Add section</b>. Elegí
<b>Custom Liquid</b>.</li>
<li>Pegá tu código en el cuadro y tocá <b>Save</b> (arriba a la derecha).</li>
<li>Volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>
<p class="help">Si después de eso no encontramos el chat, algunos temas lo necesitan en otro
lugar: usá <b>Mandarle estas instrucciones a mi programador</b> o hablá con nuestro equipo y lo
hacemos con vos.</p>
<p class="help">Si algún día cambiás de tema, pegá el código de nuevo en el nuevo.</p>""",
    "tiendanube": """<p>Tiendanube no tiene, en todos los planes, un lugar para pegar el código del
chat en todas las páginas. Lo más simple anda en todos los planes y no lleva código: un botón
<b>Chateá con nosotros</b> en tu menú.</p><ol class="guide">
<li>En el administrador de Tiendanube, entrá a <b>Tienda online</b> y después a <b>Menús</b>.</li>
<li>En <b>Menú principal</b>, tocá <b>+ Agregar link</b>.</li>
<li>En <b>Nombre</b>, escribí <i>Chateá con nosotros</i>.</li>
<li>En <b>Apunta a</b>, elegí <b>URL</b> y pegá este link: <span class="mono"
 translate="no">{chat_link}</span></li>
<li>Tocá <b>Guardar</b>, volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>
<p class="help">¿Preferís la burbuja del chat en todas las páginas? Hace falta un cambio chico en
el diseño de tu tienda: usá <b>Mandarle estas instrucciones a mi programador</b> o hablá con
nuestro equipo.</p>""",
    "wordpress": """<ol class="guide">
<li>En el admin de WordPress, entrá a <b>Appearance</b> (Apariencia) y después a
<b>Editor</b>.</li>
<li>Tocá <b>Patterns</b> (Patrones) y abrí <b>Footer</b> (Pie de página).</li>
<li>Tocá el botón <b>+</b>, buscá <b>Custom HTML</b> (HTML personalizado) y agregalo.</li>
<li>Pegá tu código y tocá <b>Save</b> (Guardar).</li>
<li>Volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>
<p class="help">¿No ves <b>Editor</b> en Apariencia? Tu tema es de los de antes: entrá a
<b>Appearance</b> → <b>Widgets</b>, agregá un bloque <b>Custom HTML</b> en el pie, pegá el código
y tocá <b>Update</b>.</p>""",
    "wix": """<ol class="guide">
<li>En el panel de Wix, tocá <b>Settings</b> (Configuración).</li>
<li>Bajá hasta <b>Advanced</b> y tocá <b>Custom Code</b>.</li>
<li>Tocá <b>+ Add Custom Code</b> y pegá tu código.</li>
<li>En <b>Add Code to Pages</b>, elegí <b>All pages</b>. En <b>Place Code in</b>, elegí
<b>Body - end</b>. Tocá <b>Apply</b>.</li>
<li>Volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>
<p class="help">Wix lo permite solo en sitios con un plan pago y dominio propio.</p>""",
    "squarespace": """<ol class="guide">
<li>En Squarespace, abrí <b>Settings</b> → <b>Advanced</b> → <b>Code Injection</b>.</li>
<li>Pegá tu código en el cuadro <b>Footer</b> y tocá <b>Save</b>.</li>
<li>Volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>
<p class="help">Squarespace lo permite desde el plan Core.</p>""",
    "other": """<ol class="guide">
<li>Tu código va al final de cada página de tu web, normalmente en un pie de página compartido.
</li>
<li>Si otra persona maneja tu web, tocá <b>Mandarle estas instrucciones a mi programador</b>: le
mandamos por email exactamente qué hacer.</li>
<li>¿No tenés constructor de webs ni programador? Compartí la página de tu chat, por ejemplo en
tus redes: <span class="mono" translate="no">{chat_link}</span></li>
<li>Cuando esté listo, volvé acá y tocá <b>Comprobar mi instalación</b>.</li></ol>""",
}
CLICKS_ES = {"other": ["Copiá tu código", "Pie de todas las páginas", "Publicar"]}


def guide(key: str, chat_link: str = "", language: str = "") -> str:
    """La guía en el idioma del panel (o el pedido: el email al programador va en inglés)."""
    from app.panel import english

    spanish = language == "es" or (not language and not english.english())
    text = (GUIDES_ES if spanish else GUIDES).get(key) or GUIDES["other"]
    strip = clicks(key)
    if spanish and key in CLICKS_ES:
        items = "".join(
            f'<li><span class="n">{n}</span>{label}</li>'
            for n, label in enumerate(CLICKS_ES[key], 1)
        )
        strip = f'<p class="small"><b>Dónde hacer clic</b></p><ol class="clicks">{items}</ol>'
    elif spanish:
        strip = strip.replace("<b>Where to click</b>", "<b>Dónde hacer clic</b>")
    return f'<div translate="no">{strip}{text.replace("{chat_link}", chat_link)}</div>'


def try_questions(state: Any) -> list[str]:
    """Tres preguntas para probar: un producto que encontramos (si hay), envíos y devoluciones."""
    asks = []
    if state.imported and state.imported.products:
        asks.append("What do you recommend? What does it cost?")
    asks += ["How long does shipping take?", "Can I return something I bought?"]
    return asks
