-- 131 — app: amostras do navio, ligação das coletas antigas com a viagem e tanque terra prévia/definitivo (tarefa N02, leva 02/12)
--
-- Depende da 130. Desfazer: 131_app_navios_amostras_ligacoes_desfazer.sql. Idempotente. Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 131_app_navios_amostras_ligacoes.sql
--
-- - app.navio_amostras: uma linha por amostra do navio. NÃO há código em sequência: a amostra se identifica por
--   VIAGEM + tanque do navio + análise (Normal/Stress) (+ "numero", de 1 a 5, quando um tanque não-NFC tem várias).
--   "fora da revisão atual" vale só para coleta de tanque do navio. coleta_id liga à coleta registrada (nula até coletar).
-- - Coluna navio_viagem_id (NULA) em public.coletas, public.embarques, public.arquivo_navios e app.coletas_agua_consumo.
--   A água de consumo do navio só guarda o nome (sem viagem): a coluna existe, mas nenhuma antiga é ligada.
--   app.navio_ligar_antigas(viagem): liga as antigas por nome (atual, antigo ou apelido da 106) + viagem; o que não bate fica nulo.
-- - Coleta de tanque terra: tipo_tt 'previa' ou 'definitivo' (NULO nas antigas = "sem tipo", valem como antes). A prévia pode virar
--   definitiva (grava quem e quando) e nunca volta. Definitivo exige o navio de destino (navio_viagem_id); prévia não tem destino.
-- - app.navio_tt_ligacoes: o tanque da revisão que o TT encheu (só rastreio, não cria amostra do navio).

BEGIN;

CREATE TABLE IF NOT EXISTS app.navio_amostras (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    viagem_id     bigint NOT NULL REFERENCES app.navio_viagens (id),
    tq_navio      text NOT NULL CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}$'),
    tipo          text NOT NULL CHECK (tipo IN ('Normal', 'Stress')),
    numero        smallint NOT NULL DEFAULT 1 CHECK (numero BETWEEN 1 AND 5),
    tt            text CHECK (tt IS NULL OR length(trim(tt)) BETWEEN 1 AND 20),
    item          text CHECK (item IS NULL OR length(trim(item)) BETWEEN 1 AND 20),
    linha         text CHECK (linha IS NULL OR length(trim(linha)) BETWEEN 1 AND 10),
    revisao_id    bigint NOT NULL REFERENCES app.navio_revisoes (id),   -- a revisão em que a amostra nasceu
    fora_da_revisao_atual boolean NOT NULL DEFAULT false,
    coleta_id     bigint REFERENCES public.coletas (id),
    criado_em     timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (viagem_id, tq_navio, tipo, numero)
);
CREATE INDEX IF NOT EXISTS navio_amostras_por_coleta ON app.navio_amostras (coleta_id) WHERE coleta_id IS NOT NULL;

-- ligação das coletas e embarques antigos com a viagem --------------------------------------------------------------------
ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS navio_viagem_id bigint REFERENCES app.navio_viagens (id);
ALTER TABLE public.embarques ADD COLUMN IF NOT EXISTS navio_viagem_id bigint REFERENCES app.navio_viagens (id);
ALTER TABLE public.arquivo_navios ADD COLUMN IF NOT EXISTS navio_viagem_id bigint REFERENCES app.navio_viagens (id);
ALTER TABLE app.coletas_agua_consumo ADD COLUMN IF NOT EXISTS navio_viagem_id bigint REFERENCES app.navio_viagens (id);
CREATE INDEX IF NOT EXISTS coletas_por_navio_viagem ON public.coletas (navio_viagem_id) WHERE navio_viagem_id IS NOT NULL;
CREATE INDEX IF NOT EXISTS embarques_por_navio_viagem ON public.embarques (navio_viagem_id) WHERE navio_viagem_id IS NOT NULL;

-- tanque terra: prévia × definitivo --------------------------------------------------------------------------------------
ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS tipo_tt text;
ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS virou_definitiva_em timestamptz;
ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS virou_definitiva_por bigint REFERENCES public.usuarios (id);

DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'coletas_tipo_tt_check' AND conrelid = 'public.coletas'::regclass) THEN
        ALTER TABLE public.coletas ADD CONSTRAINT coletas_tipo_tt_check CHECK (
            tipo_tt IS NULL OR (origem = 'terra' AND tipo_tt IN ('previa', 'definitivo')));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'coletas_tt_destino_check' AND conrelid = 'public.coletas'::regclass) THEN
        -- definitivo exige o navio de destino; prévia não tem; sem tipo (antigas) fica livre
        ALTER TABLE public.coletas ADD CONSTRAINT coletas_tt_destino_check CHECK (
            tipo_tt IS NULL OR (tipo_tt = 'definitivo') = (navio_viagem_id IS NOT NULL));
    END IF;
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conname = 'coletas_virou_definitiva_check' AND conrelid = 'public.coletas'::regclass) THEN
        ALTER TABLE public.coletas ADD CONSTRAINT coletas_virou_definitiva_check CHECK (
            (virou_definitiva_em IS NULL) = (virou_definitiva_por IS NULL) AND (virou_definitiva_em IS NULL OR tipo_tt = 'definitivo'));
    END IF;
END $$;

-- prévia -> definitiva grava quem e quando; definitiva nunca volta a prévia ----------------------------------------------------
CREATE OR REPLACE FUNCTION public.coletas_tt_virar_definitiva() RETURNS trigger AS $$
BEGIN
    IF OLD.tipo_tt = 'definitivo' AND NEW.tipo_tt IS DISTINCT FROM 'definitivo' THEN
        RAISE EXCEPTION 'Tanque terra definitivo não volta a prévia.';
    END IF;
    IF OLD.tipo_tt = 'previa' AND NEW.tipo_tt = 'definitivo' THEN
        IF NEW.virou_definitiva_por IS NULL THEN
            RAISE EXCEPTION 'Informe quem transformou a prévia em definitiva.';
        END IF;
        NEW.virou_definitiva_em := clock_timestamp();
    ELSIF OLD.virou_definitiva_em IS NOT NULL THEN
        NEW.virou_definitiva_em := OLD.virou_definitiva_em;      -- o registro de quem e quando não se reescreve
        NEW.virou_definitiva_por := OLD.virou_definitiva_por;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SET search_path = pg_catalog, public, app;
DROP TRIGGER IF EXISTS coletas_tt_virar_definitiva ON public.coletas;
CREATE TRIGGER coletas_tt_virar_definitiva BEFORE UPDATE OF tipo_tt, navio_viagem_id, virou_definitiva_em, virou_definitiva_por
    ON public.coletas FOR EACH ROW EXECUTE FUNCTION public.coletas_tt_virar_definitiva();

-- ligação TT -> tanque do navio (só rastreio) -----------------------------------------------------------------------------------
CREATE TABLE IF NOT EXISTS app.navio_tt_ligacoes (
    id                bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    revisao_tanque_id bigint NOT NULL REFERENCES app.navio_revisao_tanques (id),
    coleta_id         bigint NOT NULL REFERENCES public.coletas (id),   -- a coleta do tanque terra
    ligado_por        bigint NOT NULL REFERENCES public.usuarios (id),
    ligado_em         timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (revisao_tanque_id, coleta_id)
);

