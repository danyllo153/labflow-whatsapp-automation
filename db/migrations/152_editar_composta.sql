-- 152 - Editar os lotes de uma composta do recebimento (aba "Iniciar análise" de TAB e Coliformes)
--
-- Algumas compostas nasceram com o intervalo de lotes errado (ex.: "(17-21)" devia ser outro). A função editar_composta troca os
-- lotes da composta pelos novos, com as mesmas regras de criar_compostas: só Admin e Analista; os lotes têm de ser do MESMO load
-- da composta e já recebidos; um lote que já está em OUTRA composta é aceito, mas só com p_confirmar (a primeira chamada devolve os conflitos sem gravar; ao confirmar, o lote muda de composta e o resultado lista as compostas que o perderam, para a tela mandar editar). Recusa se a outra composta ficaria sem lote. Composta de embarque não entra (amostras, não lotes).
-- O laudo, vw_compostas e as listas leem composta_lotes ao vivo, então nada mais precisa ser atualizado.
-- Quem e quando: historico_alteracoes (tipo 'corrigido', tabela 'compostas', antes/depois com os lotes). Não mexe no que foi lido.
-- Desfazer: 152_editar_composta_desfazer.sql (só tira a função; as compostas já corrigidas ficam como estão).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 152_editar_composta.sql

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION editar_composta(p_quem bigint, p_composta_id bigint, p_lotes int[], p_motivo text DEFAULT NULL,
                                           p_confirmar boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_load   bigint;
    v_emb    bigint;
    v_antes  int[];
    v_novos  int[];
    v_erros  text;
    v_conf   jsonb;
    rr       record;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    SELECT c.load_id, c.embarque_id INTO v_load, v_emb FROM compostas c WHERE c.id = p_composta_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Composta #% não encontrada.', p_composta_id;
    END IF;
    IF v_load IS NULL OR v_emb IS NOT NULL THEN
        RAISE EXCEPTION 'A composta #% é de embarque: só dá para editar os lotes de composta do recebimento.', p_composta_id;
    END IF;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_novos FROM unnest(p_lotes) x WHERE x IS NOT NULL;
    IF v_novos IS NULL THEN
        RAISE EXCEPTION 'Diga os lotes da composta, ex.: 17-21.';
    END IF;
    SELECT array_agg(rl.lote ORDER BY rl.lote) INTO v_antes
    FROM composta_lotes cl JOIN recebimento_lotes rl ON rl.id = cl.recebimento_lote_id WHERE cl.composta_id = p_composta_id;

    SELECT string_agg('lote ' || p.lote || ' não foi recebido neste load', '; ' ORDER BY p.lote) INTO v_erros
    FROM unnest(v_novos) AS p(lote) WHERE NOT EXISTS (SELECT 1 FROM recebimento_lotes rl WHERE rl.load_id = v_load AND rl.lote = p.lote);
    IF v_erros IS NOT NULL THEN
        RAISE EXCEPTION 'Composta não alterada: %.', v_erros;
    END IF;

    -- lotes que hoje estão em OUTRA composta: aceita, mas avisa (a composta que perde o lote precisa ser revista)
    SELECT coalesce(jsonb_agg(jsonb_build_object('composta_id', x.composta_id, 'lotes_tomados', to_jsonb(x.tomados),
                                                 'lotes_antes', to_jsonb(x.todos),
                                                 'lotes_restantes', to_jsonb(ARRAY(SELECT y FROM unnest(x.todos) y WHERE NOT y = ANY (x.tomados))))
                                   ORDER BY x.composta_id), '[]'::jsonb)
    INTO v_conf
    FROM (SELECT cl.composta_id,
                 array_agg(rl.lote ORDER BY rl.lote) FILTER (WHERE rl.lote = ANY (v_novos)) AS tomados,
                 (SELECT array_agg(r2.lote ORDER BY r2.lote) FROM composta_lotes c2 JOIN recebimento_lotes r2 ON r2.id = c2.recebimento_lote_id
                  WHERE c2.composta_id = cl.composta_id) AS todos
          FROM composta_lotes cl JOIN recebimento_lotes rl ON rl.id = cl.recebimento_lote_id
          WHERE rl.load_id = v_load AND cl.composta_id <> p_composta_id
          GROUP BY cl.composta_id HAVING bool_or(rl.lote = ANY (v_novos))) x;
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(v_conf) j WHERE jsonb_array_length(j->'lotes_restantes') = 0) THEN
        RAISE EXCEPTION 'Composta não alterada: ficaria sem nenhum lote a composta #%. Edite essa primeiro.',
            (SELECT (j->>'composta_id') FROM jsonb_array_elements(v_conf) j WHERE jsonb_array_length(j->'lotes_restantes') = 0 LIMIT 1);
    END IF;

    IF jsonb_array_length(v_conf) > 0 AND NOT p_confirmar THEN
        RETURN jsonb_build_object('ok', true, 'gravado', false, 'composta_id', p_composta_id, 'antes', to_jsonb(v_antes),
                                  'depois', to_jsonb(v_novos), 'conflitos', v_conf);
    END IF;

    FOR rr IN SELECT (j->>'composta_id')::bigint AS id, ARRAY(SELECT jsonb_array_elements_text(j->'lotes_antes')::int) AS antes,
                    ARRAY(SELECT jsonb_array_elements_text(j->'lotes_restantes')::int) AS depois
             FROM jsonb_array_elements(v_conf) j LOOP
        PERFORM 1 FROM compostas WHERE id = rr.id FOR UPDATE;
        DELETE FROM composta_lotes cl USING recebimento_lotes rl
        WHERE cl.composta_id = rr.id AND rl.id = cl.recebimento_lote_id AND rl.lote = ANY (v_novos);
        INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
        VALUES ('corrigido', 'compostas', rr.id, jsonb_build_object('lotes', to_jsonb(rr.antes)), jsonb_build_object('lotes', to_jsonb(rr.depois)),
                'perdeu lote para a composta #' || p_composta_id, p_quem);
    END LOOP;
    DELETE FROM composta_lotes cl USING recebimento_lotes rl
    WHERE cl.composta_id = p_composta_id AND rl.id = cl.recebimento_lote_id AND NOT (rl.lote = ANY (v_novos));
    INSERT INTO composta_lotes (composta_id, recebimento_lote_id)
    SELECT p_composta_id, rl.id FROM recebimento_lotes rl
    WHERE rl.load_id = v_load AND rl.lote = ANY (v_novos)
      AND NOT EXISTS (SELECT 1 FROM composta_lotes x WHERE x.composta_id = p_composta_id AND x.recebimento_lote_id = rl.id);

    IF v_antes IS DISTINCT FROM v_novos THEN
        INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
        VALUES ('corrigido', 'compostas', p_composta_id, jsonb_build_object('lotes', to_jsonb(v_antes)),
                jsonb_build_object('lotes', to_jsonb(v_novos)), NULLIF(trim(COALESCE(p_motivo, '')), ''), p_quem);
    END IF;
    RETURN jsonb_build_object('ok', true, 'gravado', true, 'composta_id', p_composta_id, 'antes', to_jsonb(v_antes), 'depois', to_jsonb(v_novos),
                              'conflitos', v_conf);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE EXECUTE ON FUNCTION editar_composta(bigint, bigint, int[], text, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION editar_composta(bigint, bigint, int[], text, boolean) TO labflow_app_web;

COMMIT;
