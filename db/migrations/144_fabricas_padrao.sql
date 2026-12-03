-- 144: as seis fábricas travadas (decisão de 14/10) passam a existir sempre no cadastro `fabricas`.
-- Causa do bug: a tabela só ganhava uma fábrica quando um load dela era registrado; no laboratório só existiam AQA e CON, e os quadros
-- "Fábricas fora do padrão do sistema" (importações de resultados, desvios, etc.) listam as opções a partir dessa tabela. Sem COL, UCH,
-- ITA e TMG ali, não dava para escolhê-las nem guardar o apelido (que aponta para fabricas.id).
-- Só insere o que falta (ON CONFLICT DO NOTHING); nada existente muda. Desfazer: 144_fabricas_padrao_desfazer.sql. Idempotente.
BEGIN;

INSERT INTO fabricas (nome) VALUES ('AQA'), ('CON'), ('COL'), ('UCH'), ('ITA'), ('TMG') ON CONFLICT (nome) DO NOTHING;

COMMIT;