-- liga as antigas por nome + viagem (nome atual, antigo ou apelido da 106; zeros à esquerda da viagem não contam) -------------------
CREATE OR REPLACE FUNCTION app.navio_ligar_antigas(p_viagem_id bigint) RETURNS integer AS $$
DECLARE v_viagem text; v_nomes text[]; n_col integer; n_emb integer; n_arq integer;
BEGIN
    SELECT regexp_replace(v.viagem, '^0+(?=.)', ''), ARRAY(
               SELECT x.nome FROM app.navios_nossos x WHERE x.id = v.navio_id
               UNION SELECT o.nome FROM app.navio_nomes o WHERE o.navio_id = v.navio_id)
      INTO v_viagem, v_nomes FROM app.navio_viagens v WHERE v.id = p_viagem_id;
    IF v_viagem IS NULL THEN RAISE EXCEPTION 'Viagem não encontrada.'; END IF;
    IF EXISTS (SELECT 1 FROM app.navios_nossos x JOIN app.navio_viagens v ON v.id = p_viagem_id
               WHERE x.nome = ANY (v_nomes) AND x.id <> v.navio_id)
       OR EXISTS (SELECT 1 FROM app.navio_nomes o JOIN app.navio_viagens v ON v.id = p_viagem_id
                  WHERE o.nome = ANY (v_nomes) AND o.navio_id <> v.navio_id) THEN
        RAISE EXCEPTION 'O nome do navio bate com mais de um navio cadastrado: nada foi ligado.';
    END IF;
    v_nomes := ARRAY(SELECT unnest(v_nomes) UNION SELECT a.apelido FROM public.navio_apelidos a WHERE a.nome = ANY (v_nomes));

    UPDATE public.coletas c SET navio_viagem_id = p_viagem_id FROM public.navios n
     WHERE c.navio_id = n.id AND c.origem = 'navio' AND c.navio_viagem_id IS NULL
       AND upper(trim(n.nome)) = ANY (v_nomes) AND regexp_replace(trim(n.viagem), '^0+(?=.)', '') = v_viagem;
    GET DIAGNOSTICS n_col = ROW_COUNT;
    UPDATE public.embarques e SET navio_viagem_id = p_viagem_id FROM public.navios n
     WHERE e.navio_id = n.id AND e.navio_viagem_id IS NULL
       AND upper(trim(n.nome)) = ANY (v_nomes) AND regexp_replace(trim(n.viagem), '^0+(?=.)', '') = v_viagem;
    GET DIAGNOSTICS n_emb = ROW_COUNT;
    UPDATE public.arquivo_navios a SET navio_viagem_id = p_viagem_id
     WHERE a.navio_viagem_id IS NULL
       AND upper(trim(a.navio)) = ANY (v_nomes) AND regexp_replace(trim(a.viagem), '^0+(?=.)', '') = v_viagem;
    GET DIAGNOSTICS n_arq = ROW_COUNT;
    RETURN n_col + n_emb + n_arq;
END;
$$ LANGUAGE plpgsql SET search_path = pg_catalog, public, app;
REVOKE ALL ON FUNCTION app.navio_ligar_antigas(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.navio_ligar_antigas(bigint) TO labflow_app_web;

-- RLS e GRANT (papel do app, sem USING (true)) -----------------------------------------------------------------------------------
DO $$
DECLARE t text;
BEGIN
    FOREACH t IN ARRAY ARRAY['navio_amostras', 'navio_tt_ligacoes'] LOOP
        EXECUTE format('ALTER TABLE app.%I ENABLE ROW LEVEL SECURITY', t);
        EXECUTE format('DROP POLICY IF EXISTS app_web ON app.%I', t);
        EXECUTE format('CREATE POLICY app_web ON app.%I FOR ALL TO labflow_app_web '
                       'USING (current_user = ''labflow_app_web'') WITH CHECK (current_user = ''labflow_app_web'')', t);
    END LOOP;
END $$;
GRANT SELECT, INSERT ON app.navio_amostras TO labflow_app_web;
GRANT UPDATE (coleta_id, fora_da_revisao_atual) ON app.navio_amostras TO labflow_app_web;
GRANT SELECT, INSERT, DELETE ON app.navio_tt_ligacoes TO labflow_app_web;
GRANT UPDATE (navio_viagem_id) ON public.coletas, public.embarques, public.arquivo_navios, app.coletas_agua_consumo TO labflow_app_web;
GRANT UPDATE (tipo_tt, virou_definitiva_por) ON public.coletas TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

COMMIT;
