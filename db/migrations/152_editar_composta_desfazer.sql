-- Desfaz a 152: tira a função editar_composta. As compostas já corrigidas e o histórico ficam como estão.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 152_editar_composta_desfazer.sql
BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS editar_composta(bigint, bigint, int[], text, boolean);

COMMIT;
