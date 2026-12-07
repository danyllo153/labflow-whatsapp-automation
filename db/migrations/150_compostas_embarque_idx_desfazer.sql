-- Desfaz a 150: tira o índice de compostas(embarque_id). Não perde dado (índice só acelera consulta). Idempotente.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 150_compostas_embarque_idx_desfazer.sql

BEGIN;
SET LOCAL lock_timeout = '3s';

DROP INDEX IF EXISTS public.compostas_embarque_idx;

COMMIT;
