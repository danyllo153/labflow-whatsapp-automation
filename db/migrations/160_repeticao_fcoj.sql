-- 160 - Repetição FQ no Recebimento FCOJ e no Embarque FCOJ (pedido do Danyllo, 15/12/2026)
--
-- Faixa do app (150-199). Idempotente. Desfazer: 160_repeticao_fcoj_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 160_repeticao_fcoj.sql
--
-- Quando uma amostra dá resultado alto e é refeita, a repetição é uma LINHA NOVA do laudo (load, fábrica, item, lote ou amostra,
-- data e resultados próprios) e a coluna Observação diz "Repetição FQ". Ela mora numa tabela à parte (app.repeticoes_fcoj) e NÃO em
-- recebimento_lotes / embarque_amostras, de propósito: lote e amostra continuam únicos (load + lote, embarque + número), então
-- compostas, TAB, Coliformes, Arquivo, Incubação e o bot seguem iguais e a repetição nunca entra numa composta.
--
-- Funções (Admin e Analista; erro de regra sai como exceção em português; previa = true não grava):
--   criar_repeticao_recebimento(quem, load, item, lotes, data, previa)  - o lote já tem de estar recebido; item 129 (NFC) não tem.
--   criar_repeticao_embarque(quem, navio, linha, fase, amostras, data, previa) - a amostra já tem de estar registrada.
--   lancar_repeticao_fcoj(quem, repeticao_id, analise, sinal, valor, previa) - C.T 48h, B.L 72h ou B.L 120h; "<" nunca é alarme;
--     C.T >= 200 e B.L >= 50 são não ok, como no recebimento. Folha do laudo já finalizada: o resultado não muda (reabra a folha).
-- Laudo finalizado não é alterado: a repetição entra numa folha ABERTA (o laudo lê as tabelas ao vivo, então a folha finalizada
-- não ganha linha). app.laudo_fcoj_finalizado (158) passa a olhar também a folha das repetições do load.

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE TABLE IF NOT EXISTS app.repeticoes_fcoj (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    recebimento_lote_id bigint REFERENCES public.recebimento_lotes (id) ON DELETE CASCADE,
    embarque_amostra_id bigint REFERENCES public.embarque_amostras (id) ON DELETE CASCADE,
    numero              int    NOT NULL CHECK (numero >= 1),            -- 1 = primeira repetição desse lote ou amostra
    data_analise        date   NOT NULL,                                -- a "Data da análise" da linha no laudo
    resultados          jsonb  NOT NULL DEFAULT '{}'::jsonb,            -- {"CT": {"sinal": "<", "valor": 10}, "BL72": ..., "BL120": ...}
    pagina_id           bigint REFERENCES app.paginas_laudo (id),       -- Recebimento: a folha do laudo (Embarque usa app.laudo_linhas)
    registrado_por      bigint REFERENCES public.usuarios (id),
    registrado_em       timestamptz NOT NULL DEFAULT now(),
    CHECK ((recebimento_lote_id IS NULL) <> (embarque_amostra_id IS NULL)),
    UNIQUE (recebimento_lote_id, numero),
    UNIQUE (embarque_amostra_id, numero)
);
CREATE INDEX IF NOT EXISTS repeticoes_fcoj_pagina ON app.repeticoes_fcoj (pagina_id);

GRANT SELECT ON app.repeticoes_fcoj TO labflow_app_web;
GRANT UPDATE (pagina_id) ON app.repeticoes_fcoj TO labflow_app_web;  -- só o lugar na folha; criar e lançar passam pelas funções

-- A repetição de embarque tem a linha dela em app.laudo_linhas (ref 'r<id>'): se a repetição some (a amostra foi para a Lixeira), sai junto.
CREATE OR REPLACE FUNCTION app.repeticao_fcoj_apagada() RETURNS trigger AS $$
BEGIN
    IF OLD.embarque_amostra_id IS NOT NULL THEN
        DELETE FROM app.laudo_linhas WHERE laudo = 'embarque-fcoj' AND ref = 'r' || OLD.id::text;
    END IF;
    RETURN OLD;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

