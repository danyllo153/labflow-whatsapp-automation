-- Desfaz a 126: somem as tabelas do histórico de desvios importado e a foto dele na Lixeira. ATENCAO: os desvios importados se perdem.
-- Backup antes. Se o app já lê o histórico, tire isso do app antes.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 126_app_desvios_historico_desfazer.sql

BEGIN;

DELETE FROM app.lixeira WHERE tipo = 'importacoes_desvios';
DELETE FROM app.lixeira_tipos WHERE tipo = 'importacoes_desvios';
DROP TABLE IF EXISTS app.desvios_importados;
DROP TABLE IF EXISTS app.importacoes_desvios;

COMMIT;
