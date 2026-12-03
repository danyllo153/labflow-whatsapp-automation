-- 130 — app: cadastro dos nossos navios, viagens e revisões (base da aba Navios; pedidos P08 e P11, tarefa N02, leva 02/12)
--
-- Desfazer: 130_app_navios_cadastro_desfazer.sql. Idempotente. Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 130_app_navios_cadastro.sql
--
-- O que já existia: public.navios (nome + viagem JUNTOS, uma linha por navio e viagem; é onde coletas, embarques e a caixa do
-- arquivo se penduram) e public.navio_apelidos (106). Eles NÃO mudam aqui. As tabelas novas ficam no schema app, com o prefixo
-- "navio_" (e "navios_nossos" para o cadastro, para não confundir com public.navios):
-- - app.navios_nossos: o navio como cadastro (nome atual, ativo). app.navio_nomes: os nomes antigos, com "até quando".
-- - app.navio_viagens: uma viagem do navio (destino, sigla, situação). A VIAGEM é o número de rastreio (laudos, caixas do
--   arquivo, laudo de FCOJ). NÃO existe código de amostra em sequência (decisão do Danyllo, 02/12).
-- - app.navio_revisoes: cada revisão da viagem (nº, data, quem cadastrou, nome do arquivo). UMA SÓ ATUAL por viagem. O arquivo em si
--   nunca é guardado. app.navio_revisao_tanques: uma linha por tanque do navio da revisão (TQ, produto, ton, loads, item, TT,
--   destino, fase, linha, origem).
-- - RLS ligada, com política só para o papel do app (sem USING (true)); o acesso fino é por cargo, no código da API.

BEGIN;

CREATE TABLE IF NOT EXISTS app.navios_nossos (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome        text NOT NULL CHECK (length(trim(nome)) BETWEEN 1 AND 40 AND nome = upper(trim(nome))),
    ativo       boolean NOT NULL DEFAULT true,
    criado_por  bigint REFERENCES public.usuarios (id),
    criado_em   timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS navios_nossos_nome_unico ON app.navios_nossos (nome);

CREATE TABLE IF NOT EXISTS app.navio_nomes (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    navio_id    bigint NOT NULL REFERENCES app.navios_nossos (id),
    nome        text NOT NULL CHECK (length(trim(nome)) BETWEEN 1 AND 40 AND nome = upper(trim(nome))),
    ate         date NOT NULL,   -- o nome valeu até esta data (a última vez que deixou de ser o atual)
    voltou_em   date,            -- preenchido quando o navio volta a ter este nome (ele deixa de ser "antigo"; o período fica)
    criado_por  bigint REFERENCES public.usuarios (id),
    criado_em   timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (navio_id, nome)
);
-- o mesmo nome antigo nunca fica em dois navios
CREATE UNIQUE INDEX IF NOT EXISTS navio_nomes_nome_unico ON app.navio_nomes (nome);

CREATE TABLE IF NOT EXISTS app.navio_viagens (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    navio_id    bigint NOT NULL REFERENCES app.navios_nossos (id),
    viagem      text NOT NULL CHECK (viagem ~ '^[0-9A-Za-z]{1,12}$'),   -- sem espaço; "01" e "1" são tratadas como a mesma no app
    destino     text CHECK (destino IS NULL OR length(trim(destino)) BETWEEN 1 AND 60),
    sigla       text CHECK (sigla IS NULL OR length(trim(sigla)) BETWEEN 1 AND 10),
    situacao    text NOT NULL DEFAULT 'em andamento' CHECK (situacao IN ('em andamento', 'encerrada')),
    criado_por  bigint REFERENCES public.usuarios (id),
    criado_em   timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (navio_id, viagem)
);

CREATE TABLE IF NOT EXISTS app.navio_revisoes (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    viagem_id     bigint NOT NULL REFERENCES app.navio_viagens (id),
    numero        smallint NOT NULL CHECK (numero BETWEEN 1 AND 99),
    data_revisao  date NOT NULL,
    atual         boolean NOT NULL DEFAULT true,
    cadastrada_por bigint NOT NULL REFERENCES public.usuarios (id),
    cadastrada_em timestamptz NOT NULL DEFAULT clock_timestamp(),
    nome_arquivo  text CHECK (nome_arquivo IS NULL OR (length(nome_arquivo) <= 255 AND nome_arquivo !~ '[/\]')),   -- só o nome, nunca o arquivo
    UNIQUE (viagem_id, numero)
);
-- duas revisões "atuais" na mesma viagem = erro
CREATE UNIQUE INDEX IF NOT EXISTS navio_revisoes_uma_atual ON app.navio_revisoes (viagem_id) WHERE atual;

CREATE TABLE IF NOT EXISTS app.navio_revisao_tanques (
    id          bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revisao_id  bigint NOT NULL REFERENCES app.navio_revisoes (id),
    tq_navio    text NOT NULL CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}$'),          -- 1C, 2P, 2S...
    produto     text CHECK (produto IS NULL OR length(trim(produto)) BETWEEN 1 AND 40),
    toneladas   numeric(12, 3) CHECK (toneladas >= 0),
    loads       text[] NOT NULL DEFAULT '{}' CHECK (cardinality(loads) <= 2),     -- 1 ou 2 loads (a revisão pode vir sem)
    item        text CHECK (item IS NULL OR length(trim(item)) BETWEEN 1 AND 20),  -- 129 = NFC
    tt          text CHECK (tt IS NULL OR length(trim(tt)) BETWEEN 1 AND 20),      -- o tanque terra que encheu este tanque
    destino     text CHECK (destino IS NULL OR length(trim(destino)) BETWEEN 1 AND 60),
    fase        smallint CHECK (fase BETWEEN 1 AND 99),
    linha       text CHECK (linha IS NULL OR length(trim(linha)) BETWEEN 1 AND 10),   -- só nos itens que não são NFC
    origem      text CHECK (origem IS NULL OR length(trim(origem)) BETWEEN 1 AND 40),
    UNIQUE (revisao_id, tq_navio)
);