DROP TRIGGER IF EXISTS repeticao_fcoj_apagada ON app.repeticoes_fcoj;
CREATE TRIGGER repeticao_fcoj_apagada AFTER DELETE ON app.repeticoes_fcoj FOR EACH ROW EXECUTE FUNCTION app.repeticao_fcoj_apagada();

-- Recebimento: uma repetição por lote pedido (lote que não foi recebido é recusado; nada é criado pela metade)
CREATE OR REPLACE FUNCTION criar_repeticao_recebimento(p_quem bigint, p_load text, p_item text, p_lotes int[], p_data date,
                                                       p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_load   text := trim(COALESCE(p_load, ''));
    v_item   text := trim(COALESCE(p_item, ''));
    v_lotes  int[];
    v_ld     bigint;
    v_falta  int[];
    v_antes  text;
    v_criadas jsonb := '[]'::jsonb;
    v_linhas text[] := '{}';
    n        int;
    v_r      record;
    v_num    int;
    v_id     bigint;
BEGIN
    PERFORM recebimento_exigir_permissao(p_quem);
    IF v_item = '129' THEN
        RAISE EXCEPTION 'O item 129 é o NFC: a repetição do NFC segue o desvio de tanque, não esta.';
    END IF;
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data da análise da repetição.';
    END IF;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_lotes FROM unnest(p_lotes) x WHERE x IS NOT NULL;
    IF v_lotes IS NULL OR v_lotes[1] < 1 THEN
        RAISE EXCEPTION 'Diga os lotes da repetição (ex.: 7 ou 3-4).';
    END IF;
    IF cardinality(v_lotes) > 50 THEN
        RAISE EXCEPTION 'Máximo de 50 repetições por vez.';
    END IF;
    SELECT l.id INTO v_ld FROM loads l JOIN itens i ON i.id = l.item_id WHERE l.numero = v_load AND i.codigo = v_item;
    IF v_ld IS NULL THEN
        RAISE EXCEPTION 'O load % (item %) não foi recebido: registre o recebimento antes de criar a repetição.', v_load, v_item;
    END IF;
    SELECT array_agg(x ORDER BY x) INTO v_falta FROM unnest(v_lotes) x
    WHERE NOT EXISTS (SELECT 1 FROM recebimento_lotes r WHERE r.load_id = v_ld AND r.lote = x);
    IF v_falta IS NOT NULL THEN
        RAISE EXCEPTION 'O lote % do load % ainda não foi recebido: só se repete lote já registrado.', lista_compacta(v_falta), v_load;
    END IF;
    FOR v_r IN SELECT rl.id, rl.lote, rl.data_recebimento FROM recebimento_lotes rl
             WHERE rl.load_id = v_ld AND rl.lote = ANY (v_lotes) ORDER BY rl.lote FOR UPDATE LOOP
        IF p_data < v_r.data_recebimento THEN
            RAISE EXCEPTION 'A repetição do lote % não pode ser antes do recebimento (%).', v_r.lote, to_char(v_r.data_recebimento, 'DD/MM/YYYY');
        END IF;
        SELECT COALESCE(max(q.numero), 0) + 1 INTO v_num FROM app.repeticoes_fcoj q WHERE q.recebimento_lote_id = v_r.id;
        v_linhas := v_linhas || ('lote ' || v_r.lote || ' (repetição)');
        IF NOT p_previa THEN
            INSERT INTO app.repeticoes_fcoj (recebimento_lote_id, numero, data_analise, registrado_por)
            VALUES (v_r.id, v_num, p_data, p_quem) RETURNING id INTO v_id;
            v_criadas := v_criadas || jsonb_build_object('id', v_id, 'lote', v_r.lote, 'numero', v_num);
        END IF;
    END LOOP;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'criadas', v_criadas,
        'texto', 'Repetição do load ' || v_load || ' (item ' || v_item || '): ' || array_to_string(v_linhas, ', ') || ', análise de '
                 || to_char(p_data, 'DD/MM/YYYY') || '. Entra no laudo com "Repetição FQ" na Observação.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Embarque: uma repetição por amostra pedida (a amostra tem de estar registrada nessa linha e fase)
CREATE OR REPLACE FUNCTION criar_repeticao_embarque(p_quem bigint, p_navio text, p_linha int, p_fase int, p_amostras int[], p_data date,
                                                    p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_navio  text := upper(trim(COALESCE(p_navio, '')));
    v_em     bigint;
    v_am     int[];
    v_falta  int[];
    v_criadas jsonb := '[]'::jsonb;
    v_linhas text[] := '{}';
    v_r      record;
    v_num    int;
    v_id     bigint;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data da análise da repetição.';
    END IF;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_am FROM unnest(p_amostras) x WHERE x IS NOT NULL;
    IF v_am IS NULL OR v_am[1] < 1 THEN
        RAISE EXCEPTION 'Diga as amostras da repetição (ex.: 3 ou A1-A2).';
    END IF;
    IF cardinality(v_am) > 50 THEN
        RAISE EXCEPTION 'Máximo de 50 repetições por vez.';
    END IF;
    SELECT e.id INTO v_em FROM embarques e JOIN navios n ON n.id = e.navio_id
    WHERE upper(trim(n.nome || ' ' || n.viagem)) = v_navio AND e.linha = p_linha AND e.fase = p_fase;
    IF v_em IS NULL THEN
        RAISE EXCEPTION 'Embarque % linha % fase % não encontrado. Registre o embarque primeiro.', v_navio, p_linha, p_fase;
    END IF;
    SELECT array_agg(x ORDER BY x) INTO v_falta FROM unnest(v_am) x
    WHERE NOT EXISTS (SELECT 1 FROM embarque_amostras ea WHERE ea.embarque_id = v_em AND ea.numero = x);
    IF v_falta IS NOT NULL THEN
        RAISE EXCEPTION 'A amostra % ainda não foi registrada nesse embarque: só se repete amostra já registrada.',
            (SELECT string_agg('A' || x, ', ' ORDER BY x) FROM unnest(v_falta) x);
    END IF;
    FOR v_r IN SELECT ea.id, ea.numero, ea.data_embarque FROM embarque_amostras ea
             WHERE ea.embarque_id = v_em AND ea.numero = ANY (v_am) ORDER BY ea.numero FOR UPDATE LOOP
        IF p_data < v_r.data_embarque THEN
            RAISE EXCEPTION 'A repetição da amostra A% não pode ser antes do embarque (%).', v_r.numero, to_char(v_r.data_embarque, 'DD/MM/YYYY');
        END IF;
        SELECT COALESCE(max(q.numero), 0) + 1 INTO v_num FROM app.repeticoes_fcoj q WHERE q.embarque_amostra_id = v_r.id;
        v_linhas := v_linhas || ('A' || v_r.numero || ' (repetição)');
        IF NOT p_previa THEN
            INSERT INTO app.repeticoes_fcoj (embarque_amostra_id, numero, data_analise, registrado_por)
            VALUES (v_r.id, v_num, p_data, p_quem) RETURNING id INTO v_id;
            v_criadas := v_criadas || jsonb_build_object('id', v_id, 'amostra', v_r.numero, 'numero', v_num);
        END IF;
    END LOOP;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'criadas', v_criadas,
        'texto', 'Repetição de ' || v_navio || ' linha ' || p_linha || ' fase ' || p_fase || ': ' || array_to_string(v_linhas, ', ')
                 || ', análise de ' || to_char(p_data, 'DD/MM/YYYY') || '. Entra no laudo com "Repetição FQ" na Observação.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Trava a repetição para mexer nela (lançar, mudar data, editar): a MESMA trava das distribuições de folha (laudos.distribuir_linhas
-- no Embarque, distribuir_lotes no Recebimento), tomada ANTES da linha, para ninguém mover a repetição de folha, finalizar ou
-- reabrir a folha no meio. Devolve a repetição. Folha finalizada é recusada aqui (não só na API). p_exigir_folha: a linha tem de
-- estar numa folha em preenchimento (editar linhas); sem isso (lançar o resultado) a repetição ainda sem folha também vale.
CREATE OR REPLACE FUNCTION app.repeticao_fcoj_travar(p_id bigint, p_exigir_folha boolean) RETURNS app.repeticoes_fcoj AS $$
DECLARE
    v_emb    boolean;
    v_rep    app.repeticoes_fcoj;
    v_pagina bigint;
    v_impresso timestamptz;
    v_excluida timestamptz;
    v_nome   text;
BEGIN
    SELECT embarque_amostra_id IS NOT NULL INTO v_emb FROM app.repeticoes_fcoj WHERE id = p_id;
    IF v_emb IS NULL THEN
        RAISE EXCEPTION 'Repetição não encontrada (talvez outra pessoa a tenha excluído).';
    END IF;
    PERFORM pg_advisory_xact_lock(60, hashtext(CASE WHEN v_emb THEN 'embarque-fcoj' ELSE 'recebimento-fcoj' END));
    SELECT * INTO v_rep FROM app.repeticoes_fcoj WHERE id = p_id FOR UPDATE;
    IF v_rep.id IS NULL THEN
        RAISE EXCEPTION 'Repetição não encontrada (talvez outra pessoa a tenha excluído).';
    END IF;
    v_pagina := v_rep.pagina_id;
    IF v_emb THEN
        SELECT pagina_id INTO v_pagina FROM app.laudo_linhas WHERE laudo = 'embarque-fcoj' AND ref = 'r' || v_rep.id::text;
    END IF;
    IF v_pagina IS NOT NULL THEN
        SELECT impresso_em, excluida_em, laudo INTO v_impresso, v_excluida, v_nome FROM app.paginas_laudo WHERE id = v_pagina FOR SHARE;
        IF v_impresso IS NOT NULL THEN
            RAISE EXCEPTION 'A repetição já aparece no laudo % finalizado: reabra essa folha antes de mexer nela.',
                CASE v_nome WHEN 'recebimento-fcoj' THEN 'Recebimento FCOJ' WHEN 'embarque-fcoj' THEN 'Embarque FCOJ' ELSE v_nome END;
        END IF;
        IF v_excluida IS NOT NULL THEN
            v_pagina := NULL;
        END IF;
    END IF;
    IF p_exigir_folha AND v_pagina IS NULL THEN
        RAISE EXCEPTION 'A repetição não está numa folha em preenchimento.';
    END IF;
    RETURN v_rep;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Resultado da repetição (C.T 48h, B.L 72h ou B.L 120h). Repetir o lançamento corrige o anterior.
CREATE OR REPLACE FUNCTION lancar_repeticao_fcoj(p_quem bigint, p_repeticao_id bigint, p_analise text, p_sinal text, p_valor numeric,
                                                 p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_rep    app.repeticoes_fcoj;
    v_alarme boolean;
    v_rotulo text;
BEGIN
    PERFORM recebimento_exigir_permissao(p_quem);
    IF p_analise NOT IN ('CT', 'BL72', 'BL120') THEN
        RAISE EXCEPTION 'Análise inválida: use CT, BL72 ou BL120.';
    END IF;
    IF p_sinal IS NULL OR p_sinal NOT IN ('<', '=', '>') OR p_valor IS NULL OR p_valor < 0 THEN
        RAISE EXCEPTION 'Resultado inválido: use um número, ou < ou > antes do número (ex.: <10).';
    END IF;
    v_rep := app.repeticao_fcoj_travar(p_repeticao_id, false);   -- trava + folha finalizada recusada
    v_alarme := p_sinal <> '<' AND p_valor >= CASE p_analise WHEN 'CT' THEN 200 ELSE 50 END;
    v_rotulo := CASE p_analise WHEN 'CT' THEN 'C.T 48h' WHEN 'BL72' THEN 'B.L 72h' ELSE 'B.L 120h' END;
    IF NOT p_previa THEN
        UPDATE app.repeticoes_fcoj
        SET resultados = resultados || jsonb_build_object(p_analise, jsonb_build_object('sinal', p_sinal, 'valor', p_valor))
        WHERE id = v_rep.id;
    END IF;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'alarme', v_alarme,
        'texto', 'Repetição: ' || v_rotulo || ' ' || CASE WHEN p_sinal = '=' THEN '' ELSE p_sinal END || trim_scale(p_valor)::text
                 || CASE WHEN v_alarme THEN ' (não ok)' ELSE '' END);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- "Editar linhas" do laudo: a data da análise da repetição. Mesmas regras do app.laudo_mudar_data (155): Admin e Analista, não no
-- futuro, folha em preenchimento; mais: não antes do recebimento do lote (ou do embarque da amostra).
CREATE OR REPLACE FUNCTION app.repeticao_fcoj_mudar_data(p_quem bigint, p_id bigint, p_data date) RETURNS jsonb AS $$
DECLARE
    v_rep   app.repeticoes_fcoj;
    v_hoje  date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_base  date;
BEGIN
    PERFORM recebimento_exigir_permissao(p_quem);
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data da análise.';
    END IF;
    IF p_data > v_hoje THEN
        RAISE EXCEPTION 'A data da análise não pode ser no futuro.';
    END IF;
    v_rep := app.repeticao_fcoj_travar(p_id, true);
    SELECT coalesce((SELECT r.data_recebimento FROM recebimento_lotes r WHERE r.id = v_rep.recebimento_lote_id),
                    (SELECT ea.data_embarque FROM embarque_amostras ea WHERE ea.id = v_rep.embarque_amostra_id)) INTO v_base;
    IF p_data < v_base THEN
        RAISE EXCEPTION 'A repetição não pode ser antes do % (%).',
            CASE WHEN v_rep.recebimento_lote_id IS NOT NULL THEN 'recebimento' ELSE 'embarque' END, to_char(v_base, 'DD/MM/YYYY');
    END IF;
    IF p_data = v_rep.data_analise THEN
        RAISE EXCEPTION 'Nada mudou: a data é a mesma.';
    END IF;
    UPDATE app.repeticoes_fcoj SET data_analise = p_data WHERE id = v_rep.id;
    -- a folha do Embarque ordena pelo "dia" guardado na linha dela (app.laudo_linhas): acompanha a data nova
    UPDATE app.laudo_linhas SET dia = p_data WHERE laudo = 'embarque-fcoj' AND ref = 'r' || v_rep.id::text;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', 'app.repeticoes_fcoj', v_rep.id, jsonb_build_object('data_analise', v_rep.data_analise),
            jsonb_build_object('data_analise', p_data), 'Editar linhas do laudo', p_quem);
    RETURN jsonb_build_object('ok', true, 'antes', v_rep.data_analise, 'depois', p_data);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- "Editar linhas" do laudo: os resultados da repetição (CT, BL72, BL120). {"sinal","valor"} grava; JSON null limpa; chave ausente
