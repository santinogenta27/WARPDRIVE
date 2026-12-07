"""El panel en español (decisión 085).

Desde el Hito 13 el panel sale en inglés por defecto y cada usuario elige su idioma. Las
pantallas nuevas se escriben en inglés y este catálogo las pasa al español; las de antes siguen
escritas en español y `english.py` las pasa al inglés. Funciona igual que `english.py`: cada nodo
de texto (y `placeholder`, `aria-label`, `title`) se busca entero, con los espacios normalizados,
y lo que no está queda igual.
"""

import re
from collections.abc import Callable

_MONTHS_EN = (
    "January", "February", "March", "April", "May", "June", "July", "August", "September",
    "October", "November", "December",
)  # fmt: skip
_MONTHS_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio", "julio", "agosto", "septiembre",
    "octubre", "noviembre", "diciembre",
)  # fmt: skip


PHRASES: dict[str, str] = {
    # layout
    "Skip to content": "Ir al contenido",
    "Open menu": "Abrir el menú",
    "Main": "Principal",
    "Sections": "Secciones",
    "Section": "Sección",
    "Company": "Empresa",
    "Operator": "Operador",
    "Sign out": "Salir",
    "Dark theme": "Tema oscuro",
    "Light theme": "Tema claro",
    # secciones
    "Home": "Inicio",
    "Inbox": "Bandeja",
    "Customers": "Clientes",
    "Agent": "Agente",
    "Knowledge": "Conocimiento",
    "Deploy": "Publicar",
    "Test & Improve": "Probar y mejorar",
    "Insights": "Métricas",
    "Settings": "Ajustes",
    # pestañas
    "Conversations": "Conversaciones",
    "Approvals": "Aprobaciones",
    "Drafts": "Borradores",
    "Rules": "Reglas",
    "Actions": "Acciones",
    "Topics": "Temas",
    "Brand & voice": "Marca y voz",
    "How your chat looks": "Cómo se ve tu chat",
    "How your agent writes": "Cómo escribe tu agente",
    "Sales": "Ventas",
    "Language": "Idioma",
    "Readiness": "Preparación",
    "Playground": "Probar el chat",
    "Simulations": "Simulaciones",
    "To improve": "Para mejorar",
    "Overview": "Resumen",
    "Results": "Resultados",
    "Team": "Equipo",
    "Usage & model": "Uso y modelo",
    "Usage": "Gasto",
    "Your data": "Tus datos",
    # Usage & model y Usage (decisión 102)
    "AI model": "Modelo de IA",
    "Spending cap": "Tope de gasto",
    "This month": "Este mes",
    "See usage": "Ver el gasto",
    "Platform model": "Modelo de la plataforma",
    "Use your own key": "Usar tu propia key",
    "Provider": "Proveedor",
    "Model": "Modelo",
    "API key": "API key",
    "Paste your key": "Pegá tu key",
    "Test key": "Probar key",
    "Save key": "Guardar key",
    "Change model": "Cambiar de modelo",
    "Replace the key": "Reemplazar la key",
    "Save cap": "Guardar tope",
    "No cap": "Sin tope",
    "Set one in Usage & model": "Fijalo en Uso y modelo",
    "Monthly spending cap (USD)": "Tope de gasto mensual (USD)",
    "Included in your plan": "Incluido en tu plan",
    "Over 80% of the cap": "Más del 80 % del tope",
    "We test the key with a tiny request and save it encrypted. It's never shown again.": (
        "Probamos la key con un pedido mínimo y la guardamos cifrada. No se vuelve a mostrar."
    ),
    "Removing the key switches your agent back to the platform model, with its limits.": (
        "Si quitás la key, tu agente vuelve al modelo de la plataforma, con sus límites."
    ),
    "Search over your documents keeps working as it does today, with the platform's search, so "
    "nothing needs to be processed again.": (
        "La búsqueda en tus documentos sigue funcionando como hoy, con la de la plataforma, así "
        "que no hace falta volver a procesar nada."
    ),
    "Your agent uses our model, included in your plan.": (
        "Tu agente usa nuestro modelo, incluido en tu plan."
    ),
    "Add your own key to use your provider account, with no platform limits.": (
        "Cargá tu propia key para usar tu cuenta del proveedor, sin los límites de la plataforma."
    ),
    "At 80% we send a warning. At 100%, your agent hands every message to your team until next "
    "month or until you raise the cap.": (
        "Al 80 % te avisamos. Al 100 %, tu agente pasa cada mensaje a tu equipo hasta el mes "
        "siguiente o hasta que subas el tope."
    ),
    "With your own key there's no cap unless you set one.": (
        "Con tu propia key no hay tope, salvo que fijes uno."
    ),
    "With the platform model, the platform limit applies even if you set a higher cap.": (
        "Con el modelo de la plataforma, rige su límite aunque fijes un tope más alto."
    ),
    "These amounts are an estimate, calculated from each model's published price.": (
        "Estos montos son una estimación, calculada con el precio publicado de cada modelo."
    ),
    "The exact amount is on your provider's invoice.": (
        "El monto exacto está en la factura de tu proveedor."
    ),
    "No monthly cap": "Sin tope mensual",
    "Saved key": "Key guardada",
    "Previous month": "Mes anterior",
    "Next month": "Mes siguiente",
    "Share of the monthly cap used": "Parte del tope mensual usada",
    "This model has no price in our table": "Este modelo no tiene precio en nuestra tabla",
    "(document search)": "(búsqueda en documentos)",
    "Day": "Día",
    "Calls": "Llamadas",
    "Case": "Caso",
    "Tokens": "Tokens",
    "Testing…": "Probando…",
    "Recommended. The best answers for customer conversations.": (
        "Recomendado. Las mejores respuestas para conversar con tus clientes."
    ),
    "Fastest and about 20 times cheaper. Good for simple questions.": (
        "El más rápido y unas 20 veces más barato. Bueno para preguntas simples."
    ),
    "Recommended. Good answers at a low cost.": "Recomendado. Buenas respuestas a bajo costo.",
    "Newer and stronger, about 3 times the cost.": "Más nuevo y mejor, a unas 3 veces el costo.",
    "Recommended. Google's most capable Flash model.": (
        "Recomendado. El modelo Flash más capaz de Google."
    ),
    "Fastest and cheapest. Good for simple questions.": (
        "El más rápido y barato. Bueno para preguntas simples."
    ),
    "Recommended. An open model with very fast replies.": (
        "Recomendado. Un modelo abierto que responde muy rápido."
    ),
    "Smaller and cheaper.": "Más chico y más barato.",
    "Cap saved.": "Tope guardado.",
    "Cap removed.": "Tope quitado.",
    "Key removed. Your agent uses the platform model again, with its limits.": (
        "Key quitada. Tu agente vuelve a usar el modelo de la plataforma, con sus límites."
    ),
    "Spent this month": "Gasto del mes",
    "Projected for the month": "Proyección del mes",
    "Monthly cap": "Tope mensual",
    "Average per conversation": "Promedio por conversación",
    "Average per resolved case": "Promedio por caso resuelto",
    "Input tokens": "Tokens de entrada",
    "Output tokens": "Tokens de salida",
    "Spend per day": "Gasto por día",
    "By model": "Por modelo",
    "Billed to": "A cargo de",
    "Most expensive conversations": "Conversaciones más caras",
    "Export CSV": "Exportar CSV",
    "Show as a table": "Ver como tabla",
    "price unknown": "precio desconocido",
    "No spending yet this month": "Todavía no hay gasto este mes",
    "No model calls this month.": "No hubo llamadas al modelo este mes.",
    "No conversations this month.": "No hubo conversaciones este mes.",
    "You passed 80% of your monthly cap.": "Pasaste el 80 % de tu tope mensual.",
    "What your agent spent this month, estimated from the tokens each call used and the "
    "published price of each model.": (
        "Lo que gastó tu agente este mes, estimado con los tokens de cada llamada y el precio "
        "publicado de cada modelo."
    ),
    # operador
    "Companies": "Empresas",
    "Trials": "Pruebas",
    "Billing": "Facturación",
    "Behind the scenes": "Detrás de escena",
    # login
    "Sign in": "Ingresar",
    "Password": "Clave",
    "Manage your AI agent, conversations and results.": (
        "Administrá tu agente de IA, sus conversaciones y sus resultados."
    ),
    "New here?": "¿Primera vez?",
    "Create your account": "Creá tu cuenta",
    # home
    "What your agent is doing and what needs you.": (
        "Qué está haciendo tu agente y qué te necesita."
    ),
    "Get started": "Primeros pasos",
    "Your agent goes live when these steps are done.": (
        "Tu agente sale en vivo cuando completes estos pasos."
    ),
    "Setup progress": "Avance de la configuración",
    "Done": "Hecho",
    "Start": "Empezar",
    "Needs your attention": "Te necesita",
    "Open Inbox": "Abrir la bandeja",
    "Approval": "Aprobación",
    "View conversation": "Ver conversación",
    "Reject": "Rechazar",
    "Approve": "Aprobar",
    "Handed off": "Derivado",
    "A customer is waiting for your team": "Un cliente espera a tu equipo",
    "Reply": "Responder",
    "Draft": "Borrador",
    "Draft to review": "Borrador por revisar",
    "Review": "Revisar",
    "You're all caught up": "Estás al día",
    "Nothing needs you right now. Approvals, hand-offs and drafts show up here.": (
        "Nada te necesita ahora. Acá aparecen las aprobaciones, derivaciones y borradores."
    ),
    "Last 7 days": "Últimos 7 días",
    "See all insights": "Ver todas las métricas",
    "Resolved by your agent": "Resueltas por tu agente",
    "Attributed sales": "Ventas atribuidas",
    "AI cost": "Costo de IA",
    "Agent status": "Estado del agente",
    "Live": "En vivo",
    "Paused": "En pausa",
    "Setting up": "Configurándose",
    "Your agent is answering your customers.": "Tu agente está atendiendo a tus clientes.",
    "Your agent isn't answering. Customers are told a person will reply.": (
        "Tu agente no está atendiendo. A los clientes se les dice que responde una persona."
    ),
    "Finish the steps above to go live.": "Completá los pasos para salir en vivo.",
    "Pause agent": "Pausar el agente",
    "Resume": "Reanudar",
    "Website chat": "Chat del sitio",
    "Store": "Tienda",
    "Installed": "Instalado",
    "Not installed": "Sin instalar",
    "Connected": "Conectado",
    "Not active": "Inactivo",
    "Not connected": "Sin conectar",
    "Demo store": "Tienda de demo",
    "Test mode": "Modo de prueba",
    "Manage channels": "Administrar canales",
    # inbox
    "No drafts waiting": "No hay borradores esperando",
    "With review before sending on, every answer from your agent waits here until someone on "
    "your team sends, edits or rejects it.": (
        "Con la revisión antes de enviar activada, cada respuesta de tu agente espera acá hasta "
        "que alguien de tu equipo la envía, la edita o la rechaza."
    ),
    "Review settings": "Ver la configuración",
    "Answers your agent wrote that wait for a person before they reach the customer.": (
        "Respuestas de tu agente que esperan a una persona antes de llegar al cliente."
    ),
    # test & improve
    "Chat with your agent as a customer would. Next to the chat you see each step it takes: what "
    "it understood, what it looked up and why it answered that way.": (
        "Chateá con tu agente como lo haría un cliente. Al lado del chat ves cada paso: qué "
        "entendió, qué consultó y por qué respondió así."
    ),
    "Open in a new tab": "Abrir en otra pestaña",
    "Simulated customers talk to your agent before real ones do, and a reviewer checks every "
    "conversation.": (
        "Clientes simulados conversan con tu agente antes que los reales, y un revisor controla "
        "cada conversación."
    ),
    # agent
    "When your agent answers, when it hands off to your team, and how much it can do on its own.": (
        "Cuándo atiende tu agente, cuándo deriva a tu equipo y cuánto puede hacer por su cuenta."
    ),
    "Business hours and hand-offs": "Horario y derivaciones",
    "Review before sending": "Revisar antes de enviar",
    "Answer check": "Control de respuestas",
    "What your agent can do in your store, like looking up an order or starting a refund. "
    "Nothing runs until you approve it.": (
        "Lo que tu agente puede hacer en tu tienda, como consultar un pedido o iniciar un "
        "reembolso. Nada se ejecuta hasta que lo aprobás."
    ),
    "The kinds of questions your customers ask, learned from your history. Turn on the ones "
    "your agent should handle.": (
        "Los tipos de consulta de tus clientes, aprendidos de tu historial. Activá los que tiene "
        "que atender tu agente."
    ),
    "How your agent sounds: its tone, the words it uses and how it signs off.": (
        "Cómo suena tu agente: su tono, las palabras que usa y cómo firma."
    ),
    "Products your agent can suggest after it solves the customer's question.": (
        "Productos que tu agente puede sugerir después de resolver la consulta del cliente."
    ),
    "The language your agent uses with your customers. Your own dashboard language is in the "
    "menu.": (
        "El idioma que usa tu agente con tus clientes. El idioma de tu panel está en el menú."
    ),
    # deploy
    "Connect your store, put the agent on your website and WhatsApp, and go live.": (
        "Conectá tu tienda, poné el agente en tu sitio y en WhatsApp, y salí en vivo."
    ),
    "Connect your store": "Conectá tu tienda",
    "Add the chat to your website": "Agregá el chat a tu sitio",
    "This company has no web chat.": "Esta empresa no tiene un chat web.",
    # deploy (decisión 086)
    "So your agent can look up orders, products and customers.": (
        "Para que tu agente consulte pedidos, productos y clientes."
    ),
    "Choose what your agent can do": "Elegí qué puede hacer tu agente",
    "Turn on the actions it can take in your store.": (
        "Activá las acciones que puede hacer en tu tienda."
    ),
    "Paste one line of code on your site.": "Pegá una línea de código en tu sitio.",
    "Connect WhatsApp": "Conectá WhatsApp",
    "Optional: the same agent answers on your WhatsApp number.": (
        "Opcional: el mismo agente atiende en tu número de WhatsApp."
    ),
    "Go live": "Salí en vivo",
    "When everything is ready, your agent starts answering customers.": (
        "Cuando todo está listo, tu agente empieza a atender a tus clientes."
    ),
    "Optional": "Opcional",
    "Ready": "Listo",
    "Not ready": "Falta preparar",
    "Connect your store first": "Primero conectá tu tienda",
    "None on yet": "Ninguna activa todavía",
    "Orders, refunds, coupons, cancellations and products": (
        "Pedidos, reembolsos, cupones, cancelaciones y productos"
    ),
    "Orders, coupons and products": "Pedidos, cupones y productos",
    "Other platform (API)": "Otra plataforma (API)",
    "Any system with an OpenAPI description": "Cualquier sistema con una descripción OpenAPI",
    "Store address": "Dirección de la tienda",
    "Example: acme-store.myshopify.com": "Ejemplo: acme-store.myshopify.com",
    "How do you want to connect?": "¿Cómo querés conectarla?",
    "App from the Dev Dashboard: Client ID and Client secret (recommended)": (
        "App del Dev Dashboard: Client ID y Client secret (recomendado)"
    ),
    "Access token of a legacy app your store already has (shpat_…)": (
        "Token de acceso de una app legacy que tu tienda ya tiene (shpat_…)"
    ),
    "Access token (legacy app only)": "Token de acceso (solo app legacy)",
    "Connect": "Conectar",
    "How to get the Client ID and secret": "Cómo conseguir el Client ID y el secret",
    "Install with Shopify": "Instalar con Shopify",
    "The fastest way: Shopify asks you to approve our app and you come back here connected. Or "
    "connect your own app below.": (
        "La forma más rápida: Shopify te pide aprobar nuestra app y volvés acá con la tienda "
        "conectada. O conectá tu propia app más abajo."
    ),
    "Store number": "Número de la tienda",
    "Access token": "Token de acceso",
    "How to get them": "Cómo conseguirlos",
    "For developers: your agent's actions are created from your API description.": (
        "Para desarrolladores: las acciones de tu agente se crean a partir de la descripción de "
        "tu API."
    ),
    "Upload your API description (OpenAPI, .json or .yaml).": (
        "Subí la descripción de tu API (OpenAPI, .json o .yaml)."
    ),
    "Or paste it here": "O pegala acá",
    "…or paste it here": "…o pegala acá",
    "Save API description": "Guardar la descripción",
    "Base URL (HTTPS)": "URL base (HTTPS)",
    "Authentication": "Autenticación",
    "No authentication": "Sin autenticación",
    "API key in a header": "Clave de API en un encabezado",
    "User and password (Basic)": "Usuario y clave (Basic)",
    "Header name (API key only)": "Nombre del encabezado (solo clave de API)",
    "Credential (token, API key or user:password)": (
        "Credencial (token, clave de API o usuario:clave)"
    ),
    "Saved. Leave it empty to keep it.": "Guardada. Dejalo vacío para conservarla.",
    "Stored encrypted and never shown again.": "Se guarda cifrada y no se vuelve a mostrar.",
    "Save": "Guardar",
    "Your agent uses your real store.": "Tu agente usa tu tienda real.",
    "Test mode: until you turn it on, your agent uses made-up answers and never touches your "
    "store.": (
        "Modo de prueba: hasta que lo actives, tu agente usa respuestas inventadas y nunca toca "
        "tu tienda."
    ),
    "Use my real store": "Usar mi tienda real",
    "Back to test mode": "Volver al modo de prueba",
    "Test connection": "Probar la conexión",
    "Connect a different store": "Conectar otra tienda",
    "The connection test failed.": "La prueba de conexión falló.",
    "What's missing": "Qué falta",
    "What to do": "Qué hacer",
    "A permission": "Un permiso",
    "A credential": "Una credencial",
    "The store": "La tienda",
    "Your system": "Tu sistema",
    "Your system (API)": "Tu sistema (API)",
    "This demo company uses a simulated store with test orders.": (
        "Esta empresa de demo usa una tienda simulada con pedidos de prueba."
    ),
    "Your agent's actions come from your store. Connect it in step 1 and they show up here.": (
        "Las acciones de tu agente salen de tu tienda. Conectala en el paso 1 y aparecen acá."
    ),
    "Nothing runs until you turn it on. High-risk actions, like a refund, always wait for a "
    "person's approval.": (
        "Nada se ejecuta hasta que lo activás. Las acciones de riesgo alto, como un reembolso, "
        "siempre esperan la aprobación de una persona."
    ),
    "On": "Activa",
    "Off": "Inactiva",
    "Choose actions and limits": "Elegir acciones y límites",
    "Your code": "Tu código",
    "Copy code": "Copiar código",
    "Copied": "Copiado",
    "Where to paste it": "Dónde pegarlo",
    "Any website": "Cualquier sitio",
    "Allowed domains": "Dominios permitidos",
    "The chat only works on these sites, one per line. Your connected store's domains are added "
    "automatically. Use *.yourstore.com for every subdomain.": (
        "El chat solo funciona en estos sitios, uno por línea. Los dominios de tu tienda "
        "conectada se agregan solos. Usá *.tutienda.com para todos los subdominios."
    ),
    "Save domains": "Guardar dominios",
    "Check installation": "Revisar la instalación",
    "Open your chat page": "Abrir la página de tu chat",
    "Domains saved.": "Dominios guardados.",
    "Add your website's domain under Allowed domains first.": (
        "Primero agregá el dominio de tu sitio en Dominios permitidos."
    ),
    "Connection test passed. You can now use your real store.": (
        "La prueba de conexión pasó. Ya podés usar tu tienda real."
    ),
    "Store connected. You can now use your real store.": (
        "Tienda conectada. Ya podés usar tu tienda real."
    ),
    # agent (decisión 087)
    "Example:": "Ejemplo:",
    "Safety checks": "Controles",
    "Your team's hours": "El horario de tu equipo",
    "Days": "Días",
    "Mon": "Lun",
    "Tue": "Mar",
    "Wed": "Mié",
    "Thu": "Jue",
    "Fri": "Vie",
    "Sat": "Sáb",
    "Sun": "Dom",
    "From": "Desde",
    "To": "Hasta",
    "Your agent answers 24/7. Outside these hours, when it passes a conversation to a person, it "
    "tells the customer when your team will reply.": (
        "Tu agente atiende siempre. Fuera de este horario, cuando pasa una conversación a una "
        "persona, le dice al cliente cuándo le responde tu equipo."
    ),
    "Mon to Fri, 9:00 to 18:00": "Lun a Vie, de 9:00 a 18:00",
    "Who gets hand-offs and approvals": "Quién recibe las derivaciones y aprobaciones",
    "This email is notified when a conversation needs a person or an approval. Empty: every user "
    "of your company.": (
        "A este email le avisamos cuando una conversación necesita a una persona o una "
        "aprobación. Vacío: a todos los usuarios de tu empresa."
    ),
    "support@yourstore.com": "soporte@tutienda.com",
    "Every answer waits in Inbox → Drafts until someone on your team sends, edits or rejects it. "
    "The customer sees “typing…” meanwhile.": (
        "Cada respuesta espera en Bandeja → Borradores hasta que alguien de tu equipo la envía, "
        "la edita o la rechaza. Mientras tanto, el cliente ve “escribiendo…”."
    ),
    "Turn it on for your first days; turn it off when the answers look right.": (
        "Activalo los primeros días; desactivalo cuando las respuestas te convenzan."
    ),
    "A second, low-cost AI checks every answer with facts, policies or actions before it goes "
    "out. If something is off, it asks for one rewrite or passes the conversation to a person.": (
        "Una segunda IA, de bajo costo, revisa cada respuesta con datos, políticas o acciones "
        "antes de enviarla. Si algo no cierra, pide reescribirla una vez o pasa la conversación "
        "a una persona."
    ),
    "It stops an answer that promises a refund your policy doesn't allow.": (
        "Frena una respuesta que promete un reembolso que tu política no permite."
    ),
    "Turn on": "Activar",
    "Turn off": "Desactivar",
    "Answers checked (30 days)": "Respuestas revisadas (30 días)",
    "Rewritten": "Reescritas",
    "Passed to a person": "Pasadas a una persona",
    "Extra time per answer": "Tiempo extra por respuesta",
    "Cost": "Costo",
    "Rules and limits": "Reglas y límites",
    "Ask for a verified customer": "Pedir un cliente verificado",
    "The customer confirms who they are (a code sent to their email) before your agent can do "
    "this.": (
        "El cliente confirma quién es (con un código que le llega por email) antes de que tu "
        "agente pueda hacerlo."
    ),
    "On for anything that shows or changes an order": (
        "Activado para todo lo que muestra o cambia un pedido"
    ),
    "Always ask a person to approve": "Pedir siempre la aprobación de una persona",
    "Every time, a person on your team approves it in Inbox → Approvals first.": (
        "Cada vez, una persona de tu equipo lo aprueba antes en Bandeja → Aprobaciones."
    ),
    "On for refunds": "Activado para los reembolsos",
    "Save rules": "Guardar reglas",
    "Ask for approval above ($)": "Pedir aprobación por encima de ($)",
    "Amounts over this wait for a person. Empty: never.": (
        "Los montos mayores esperan a una persona. Vacío: nunca."
    ),
    "Never": "Nunca",
    "Always (high risk)": "Siempre (riesgo alto)",
    "Never allow above ($)": "No permitir nunca por encima de ($)",
    "Amounts over this are always rejected, even if a person approves.": (
        "Los montos mayores se rechazan siempre, aunque los apruebe una persona."
    ),
    "No limit": "Sin tope",
    "Save limits": "Guardar límites",
    "No actions yet": "Todavía no hay acciones",
    "Your agent's actions come from your store.": "Las acciones de tu agente salen de tu tienda.",
    "Uses actions that are off:": "Usa acciones desactivadas:",
    "Actions:": "Acciones:",
    "Answers with information only": "Responde solo con información",
    "conversations in your history": "conversaciones en tu historial",
    "Instructions": "Instrucciones",
    "How your agent handles this topic": "Cómo atiende tu agente este tema",
    "Step-by-step instructions. Changes apply to the next conversation.": (
        "Instrucciones paso a paso. Los cambios valen desde la próxima conversación."
    ),
    "If the order is late, apologize and give the new date.": (
        "Si el pedido está atrasado, pedí disculpas y dá la fecha nueva."
    ),
    "Save instructions": "Guardar instrucciones",
    "No topics yet": "Todavía no hay temas",
    "Topics come from your support history. Upload it in Knowledge and run the analysis.": (
        "Los temas salen de tu historial de atención. Subilo en Conocimiento y corré el análisis."
    ),
    "Go to Knowledge": "Ir a Conocimiento",
    "Name customers see": "Nombre que ven los clientes",
    "Shown at the top of the chat.": "Aparece arriba del chat.",
    "Accent color": "Color de acento",
    "Pick a color": "Elegir un color",
    "Used for the chat button and your agent's messages.": (
        "Se usa en el botón del chat y en los mensajes de tu agente."
    ),
    "Logo": "Logo",
    "Remove the current logo": "Quitar el logo actual",
    "A square PNG, JPG or WebP image, up to 200 KB.": (
        "Una imagen cuadrada PNG, JPG o WebP, de hasta 200 KB."
    ),
    "Your store's icon": "El ícono de tu tienda",
    "Your agent's name": "El nombre de tu agente",
    "Optional. How your agent introduces itself.": "Opcional. Cómo se presenta tu agente.",
    "Greeting": "Saludo",
    "The first message customers see when they open the chat.": (
        "El primer mensaje que ven los clientes al abrir el chat."
    ),
    "Hi! I'm Nina from Acme. How can I help?": "¡Hola! Soy Nina, de Acme. ¿En qué te ayudo?",
    "Suggested questions": "Preguntas sugeridas",
    "Up to 4, one per line. Customers can tap them when the chat is empty.": (
        "Hasta 4, una por línea. Los clientes las tocan cuando el chat está vacío."
    ),
    "Where is my order?": "¿Dónde está mi pedido?",
    "Tone": "Tono",
    "A few words about how your agent should sound.": "Unas palabras sobre cómo tiene que sonar.",
    "Warm and friendly, straight to the point": "Cálido y cercano, sin vueltas",
    "Form of address in Spanish": "Trato en español",
    "Based on the language": "Según el idioma",
    "How your agent addresses customers when it writes in Spanish.": (
        "Cómo trata tu agente a los clientes cuando escribe en español."
    ),
    "Vos, for customers in Argentina": "Vos, para clientes de Argentina",
    "Words to use": "Palabras a usar",
    "Separated by commas. Your agent uses them when they fit.": (
        "Separadas por coma. Tu agente las usa cuando vienen al caso."
    ),
    "shipping, exchange, size guide": "envío, cambio, guía de talles",
    "Words to avoid": "Palabras a evitar",
    "Separated by commas. An answer that uses one is rewritten before it's sent.": (
        "Separadas por coma. Una respuesta que usa alguna se reescribe antes de enviarla."
    ),
    "cheap, problem, unfortunately": "barato, problema, lamentablemente",
    "Emojis": "Emojis",
    "Use emojis": "Usar emojis",
    "Off: emojis are removed from every answer before it's sent.": (
        "Desactivado: se sacan los emojis de cada respuesta antes de enviarla."
    ),
    "On for a casual brand; off for a formal one": (
        "Activado para una marca informal; desactivado para una formal"
    ),
    "Signature": "Firma",
    "Added at the end of every answer. Empty: no signature.": (
        "Se agrega al final de cada respuesta. Vacío: sin firma."
    ),
    "Preview": "Vista previa",
    "Your real chat. It updates as you type; nothing changes for customers until you save.": (
        "Tu chat real. Se actualiza mientras escribís; para los clientes no cambia nada hasta "
        "que guardes."
    ),
    "Products to suggest": "Productos para sugerir",
    "No products to suggest yet": "Todavía no hay productos para sugerir",
    "Add one below.": "Agregá uno abajo.",
    "Product": "Producto",
    "When": "Cuándo",
    "Max. discount": "Descuento máx.",
    "Remove": "Quitar",
    "At most one product per conversation, only after the customer's question is solved.": (
        "Como mucho un producto por conversación, y solo después de resolver la consulta del "
        "cliente."
    ),
    "Add a product": "Agregar un producto",
    "Use the same name it has in your store, so your agent can find it.": (
        "Usá el mismo nombre que tiene en tu tienda, así tu agente lo encuentra."
    ),
    "Leather care kit": "Kit de cuidado de cuero",
    "When to suggest it": "Cuándo sugerirlo",
    "After solving one of these topics. Never when the customer is upset or complaining.": (
        "Después de resolver uno de estos temas. Nunca si el cliente está enojado o reclamando."
    ),
    "After a question about shoe sizes": "Después de una consulta por talles",
    "Maximum discount (%)": "Descuento máximo (%)",
    "Your agent can never offer more than this. 0: no discount.": (
        "Tu agente nunca puede ofrecer más que esto. 0: sin descuento."
    ),
    "Add product": "Agregar producto",
    "Turn on a topic first: products are suggested after solving one.": (
        "Primero activá un tema: los productos se sugieren después de resolver uno."
    ),
    "Go to Topics": "Ir a Temas",
    "Language your agent speaks": "Idioma en el que habla tu agente",
    "Your agent answers, the chat and the verification email use this language. In Spanish, "
    "your agent writes in Rioplatense Spanish (vos).": (
        "Las respuestas de tu agente, el chat y el email de verificación usan este idioma. En "
        "español, tu agente escribe en rioplatense (con vos)."
    ),
    "English, for a store in the United States": "Inglés, para una tienda en Estados Unidos",
    # knowledge (decisión 088)
    "What your agent knows. It answers only with this.": (
        "Lo que sabe tu agente. Responde solo con esto."
    ),
    "documents ready": "documentos listos",
    "website pages": "páginas del sitio",
    "failed": "con error",
    "Add documents": "Agregá documentos",
    "Policies, FAQs, product lists and your support history. Your agent answers only with what's "
    "here.": (
        "Políticas, preguntas frecuentes, listas de productos y tu historial de atención. Tu "
        "agente responde solo con lo que está acá."
    ),
    "Drag your files here, or click to choose": (
        "Arrastrá tus archivos acá, o hacé clic para elegir"
    ),
    "PDF, DOCX, TXT, MD and CSV (a catalog or FAQs), WhatsApp chat exports (.txt or .zip) and "
    "helpdesk tickets (.csv or .json). Up to 50 MB.": (
        "PDF, DOCX, TXT, MD y CSV (un catálogo o preguntas frecuentes), chats exportados de "
        "WhatsApp (.txt o .zip) y tickets de helpdesk (.csv o .json). Hasta 50 MB."
    ),
    "Choose files": "Elegir archivos",
    "Upload": "Subir",
    "Uploading WhatsApp chats?": "¿Subís chats de WhatsApp?",
    "The name your business uses in those chats": (
        "El nombre con el que figura tu negocio en esos chats"
    ),
    "Acme Support, Ana from Acme": "Soporte Acme, Ana de Acme",
    "So we know which messages are from your team. Separate names with commas, and save them "
    "before uploading the chats. Personal data in chats is replaced before saving.": (
        "Así sabemos qué mensajes son de tu equipo. Separá los nombres con comas y guardalos "
        "antes de subir los chats. Los datos personales de los chats se reemplazan antes de "
        "guardar."
    ),
    "Save names": "Guardar nombres",
    "Failed": "Con error",
    "Needs you": "Te necesita",
    "Already uploaded": "Ya estaba subido",
    "Processing…": "Procesando…",
    "The upload failed. Check your connection and try again.": (
        "La carga falló. Revisá tu conexión y probá de nuevo."
    ),
    "It seems to have people's personal data. Review it on this page.": (
        "Parece tener datos personales de personas. Revisalo en esta página."
    ),
    "Your documents": "Tus documentos",
    "No documents yet": "Todavía no hay documentos",
    "Upload your policies and FAQs above. It's the first step to go live.": (
        "Subí tus políticas y preguntas frecuentes arriba. Es el primer paso para salir en vivo."
    ),
    "Replacing a document updates what your agent knows right away; removing it takes it out of "
    "every answer.": (
        "Reemplazar un documento actualiza lo que sabe tu agente en el momento; borrarlo lo saca "
        "de todas las respuestas."
    ),
    "Document": "Documento",
    "Status": "Estado",
    "Updated": "Actualizado",
    "sections": "secciones",
    "Replace": "Reemplazar",
    "Remove this document? Your agent stops using it right away.": (
        "¿Borrar este documento? Tu agente deja de usarlo en el momento."
    ),
    "Ask your knowledge": "Preguntale a tu conocimiento",
    "Check what your agent would answer and which documents it would use, without opening the "
    "chat.": ("Mirá qué respondería tu agente y qué documentos usaría, sin abrir el chat."),
    "Question": "Pregunta",
    "How long do I have to return a pair of shoes?": (
        "¿Cuánto tiempo tengo para devolver un calzado?"
    ),
    "Ask": "Preguntar",
    "Here's what your knowledge says about it:": "Esto es lo que dice tu conocimiento:",
    "Your knowledge doesn't answer this yet. Your agent would pass it to a person. Add a document "
    "that covers it.": (
        "Tu conocimiento todavía no responde esto. Tu agente se lo pasaría a una persona. "
        "Agregá un documento que lo cubra."
    ),
    "Sources it used": "Fuentes que usó",
    "Problems to fix": "Problemas para arreglar",
    "No problems found": "No encontramos problemas",
    "We look for documents that contradict each other, questions your agent couldn't answer and "
    "information that looks old.": (
        "Buscamos documentos que se contradicen, preguntas que tu agente no pudo responder e "
        "información que parece vieja."
    ),
    "Contradiction": "Contradicción",
    "Return period": "Plazo de devolución",
    "Exchange period": "Plazo de cambio",
    "Warranty": "Garantía",
    "Delivery time": "Plazo de entrega",
    "in": "en",
    "Your agent could give different answers. Fix the document that's wrong, or remove it.": (
        "Tu agente podría dar respuestas distintas. Corregí el documento que está mal, o borralo."
    ),
    "Not covered": "Sin cobertura",
    "questions your agent couldn't answer": "preguntas que tu agente no pudo responder",
    "Add a document that explains it.": "Agregá un documento que lo explique.",
    "May be old": "Puede estar viejo",
    "Check it's still right, and replace it if it isn't.": (
        "Revisá que siga siendo correcto, y reemplazalo si no."
    ),
    "not updated in over a year": "sin actualizar hace más de un año",
    "Your website": "Sitio web",
    "We read your site's pages (up to 30, without leaving your domain) and your agent learns from "
    "them.": (
        "Leemos las páginas de tu sitio (hasta 30, sin salir de tu dominio) y tu agente aprende "
        "de ellas."
    ),
    "Website address": "Dirección del sitio",
    "https://www.yourstore.com": "https://www.tutienda.com",
    "Find pages": "Buscar páginas",
    "Last sync:": "Última sincronización:",
    "never": "nunca",
    "pages in use. Uncheck the ones your agent shouldn't use.": (
        "páginas en uso. Desmarcá las que tu agente no tiene que usar."
    ),
    "Use selected pages": "Usar las páginas marcadas",
    "Sync now": "Sincronizar ahora",
    "Sync every week": "Sincronizar cada semana",
    "Stop weekly sync": "Dejar de sincronizar cada semana",
    "Syncs automatically every week.": "Se sincroniza solo cada semana.",
    "Syncs only when you ask.": "Se sincroniza solo cuando lo pedís.",
    "Pages saved.": "Páginas guardadas.",
    "Saved.": "Guardado.",
    "Documents uploaded.": "Documentos subidos.",
    "The upload is over 50 MB.": "La carga supera los 50 MB.",
    "Learn from your support history": "Aprendé de tu historial de atención",
    "From your past conversations, your agent learns the topics your customers ask about, builds "
    "its tests and tells you how much it would solve on its own.": (
        "De tus conversaciones anteriores, tu agente aprende los temas que consultan tus "
        "clientes, arma sus pruebas y te dice cuánto resolvería solo."
    ),
    "File": "Archivo",
    "Uploaded": "Subido",
    "Upload WhatsApp chats or helpdesk tickets above to start.": (
        "Subí chats de WhatsApp o tickets de helpdesk arriba para empezar."
    ),
    "Analysis steps": "Pasos del análisis",
    "Analyze my history": "Analizar mi historial",
    "Retry from where it stopped": "Reintentar desde donde quedó",
    "Analyze again (with new files)": "Analizar de nuevo (con los archivos nuevos)",
    "The analysis is running. This page updates by itself; you can close it and come back later.": (
        "El análisis está corriendo. Esta página se actualiza sola; podés cerrarla y volver más "
        "tarde."
    ),
    "The analysis finished.": "El análisis terminó.",
    "See how much your agent would solve in the": "Mirá cuánto resolvería tu agente en el",
    "readiness report": "reporte de preparación",
    ", then review and approve what it found:": ", y después revisá y aprobá lo que encontró:",
    "topics": "temas",
    "and": "y",
    "actions": "acciones",
    ". Nothing is used until you approve it.": ". Nada se usa hasta que lo aprobás.",
    "← Knowledge": "← Conocimiento",
    "What your agent learned": "Qué aprendió tu agente",
    "Your agent searches these sections when it answers. Each one carries its title so it makes "
    "sense on its own.": (
        "Tu agente busca en estas secciones cuando responde. Cada una lleva su título, así se "
        "entiende sola."
    ),
    "Full extracted text": "Texto extraído completo",
    "characters": "caracteres",
    # diseño (decisión 089): confirmaciones, estados vacíos y errores
    "Cancel": "Cancelar",
    "Confirm": "Confirmar",
    "Delete": "Borrar",
    "Delete everything": "Borrar todo",
    "Approve refund": "Aprobar el reembolso",
    "Approve this refund? The money goes back to the customer and it can't be undone.": (
        "¿Aprobar este reembolso? La plata vuelve al cliente y no se puede deshacer."
    ),
    "Pause your agent? Customers will be told that a person will reply.": (
        "¿Pausar tu agente? A los clientes se les va a decir que les responde una persona."
    ),
    "Delete everything your agent remembers about this customer? It can't be undone.": (
        "¿Borrar todo lo que tu agente recuerda de este cliente? No se puede deshacer."
    ),
    "Delete your company and all its data? It can't be undone.": (
        "¿Borrar tu empresa y todos sus datos? No se puede deshacer."
    ),
    "Delete this company and all its data? It can't be undone.": (
        "¿Borrar esta empresa y todos sus datos? No se puede deshacer."
    ),
    "Turn off WhatsApp? Your agent stops answering there.": (
        "¿Desactivar WhatsApp? Tu agente deja de atender ahí."
    ),
    "Stop suggesting this product?": "¿Dejar de sugerir este producto?",
    "Go back to test mode? Your agent stops using your real store.": (
        "¿Volver al modo de prueba? Tu agente deja de usar tu tienda real."
    ),
    "Go to Home": "Ir al inicio",
    "It may have been deleted, or the link is wrong.": (
        "Puede haberse borrado, o el link está mal."
    ),
    "When customers write to your agent, the conversations show up here, the ones that need you "
    "first.": (
        "Cuando los clientes le escriben a tu agente, las conversaciones aparecen acá, primero "
        "las que te necesitan."
    ),
    "Try your agent": "Probá tu agente",
    "High-risk actions, like a refund, wait here until a person approves them.": (
        "Las acciones de riesgo alto, como un reembolso, esperan acá hasta que una persona las "
        "aprueba."
    ),
    "Review your actions": "Revisar tus acciones",
    "When a customer confirms who they are, your agent remembers their name, preferences and "
    "past orders for next time.": (
        "Cuando un cliente confirma quién es, tu agente recuerda su nombre, sus preferencias y "
        "sus pedidos para la próxima vez."
    ),
    "In a conversation, mark an answer as incorrect and write the right one: it shows up here and "
    "becomes a test.": (
        "En una conversación, marcá una respuesta como incorrecta y escribí la correcta: aparece "
        "acá y se convierte en una prueba."
    ),
    # diagnóstico de la conexión (app/companies/deploy.py)
    "Connected to your store.": "Conectado a tu tienda.",
    "In the Dev Dashboard, open your app → Versions, add them under Scopes and click Release. "
    "Then click Connect again here.": (
        "En el Dev Dashboard, abrí tu app → Versions, agregalos en Scopes y tocá Release. "
        "Después tocá Conectar de nuevo acá."
    ),
    "Copy the Client ID and Client secret again from your app's Settings in the Dev Dashboard, "
    "check the app is installed on this store, and connect again.": (
        "Copiá de nuevo el Client ID y el Client secret desde Settings de tu app en el Dev "
        "Dashboard, revisá que la app esté instalada en esta tienda y conectá de nuevo."
    ),
    "Create a new access token for your Tiendanube app and paste it again.": (
        "Creá un token de acceso nuevo para tu app de Tiendanube y pegalo de nuevo."
    ),
    "Check the credential you saved for your system and save it again.": (
        "Revisá la credencial que guardaste para tu sistema y guardala de nuevo."
    ),
    "This store isn't in the same Shopify organization as your app.": (
        "Esta tienda no es de la misma organización de Shopify que tu app."
    ),
    "Create the app from the Dev Dashboard of the organization that owns the store, or use "
    "Install with Shopify.": (
        "Creá la app desde el Dev Dashboard de la organización dueña de la tienda, o usá "
        "Instalar con Shopify."
    ),
    "The Shopify store is paused or unpaid.": "La tienda de Shopify está pausada o sin pago.",
    "Reactivate the store.": "Reactivá la tienda.",
    "Check the store address (yourstore.myshopify.com) or the store number, and connect again.": (
        "Revisá la dirección de la tienda (tutienda.myshopify.com) o el número de tienda, y "
        "conectá de nuevo."
    ),
    "Check the base URL of your system.": "Revisá la URL base de tu sistema.",
    "Try again in a few minutes. If it keeps failing, check the base URL.": (
        "Probá de nuevo en unos minutos. Si sigue fallando, revisá la URL base."
    ),
    # settings
    "What your agent costs this month, your spending cap and the AI model it uses.": (
        "Cuánto cuesta tu agente este mes, tu tope de gasto y el modelo de IA que usa."
    ),
    "Your data is yours: take it with you or delete it.": (
        "Tus datos son tuyos: llevátelos o borralos."
    ),
    "The demo company is managed from": "La empresa de demo se administra desde",
    "Export your data": "Exportá tus datos",
    "Download .zip": "Descargar .zip",
    "Delete your company": "Borrar tu empresa",
    "It can't be undone.": "No se puede deshacer.",
    "Type": "Escribí",
    "to confirm": "para confirmar",
    "Delete company and all data": "Borrar la empresa y todos sus datos",
    # operador
    "The public demo page that shows each step of a case next to the chat.": (
        "La página pública de la demo que muestra cada paso de un caso al lado del chat."
    ),
    # Go live, paso a paso (decisión 104)
    "Set up step by step": "Configurar paso a paso",
    "Paste your website and we guide you through the rest.": (
        "Pegá la dirección de tu web y te guiamos en el resto."
    ),
    "Five steps to have your agent answering on your website. We guide you through each one.": (
        "Cinco pasos para que tu agente atienda en tu web. Te guiamos en cada uno."
    ),
    "Your store or website": "Tu tienda o tu web",
    "Paste your website's address. We load the rest.": (
        "Pegá la dirección de tu web. Nosotros cargamos el resto."
    ),
    "What your agent knows": "Lo que sabe tu agente",
    "Check what we found and add what's missing.": "Revisá lo que encontramos y sumá lo que falta.",
    "Your team's hours and who gets notified.": "El horario de tu equipo y a quién avisamos.",
    "Try it": "Probalo",
    "Chat with your agent like a customer would.": "Escribile a tu agente como un cliente.",
    "Install": "Instalalo",
    "Add the chat to your website and go live.": "Agregá el chat a tu web y salí en vivo.",
    "You are here": "Estás acá",
    "See or change": "Ver o cambiar",
    "Your website's address": "La dirección de tu web",
    "Load my website": "Cargar mi web",
    "Load it again": "Cargarla de nuevo",
    "Use another address": "Usar otra dirección",
    "We read your products, prices, policies and pages. It takes about 30 seconds. You don't "
    "need to upload anything.": (
        "Leemos tus productos, precios, políticas y páginas. Tarda unos 30 segundos. No tenés que "
        "subir nada."
    ),
    "Your agent learned them. We read your website again every week so it stays up to date.": (
        "Tu agente ya los aprendió. Leemos tu web de nuevo cada semana para que esté al día."
    ),
    "What customers ask about most:": "Lo que más preguntan los clientes:",
    "Shipping": "Envíos",
    "Returns and exchanges": "Cambios y devoluciones",
    "Payment methods": "Medios de pago",
    "Hours and contact": "Horarios y contacto",
    "Frequently asked questions": "Preguntas frecuentes",
    "— we didn't find it. Customers ask about this often.": (
        "— no lo encontramos. Los clientes lo preguntan seguido."
    ),
    "Paste it here": "Pegalo acá",
    "See everything it knows or upload files": "Ver todo lo que sabe o subir archivos",
    "Write to your agent like a customer. Try these:": (
        "Escribile a tu agente como un cliente. Probá con estas:"
    ),
    "Pre-launch check": "Chequeo antes de salir",
    "Run the pre-launch check": "Correr el chequeo antes de salir",
    "See each conversation": "Ver cada conversación",
    "What's this?": "¿Qué es esto?",
    "1. Copy your code": "1. Copiá tu código",
    "2. Paste it in your store": "2. Pegalo en tu tienda",
    "3. Check it": "3. Comprobalo",
    "4. Go live": "4. Salí en vivo",
    "It's one line. It only adds the chat bubble: it doesn't change anything else on your "
    "website.": (
        "Es una sola línea. Solo agrega la burbuja del chat: no cambia nada más de tu web."
    ),
    "Check my installation": "Comprobar mi instalación",
    "Send these instructions to my developer": "Mandarle estas instrucciones a mi programador",
    "Your developer's email": "El email de tu programador",
    "Send instructions": "Mandar instrucciones",
    "We send them your code and the exact steps for your store, with a copy to you.": (
        "Le mandamos tu código y los pasos exactos para tu tienda, con copia para vos."
    ),
    "Go live opens when the pre-launch check in step 4 passes.": (
        "Salir en vivo se habilita cuando pasa el chequeo antes de salir del paso 4."
    ),
    "Until you go live, the chat stays hidden on your website: only you see it here.": (
        "Hasta que salgas en vivo, el chat no aparece en tu web: solo lo ves vos acá."
    ),
    "Stuck on any step?": "¿Te trabaste en algún paso?",
    "Stuck? We help you for free.": "¿Te trabaste? Te ayudamos gratis.",
    "Talk to our team on WhatsApp": "Hablá con nuestro equipo por WhatsApp",
    # Go live: pedidos y WhatsApp (decisión 105)
    "Optional extras": "Extras opcionales",
    "Orders and sales": "Pedidos y ventas",
    "So your agent can tell customers where their order is and apply your offers. Without it, "
    "your agent still answers about products and policies.": (
        "Para que tu agente les diga a los clientes dónde está su pedido y aplique tus ofertas. "
        "Sin esto, igual responde sobre productos y políticas."
    ),
    "Connect with one click": "Conectar con un clic",
    "Connect Tiendanube with one click": "Conectar Tiendanube con un clic",
    "Shopify asks you to approve our app and brings you back here, connected.": (
        "Shopify te pide aprobar nuestra app y te trae de vuelta acá, ya conectado."
    ),
    "Tiendanube asks you to approve our app and brings you back here, connected.": (
        "Tiendanube te pide aprobar nuestra app y te trae de vuelta acá, ya conectado."
    ),
    "Our team connects it for you": "Nuestro equipo lo conecta por vos",
    "Our team connects it for you: it takes us a few minutes and you only approve it once in "
    "your store.": (
        "Nuestro equipo lo conecta por vos: nos lleva unos minutos y vos solo lo aprobás una vez "
        "en tu tienda."
    ),
    "The same agent answers on your WhatsApp number.": (
        "El mismo agente atiende en tu número de WhatsApp."
    ),
    "In your pilot, our team connects WhatsApp for you. Meta (the company behind WhatsApp) asks "
    "for a few technical steps; we do them with you.": (
        "En tu piloto, nuestro equipo conecta WhatsApp por vos. Meta (la empresa de WhatsApp) pide "
        "unos pasos técnicos; los hacemos con vos."
    ),
    "Ask our team to connect WhatsApp": "Pedirle a nuestro equipo que conecte WhatsApp",
    "I'll do it myself": "Lo hago yo",
    "(technical).": "(técnico).",
}


