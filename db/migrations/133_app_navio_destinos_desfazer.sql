-- Desfaz a 133 (cadastro de Destinos dos navios). Apaga o cadastro: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 133_app_navio_destinos_desfazer.sql

BEGIN;

DO $$
BEGIN
    IF to_regclass('app.navio_revisao_tanques') IS NOT NULL THEN
        ALTER TABLE app.navio_revisao_tanques DROP COLUMN IF EXISTS destino_id;
    END IF;
END $$;

DROP TABLE IF EXISTS app.navio_destinos;

COMMIT;
