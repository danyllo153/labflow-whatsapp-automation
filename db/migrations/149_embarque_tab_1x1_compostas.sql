-- 149 — Embarque FCOJ: a mesma amostra pode estar em DUAS compostas, desde que as compostas façam análises diferentes
-- (TAB individual 1x1 + Coliformes/Howard em grupos de até 5). Regra do laboratório: destino do tanque com "TAB individual"
-- (app.navio_destinos.tab_individual) faz o TAB uma composta por amostra; Coliformes e Howard seguem em compostas de até 5, nas MESMAS amostras.
-- Antes disso era impossível: composta_lotes.embarque_amostra_id era UNIQUE (008).
-- Desfazer: 149_embarque_tab_1x1_compostas_desfazer.sql (só volta o UNIQUE se nenhuma amostra estiver em 2 compostas). Idempotente.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 149_embarque_tab_1x1_compostas.sql
--
-- O que muda
--   * tira o UNIQUE de composta_lotes.embarque_amostra_id (fica um índice comum) e põe UNIQUE (composta_id, embarque_amostra_id),
--     que o 008 deixou sem chave primária (a amostra não repete dentro da MESMA composta).
--   * a análise da composta é a marca de app.compostas_testes (081: tab, coliformes, howard) mais os testes que ela já tem. Composta
--     do embarque SEM marca (as de antes) conta como Coliformes + Howard (a regra da 081). composta_analises(composta) devolve essa lista.
--   * regra nova (no banco, vale para qualquer caminho): a amostra não pode estar em duas compostas que tenham a MESMA análise.
--     Trigger em app.compostas_testes (ao marcar/desmarcar) e em composta_lotes (ao ligar a amostra a uma composta já marcada).
--     Composta do embarque sem marca e sem teste é conferida pela regra padrão (Coliformes + Howard). Trigger também em testes
--     (registrar TAB/Coliformes/Howard numa composta). Recusa com RAISE EXCEPTION em português.
--   * criar_compostas_embarque_analises(...): como a criar_compostas_embarque (103), mas recebe tab/coliformes/howard, grava a marca
--     NA MESMA transação e só recusa a amostra que já está em composta com a mesma análise. A criar_compostas_embarque de 6 argumentos
--     (usada pelo comando do bot, 069) NÃO muda: continua recusando amostra que já está em qualquer composta.
--   * vw_compostas e as visões de BI não mudam: agrupam por composta (uma linha por composta), então amostra em 2 compostas gera 2 linhas.

BEGIN;
SET LOCAL lock_timeout = '3s';

-- 1) o UNIQUE de 1 amostra = 1 composta sai
DO $$
DECLARE c record;
BEGIN
    FOR c IN SELECT con.conname FROM pg_constraint con
             WHERE con.conrelid = 'public.composta_lotes'::regclass AND con.contype = 'u'
               AND con.conkey = ARRAY[(SELECT attnum FROM pg_attribute WHERE attrelid = 'public.composta_lotes'::regclass AND attname = 'embarque_amostra_id')]
    LOOP
        EXECUTE format('ALTER TABLE public.composta_lotes DROP CONSTRAINT %I', c.conname);
    END LOOP;
END $$;
CREATE INDEX IF NOT EXISTS composta_lotes_embarque_amostra_idx ON public.composta_lotes (embarque_amostra_id) WHERE embarque_amostra_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS composta_lotes_composta_amostra_key ON public.composta_lotes (composta_id, embarque_amostra_id) WHERE embarque_amostra_id IS NOT NULL;

