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
profiles: <span class="mono" translate="no">{chat_link}</span></li></ol>""",
}


def guide(key: str, chat_link: str = "") -> str:
    text = GUIDES.get(key, GUIDES["other"])
    return f'<div translate="no">{text.replace("{chat_link}", chat_link)}</div>'


def try_questions(state: Any) -> list[str]:
    """Tres preguntas para probar: un producto que encontramos (si hay), envíos y devoluciones."""
    asks = []
    if state.imported and state.imported.products:
        asks.append("What do you recommend? What does it cost?")
    asks += ["How long does shipping take?", "Can I return something I bought?"]
    return asks
