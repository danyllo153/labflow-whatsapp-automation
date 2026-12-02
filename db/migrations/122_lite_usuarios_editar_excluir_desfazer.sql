-- Desfaz a 122: tira as duas funcoes e as colunas de exclusao.
-- ATENCAO: quem foi excluido volta a aparecer na lista como pessoa normal (o acesso fica bloqueado, pois a exclusao
-- tambem bloqueou). Backup antes.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 122_lite_usuarios_editar_excluir_desfazer.sql

BEGIN;

DROP FUNCTION IF EXISTS public.lite_editar_nome_usuario(bigint, text, bigint);
DROP FUNCTION IF EXISTS public.lite_excluir_usuario(bigint, bigint);
ALTER TABLE usuarios DROP COLUMN IF EXISTS excluido_por;
ALTER TABLE usuarios DROP COLUMN IF EXISTS excluido_em;

COMMIT;
