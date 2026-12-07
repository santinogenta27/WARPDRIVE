"""Los textos visibles de la prueba gratis, en inglés (el original) y en castellano (decisión 112).

Todo lo que se ve en sus páginas sale de acá: títulos, botones, errores, avisos, el aria-label
del selector de idioma y el "demo ocupada" del chat. Los dos diccionarios tienen las mismas
claves y los mismos {campos} (lo comprueba `test_prueba_idioma`). Sin dependencias: lo importan
las páginas, el servicio y el agente de la prueba.
"""

import json

LANGUAGES = ("en", "es")

T: dict[str, dict[str, str]] = {
    "en": {
        # -- marca y selector --------------------------------------------------------------------
        "brand": "Enterprise Data AI",
        "home_url": "https://www.enterprisedataai.com",
        "home_label": "Enterprise Data AI home",
        "lang_label": "Language",
        "lang_en": "English",
        "lang_es": "Spanish",
        "demo_tag": "demo",
        "seconds": "{n} s",
        "date": "{month} {day}",
        "trap": "Website",
        "months": json.dumps(
            [
                "January",
                "February",
                "March",
                "April",
                "May",
                "June",
                "July",
                "August",
                "September",
                "October",
                "November",
                "December",
            ]
        ),  # fmt: skip
        # -- formulario --------------------------------------------------------------------------
        "title": "Try it with your store",
        "trial_tag": "Free trial",
        "lead": (
            "Enter your store's address and your email. In a few minutes you get the same "
            "assistant we sell, with your policies and your products. It doesn't touch your real "
            "store."
        ),
        "site": "Your store's address",
        "placeholder": "yourstore.com",
        "email": "Your email",
        "start": "Set up my trial",
        "fine": "One trial per store and per email. It deletes itself after 7 days.",
        "get_title": "What you'll get",
        "get_1": ("The agent reads your public pages: shipping, returns, FAQ and products."),
        "get_2": ("You try it with sample orders: tracking, offers and a refund that you approve."),
        "get_3": "It doesn't touch your real store and deletes itself after 7 days.",
        "preview_label": "Example conversation",
        "preview_store": "Your store",
        "preview_online": "Assistant · online",
        "preview_q": "Do you have this in M?",
        "preview_a": (
            "Yes! The Linen Shirt in size M is $49 and we have 3 left in stock. Here's your link "
            "to buy it:"
        ),
        "preview_link": "Buy Linen Shirt · M · $49",
        "preview_note": "An example. Your trial answers with your own products and policies.",
        "err_site": "The store address isn't valid. Write it like yourstore.com.",
        "err_not_found": (
            "We couldn't find the site {domain}. Check that it's spelled right, like yourstore.com."
        ),
        "err_email": "The email isn't valid.",
        "err_taken": "There's already a trial with that email or store. Write to us to continue.",
        "err_ip": "Several trials were requested from your connection today. Try again tomorrow.",
        "err_code": "The code isn't right.",
        "err_code_expired": "The code expired or was tried too many times. Request a new trial.",
        # -- código ------------------------------------------------------------------------------
        "code_title": "Check your email",
        "code_lead": "We sent a 6-digit code to {email}. Enter it to continue.",
        "code": "Code",
        "confirm": "Confirm",
        # -- armado ------------------------------------------------------------------------------
        "building": "We're setting up your trial",
        "step_crawl": "Reading your site",
        "step_index": "Reading products",
        "step_agent": "Setting up the agent",
        "step_done": "Ready",
        "read_of": "Read {read} of {total} pages",
        "read_done": "Read {n} pages",
        "reading": "Reading {page}",
        "elapsed": "Elapsed",
        "found_products": "Products we found",
        "found_policies": "Policies we found",
        "calm": (
            "This can take a few minutes. You can keep this tab open; we'll also email you when "
            "it's ready."
        ),
        "stale": "This is taking longer than usual. You can try again: nothing gets duplicated.",
        "retry": "Try again",
        "build_note": (
            "Building your trial on our shared demo setup. Your real agent is set up once and is "
            "always ready."
        ),
        # -- falla -------------------------------------------------------------------------------
        "failed": "We couldn't set up your trial",
        "policy_shipping": "Shipping",
        "policy_returns": "Returns",
        "policy_warranty": "Warranty",
        "policy_payments": "Payments",
        "policy_faq": "FAQ",
        "policy_privacy": "Privacy",
        "policy_terms": "Terms",
        "policy_contact": "Contact",
        "error_unreachable": (
            "We couldn't open {domain}. Check that the address is right and that the site is "
            "public, then try again."
        ),
        "error_not_found": (
            "We couldn't find {domain}. Check that the address is spelled right and try again."
        ),
        "error_slow": (
            "{domain} took too long to respond. It may be busy right now: try again in a minute."
        ),
        "error_blocked": (
            "{domain} blocks automated visits, so we couldn't read its pages. You can continue "
            "with a sample trial (sample products and policies with your store's name) or talk "
            "to our team on WhatsApp and we'll set it up with you."
        ),
        "error_js_only": (
            "{domain} builds its pages with JavaScript and doesn't publish a sitemap or product "
            "data we can read without a browser. You can continue with a sample trial or talk to "
            "our team on WhatsApp."
        ),
        "error_password": (
            "{domain} is password protected, so we can't see the store yet. You can continue with "
            "a sample trial, or try again once the store is public."
        ),
        "error_empty": (
            "We opened {domain} but found no text to read. You can continue with a sample trial "
            "or talk to our team on WhatsApp."
        ),
        "error_unsafe": "The address {domain} isn't a public site.",
        "error_internal": (
            "Something went wrong on our side while setting up your trial. Try again; if it "
            "happens again, we'll help you."
        ),
        "sample": "Continue with a sample trial",
        # -- prueba lista ------------------------------------------------------------------------
        "ready_lead": (
            "This is the same assistant we sell, with your site's policies and a sample store "
            "with your products. Next to the conversation you see what it does behind the "
            "scenes. None of this touches your real store."
        ),
        "services_lead": (
            "This is the same assistant we sell, with your site's pages and services. Next to the "
            "conversation you see what it does behind the scenes. None of this touches your real "
            "site."
        ),
        "orders": "Sample orders",
        "orders_note": (
            "These are made-up orders with your products, to try it out. To see them, the "
            "assistant asks you to verify: use your email ({email}) and you'll get a code."
        ),
        "orders_no_email": (
            "Sample orders made with your products. To see one, the assistant asks you to verify "
            "with a code sent by email: write to us and we'll turn it on for your email."
        ),
        "tries": "Try these messages",
        "approvals": "Approvals",
        "approvals_note": (
            "Refunds don't run until a person approves them. In your pilot your team does it from "
            "the dashboard; here, you do."
        ),
        "none": "Nothing is waiting for approval.",
        "approve": "Approve",
        "reject": "Reject",
        "pilot": "Start my pilot",
        "talk": "Talk to our team on WhatsApp",
        "talk_note": "A person from our team will reply.",
        "products": "Your products",
        "generic": "We couldn't read your site: this trial uses sample products and policies.",
        "coverage_read": (
            "What the assistant read from your site: {products} products{unpriced} and {policies}."
        ),
        "coverage_unpriced": " ({n} without a price)",
        "coverage_policies": "these policies: {names}",
        "coverage_no_policies": "no shipping or returns policy",
        "coverage_thin": (
            "That's little information, so the assistant will say what it doesn't know instead "
            "of making it up. With more products and your policies it answers more."
        ),
        "speed": (
            "Heads up: this free trial runs on a shared demo model, so replies can take a few "
            "extra seconds. In your pilot, the agent runs on dedicated, faster models and replies "
            "in seconds."
        ),
        "typing": "Typing…",
        "still": "Still working on it — the trial runs on a shared demo model.",
        "busy": (
            "Our demo is very busy right now. Please try again in a few minutes; your message is "
            "saved."
        ),
        "looking": (
            "I'm still loading {name}'s catalog, so I may not have that product yet. I'm still "
            "looking for it: could you tell me a bit more, like the brand, model or size?"
        ),
        "summary": "Your trial so far",
        "summary_lead": "What the agent did in this trial, with your messages.",
        "summary_resolved": "Questions the agent resolved: {n}",
        "summary_escalated": "Questions it handed to a person: {n}",
        "summary_verified": "Orders verified: {n}",
        "summary_denied": "Offers denied by policy: {n}",
        "summary_refunds": "Refunds waiting for approval: {n}",
        "summary_next": "Want it with your real store? In the pilot we connect your system.",
        "left": "Trial messages: {left} of {total}",
        "statuses": json.dumps(
            {
                "shipped": "On its way",
                "delivered": "Delivered",
                "paid": "Not shipped yet",
                "cancelled": "Cancelled",
            }
        ),
        "delay": "Delay",
        "tracking": "Tracking",
        # -- otros estados -----------------------------------------------------------------------
        "converted": "This trial is already your pilot",
        "converted_lead": "Log in to the dashboard with the email and password you chose.",
        "login": "Go to the dashboard",
        "expired": "This trial expired. Write to us if you want to continue.",
        "not_found_title": "This trial doesn't exist",
        "not_found_lead": "Check the link or request a new trial.",
        "gone_title": "This trial is no longer available",
        "gone_lead": (
            "The link expired or was turned off. Write to us and we'll set up a new one for you."
        ),
        "gone_action": "Talk to us on WhatsApp",
    },
    "es": {
        # -- marca y selector --------------------------------------------------------------------
        "brand": "Enterprise Data AI",
        "home_url": "https://www.enterprisedataai.com/es/",
        "home_label": "Inicio de Enterprise Data AI",
        "lang_label": "Idioma",
        "lang_en": "Inglés",
        "lang_es": "Español",
        "demo_tag": "demo",
        "seconds": "{n} s",
        "date": "{day} de {month}",
        "trap": "Sitio web",
        "months": json.dumps(
            [
                "enero",
                "febrero",
                "marzo",
                "abril",
                "mayo",
                "junio",
                "julio",
                "agosto",
                "septiembre",
                "octubre",
                "noviembre",
                "diciembre",
            ]
        ),  # fmt: skip
        # -- formulario --------------------------------------------------------------------------
        "title": "Probalo con tu tienda",
        "trial_tag": "Prueba gratis",
        "lead": (
            "Escribí la dirección de tu tienda y tu email. En unos minutos tenés el mismo "
            "asistente que vendemos, con tus políticas y tus productos. No toca tu tienda real."
        ),
        "site": "Dirección de tu tienda",
        "placeholder": "tutienda.com",
        "email": "Tu email",
        "start": "Armar mi prueba",
        "fine": "Una prueba por tienda y por email. Se borra sola a los 7 días.",
        "get_title": "Qué vas a obtener",
        "get_1": (
            "El agente lee tus páginas públicas: envíos, devoluciones, preguntas frecuentes y "
            "productos."
        ),
        "get_2": (
            "Lo probás con pedidos de ejemplo: seguimiento, ofertas y un reembolso que aprobás vos."
        ),
        "get_3": "No toca tu tienda real y se borra solo a los 7 días.",
        "preview_label": "Conversación de ejemplo",
        "preview_store": "Tu tienda",
        "preview_online": "Asistente · en línea",
        "preview_q": "¿La tienen en talle M?",
        "preview_a": (
            "¡Sí! La Camisa de lino en talle M sale $49 y nos quedan 3. Acá tenés el link para "
            "comprarla:"
        ),
        "preview_link": "Comprar Camisa de lino · M · $49",
        "preview_note": "Es un ejemplo. Tu prueba responde con tus productos y tus políticas.",
        "err_site": "La dirección de la tienda no es válida. Escribila como tutienda.com.",
        "err_not_found": (
            "No encontramos el sitio {domain}. Revisá que esté bien escrito, por ejemplo "
            "tutienda.com."
        ),
        "err_email": "El email no es válido.",
        "err_taken": (
            "Ya hay una prueba con ese email o con esa tienda. Si querés seguir, escribinos."
        ),
        "err_ip": "Ya se pidieron varias pruebas desde tu conexión hoy. Probá de nuevo mañana.",
        "err_code": "El código no es correcto.",
        "err_code_expired": "El código venció o se usó demasiadas veces. Pedí una prueba nueva.",
        # -- código ------------------------------------------------------------------------------
        "code_title": "Revisá tu email",
        "code_lead": "Te mandamos un código de 6 dígitos a {email}. Escribilo para seguir.",
        "code": "Código",
        "confirm": "Confirmar",
        # -- armado ------------------------------------------------------------------------------
        "building": "Estamos armando tu prueba",
        "step_crawl": "Leyendo tu sitio",
        "step_index": "Leyendo productos",
        "step_agent": "Configurando el agente",
        "step_done": "Listo",
        "read_of": "Leímos {read} de {total} páginas",
        "read_done": "Leímos {n} páginas",
        "reading": "Leyendo {page}",
        "elapsed": "Tiempo",
        "found_products": "Productos que encontramos",
        "found_policies": "Políticas que encontramos",
        "calm": (
            "Puede tardar unos minutos. Podés dejar esta pestaña abierta; también te avisamos por "
            "email cuando esté listo."
        ),
        "stale": "Está tardando más de lo normal. Podés reintentar: no se duplica nada.",
        "retry": "Reintentar",
        "build_note": (
            "Armamos tu prueba en nuestro entorno de demo compartido. Tu agente real se configura "
            "una sola vez y está siempre listo."
        ),
        # -- falla -------------------------------------------------------------------------------
        "failed": "No pudimos armar tu prueba",
        "policy_shipping": "Envíos",
        "policy_returns": "Devoluciones",
        "policy_warranty": "Garantía",
        "policy_payments": "Pagos",
        "policy_faq": "Preguntas frecuentes",
        "policy_privacy": "Privacidad",
        "policy_terms": "Términos",
        "policy_contact": "Contacto",
        "error_unreachable": (
            "No pudimos abrir {domain}. Revisá que la dirección esté bien y que el sitio sea "
            "público, y probá de nuevo."
        ),
        "error_not_found": (
            "No encontramos {domain}. Revisá que la dirección esté bien escrita y probá de nuevo."
        ),
        "error_slow": (
            "{domain} tardó demasiado en responder. Puede estar con mucho tráfico: probá de nuevo "
            "en un minuto."
        ),
        "error_blocked": (
            "{domain} bloquea las visitas automáticas, así que no pudimos leer sus páginas. Podés "
            "seguir con una prueba de ejemplo (productos y políticas de ejemplo con el nombre de "
            "tu tienda) o hablar con nuestro equipo por WhatsApp y la armamos con vos."
        ),
        "error_js_only": (
            "{domain} arma sus páginas con JavaScript y no publica un sitemap ni datos de "
            "productos que podamos leer sin un navegador. Podés seguir con una prueba de ejemplo "
            "o hablar con nuestro equipo por WhatsApp."
        ),
        "error_password": (
            "{domain} tiene contraseña, así que todavía no podemos ver la tienda. Podés seguir con "
            "una prueba de ejemplo o probar de nuevo cuando la tienda sea pública."
        ),
        "error_empty": (
            "Abrimos {domain} pero no encontramos texto para leer. Podés seguir con una prueba de "
            "ejemplo o hablar con nuestro equipo por WhatsApp."
        ),
        "error_unsafe": "La dirección {domain} no es un sitio público.",
        "error_internal": (
            "Algo falló de nuestro lado mientras armábamos tu prueba. Probá de nuevo; si vuelve a "
            "pasar, te ayudamos."
        ),
        "sample": "Seguir con una prueba de ejemplo",
        # -- prueba lista ------------------------------------------------------------------------
        "ready_lead": (
            "Este es el mismo asistente que vendemos, con las políticas de tu sitio y una tienda "
            "de ejemplo con tus productos. Junto a la conversación ves qué hace por "
            "dentro. Nada de esto toca tu tienda real."
        ),
        "services_lead": (
            "Este es el mismo asistente que vendemos, con las páginas y los servicios de tu sitio. "
            "Junto a la conversación ves qué hace por dentro. Nada de esto toca tu sitio real."
        ),
        "orders": "Pedidos de ejemplo",
        "orders_note": (
            "Son pedidos inventados con tus productos, para probar. Para verlos, el asistente "
            "te pide verificarte: usá tu email ({email}), te llega un código."
        ),
        "orders_no_email": (
            "Son pedidos inventados con tus productos. Para ver uno, el asistente pide verificarte "
            "con un código por email: escribinos y lo activamos con tu email."
        ),
        "tries": "Probá estos mensajes",
        "approvals": "Aprobaciones",
        "approvals_note": (
            "Los reembolsos no se ejecutan hasta que una persona los aprueba. En tu piloto lo hace "
            "tu equipo desde el panel; acá lo hacés vos."
        ),
        "none": "No hay nada esperando aprobación.",
        "approve": "Aprobar",
        "reject": "Rechazar",
        "pilot": "Empezar mi piloto",
        "talk": "Hablá con nuestro equipo por WhatsApp",
        "talk_note": "Te atiende una persona del equipo.",
        "products": "Tus productos",
        "generic": "No pudimos leer tu sitio: esta prueba usa productos y políticas de ejemplo.",
        "coverage_read": (
            "Lo que el asistente leyó de tu sitio: {products} productos{unpriced} y {policies}."
        ),
        "coverage_unpriced": " ({n} sin precio)",
        "coverage_policies": "estas políticas: {names}",
        "coverage_no_policies": "ninguna política de envíos ni devoluciones",
        "coverage_thin": (
            "Es poca información, así que el asistente va a decir lo que no sabe en vez de "
            "inventarlo. Con más productos y tus políticas responde más."
        ),
        "speed": (
            "Atención: esta prueba gratis usa un modelo de demo compartido, así que las respuestas "
            "pueden tardar unos segundos más. En tu piloto, el agente usa modelos dedicados y más "
            "rápidos, y responde en segundos."
        ),
        "typing": "Escribiendo…",
        "still": "Todavía estoy en eso: la prueba usa un modelo de demo compartido.",
        "busy": (
            "Nuestra demo tiene mucha demanda en este momento. Probá de nuevo en unos minutos; tu "
            "mensaje quedó guardado."
        ),
        "looking": (
            "Todavía estoy cargando el catálogo de {name}, así que puede que ese producto no me "
            "aparezca aún. Lo sigo buscando: ¿me das más detalles, como la marca, el modelo o el "
            "tamaño?"
        ),
        "summary": "Tu prueba hasta ahora",
        "summary_lead": "Lo que hizo el agente en esta prueba, con tus mensajes.",
        "summary_resolved": "Consultas que resolvió el agente: {n}",
        "summary_escalated": "Consultas que derivó a una persona: {n}",
        "summary_verified": "Pedidos verificados: {n}",
        "summary_denied": "Ofertas negadas por la política: {n}",
        "summary_refunds": "Reembolsos esperando aprobación: {n}",
        "summary_next": "¿Lo querés con tu tienda real? En el piloto conectamos tu sistema.",
        "left": "Mensajes de la prueba: {left} de {total}",
        "statuses": json.dumps(
            {
                "shipped": "En camino",
                "delivered": "Entregado",
                "paid": "Sin despachar",
                "cancelled": "Cancelado",
            }
        ),
        "delay": "Demora",
        "tracking": "Seguimiento",
        # -- otros estados -----------------------------------------------------------------------
        "converted": "Esta prueba ya es tu piloto",
        "converted_lead": "Entrá al panel con el email y la clave que elegiste.",
        "login": "Ir al panel",
        "expired": "Esta prueba venció. Si querés seguir, escribinos.",
        "not_found_title": "La prueba no existe",
        "not_found_lead": "Revisá el enlace o pedí una prueba nueva.",
        "gone_title": "Esta prueba ya no está disponible",
        "gone_lead": "El link venció o se desactivó. Escribinos y te armamos una nueva.",
        "gone_action": "Hablanos por WhatsApp",
    },
}


def pick(value: object, default: str = "en") -> str:
    """El idioma pedido si es uno de los dos; si no, `default`."""
    return str(value) if value in LANGUAGES else default