-- 2) as análises de uma composta: 'TAB', 'COLIFORMES', 'HOWARD'
CREATE OR REPLACE FUNCTION composta_analises(p_composta bigint) RETURNS text[] AS $$
    SELECT COALESCE(array_agg(DISTINCT x ORDER BY x), '{}') FROM (
        SELECT 'TAB' AS x FROM app.compostas_testes WHERE composta_id = p_composta AND tab
        UNION SELECT 'COLIFORMES' FROM app.compostas_testes WHERE composta_id = p_composta AND coliformes
        UNION SELECT 'HOWARD' FROM app.compostas_testes WHERE composta_id = p_composta AND howard
        UNION SELECT 'COLIFORMES' WHERE NOT EXISTS (SELECT 1 FROM app.compostas_testes WHERE composta_id = p_composta)
        UNION SELECT 'HOWARD' WHERE NOT EXISTS (SELECT 1 FROM app.compostas_testes WHERE composta_id = p_composta)
        UNION SELECT tipo FROM testes WHERE composta_id = p_composta
    ) q;
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;

-- 3) as amostras (ids) que já estão em OUTRA composta com alguma dessas análises
CREATE OR REPLACE FUNCTION embarque_amostra_conflitos(p_amostras bigint[], p_analises text[], p_ignorar bigint DEFAULT NULL)
RETURNS TABLE (amostra_id bigint, numero integer, composta_id bigint, analise text) AS $$
    SELECT ea.id, ea.numero, cl.composta_id, a
    FROM embarque_amostras ea
    JOIN composta_lotes cl ON cl.embarque_amostra_id = ea.id
    CROSS JOIN LATERAL unnest(composta_analises(cl.composta_id)) AS a
    WHERE ea.id = ANY (p_amostras) AND cl.composta_id IS DISTINCT FROM p_ignorar AND a = ANY (p_analises)
    ORDER BY ea.numero, cl.composta_id, a;
$$ LANGUAGE sql STABLE SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION nome_da_analise(p text) RETURNS text AS $$
    SELECT CASE p WHEN 'COLIFORMES' THEN 'Coliformes' WHEN 'TAB' THEN 'TAB' WHEN 'HOWARD' THEN 'Howard' ELSE p END;
$$ LANGUAGE sql IMMUTABLE;

-- 4) triggers: a conferência vale para qualquer caminho (app, bot, SQL)
CREATE OR REPLACE FUNCTION composta_conferir_analises(p_composta bigint, p_analises text[]) RETURNS void AS $$
DECLARE v_erros text;
BEGIN
    SELECT string_agg(DISTINCT 'a amostra A' || numero || ' já está na composta #' || composta_id || ', que também faz ' || nome_da_analise(analise), '; ')
    INTO v_erros
    FROM embarque_amostra_conflitos(
        ARRAY(SELECT cl.embarque_amostra_id FROM composta_lotes cl WHERE cl.composta_id = p_composta AND cl.embarque_amostra_id IS NOT NULL),
        p_analises, p_composta);
    IF v_erros IS NOT NULL THEN
        RAISE EXCEPTION 'Cada análise fica em uma composta só por amostra: %.', v_erros;
    END IF;
END;
$$ LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION trg_marcas_conferir() RETURNS trigger AS $$
DECLARE v_analises text[];
BEGIN
    SELECT COALESCE(array_agg(DISTINCT x ORDER BY x), '{}') INTO v_analises FROM (
        SELECT 'TAB' AS x WHERE NEW.tab UNION SELECT 'COLIFORMES' WHERE NEW.coliformes UNION SELECT 'HOWARD' WHERE NEW.howard
        UNION SELECT tipo FROM testes WHERE composta_id = NEW.composta_id) q;
    PERFORM pg_advisory_xact_lock(1490000000000::bigint + a) FROM (SELECT DISTINCT cl.embarque_amostra_id AS a FROM composta_lotes cl
        WHERE cl.composta_id = NEW.composta_id AND cl.embarque_amostra_id IS NOT NULL ORDER BY 1) s;
    PERFORM composta_conferir_analises(NEW.composta_id, v_analises);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION trg_lotes_conferir() RETURNS trigger AS $$
