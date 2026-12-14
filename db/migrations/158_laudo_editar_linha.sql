-- 158 - Laudo: "Editar linhas" corrige os CAMPOS da linha na FONTE (Recebimento FCOJ; o NFC entra depois)
--
-- Faixa do app (150-199). Idempotente (CREATE OR REPLACE). Desfazer: 158_laudo_editar_linha_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 158_laudo_editar_linha.sql
--
-- Pedido do Danyllo (14/12/2026): no laudo do Recebimento FCOJ corrigir Load, fábrica, item, lote e os resultados (C.T 48h,
-- B.L 72h e B.L 120h) de uma linha, sem excluir a folha. A função NÃO inventa regra: reaproveita as do Recebimento
-- (corrigir_load, 036, e corrigir_recebimento, 036) e as do lançamento de C.T/B.L (lancar_contagem, 040).
--   app.laudo_editar_linha(quem, tipo, id, campos jsonb, motivo) -> jsonb
--     tipo: só 'recebimento_lotes' (id = recebimento_lotes.id). Outros tipos: recusados (o NFC e os outros laudos entram depois).
--     campos (só o que veio é mexido; o que ficou igual é ignorado, mas ao menos UMA coisa tem de mudar):
--       numero, item, fabrica  -> corrigir_load: valem para TODOS os lotes do load (como na tela Recebimento). Recusa se o load novo já
--                                 existe ("para juntar os lotes, peça a um Admin") e se outro lote do load está em folha FINALIZADA
--                                 (ela não pode mudar de conteúdo);
--       lote                   -> corrigir_recebimento (o load já ter o lote recusa);
--       CT, BL72, BL120        -> {"sinal": "<"|"="|">", "valor": n} grava (mesmo sinal que o "<10" da tela, nunca 0 forçado);
--                                 JSON null = limpa o resultado (volta a "não lido"); chave ausente = não mexe.
--   A data da análise continua em app.laudo_mudar_data (155).
-- Quem pode: Admin e Analista (recebimento_exigir_permissao). Folha finalizada: recusada AQUI (a linha e a folha ficam travadas
-- até o fim da transação), não só na API. Histórico: o das funções reaproveitadas (loads, recebimento_lotes) e uma linha por
-- resultado mudado em historico_alteracoes (tabela contagens, antes/depois, quem, quando); o motivo sai "Editar linhas do laudo".

BEGIN;
SET LOCAL lock_timeout = '5s';

-- Que laudo FINALIZADO (além da folha da própria linha) lê esta linha ao vivo? Devolve os nomes, ou NULL.
--   p_lote = NULL: o load inteiro (load, item e fábrica valem para todos os lotes dele); com p_lote: só esse lote (troca de lote,
--   mudar ou limpar resultado). Quem lê load/lote/resultado na hora de gerar o PDF: o próprio Recebimento FCOJ (outros lotes do
--   load), TAB, Coliformes e Howard (testes das compostas do load, vw_compostas), a Contra-amostra do recebimento (arquivo do load)
--   e a Incubação (o dia do recebimento). TODAS as folhas ligadas (abertas ou finalizadas) são travadas com FOR SHARE, em ordem de
--   id, para ninguém finalizar ou reabrir uma delas no meio da edição.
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

REVOKE ALL ON FUNCTION app.laudo_fcoj_finalizado(bigint, bigint) FROM PUBLIC;

CREATE OR REPLACE FUNCTION app.laudo_editar_linha(p_quem bigint, p_tipo text, p_id bigint, p_campos jsonb, p_motivo text DEFAULT NULL)
RETURNS jsonb AS $$
DECLARE
    v_motivo  text := COALESCE(NULLIF(trim(COALESCE(p_motivo, '')), ''), 'Editar linhas do laudo');
    v_chave   text;
    v_lote    recebimento_lotes;
    v_load    loads;
    v_aberta  boolean;
    v_cod     text;
    v_fab     text;
    v_cargo_f jsonb := '{}'::jsonb;
    v_lote_f  jsonb := '{}'::jsonb;
    v_mudou   int := 0;
    v_final   text;
    v_analise text;
    v_novo    jsonb;
    v_atual   contagens;
    v_sinal   text;
    v_valor   numeric;
