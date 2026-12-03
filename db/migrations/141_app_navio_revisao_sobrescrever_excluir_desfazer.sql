-- Desfaz a 141: o app volta a não poder apagar revisão, tanque de revisão nem amostra, nem trocar a data da revisão.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 141_app_navio_revisao_sobrescrever_excluir_desfazer.sql
BEGIN;

REVOKE DELETE ON app.navio_revisoes, app.navio_revisao_tanques, app.navio_amostras FROM labflow_app_web;
REVOKE UPDATE (data_revisao, nome_arquivo) ON app.navio_revisoes FROM labflow_app_web;
REVOKE UPDATE (revisao_id) ON app.navio_amostras, app.navio_contra_amostras FROM labflow_app_web;

DROP POLICY IF EXISTS app_web_sem_apagar_coletada ON app.navio_amostras;

COMMIT;
