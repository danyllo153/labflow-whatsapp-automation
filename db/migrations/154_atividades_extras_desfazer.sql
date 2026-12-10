-- Desfaz a 154: apaga as funções e a tabela de atividades extras (as atividades cadastradas se perdem; faça backup antes).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 154_atividades_extras_desfazer.sql
BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS app.atividade_extra_desfazer(bigint, bigint);
DROP FUNCTION IF EXISTS app.atividade_extra_concluir(bigint, bigint, date);
DROP FUNCTION IF EXISTS app.atividade_extra_excluir(bigint, bigint);
DROP FUNCTION IF EXISTS app.atividade_extra_editar(bigint, bigint, text, date, date);
DROP FUNCTION IF EXISTS app.atividade_extra_criar(bigint, bigint, text, date, date);
DROP FUNCTION IF EXISTS app.atividade_extra_hoje();
DROP POLICY IF EXISTS app_web ON app.atividades_extras;
DROP TABLE IF EXISTS app.atividades_extras;
DELETE FROM historico_alteracoes WHERE tabela = 'atividades_extras';

COMMIT;