-- o nome atual de um navio não pode ser nome antigo de outro, nem o contrário --------------------------------------------------
CREATE OR REPLACE FUNCTION app.navio_nome_livre() RETURNS trigger AS $$
BEGIN
    IF TG_TABLE_NAME = 'navios_nossos' THEN
        IF EXISTS (SELECT 1 FROM app.navio_nomes o WHERE o.nome = NEW.nome AND o.navio_id <> NEW.id AND o.voltou_em IS NULL) THEN
            RAISE EXCEPTION 'O nome % já é nome antigo de outro navio.', NEW.nome;
        END IF;
    ELSIF EXISTS (SELECT 1 FROM app.navios_nossos n WHERE n.nome = NEW.nome AND n.id <> NEW.navio_id) THEN
        RAISE EXCEPTION 'O nome % é o nome atual de outro navio.', NEW.nome;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SET search_path = pg_catalog, public, app;
DROP TRIGGER IF EXISTS navios_nossos_nome_livre ON app.navios_nossos;
CREATE TRIGGER navios_nossos_nome_livre BEFORE INSERT OR UPDATE OF nome ON app.navios_nossos
    FOR EACH ROW EXECUTE FUNCTION app.navio_nome_livre();
DROP TRIGGER IF EXISTS navio_nomes_nome_livre ON app.navio_nomes;
CREATE TRIGGER navio_nomes_nome_livre BEFORE INSERT ON app.navio_nomes
    FOR EACH ROW EXECUTE FUNCTION app.navio_nome_livre();

-- RLS: política só para o papel do app, sem USING (true) -------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['navios_nossos', 'navio_nomes', 'navio_viagens', 'navio_revisoes', 'navio_revisao_tanques'] LOOP
        EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS app_web ON app.%I', t);
        EXECUTE format('CREATE POLICY app_web ON app.%I FOR ALL TO labflow_app_web '
                       'USING (current_user = ''labflow_app_web'') WITH CHECK (current_user = ''labflow_app_web'')', t);
    END LOOP;
END $$;

-- UPDATE só nas colunas que precisam mudar (nunca quem cadastrou nem quando)
GRANT SELECT, INSERT ON app.navios_nossos, app.navio_nomes, app.navio_viagens, app.navio_revisoes, app.navio_revisao_tanques TO labflow_app_web;
GRANT UPDATE (nome, ativo) ON app.navios_nossos TO labflow_app_web;
GRANT UPDATE (ate, voltou_em) ON app.navio_nomes TO labflow_app_web;
GRANT UPDATE (destino, sigla, situacao) ON app.navio_viagens TO labflow_app_web;
GRANT UPDATE (atual) ON app.navio_revisoes TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

COMMIT;
