-- Desfaz a 123: apaga as colunas temp_painel e temp_field e volta a regra "Ok não guarda número".
-- ATENÇÃO: a temperatura das leituras Ok novas é apagada (a coluna temperatura volta a ficar vazia nas Ok). Backup antes.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 123_app_estufas_painel_field_desfazer.sql

BEGIN;

ALTER TABLE app.leituras_estufa DROP CONSTRAINT IF EXISTS leituras_estufa_painel_field;
UPDATE app.leituras_estufa SET temperatura = NULL WHERE ok AND temperatura IS NOT NULL;
ALTER TABLE app.leituras_estufa DROP COLUMN IF EXISTS temp_painel;
ALTER TABLE app.leituras_estufa DROP COLUMN IF EXISTS temp_field;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint
                   WHERE conrelid = 'app.leituras_estufa'::regclass AND conname = 'leituras_estufa_ok_sem_numero') THEN
        ALTER TABLE app.leituras_estufa ADD CONSTRAINT leituras_estufa_ok_sem_numero CHECK (NOT ok OR temperatura IS NULL);
    END IF;
END $$;

COMMIT;
