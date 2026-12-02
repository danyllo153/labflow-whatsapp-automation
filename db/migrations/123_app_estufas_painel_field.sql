-- 123 — app: temperatura do Painel e do Field nas estufas (no lugar de OK / Não OK)
--
-- Pedido do Danyllo de 02/12/2026 (P07): "Sup." vira "Painel"; "Field" é o app de temperatura em tempo real. Os dois valores são
-- digitados (obrigatórios) e comparados com a MESMA faixa cadastrada da estufa (verde dentro, vermelho fora); diferença maior que 1
-- entre os dois pede "Chamar técnico". Faixas e valores reais ficam só no banco (nada no repositório).
--
-- O que muda em app.leituras_estufa:
--   * temp_painel e temp_field (numeric(4,1), nulas): os dois números da conferência, gravados nas duas linhas (Supervisório = Painel,
--     Field chart = Field). Nulas nas leituras antigas (OK / Não OK), que continuam legíveis do jeito que estavam.
--   * a regra "Ok não guarda número" sai: a leitura nova guarda a temperatura digitada e ok = dentro da faixa.
-- Idempotente. Nenhuma migration anterior foi editada. Desfazer: 123_app_estufas_painel_field_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 123_app_estufas_painel_field.sql

BEGIN;

ALTER TABLE app.leituras_estufa ADD COLUMN IF NOT EXISTS temp_painel numeric(4, 1);
ALTER TABLE app.leituras_estufa ADD COLUMN IF NOT EXISTS temp_field numeric(4, 1);

-- tira a regra "ok => sem temperatura" (a da 055, sem nome fixo); a regra "não ok => com temperatura" continua
DO $$
DECLARE
    r record;
BEGIN
    FOR r IN SELECT conname FROM pg_constraint
             WHERE conrelid = 'app.leituras_estufa'::regclass AND contype = 'c'
               AND pg_get_constraintdef(oid) ILIKE '%NOT ok%temperatura IS NULL%' LOOP
        EXECUTE format('ALTER TABLE app.leituras_estufa DROP CONSTRAINT %I', r.conname);
    END LOOP;
END $$;

-- as duas temperaturas andam juntas: ou as duas vêm preenchidas (leitura nova) ou nenhuma (leitura antiga)
ALTER TABLE app.leituras_estufa DROP CONSTRAINT IF EXISTS leituras_estufa_painel_field;
ALTER TABLE app.leituras_estufa ADD CONSTRAINT leituras_estufa_painel_field
    CHECK ((temp_painel IS NULL) = (temp_field IS NULL));

COMMIT;
