-- Desfaz a 139: some a tabela dos desvios digitados e saem do histórico as linhas que ela criou (fonte 'Desvio em análise') e os
-- lotes de uma linha só que as trouxeram. ATENCAO: os desvios digitados no app se perdem. Backup antes; tire a aba do app antes.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 139_app_desvios_em_analise_desfazer.sql

BEGIN;

-- lotes criados na finalização (o CASCADE leva as linhas deles); depois, qualquer linha solta com a fonte nova
DELETE FROM app.importacoes_desvios i WHERE EXISTS (
    SELECT 1 FROM app.desvios_importados d WHERE d.importacao_id = i.id AND d.fonte = 'Desvio em análise'
);
DELETE FROM app.desvios_importados WHERE fonte = 'Desvio em análise';

DROP TRIGGER IF EXISTS desvios_em_analise_travar ON app.desvios_em_analise;
DROP FUNCTION IF EXISTS app.desvios_em_analise_travar();
DROP TABLE IF EXISTS app.desvios_em_analise;

DO $$
DECLARE nome text;
BEGIN
    FOR nome IN
        SELECT c.conname FROM pg_constraint c
        WHERE c.conrelid = 'app.desvios_importados'::regclass AND c.contype = 'c' AND pg_get_constraintdef(c.oid) LIKE '%fonte%'
    LOOP
        EXECUTE format('ALTER TABLE app.desvios_importados DROP CONSTRAINT %I', nome);
    END LOOP;
    ALTER TABLE app.desvios_importados
        ADD CONSTRAINT desvios_importados_fonte_check CHECK (fonte IN ('Desvio geral', 'Visão geral'));
END $$;

COMMIT;
