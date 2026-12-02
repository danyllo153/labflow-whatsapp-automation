-- 125 - app: ajustar a fábrica dos resultados já importados (leva 02/12, P20)
--
-- O botão "Ajustar fábricas dos importados" troca a fábrica de resultados já importados que vieram com nome fora do padrão
-- (ex.: "COM", que o Excel estragou, vira CON). O app só tinha SELECT e INSERT nas duas tabelas; agora também pode ALTERAR
-- só a coluna fábrica (nenhuma outra coluna). A API só aceita fábrica do cadastro ou vazio.
-- Idempotente (GRANT pode rodar de novo). Nenhuma migration anterior foi editada. Desfazer: 125_app_ajustar_fabrica_importados_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 125_app_ajustar_fabrica_importados.sql

BEGIN;

GRANT UPDATE (fabrica) ON app.resultados_importados, app.resultados_nfc_importados TO labflow_app_web;

COMMIT;
