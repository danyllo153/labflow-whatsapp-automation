-- 153 — o desvio concluído no app (drop ou tanque) entra sozinho no Histórico de desvios e na aba Laudo
--
-- Antes só o "Desvio em análise" digitado à mão virava laudo e entrava no Histórico (139). O desvio de drop (e o de tanque) fechado
-- pelo fluxo normal ficava de fora. Agora a API gera, ao concluir, uma linha no Histórico (app.desvios_importados) e um laudo
-- finalizado (app.desvios_em_analise), os dois ligados ao desvio de origem por origem_tipo + origem_id (sem chave estrangeira:
-- a Lixeira apaga e restaura o desvio de origem). Excluir o desvio na Lixeira esconde o laudo e a linha do Histórico (a API
-- confere se a origem ainda existe); restaurar traz de volta. Nada é apagado aqui.
-- Desfazer: 153_desvios_do_app_no_historico_desfazer.sql.

BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE app.desvios_importados
    ADD COLUMN IF NOT EXISTS origem_tipo text CHECK (origem_tipo IS NULL OR origem_tipo IN ('drop', 'tanque')),
    ADD COLUMN IF NOT EXISTS origem_id   bigint;
CREATE UNIQUE INDEX IF NOT EXISTS desvios_importados_origem ON app.desvios_importados (origem_tipo, origem_id) WHERE origem_tipo IS NOT NULL;

ALTER TABLE app.desvios_em_analise
    ADD COLUMN IF NOT EXISTS origem_tipo text CHECK (origem_tipo IS NULL OR origem_tipo IN ('drop', 'tanque')),
    ADD COLUMN IF NOT EXISTS origem_id   bigint;
CREATE UNIQUE INDEX IF NOT EXISTS desvios_em_analise_origem ON app.desvios_em_analise (origem_tipo, origem_id) WHERE origem_tipo IS NOT NULL;

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'desvios_importados_origem_junta' AND conrelid = 'app.desvios_importados'::regclass) THEN
        ALTER TABLE app.desvios_importados ADD CONSTRAINT desvios_importados_origem_junta CHECK ((origem_tipo IS NULL) = (origem_id IS NULL));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'desvios_em_analise_origem_junta' AND conrelid = 'app.desvios_em_analise'::regclass) THEN
        ALTER TABLE app.desvios_em_analise ADD CONSTRAINT desvios_em_analise_origem_junta CHECK ((origem_tipo IS NULL) = (origem_id IS NULL));
    END IF;
END $$;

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
        ADD CONSTRAINT desvios_importados_fonte_check
        CHECK (fonte IN ('Desvio geral', 'Visão geral', 'Desvio em análise', 'Desvio concluído no app'));
END $$;

COMMIT;
