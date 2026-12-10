-- ATENCAO: este desfazer APAGA os laudos e as linhas do Historico gerados pelo app (desvios de drop/tanque concluidos).
-- Faca backup antes (scripts/backup-db.sh). Ao reaplicar a 153 eles voltam sozinhos, mas o laudo novo tem data/numero novos.
-- Desfaz a 153: tira o que o app gerou sozinho (linhas do Histórico e laudos ligados a desvio de drop ou de tanque) e as colunas.
-- Os desvios de origem não são tocados.

BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE app.desvios_em_analise DISABLE TRIGGER desvios_em_analise_travar;  -- o laudo finalizado é travado: só este desfazer o apaga
DELETE FROM app.desvios_em_analise WHERE origem_tipo IS NOT NULL;
ALTER TABLE app.desvios_em_analise ENABLE TRIGGER desvios_em_analise_travar;
DELETE FROM app.desvios_importados WHERE origem_tipo IS NOT NULL;
DELETE FROM app.importacoes_desvios i WHERE i.arquivo = 'Desvio concluído no app'
    AND NOT EXISTS (SELECT 1 FROM app.desvios_importados d WHERE d.importacao_id = i.id);

DROP INDEX IF EXISTS app.desvios_importados_origem;
DROP INDEX IF EXISTS app.desvios_em_analise_origem;
ALTER TABLE app.desvios_importados DROP CONSTRAINT IF EXISTS desvios_importados_origem_junta, DROP COLUMN IF EXISTS origem_id, DROP COLUMN IF EXISTS origem_tipo;
ALTER TABLE app.desvios_em_analise DROP CONSTRAINT IF EXISTS desvios_em_analise_origem_junta, DROP COLUMN IF EXISTS origem_id, DROP COLUMN IF EXISTS origem_tipo;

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
        ADD CONSTRAINT desvios_importados_fonte_check CHECK (fonte IN ('Desvio geral', 'Visão geral', 'Desvio em análise'));
END $$;

COMMIT;
