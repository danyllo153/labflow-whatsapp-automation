-- Desfaz a 128. ATENCAO: somem as coletas semanais criadas por importação de pH e CRL (e as linhas delas), os lotes de importação e as
-- entradas da Lixeira desses lotes. Coleta digitada à mão não é tocada. Backup antes.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 128_app_importar_agua_fq_desfazer.sql

BEGIN;

DELETE FROM app.lixeira WHERE tipo = 'importacoes_agua_fq';
DELETE FROM app.lixeira_tipos WHERE tipo = 'importacoes_agua_fq';

DELETE FROM app.resultados_agua_consumo r USING app.coletas_agua_consumo c WHERE r.coleta_id = c.id AND c.importacao_id IS NOT NULL;
DELETE FROM app.coletas_agua_consumo WHERE importacao_id IS NOT NULL;

DROP INDEX IF EXISTS app.coletas_agua_consumo_fq_importada_dia;
DROP INDEX IF EXISTS app.coletas_agua_consumo_importacao;
ALTER TABLE app.coletas_agua_consumo DROP COLUMN IF EXISTS importacao_id;
DROP TABLE IF EXISTS app.importacoes_agua_fq;

COMMIT;
