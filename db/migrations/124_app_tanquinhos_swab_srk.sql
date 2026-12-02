-- 124 — app: Tanquinhos de FCOJ (Contagem e B.L) e Swab SRK (C.T e B.L, diluição 1 como padrão) + limites com vigência
--
-- Faixa do app (050–099) estendida pela leva de 02/12/2026 (reserva 120–125 do plano do lab). Pedidos P18 e P19 do Danyllo.
-- Desfazer: 124_app_tanquinhos_swab_srk_desfazer.sql. Idempotente (pode rodar de novo sem erro). Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 124_app_tanquinhos_swab_srk.sql
--
-- - tanquinhos_fcoj: uma amostra de tanquinho (identificação livre, data da coleta, Contagem e B.L). Contagem e B.L podem
--   ser lidos em dias diferentes, então cada um é opcional (pelo menos um na criação); o app só preenche o que está vazio.
-- - swabs_srk_fcoj: um swab (ponto/local, data, C.T e B.L e a diluição, 1 por padrão).
-- - limites_fcoj_micro: o alerta e a ação (o limite, no Swab SRK) de cada análise e parâmetro, com VIGÊNCIA: o valor vale
--   da data de vigência em diante e o anterior continua na tabela (histórico). A tabela nasce VAZIA: os números reais não
--   ficam no repositório (público); o Admin digita em Admin › Limites. Sem limite cadastrado, o app não pinta o resultado
--   de verde nem de vermelho.
-- - RLS ligada, com uma política só para o papel do app (o acesso fino é por cargo, no código da API).

BEGIN;

CREATE TABLE IF NOT EXISTS app.tanquinhos_fcoj (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identificacao  text NOT NULL CHECK (length(trim(identificacao)) BETWEEN 1 AND 40),
    coletado_em    date NOT NULL,
    ct             numeric(12, 2) CHECK (ct >= 0),
    bl             numeric(12, 2) CHECK (bl >= 0),
    registrado_por bigint NOT NULL REFERENCES usuarios (id),
    registrado_em  timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (ct IS NOT NULL OR bl IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS tanquinhos_fcoj_por_data ON app.tanquinhos_fcoj (coletado_em DESC, id DESC);

CREATE TABLE IF NOT EXISTS app.swabs_srk_fcoj (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    identificacao  text NOT NULL CHECK (length(trim(identificacao)) BETWEEN 1 AND 40),
    coletado_em    date NOT NULL,
    diluicao       integer NOT NULL DEFAULT 1 CHECK (diluicao BETWEEN 1 AND 100000),
    ct             numeric(12, 2) CHECK (ct >= 0),
    bl             numeric(12, 2) CHECK (bl >= 0),
    registrado_por bigint NOT NULL REFERENCES usuarios (id),
    registrado_em  timestamptz NOT NULL DEFAULT clock_timestamp(),
    CHECK (ct IS NOT NULL OR bl IS NOT NULL)
);
CREATE INDEX IF NOT EXISTS swabs_srk_fcoj_por_data ON app.swabs_srk_fcoj (coletado_em DESC, id DESC);

CREATE TABLE IF NOT EXISTS app.limites_fcoj_micro (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    analise    text NOT NULL CHECK (analise IN ('tanquinho', 'swab_srk')),
    parametro  text NOT NULL CHECK (parametro IN ('ct', 'bl')),
    nivel      text NOT NULL CHECK (nivel IN ('alerta', 'acao')),   -- no Swab SRK, 'acao' é o "limite"
    valor      numeric(12, 2) NOT NULL CHECK (valor >= 0),
    vigencia   date NOT NULL,                                       -- vale desta data em diante
    criado_por bigint REFERENCES usuarios (id),
    criado_em  timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (analise, parametro, nivel, vigencia)
);
-- (sem INSERT: a tabela nasce vazia, de propósito)

ALTER TABLE app.tanquinhos_fcoj ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.swabs_srk_fcoj ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.limites_fcoj_micro ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS app_web ON app.tanquinhos_fcoj;
CREATE POLICY app_web ON app.tanquinhos_fcoj FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_web ON app.swabs_srk_fcoj;
CREATE POLICY app_web ON app.swabs_srk_fcoj FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_web ON app.limites_fcoj_micro;
CREATE POLICY app_web ON app.limites_fcoj_micro FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);

-- sem DELETE: o histórico dos limites e as amostras não se apagam pelo app
GRANT SELECT, INSERT, UPDATE ON app.tanquinhos_fcoj, app.swabs_srk_fcoj, app.limites_fcoj_micro TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

COMMIT;
