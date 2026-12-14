-- 0041 — Prueba de prospecto mayorista: sin precios (decisión 121).

-- La casilla "Mayorista: sin precios" de Prospect trials. Apagada por defecto: las filas de antes
-- y las pruebas sin la casilla siguen igual. `signup_url`: el link de registro de la tienda que da
-- el agente cuando preguntan el precio; vacío, se arma con el dominio de la tienda.
alter table trials add column if not exists wholesale boolean not null default false;
alter table trials add column if not exists signup_url text not null default '';
