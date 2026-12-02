-- 124 — app: Tanquinhos de FCOJ (Bomba 0 a 5, com Swab opcional em cada uma), laudo e limites com vigência
--
-- Pedidos P18 e P19 e correções do Danyllo de 02/12/2026 (leva do lab, tarefa C19). Desfazer: 124_app_tanquinhos_fcoj_desfazer.sql.
-- Idempotente (pode rodar de novo). Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 124_app_tanquinhos_fcoj.sql
--
-- - tanquinhos_fcoj: uma coleta (a data). tanquinhos_bombas: uma linha por bomba marcada (0 a 5), com a marca "Swab" e os
--   resultados C.T 48h, B.L 72h e B.L 120h (lidos em dias diferentes: cada um é opcional e só se preenche o que está vazio).
--   O Swab SRK não é tela nem tabela à parte: é a marca "Swab" da bomba.
-- - tanquinhos_laudo: o lugar de cada linha no laudo "tanquinhos-fcoj", que usa o modelo do Recebimento FCOJ (como o
--   Recebimento NFC): Lote "B Ø", "B I"... "B V"; Observação "SWAB" na bomba com Swab.
-- - limites_fcoj_micro: alerta e ação (C.T e B.L) do Tanquinho e do Swab SRK, com VIGÊNCIA (vale da data em diante; o antigo
--   fica no histórico). Nasce VAZIA: os números reais não ficam no repositório (público); o Admin digita em Admin › Limites.
--   Sem limite cadastrado, o resultado não fica verde nem vermelho.
-- - RLS ligada, com uma política só para o papel do app (o acesso fino é por cargo, no código da API).

BEGIN;

CREATE TABLE IF NOT EXISTS app.tanquinhos_fcoj (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    coletado_em    date NOT NULL,
    registrado_por bigint NOT NULL REFERENCES usuarios (id),
    registrado_em  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS tanquinhos_fcoj_por_data ON app.tanquinhos_fcoj (coletado_em DESC, id DESC);

CREATE TABLE IF NOT EXISTS app.tanquinhos_bombas (
    id           bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tanquinho_id bigint NOT NULL REFERENCES app.tanquinhos_fcoj (id),
    bomba        smallint NOT NULL CHECK (bomba BETWEEN 0 AND 5),
    swab         boolean NOT NULL DEFAULT false,
    ct48         numeric(12, 2) CHECK (ct48 >= 0),
    bl72         numeric(12, 2) CHECK (bl72 >= 0),
    bl120        numeric(12, 2) CHECK (bl120 >= 0),
    lido_por     bigint REFERENCES usuarios (id),
    lido_em      timestamptz,
    UNIQUE (tanquinho_id, bomba)
);

CREATE TABLE IF NOT EXISTS app.tanquinhos_laudo (
    bomba_id    bigint PRIMARY KEY REFERENCES app.tanquinhos_bombas (id),
    pagina_id   bigint NOT NULL,   -- app.paginas_laudo.id, sem chave estrangeira: a Lixeira (114) não conhece esta tabela e não pode tropeçar nela
    incluido_em timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS tanquinhos_laudo_pagina ON app.tanquinhos_laudo (pagina_id);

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
-- (sem INSERT nos limites: a tabela nasce vazia, de propósito)

-- o nome do laudo entra na lista de laudos permitidos (a lista atual é lida do banco, sem repetir as das migrations antigas)
DO $$
DECLARE d text;
BEGIN
    SELECT pg_get_constraintdef(oid) INTO d FROM pg_constraint
    WHERE conname = 'paginas_laudo_laudo_check' AND conrelid = 'app.paginas_laudo'::regclass;
    IF d NOT LIKE '%tanquinhos-fcoj%' THEN
        IF d NOT LIKE '%''recebimento-fcoj''::text,%' THEN RAISE EXCEPTION 'lista de laudos inesperada: %', d; END IF;
        EXECUTE 'ALTER TABLE app.paginas_laudo DROP CONSTRAINT paginas_laudo_laudo_check';
        EXECUTE 'ALTER TABLE app.paginas_laudo ADD CONSTRAINT paginas_laudo_laudo_check '
             || replace(d, '''recebimento-fcoj''::text,', '''recebimento-fcoj''::text, ''tanquinhos-fcoj''::text,');
    END IF;
END $$;

ALTER TABLE app.tanquinhos_fcoj ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tanquinhos_bombas ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.tanquinhos_laudo ENABLE ROW LEVEL SECURITY;
ALTER TABLE app.limites_fcoj_micro ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS app_web ON app.tanquinhos_fcoj;
CREATE POLICY app_web ON app.tanquinhos_fcoj FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_web ON app.tanquinhos_bombas;
CREATE POLICY app_web ON app.tanquinhos_bombas FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_web ON app.tanquinhos_laudo;
CREATE POLICY app_web ON app.tanquinhos_laudo FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);
DROP POLICY IF EXISTS app_web ON app.limites_fcoj_micro;
CREATE POLICY app_web ON app.limites_fcoj_micro FOR ALL TO labflow_app_web USING (true) WITH CHECK (true);

-- sem DELETE: o histórico dos limites e as coletas não se apagam pelo app; o laudo só troca de folha (UPDATE de pagina_id)
GRANT SELECT, INSERT ON app.tanquinhos_fcoj TO labflow_app_web;
GRANT SELECT, INSERT, UPDATE ON app.tanquinhos_bombas, app.limites_fcoj_micro TO labflow_app_web;
GRANT SELECT, INSERT ON app.tanquinhos_laudo TO labflow_app_web;
GRANT UPDATE (pagina_id) ON app.tanquinhos_laudo TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

COMMIT;
