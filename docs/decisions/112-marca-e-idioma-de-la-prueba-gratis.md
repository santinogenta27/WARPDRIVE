# 112 — Marca e idioma de las páginas de la prueba gratis

**Contexto.** Las páginas de la prueba gratis (formulario, código, armado, prueba lista, falla,
prospecto y errores) tenían un estilo propio, claro u oscuro según el sistema, y el idioma de la
prueba fijo. Se pidió que tengan la marca de enterprisedataai.com y un selector EN | ES en todas.
El alcance es solo `backend/app/trial/`, sin dependencias nuevas.

## Decisiones

1. **Marca.** Fondo oscuro, fuente Inter, naranja `#f97316` como color principal, botones
   redondeados y el logo "Enterprise Data AI" arriba a la izquierda.
   - El logo lleva a `https://www.enterprisedataai.com`, o a `/es/` si la página está en
     castellano.
   - Inter se carga de Google Fonts con un `<link>`. Es un pedido del navegador, no una
     dependencia del proyecto. Si no carga, se usa la fuente del sistema.
   - El texto de los botones naranjas es casi negro, no blanco: el blanco sobre `#f97316` no
     llega al contraste mínimo para texto chico.
2. **Todos los textos visibles están en `app/trial/texts.py`**, en `T["en"]` y `T["es"]`, con
   las mismas claves y los mismos `{campos}` (lo comprueba un test). Entran también:
   - los errores del formulario: `TrialError` guarda la clave y se muestra en el idioma de la
     página;
   - la cobertura del catálogo;
   - los meses y el formato de fecha;
   - el aria-label del selector;
   - los avisos del chat "demo ocupada" y "todavía estoy cargando el catálogo".

   `routes.T` es el mismo diccionario.
3. **El idioma de la interfaz.**
   - **Formulario:** `?lang` > el de la ruta. `/try` está en inglés y `/probar` en castellano,
     como antes. Cambiar de idioma recarga la página con `?lang=…` y lo escrito en sitio y
     email: el servidor arma el link y un script le suma lo tipeado. El input oculto `lang` toma
     el idioma elegido, así que la prueba se crea en ese idioma.
   - **Una prueba ya creada:** `?lang` > cookie `edai_lang` (SameSite=Lax, un año) > idioma de
     la prueba. Vale para el código, el armado, la falla, la prueba lista, piloto convertido,
     vencida, y para lo que piden esas páginas (`/estado` y `/aprobaciones`). Nunca cambia
     `trial.language`, el idioma del agente ni la creación.
   - **Prospecto (`/try/p/{código}`) y "la prueba no existe":** `?lang` > cookie > **inglés**,
     porque se pidió que toda página sin idioma elegido se vea en inglés. Antes, un prospecto
     armado en castellano se veía en castellano: ahora el visitante elige con el selector.
4. **Lo que no cambia de idioma con el selector:**
   - **El chat dentro de la página** (`/demo/{slug}`, fuera de `app/trial`): el agente habla en
     el idioma del visitante (decisión 101).
   - **Los datos de los pedidos de ejemplo**, como el motivo de una demora, porque son datos.
   - **Las sugerencias "Probá estos mensajes"** sí cambian: se arman en el idioma de la
     interfaz, y el agente contesta en el idioma en que le escriben.
5. **El armado muestra 4 pasos:** leyendo tu sitio → leyendo productos → configurando el
   agente → listo. Arriba avisa que puede tardar unos minutos.