-- não mexe. A mesma validação do app.laudo_editar_linha (158); a repetição não tem load, fábrica, item nem lote próprios.
CREATE OR REPLACE FUNCTION app.repeticao_fcoj_editar(p_quem bigint, p_id bigint, p_campos jsonb, p_motivo text DEFAULT NULL) RETURNS jsonb AS $$
DECLARE
    v_rep    app.repeticoes_fcoj;
    v_motivo text := COALESCE(NULLIF(trim(COALESCE(p_motivo, '')), ''), 'Editar linhas do laudo');
    v_chave  text;
    v_analise text;
    v_novo   jsonb;
    v_atual  jsonb;
    v_sinal  text;
    v_valor  numeric;
    v_res    jsonb;
    v_mudou  int := 0;
BEGIN
    PERFORM recebimento_exigir_permissao(p_quem);
    IF p_campos IS NULL OR jsonb_typeof(p_campos) <> 'object' OR p_campos = '{}'::jsonb THEN
        RAISE EXCEPTION 'Diga o que corrigir.';
    END IF;
    FOR v_chave IN SELECT jsonb_object_keys(p_campos) LOOP
        IF v_chave NOT IN ('CT', 'BL72', 'BL120') THEN
            RAISE EXCEPTION 'Esse campo não pode ser corrigido na repetição: %.', v_chave;
        END IF;
    END LOOP;
    v_rep := app.repeticao_fcoj_travar(p_id, true);
    v_res := v_rep.resultados;
    FOREACH v_analise IN ARRAY ARRAY['CT', 'BL72', 'BL120'] LOOP
        CONTINUE WHEN NOT p_campos ? v_analise;
        v_novo := p_campos -> v_analise;
        v_atual := v_res -> v_analise;
        IF v_novo IS NULL OR jsonb_typeof(v_novo) = 'null' THEN
            IF v_atual IS NOT NULL THEN
                v_res := v_res - v_analise;
                v_mudou := v_mudou + 1;
            END IF;
            CONTINUE;
        END IF;
        IF jsonb_typeof(v_novo) <> 'object' THEN
            RAISE EXCEPTION 'Resultado inválido.';
        END IF;
        v_sinal := COALESCE(NULLIF(v_novo ->> 'sinal', ''), '=');
        IF v_sinal NOT IN ('<', '=', '>') THEN
            RAISE EXCEPTION 'Sinal inválido: use <, = ou >.';
        END IF;
        BEGIN
            v_valor := (v_novo ->> 'valor')::numeric;
        EXCEPTION WHEN others THEN
            RAISE EXCEPTION 'Valor inválido.';
        END;
        IF v_valor IS NULL OR v_valor < 0 OR v_valor > 1000000000 THEN
            RAISE EXCEPTION 'Valor inválido.';
        END IF;
        IF v_atual IS NULL OR v_atual ->> 'sinal' IS DISTINCT FROM v_sinal OR (v_atual ->> 'valor')::numeric IS DISTINCT FROM v_valor THEN
            v_res := v_res || jsonb_build_object(v_analise, jsonb_build_object('sinal', v_sinal, 'valor', v_valor));
            v_mudou := v_mudou + 1;
        END IF;
    END LOOP;
    IF v_mudou = 0 THEN
        RAISE EXCEPTION 'Nada mudou: os valores novos são iguais aos atuais.';
    END IF;
    UPDATE app.repeticoes_fcoj SET resultados = v_res WHERE id = v_rep.id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', 'app.repeticoes_fcoj', v_rep.id, jsonb_build_object('resultados', v_rep.resultados),
            jsonb_build_object('resultados', v_res), v_motivo, p_quem);
    RETURN jsonb_build_object('ok', true, 'mudancas', v_mudou);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- 158: folha finalizada que lê o load. Igual à da 158, mais a folha das repetições do load (ou do lote).
