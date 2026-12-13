-- 0040 — Prueba gratis: el precio leído de la página de cada producto (decisión 117).

-- Por URL de producto: {"prices": {variante: precio}, "currency": "USD", "at": cuándo se leyó}.
-- Vale 12 horas: cada página se lee como mucho una vez cada 12 horas.
alter table trials add column page_prices jsonb not null default '{}';
-- Tras un 429 de la tienda, no se le piden páginas hasta acá (15 min o Retry-After si es más).
alter table trials add column pages_blocked_until timestamptz;