BEGIN
    PERFORM recebimento_exigir_permissao(p_quem);
    IF p_tipo IS DISTINCT FROM 'recebimento_lotes' THEN
        RAISE EXCEPTION 'Esse tipo de linha não se edita por aqui.';
    END IF;
    IF p_campos IS NULL OR jsonb_typeof(p_campos) <> 'object' OR p_campos = '{}'::jsonb THEN
        RAISE EXCEPTION 'Diga o que corrigir.';
    END IF;
    FOR v_chave IN SELECT jsonb_object_keys(p_campos) LOOP
        IF v_chave NOT IN ('numero', 'item', 'fabrica', 'lote', 'CT', 'BL72', 'BL120') THEN
            RAISE EXCEPTION 'Esse campo não pode ser corrigido: %.', v_chave;
        END IF;
    END LOOP;

    -- ordem das travas: load -> lote -> folha da linha -> outras folhas (a mesma em toda edição: sem deadlock entre lotes do mesmo load)
    PERFORM 1 FROM loads WHERE id = (SELECT load_id FROM recebimento_lotes WHERE id = p_id) FOR UPDATE;
    SELECT * INTO v_lote FROM recebimento_lotes WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Linha não encontrada (talvez outra pessoa a tenha excluído).';
    END IF;
    -- a folha da linha tem de estar em preenchimento (trava a folha, para ninguém finalizar no meio)
    SELECT p.impresso_em IS NULL AND p.excluida_em IS NULL INTO v_aberta
    FROM app.recebimento_laudo x JOIN app.paginas_laudo p ON p.id = x.pagina_id WHERE x.recebimento_lote_id = p_id FOR UPDATE OF p;
    IF v_aberta IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'A folha deste laudo está finalizada (ou a linha não está numa folha). Reabra a folha antes de editar a linha.';
    END IF;
    SELECT * INTO v_load FROM loads WHERE id = v_lote.load_id;

    -- Load, item e fábrica (valem para o load inteiro)
    IF p_campos ? 'numero' AND trim(COALESCE(p_campos ->> 'numero', '')) IS DISTINCT FROM v_load.numero THEN
        v_cargo_f := v_cargo_f || jsonb_build_object('numero', p_campos ->> 'numero');
    END IF;
    IF p_campos ? 'item' THEN
        SELECT codigo INTO v_cod FROM itens WHERE id = v_load.item_id;
        IF trim(COALESCE(p_campos ->> 'item', '')) IS DISTINCT FROM v_cod THEN
            v_cargo_f := v_cargo_f || jsonb_build_object('item', p_campos ->> 'item');
        END IF;
    END IF;
    IF p_campos ? 'fabrica' THEN
        SELECT nome INTO v_fab FROM fabricas WHERE id = v_load.fabrica_id;
        IF upper(trim(COALESCE(p_campos ->> 'fabrica', ''))) IS DISTINCT FROM v_fab THEN
            v_cargo_f := v_cargo_f || jsonb_build_object('fabrica', p_campos ->> 'fabrica');
        END IF;
    END IF;
    IF v_cargo_f <> '{}'::jsonb THEN
        -- o conteúdo de uma folha finalizada não muda: se outro laudo finalizado lê este load (outro lote, TAB, Coliformes, Howard,
        -- contra-amostra, incubação), recusa; load, item e fábrica valem para o load inteiro
        v_final := app.laudo_fcoj_finalizado(v_lote.load_id, NULL);
        IF v_final IS NOT NULL THEN
            RAISE EXCEPTION 'Load, item e fábrica valem para o load inteiro e o laudo % já está finalizado com ele: reabra essa folha antes.', v_final;
        END IF;
        PERFORM corrigir_load(v_lote.load_id, v_cargo_f, p_quem, v_motivo);
        v_mudou := v_mudou + 1;
    END IF;

    -- Lote
    IF p_campos ? 'lote' THEN
        IF COALESCE(p_campos ->> 'lote', '') !~ '^[0-9]{1,4}$' THEN
            RAISE EXCEPTION 'Número do lote inválido.';
        END IF;
        IF (p_campos ->> 'lote')::int IS DISTINCT FROM v_lote.lote THEN
            v_final := app.laudo_fcoj_finalizado(v_lote.load_id, p_id);
            IF v_final IS NOT NULL THEN
                RAISE EXCEPTION 'O lote já aparece no laudo % finalizado: reabra essa folha antes de trocar o número do lote.', v_final;
            END IF;
            PERFORM corrigir_recebimento(p_id, jsonb_build_object('lote', p_campos ->> 'lote'), p_quem, v_motivo);
            v_mudou := v_mudou + 1;
        END IF;
    END IF;

    -- Resultados (C.T 48h, B.L 72h, B.L 120h): a Incubação (e os laudos que leem o lote) mostram se o resultado existe
    IF (p_campos ? 'CT' OR p_campos ? 'BL72' OR p_campos ? 'BL120') THEN
        v_final := app.laudo_fcoj_finalizado(v_lote.load_id, p_id);
        IF v_final IS NOT NULL THEN
            RAISE EXCEPTION 'O lote já aparece no laudo % finalizado: reabra essa folha antes de mudar um resultado.', v_final;
        END IF;
    END IF;
    FOREACH v_analise IN ARRAY ARRAY['CT', 'BL72', 'BL120'] LOOP
        CONTINUE WHEN NOT p_campos ? v_analise;
        v_novo := p_campos -> v_analise;
        SELECT * INTO v_atual FROM contagens WHERE analise = v_analise AND recebimento_lote_id = p_id FOR UPDATE;
        IF v_novo IS NULL OR jsonb_typeof(v_novo) = 'null' THEN
            IF v_atual.id IS NOT NULL THEN
                DELETE FROM contagens WHERE id = v_atual.id;
                INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
                VALUES ('corrigido', 'contagens', v_atual.id,
                        jsonb_build_object('analise', v_analise, 'sinal', v_atual.sinal, 'valor', v_atual.valor),
                        jsonb_build_object('analise', v_analise, 'sinal', NULL, 'valor', NULL), v_motivo, p_quem);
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
        IF v_atual.id IS NULL THEN
            INSERT INTO contagens (analise, recebimento_lote_id, sinal, valor, lido_por)
            VALUES (v_analise, p_id, v_sinal, v_valor, p_quem) RETURNING * INTO v_atual;
            INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
            VALUES ('corrigido', 'contagens', v_atual.id, jsonb_build_object('analise', v_analise, 'sinal', NULL, 'valor', NULL),
                    jsonb_build_object('analise', v_analise, 'sinal', v_sinal, 'valor', v_valor), v_motivo, p_quem);
            v_mudou := v_mudou + 1;
        ELSIF v_atual.sinal IS DISTINCT FROM v_sinal OR v_atual.valor IS DISTINCT FROM v_valor THEN
            UPDATE contagens SET sinal = v_sinal, valor = v_valor, lido_por = p_quem, lido_em = now() WHERE id = v_atual.id;
            INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
            VALUES ('corrigido', 'contagens', v_atual.id, jsonb_build_object('analise', v_analise, 'sinal', v_atual.sinal, 'valor', v_atual.valor),
                    jsonb_build_object('analise', v_analise, 'sinal', v_sinal, 'valor', v_valor), v_motivo, p_quem);
            v_mudou := v_mudou + 1;
        END IF;
    END LOOP;

    IF v_mudou = 0 THEN
        RAISE EXCEPTION 'Nada mudou: os valores novos são iguais aos atuais.';
    END IF;
    RETURN jsonb_build_object('ok', true, 'mudancas', v_mudou);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION app.laudo_editar_linha(bigint, text, bigint, jsonb, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.laudo_editar_linha(bigint, text, bigint, jsonb, text) TO labflow_app_web;

COMMIT;