def _normal(text: str) -> str:
    return " ".join(text.split())


_PHRASES = {_normal(k): v for k, v in PHRASES.items()}

# Textos con partes variables: (patrón en inglés, armado en español).
PATTERNS: list[tuple[re.Pattern[str], Callable[[re.Match[str]], str]]] = [
    (re.compile(r"(\d+) waiting for approval"), lambda m: f"{m[1]} esperando aprobación"),
    (re.compile(r"(\d+) of (\d+) done"), lambda m: f"{m[1]} de {m[2]} hechos"),
    (
        re.compile(r"(\d+) of (\d+) required steps done"),
        lambda m: f"{m[1]} de {m[2]} pasos obligatorios hechos",
    ),
    (re.compile(r"(\d+) of (\d+) on"), lambda m: f"{m[1]} de {m[2]} activas"),
    (re.compile(r"Connected to (.+)\."), lambda m: f"Conectado a {m[1]}."),
    (re.compile(r"(\d+) of (\d+)"), lambda m: f"{m[1]} de {m[2]}"),
    (
        re.compile(r"Website synced: (\d+) pages found\."),
        lambda m: f"Sitio sincronizado: {m[1]} páginas encontradas.",
    ),
    (
        re.compile(r"We couldn't read the site: (.+)"),
        lambda m: f"No pudimos leer el sitio: {m[1]}",
    ),
    (
        re.compile(r"The last sync failed: (.+)"),
        lambda m: f"La última sincronización falló: {m[1]}",
    ),
    (re.compile(r"mentions (\d{4})"), lambda m: f"menciona {m[1]}"),
    (
        re.compile(r"(\d+) conversations to learn from"),
        lambda m: f"{m[1]} conversaciones para aprender",
    ),
    (re.compile(r"— The (.+) team"), lambda m: f"— El equipo de {m[1]}"),
    (
        re.compile(r"Messages you send here show up in your Inbox as (.+)'s chat\."),
        lambda m: f"Los mensajes que mandes acá aparecen en tu Bandeja como chat de {m[1]}.",
    ),
    (
        re.compile(
            r"(Low|Medium|High) risk · (requires a verified identity|no identity needed) · "
            r"(changes data|read only)(?: · cap (.+))?"
        ),
        lambda m: " · ".join(
            [
                {"Low": "Riesgo bajo", "Medium": "Riesgo medio", "High": "Riesgo alto"}[m[1]],
                "pide identidad verificada" if m[2].startswith("requires") else "sin identidad",
                "modifica datos" if m[3] == "changes data" else "solo consulta",
            ]
            + ([f"tope {m[4]}"] if m[4] else [])
        ),
    ),
    (
        re.compile(r"Your Shopify app is missing these permissions: (.+)\."),
        lambda m: f"A tu app de Shopify le faltan estos permisos: {m[1]}.",
    ),
    (
        re.compile(r"(Shopify|Tiendanube|Your system) didn't accept the credentials\."),
        lambda m: f"{'Tu sistema' if m[1] == 'Your system' else m[1]} no aceptó las credenciales.",
    ),
    (
        re.compile(r"We couldn't find the store on (.+)\."),
        lambda m: f"No encontramos la tienda en {m[1]}.",
    ),
    (
        re.compile(r"(Shopify|Tiendanube|Your system) answered with an error \((.+)\)\."),
        lambda m: (
            f"{'Tu sistema' if m[1] == 'Your system' else m[1]} respondió con un error ({m[2]})."
        ),
    ),
    (
        re.compile(
            r"(Store connected|Connection test passed)\. We added (.+) to your chat's "
            r"allowed domains\. You can now use your real store\."
        ),
        lambda m: (
            f"{'Tienda conectada' if m[1] == 'Store connected' else 'La prueba de conexión pasó'}"
            f". Se agregaron {m[2]} a los dominios permitidos del chat. Ya podés usar tu tienda "
            "real."
        ),
    ),
    (
        re.compile(r"Your chat is installed: it loaded from (.+)\."),
        lambda m: f"Tu chat está instalado: cargó desde {m[1]}.",
    ),
    (
        re.compile(
            r"We found the code on (.+), but the chat hasn't loaded there yet\. Open your site in "
            r"a browser and check again\."
        ),
        lambda m: (
            f"Encontramos el código en {m[1]}, pero el chat todavía no cargó ahí. Abrí tu sitio en "
            "un navegador y revisá de nuevo."
        ),
    ),
    (
        re.compile(
            r"We couldn't find the code on (.+)\. Paste it right before </body> and publish your "
            r"site\."
        ),
        lambda m: (
            f"No encontramos el código en {m[1]}. Pegalo justo antes de </body> y publicá tu sitio."
        ),
    ),
    (
        re.compile(
            r"We couldn't open (.+)\. Check that the domain is right and your site is online\."
        ),
        lambda m: (
            f"No pudimos abrir {m[1]}. Revisá que el dominio esté bien y que tu sitio esté "
            "en línea."
        ),
    ),
    (
        re.compile(
            r"Download everything (.+) has here \(conversations, customers, knowledge, rules and "
            r"settings\) as a \.zip file\. Passwords and keys are never included\."
        ),
        lambda m: (
            f"Descargá todo lo que {m[1]} tiene acá (conversaciones, clientes, conocimiento, "
            "reglas y configuración) en un .zip. Nunca incluye claves."
        ),
    ),
    (
        re.compile(
            r"This permanently deletes (.+) and all its data: conversations, customers, "
            r"knowledge, users and connections\."
        ),
        lambda m: (
            f"Esto borra para siempre {m[1]} y todos sus datos: conversaciones, clientes, "
            "conocimiento, usuarios y conexiones."
        ),
    ),
    # Usage & model y Usage (decisión 102)
    (
        re.compile(r"(\d+)% of your (.+) cap(?: · ([\d,.]+) of ([\d,.]+) model calls)?"),
        lambda m: (
            f"{m[1]} % de tu tope de {m[2]}"
            + (f" · {m[3]} de {m[4]} llamadas al modelo" if m[3] else "")
        ),
    ),
    (
        re.compile(r"Limit: (.+?)(?: a month)?(?: and (.+) model calls a month)?\."),
        lambda m: (
            f"Límite: {m[1]} por mes" + (f" y {m[2]} llamadas al modelo por mes." if m[2] else ".")
        ),
    ),
    (
        re.compile(r"Billed to your (.+) account"),
        lambda m: f"A cargo de tu cuenta de {m[1]}",
    ),
    (re.compile(r"Your (.+) account"), lambda m: f"Tu cuenta de {m[1]}"),
    (
        re.compile(
            r"Conversations use (.+)\. Classifying messages and checking answers use (.+), the "
            r"provider's fast model\."
        ),
        lambda m: (
            f"Las conversaciones usan {m[1]}. Para clasificar mensajes y revisar respuestas se usa "
            f"{m[2]}, el modelo rápido del proveedor."
        ),
    ),
    (re.compile(r"([\d,.]+) conversations"), lambda m: f"{m[1]} conversaciones"),
    (re.compile(r"([\d,.]+) resolved"), lambda m: f"{m[1]} resueltos"),
    (
        re.compile(r"(?:Spent in )?(" + "|".join(_MONTHS_EN) + r") (\d{4})"),
        lambda m: (
            ("Gasto de " if m[0].startswith("Spent") else "")
            + f"{_MONTHS_ES[_MONTHS_EN.index(m[1])]} {m[2]}"
        ),
    ),
    (
        re.compile(r"Spend per day in (" + "|".join(_MONTHS_EN) + r")"),
        lambda m: f"Gasto por día en {_MONTHS_ES[_MONTHS_EN.index(m[1])]}",
    ),
    (
        re.compile(r"Prices last checked on (" + "|".join(_MONTHS_EN) + r") (\d+), (\d{4})\."),
        lambda m: (
            f"Precios verificados el {m[2]} de {_MONTHS_ES[_MONTHS_EN.index(m[1])]} de {m[3]}."
        ),
    ),
    (
        re.compile(
            r"([\d,.]+) calls used a model with no price in our table\. They show as price "
            r"unknown and aren't included in the totals\."
        ),
        lambda m: (
            f"{m[1]} llamadas usaron un modelo sin precio en nuestra tabla. Figuran como precio "
            "desconocido y no suman en los totales."
        ),
    ),
    (
        re.compile(r"Connected to (.+) with (.+)\."),
        lambda m: f"Conectado a {m[1]} con {m[2]}.",
    ),
    (
        re.compile(r"Connected\. Your agent now uses (.+?)( with your key)?\."),
        lambda m: f"Conectado. Tu agente ahora usa {m[1]}" + (" con tu key." if m[2] else "."),
    ),
    (
        re.compile(r"(.+?)( The key wasn't saved\.| The model wasn't changed\.)"),
        lambda m: (
            translate_text(m[1])
            + (" La key no se guardó." if "key" in m[2] else " El modelo no se cambió.")
        ),
    ),
    (
        re.compile(
            r"This key isn't valid\. Check that you copied the whole key from your (.+) account\."
        ),
        lambda m: (
            "Esta key no es válida. Revisá que hayas copiado la key completa de tu cuenta de "
            f"{m[1]}."
        ),
    ),
    (
        re.compile(
            r"The key works, but the account has no credit or quota left\. Add credit in your (.+) "
            r"billing settings and try again\."
        ),
        lambda m: (
            f"La key funciona, pero la cuenta no tiene saldo ni cuota. Cargá saldo en la "
            f"facturación de {m[1]} y probá de nuevo."
        ),
    ),
    (
        re.compile(
            r"The key works, but it doesn't have access to (.+)\. Choose another model or "
            r"enable it in your (.+) account\."
        ),
        lambda m: (
            f"La key funciona, pero no tiene acceso a {m[1]}. Elegí otro modelo o habilitalo en tu "
            f"cuenta de {m[2]}."
        ),
    ),
    (
        re.compile(r"(.+) is limiting requests right now\. Wait a minute and test the key again\."),
        lambda m: f"{m[1]} está limitando los pedidos. Esperá un minuto y volvé a probar la key.",
    ),
    (
        re.compile(
            r"(.+) is busy right now and couldn't answer\. Test the key again in a minute\."
        ),
        lambda m: f"{m[1]} está ocupado y no pudo responder. Volvé a probar la key en un minuto.",
    ),
    (
        re.compile(r"We couldn't reach (.+)\. Check your connection and try again in a minute\."),
        lambda m: f"No pudimos comunicarnos con {m[1]}. Revisá tu conexión y probá en un minuto.",
    ),
    (
        re.compile(
            r"(.+) rejected the test call(?: \(HTTP (\d+)\))?\. Check the key and try again\."
        ),
        lambda m: (
            f"{m[1]} rechazó la llamada de prueba"
            + (f" (HTTP {m[2]})" if m[2] else "")
            + ". Revisá la key y probá de nuevo."
        ),
    ),
]


def translate_text(text: str) -> str:
    """Un texto entero en español, si está en el catálogo; si no, igual."""
    key = _normal(text)
    if not key:
        return text
    if key in _PHRASES:
        return _PHRASES[key]
    for pattern, replace in PATTERNS:
        found = pattern.fullmatch(key)
        if found:
            return replace(found)
    return text