CREATE OR REPLACE FUNCTION app.laudo_fcoj_finalizado(p_load bigint, p_lote bigint) RETURNS text AS $$
DECLARE
    v_pag   record;
    v_nomes text[] := '{}';
BEGIN
    FOR v_pag IN
        SELECT p.id, p.laudo, p.impresso_em FROM app.paginas_laudo p
        WHERE p.excluida_em IS NULL AND p.id IN (
            SELECT x.pagina_id FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id
            WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote)
            UNION
            SELECT q.pagina_id FROM app.repeticoes_fcoj q JOIN recebimento_lotes r ON r.id = q.recebimento_lote_id
            WHERE q.pagina_id IS NOT NULL AND r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote)
            UNION
            SELECT ll.pagina_id FROM app.laudo_linhas ll
            WHERE (ll.laudo IN ('tab', 'howard', 'coliformes') AND ll.ref ~ '^[0-9]{1,15}$' AND ll.ref::bigint IN (
                       SELECT t.id FROM testes t LEFT JOIN testes pai ON pai.id = t.teste_pai_id
                       WHERE coalesce(t.composta_id, pai.composta_id) IN (
                                 SELECT c.id FROM compostas c WHERE c.load_id = p_load
                                   AND (p_lote IS NULL OR EXISTS (SELECT 1 FROM composta_lotes cl WHERE cl.composta_id = c.id AND cl.recebimento_lote_id = p_lote)))
                          OR t.recebimento_lote_id IN (SELECT r.id FROM recebimento_lotes r WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote))))
               OR (ll.laudo = 'contra-recebimento' AND ll.ref ~ '^recebimento:[0-9]{1,15}$' AND substr(ll.ref, 13)::bigint IN (
                       SELECT a.id FROM arquivo_recebimento a WHERE a.load_id = p_load
                         AND (p_lote IS NULL OR (SELECT r.lote FROM recebimento_lotes r WHERE r.id = p_lote) = ANY (a.lotes))))
            UNION
            SELECT d.pagina_id FROM app.incubacao_dias d
            WHERE d.dia IN (SELECT r.data_recebimento FROM recebimento_lotes r WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote))
        )
        ORDER BY p.id FOR SHARE OF p
    LOOP
        IF v_pag.impresso_em IS NOT NULL THEN
            v_nomes := v_nomes || CASE v_pag.laudo WHEN 'recebimento-fcoj' THEN 'Recebimento FCOJ' WHEN 'tab' THEN 'TAB' WHEN 'coliformes' THEN 'Coliformes'
                WHEN 'howard' THEN 'Howard' WHEN 'contra-recebimento' THEN 'Contra-amostra do recebimento' WHEN 'incubacao' THEN 'Incubação' ELSE v_pag.laudo END;
        END IF;
    END LOOP;
    RETURN (SELECT string_agg(DISTINCT n, ', ') FROM unnest(v_nomes) n);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION criar_repeticao_recebimento(bigint, text, text, int[], date, boolean),
    criar_repeticao_embarque(bigint, text, int, int, int[], date, boolean),
    lancar_repeticao_fcoj(bigint, bigint, text, text, numeric, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION criar_repeticao_recebimento(bigint, text, text, int[], date, boolean),
    criar_repeticao_embarque(bigint, text, int, int, int[], date, boolean),
    lancar_repeticao_fcoj(bigint, bigint, text, text, numeric, boolean) TO labflow_app_web, labflow_app;

REVOKE ALL ON FUNCTION app.repeticao_fcoj_travar(bigint, boolean), app.repeticao_fcoj_mudar_data(bigint, bigint, date),
    app.repeticao_fcoj_editar(bigint, bigint, jsonb, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.repeticao_fcoj_mudar_data(bigint, bigint, date), app.repeticao_fcoj_editar(bigint, bigint, jsonb, text)
    TO labflow_app_web;

-- Lixeira (112-114): a repetição se exclui sozinha (Excluir do "Editar linhas") e também vai junto quando o lote ou a amostra dela
-- é excluído (a chave estrangeira tem ON DELETE CASCADE, então o fecho da Lixeira a leva). A linha dela no laudo do Embarque
-- (app.laudo_linhas, ref 'r<id>') sai da folha ao excluir e volta ao restaurar (na folha de antes se aberta e com vaga; senão a
-- folha refaz sozinha). No Recebimento a folha é a coluna pagina_id da própria repetição (a Lixeira a trata como as outras).
INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo) VALUES
 ('repeticoes_fcoj', 'app.repeticoes_fcoj', 'Repetição FQ',
  $r$'Repetição FQ ' || coalesce(
        (SELECT 'do lote ' || r.lote || ' do load ' || coalesce((SELECT l.numero FROM public.loads l WHERE l.id = r.load_id), '?')
         FROM public.recebimento_lotes r WHERE r.id = t.recebimento_lote_id),
        (SELECT 'da amostra A' || ea.numero || ' do embarque' FROM public.embarque_amostras ea WHERE ea.id = t.embarque_amostra_id), '')
     || ' · ' || to_char(t.data_analise, 'DD/MM/YYYY')$r$)
ON CONFLICT (tipo) DO NOTHING;
INSERT INTO app.lixeira_laudo_linhas (tabela, laudo_como, condicao) VALUES
 ('app.repeticoes_fcoj', 'embarque-fcoj', $c$l.ref = 'r' || t.id::text$c$)
ON CONFLICT (tabela, laudo_como) DO NOTHING;

COMMIT;
