-- Desfaz a 143_app_pendencias_proximo_turno.sql: apaga a tabela das pendências para o próximo turno. Backup antes (apaga o que foi passado).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 143_app_pendencias_proximo_turno_desfazer.sql

BEGIN;

DROP TRIGGER IF EXISTS pendencias_turno_travar ON app.pendencias_turno;
DROP FUNCTION IF EXISTS app.pendencias_turno_travar();
DROP TABLE IF EXISTS app.pendencias_turno;

COMMIT;
