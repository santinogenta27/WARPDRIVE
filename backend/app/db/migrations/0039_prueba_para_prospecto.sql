-- 0039 — Prueba armada para un prospecto (decisión 109).

-- La arma el operador con la URL de la tienda: sin email ni código, con un link que vence a los
-- 14 días. Es una fila de `trials` (el mismo armado, agente, límites y borrado).
alter table trials add column prospect boolean not null default false;
alter table trials add column code_enc text;             -- el código del link, cifrado (copiarlo)
alter table trials add column prospect_expires_at timestamptz;
alter table trials add column contact_name text not null default '';
alter table trials add column contact_company text not null default '';
alter table trials add column opened_at timestamptz;         -- el aviso de "abrió", una vez
alter table trials add column first_message_at timestamptz;  -- el de "primer mensaje", una vez

-- Una prueba por email y por dominio sigue valiendo para /try. Las del prospecto no tienen email
-- obligatorio y su tienda puede haber pedido una prueba antes. Las filas de antes quedan con
-- prospect = false: el código anterior sigue igual.
create unique index trials_email_self_key on trials (lower(email)) where not prospect;
create unique index trials_domain_self_key on trials (domain) where not prospect;
drop index trials_email_key;
drop index trials_domain_key;
create index trials_prospect_idx on trials (created_at) where prospect;
