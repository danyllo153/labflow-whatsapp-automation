-- Desfaz a 124 (Tanquinhos de FCOJ, Swab SRK e os limites deles). Apaga o que o app gravou: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 124_app_tanquinhos_swab_srk_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.tanquinhos_fcoj;
DROP TABLE IF EXISTS app.swabs_srk_fcoj;
DROP TABLE IF EXISTS app.limites_fcoj_micro;

COMMIT;
