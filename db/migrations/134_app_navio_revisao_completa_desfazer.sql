-- Desfaz a 134. Ensaiar antes: quem já gravou nome com "/" ou 3 loads precisa ser tratado à mão (as restrições antigas voltam
-- como NOT VALID: valem para o que for gravado daqui para frente, sem reescrever o que já existe).
BEGIN;

ALTER TABLE app.navio_amostras DROP CONSTRAINT IF EXISTS navio_amostras_tq_navio_check;
ALTER TABLE app.navio_amostras ADD CONSTRAINT navio_amostras_tq_navio_check CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}$') NOT VALID;
ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_tq_navio_check;
ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_tq_navio_check CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}$') NOT VALID;
ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_loads_check;
ALTER TABLE app.navio_revisao_tanques ADD CONSTRAINT navio_revisao_tanques_loads_check CHECK (cardinality(loads) <= 2) NOT VALID;

ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_listas_check;
ALTER TABLE app.navio_revisao_tanques DROP CONSTRAINT IF EXISTS navio_revisao_tanques_posicao_check;
ALTER TABLE app.navio_revisao_tanques
    DROP COLUMN IF EXISTS origens, DROP COLUMN IF EXISTS tts, DROP COLUMN IF EXISTS itens,
    DROP COLUMN IF EXISTS vazio, DROP COLUMN IF EXISTS posicao;

COMMIT;
