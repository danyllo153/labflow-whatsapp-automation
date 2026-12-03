-- Desfaz a 132 (anexos da viagem do navio). Apaga as ligações e os PDFs enviados: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 132_app_navio_anexos_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.navio_anexos;

COMMIT;