BEGIN
    IF NEW.embarque_amostra_id IS NULL THEN RETURN NEW; END IF;
    PERFORM pg_advisory_xact_lock(1490000000000::bigint + NEW.embarque_amostra_id);
    -- sempre que a composta for do embarque (composta sem marca e sem teste conta como Coliformes + Howard, composta_analises)
    IF EXISTS (SELECT 1 FROM compostas WHERE id = NEW.composta_id AND embarque_id IS NOT NULL) THEN
        IF EXISTS (SELECT 1 FROM embarque_amostra_conflitos(ARRAY[NEW.embarque_amostra_id], composta_analises(NEW.composta_id), NEW.composta_id)) THEN
            RAISE EXCEPTION 'Cada análise fica em uma composta só por amostra: a amostra % já está em outra composta com a mesma análise.',
                (SELECT 'A' || numero FROM embarque_amostras WHERE id = NEW.embarque_amostra_id);
        END IF;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

DROP TRIGGER IF EXISTS compostas_testes_conferir ON app.compostas_testes;
CREATE TRIGGER compostas_testes_conferir BEFORE INSERT OR UPDATE OF tab, coliformes, howard ON app.compostas_testes
    FOR EACH ROW EXECUTE FUNCTION trg_marcas_conferir();
DROP TRIGGER IF EXISTS composta_lotes_conferir ON public.composta_lotes;
CREATE TRIGGER composta_lotes_conferir BEFORE INSERT ON public.composta_lotes
    FOR EACH ROW EXECUTE FUNCTION trg_lotes_conferir();

-- testes: registrar TAB/Coliformes/Howard numa composta também respeita a regra (as funções de 043 aceitam qualquer composta)
CREATE OR REPLACE FUNCTION trg_testes_conferir() RETURNS trigger AS $$
BEGIN
    PERFORM pg_advisory_xact_lock(1490000000000::bigint + a) FROM (SELECT DISTINCT cl.embarque_amostra_id AS a FROM composta_lotes cl
        WHERE cl.composta_id = NEW.composta_id AND cl.embarque_amostra_id IS NOT NULL ORDER BY 1) s;
    PERFORM composta_conferir_analises(NEW.composta_id, ARRAY[NEW.tipo]);
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;
DROP TRIGGER IF EXISTS testes_conferir ON public.testes;
CREATE TRIGGER testes_conferir BEFORE INSERT OR UPDATE OF tipo, composta_id ON public.testes
    FOR EACH ROW WHEN (NEW.composta_id IS NOT NULL) EXECUTE FUNCTION trg_testes_conferir();

-- 5) criar compostas do embarque dizendo a análise de cada uma (tab 1x1, coliformes/howard em grupos)
CREATE OR REPLACE FUNCTION criar_compostas_embarque_analises(p_quem bigint, p_navio text, p_linha int, p_fase int, p_grupos jsonb,
                                                             p_previa boolean, p_tab boolean, p_coliformes boolean, p_howard boolean)
