-- 134 (N06/N07/N15, 02/12/2026): a revisão guarda tudo que o leitor lê, sem perder nada na gravação.
--  - posicao: onde o tanque está no PDF (pagina, x, y, largura, altura), para a planta repetir a folha;
--  - vazio: "Empty" (sem produto falso nem 0 t);
--  - itens / tts / origens: todos os valores lidos (itens com sufixo, ex.: "2548 SCL"); as colunas simples item, tt e origem
--    continuam com o 1º valor (compatibilidade);
--  - loads: até 3 (era 2);
--  - tq_navio: aceita nomes combinados separados por "/" (ex.: 2PF/2PA, OC/OP/OS), até 20 caracteres.
-- Idempotente. Não edita a 130 nem a 131. GRANT por coluna (o INSERT da tabela já cobre colunas novas; fica explícito).
BEGIN;

ALTER TABLE app.navio_revisao_tanques
    ADD COLUMN IF NOT EXISTS posicao jsonb,
    ADD COLUMN IF NOT EXISTS vazio   boolean NOT NULL DEFAULT false,
    ADD COLUMN IF NOT EXISTS itens    text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS tts      text[] NOT NULL DEFAULT '{}',
    ADD COLUMN IF NOT EXISTS origens  text[] NOT NULL DEFAULT '{}';

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'navio_revisao_tanques_posicao_check' AND conrelid = 'app.navio_revisao_tanques'::regclass) THEN
        ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_posicao_check CHECK (
            posicao IS NULL OR (jsonb_typeof(posicao) = 'object'
                AND posicao ?& ARRAY['pagina', 'x', 'y', 'largura', 'altura']
                AND jsonb_typeof(posicao -> 'pagina') = 'number' AND jsonb_typeof(posicao -> 'x') = 'number'
                AND jsonb_typeof(posicao -> 'y') = 'number' AND jsonb_typeof(posicao -> 'largura') = 'number'
                AND jsonb_typeof(posicao -> 'altura') = 'number'));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'navio_revisao_tanques_listas_check' AND conrelid = 'app.navio_revisao_tanques'::regclass) THEN
        ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_listas_check CHECK (
            cardinality(itens) <= 6 AND cardinality(tts) <= 6 AND cardinality(origens) <= 6);
    END IF;
END $$;

-- loads: até 3 (a restrição da 130 aceitava 2)
ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_loads_check;
ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_loads_check CHECK (cardinality(loads) <= 3);

-- nomes combinados: 1 a 6 nomes de até 6 letras/números separados por "/", no máximo 20 caracteres no total
ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_tq_navio_check;
ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_tq_navio_check
    CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}(/[0-9A-Za-z]{1,6}){0,5}$' AND length(tq_navio) <= 20);
ALTER TABLE app.navio_amostras DROP CONSTRAINT IF EXISTS navio_amostras_tq_navio_check;
ALTER TABLE app.navio_amostras ADD CONSTRAINT navio_amostras_tq_navio_check
    CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}(/[0-9A-Za-z]{1,6}){0,5}$' AND length(tq_navio) <= 20);

GRANT INSERT (posicao, vazio, itens, tts, origens) ON app.navio_revisao_tanques TO labflow_app_web;

COMMIT;
