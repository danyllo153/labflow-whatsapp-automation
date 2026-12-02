-- Desfaz a 121 ("Arquivado" marcado à mão): saem as funções e a tabela das marcas. Quem e quando marcou se perde; os itens
-- voltam a aparecer como "Arquivado" na tela da versão anterior do app (volte o app antes de rodar este arquivo).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 121_app_arquivado_marcado_desfazer.sql

BEGIN;

DROP FUNCTION IF EXISTS arquivo_desmarcar_arquivado(bigint, text, bigint);
DROP FUNCTION IF EXISTS arquivo_marcar_caixa(bigint, text, int);
DROP FUNCTION IF EXISTS arquivo_marcar_arquivado(bigint, text, bigint);
DROP TABLE IF EXISTS arquivo_marcas;

COMMIT;
