-- Desfaz a 129 (destinatários do e-mail do Relatório do dia). Apaga a lista cadastrada: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 129_app_email_destinatarios_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.email_destinatarios;

COMMIT;