RETURNS jsonb AS $$
DECLARE
    v_navio  text := upper(trim(COALESCE(p_navio, '')));
    v_em     bigint;
    v_erros  text;
    v_ids    bigint[] := '{}';
    v_cid    bigint;
    v_an     text[] := '{}';
    g        record;
    v_linhas text[] := '{}';
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF p_grupos IS NULL OR jsonb_typeof(p_grupos) <> 'array' OR jsonb_array_length(p_grupos) = 0
       OR EXISTS (SELECT 1 FROM jsonb_array_elements(p_grupos) x WHERE jsonb_typeof(x) <> 'array' OR jsonb_array_length(x) = 0) THEN
        RAISE EXCEPTION 'Diga as amostras de cada composta, ex.: (A1-A5)(A6-A10).';
    END IF;
    IF COALESCE(p_tab, false) THEN v_an := array_append(v_an, 'TAB'); END IF;
    IF COALESCE(p_coliformes, false) THEN v_an := array_append(v_an, 'COLIFORMES'); END IF;
    IF COALESCE(p_howard, false) THEN v_an := array_append(v_an, 'HOWARD'); END IF;
    SELECT e.id INTO v_em FROM embarques e JOIN navios n ON n.id = e.navio_id
    WHERE upper(trim(n.nome || ' ' || n.viagem)) = v_navio AND e.linha = p_linha AND e.fase = p_fase;
    IF v_em IS NULL THEN
        RAISE EXCEPTION 'Embarque % linha % fase % não encontrado. Registre o embarque primeiro.', v_navio, p_linha, p_fase;
    END IF;
    PERFORM pg_advisory_xact_lock(1490000000000::bigint + ea.id) FROM (SELECT id FROM embarque_amostras WHERE embarque_id = v_em ORDER BY id) ea;
    WITH pedidos AS (
        SELECT x::int AS numero FROM jsonb_array_elements(p_grupos) gg, jsonb_array_elements_text(gg) x
    ), am AS (
        SELECT p.numero, ea.id AS ea_id, count(*) OVER (PARTITION BY p.numero) AS vezes,
               (SELECT string_agg(DISTINCT '#' || k.composta_id || ' (' || nome_da_analise(k.analise) || ')', ', ')
                  FROM embarque_amostra_conflitos(ARRAY[ea.id], v_an) k) AS conflito
        FROM pedidos p LEFT JOIN embarque_amostras ea ON ea.embarque_id = v_em AND ea.numero = p.numero
    )
    SELECT string_agg(DISTINCT CASE WHEN ea_id IS NULL THEN 'amostra A' || numero || ' não foi registrada'
                                    WHEN conflito IS NOT NULL THEN 'amostra A' || numero || ' já está na composta ' || conflito || ' com a mesma análise'
                                    ELSE 'amostra A' || numero || ' aparece em duas compostas' END, '; ')
    INTO v_erros FROM am WHERE ea_id IS NULL OR conflito IS NOT NULL OR vezes > 1;
    IF v_erros IS NOT NULL THEN
        RAISE EXCEPTION 'Nenhuma composta criada: %.', v_erros;
    END IF;
    FOR g IN SELECT val, ord FROM jsonb_array_elements(p_grupos) WITH ORDINALITY AS t(val, ord) ORDER BY ord LOOP
        v_linhas := v_linhas || ('amostras ' || (SELECT string_agg('A' || x, ',' ORDER BY x::int) FROM jsonb_array_elements_text(g.val) x));
        IF NOT p_previa THEN
            INSERT INTO compostas (embarque_id, criada_por) VALUES (v_em, p_quem) RETURNING id INTO v_cid;
            INSERT INTO app.compostas_testes (composta_id, tab, coliformes, howard, marcado_por)
            VALUES (v_cid, COALESCE(p_tab, false), COALESCE(p_coliformes, false), COALESCE(p_howard, false), p_quem);
            INSERT INTO composta_lotes (composta_id, embarque_amostra_id)
            SELECT v_cid, ea.id FROM embarque_amostras ea
            WHERE ea.embarque_id = v_em AND ea.numero IN (SELECT x::int FROM jsonb_array_elements_text(g.val) x);
            v_ids := v_ids || v_cid;
            v_linhas[cardinality(v_linhas)] := '#' || v_cid || ' ' || v_linhas[cardinality(v_linhas)];
        END IF;
    END LOOP;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'ids', to_jsonb(v_ids), 'criadas', cardinality(v_ids),
        'texto', jsonb_array_length(p_grupos) || ' composta' || CASE WHEN jsonb_array_length(p_grupos) > 1 THEN 's' ELSE '' END
                 || ' em ' || v_navio || ' linha ' || p_linha || ' fase ' || p_fase || ': ' || array_to_string(v_linhas, '; ') || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION composta_analises(bigint), embarque_amostra_conflitos(bigint[], text[], bigint),
    composta_conferir_analises(bigint, text[]), criar_compostas_embarque_analises(bigint, text, int, int, jsonb, boolean, boolean, boolean, boolean)
    FROM PUBLIC;
GRANT EXECUTE ON FUNCTION composta_analises(bigint), embarque_amostra_conflitos(bigint[], text[], bigint),
    criar_compostas_embarque_analises(bigint, text, int, int, jsonb, boolean, boolean, boolean, boolean) TO labflow_app_web;

COMMIT;
