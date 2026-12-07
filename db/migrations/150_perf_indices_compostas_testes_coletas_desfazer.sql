-- Desfaz a 150: tira os seis índices (não mexe em dado; só deixa as buscas mais lentas de novo).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 150_perf_indices_compostas_testes_coletas_desfazer.sql
BEGIN;
SET LOCAL lock_timeout = '3s';

DROP INDEX IF EXISTS public.compostas_por_embarque;
DROP INDEX IF EXISTS public.compostas_por_load;
DROP INDEX IF EXISTS public.testes_por_composta;
DROP INDEX IF EXISTS public.testes_por_coleta;
DROP INDEX IF EXISTS public.coletas_por_data;
DROP INDEX IF EXISTS public.coletas_por_navio;

COMMIT;
