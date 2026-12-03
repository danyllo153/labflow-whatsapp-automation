-- 141 (03/12/2026): sobrescrever e excluir revisão de navio (pedido do lab, Navios).
-- O app passa a poder: trocar os tanques de uma revisão (DELETE em navio_revisao_tanques) e a data e o nome do arquivo dela,
-- apagar amostras que NUNCA foram coletadas (DELETE em navio_amostras; a regra no app só apaga com coleta_id nulo),
-- apagar uma revisão sem coleta (DELETE em navio_revisoes) e religar à revisão atual as amostras e linhas da contra amostra
-- nascidas numa revisão excluída (UPDATE só da coluna revisao_id). Coleta e análise (public.coletas / public.analises) não mudam.
-- GRANT por coluna; RLS das tabelas já cobre o papel do app (130, 131, 136). Idempotente. Desfazer: 141_..._desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 141_app_navio_revisao_sobrescrever_excluir.sql
BEGIN;

GRANT DELETE ON app.navio_revisoes, app.navio_revisao_tanques, app.navio_amostras TO labflow_app_web;
GRANT UPDATE (data_revisao, nome_arquivo) ON app.navio_revisoes TO labflow_app_web;
GRANT UPDATE (revisao_id) ON app.navio_amostras, app.navio_contra_amostras TO labflow_app_web;

COMMIT;
