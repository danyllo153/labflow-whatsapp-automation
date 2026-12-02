-- Desfaz a 125: o app volta a só ler e inserir nos resultados importados (o botão "Ajustar fábricas dos importados" para de gravar).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 125_app_ajustar_fabrica_importados_desfazer.sql

BEGIN;

REVOKE UPDATE (fabrica) ON app.resultados_importados, app.resultados_nfc_importados FROM labflow_app_web;

COMMIT;
