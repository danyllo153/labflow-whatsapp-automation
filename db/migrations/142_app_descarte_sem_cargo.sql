-- 142: descartar, descartar à mão e desfazer o descarte das caixas valem para qualquer usuário (app sem níveis, 03/12).
-- A exigência de cargo Admin/Analista sai; ficam as validações (caixa existe, ocupada, vencida). Permissões (GRANT) não mudam.
BEGIN;

CREATE OR REPLACE FUNCTION arquivo_descartar(p_quem bigint, p_tipo text, p_numero int, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_tipo  text := lower(trim(COALESCE(p_tipo, '')));
    v_hoje  date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_an    arquivo_navios%ROWTYPE;
    v_ate   date;
    v_n     int;
    v_resto int;
    v_lista text;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = v_tipo AND numero = p_numero) THEN
        RAISE EXCEPTION 'Caixa % não existe no arquivo %.', p_numero,
            CASE v_tipo WHEN 'tanque' THEN 'dos tanques (34 a 49)' WHEN 'recebimento' THEN 'do recebimento (' || arquivo_recebimento_faixas_texto() || ')' ELSE 'de navios' END;
    END IF;

    IF v_tipo = 'navio' THEN
        SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A caixa % está vazia.', p_numero;
        END IF;
        SELECT descarte_em INTO v_ate FROM vw_arquivo_caixas WHERE tipo = 'navio' AND numero = p_numero;
        IF v_ate IS NULL AND EXISTS (SELECT 1 FROM vw_arquivo_itens i
                                     WHERE i.caixa_tipo = 'navio' AND i.caixa = p_numero AND i.situacao <> 'Descartado'
                                       AND i.data_descarte IS NULL AND i.item IN ('pote', 'fcoj')
                                       AND arquivo_nome_navio(i.navio) = v_an.navio AND arquivo_viagem(i.viagem) = v_an.viagem) THEN
            RAISE EXCEPTION 'A caixa % (% %) ainda não tem data de liberação: o último drop do navio não foi lido.',
                p_numero, v_an.navio, v_an.viagem;
        END IF;
        IF v_ate IS NOT NULL AND v_ate > v_hoje THEN
            RAISE EXCEPTION 'A caixa % (% %) ainda não venceu: libera em %.', p_numero, v_an.navio, v_an.viagem, to_char(v_ate, 'DD/MM/YYYY');
        END IF;
        SELECT count(*), string_agg(i.descricao || COALESCE(' load ' || i.load, ''), '; ' ORDER BY i.item, i.descricao)
        INTO v_n, v_lista FROM vw_arquivo_itens i
        WHERE i.caixa_tipo = 'navio' AND i.caixa = p_numero AND i.situacao <> 'Descartado'
          AND arquivo_nome_navio(i.navio) = v_an.navio AND arquivo_viagem(i.viagem) = v_an.viagem;
        IF NOT p_previa THEN
            UPDATE arquivo_navios SET descartado_em = now(), descartado_por = p_quem WHERE id = v_an.id;
            UPDATE arquivo_amostras a SET status = 'Descartado', descartado_em = now(), descartado_por = p_quem
            FROM coletas c WHERE c.id = a.coleta_id AND a.tipo = 'pote' AND a.status = 'Arquivado' AND c.navio_id = v_an.navio_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'descartados', v_n,
            'texto', 'Caixa ' || p_numero || ' (navio ' || v_an.navio || ' ' || v_an.viagem || '): ' || COALESCE(v_lista, 'carga inicial')
                     || '. A caixa fica disponível.');
    END IF;

    SELECT count(*), string_agg(i.descricao || COALESCE(' lotes ' || i.lotes, '') || ' (' || to_char(i.data_ref, 'DD/MM/YYYY') || ')',
                                '; ' ORDER BY i.data_ref, i.descricao)
    INTO v_n, v_lista FROM vw_arquivo_itens i
    WHERE i.caixa_tipo = v_tipo AND i.caixa = p_numero AND i.situacao = 'Vencido';
    SELECT count(*) INTO v_resto FROM vw_arquivo_itens i
    WHERE i.caixa_tipo = v_tipo AND i.caixa = p_numero AND i.situacao = 'Arquivado';
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Nada vencido na caixa %.', p_numero
            || CASE WHEN v_resto > 0 THEN ' (' || v_resto || ' ainda dentro do prazo)' ELSE ' (está vazia)' END;
    END IF;
    IF NOT p_previa THEN
        IF v_tipo = 'recebimento' THEN
            UPDATE arquivo_recebimento SET descartado_em = now(), descartado_por = p_quem
            WHERE caixa = p_numero AND descartado_em IS NULL AND data_descarte <= v_hoje;
        ELSE
            UPDATE arquivo_amostras a SET status = 'Descartado', descartado_em = now(), descartado_por = p_quem
            FROM coletas c WHERE c.id = a.coleta_id AND a.tipo = 'bag' AND a.status = 'Arquivado' AND a.data_descarte <= v_hoje
              AND c.tanque ~ '^\d{1,4}$' AND c.tanque::int = p_numero;
        END IF;
    END IF;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'descartados', v_n,
        'texto', 'Caixa ' || p_numero || CASE v_tipo WHEN 'tanque' THEN ' (tanque ' || p_numero || ', bags)' ELSE ' (recebimento)' END
                 || ': ' || v_lista || '.'
                 || CASE WHEN v_resto > 0 THEN ' Ficam ' || v_resto || ' dentro do prazo.' ELSE ' A caixa fica disponível.' END);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_descartar_manual(p_quem bigint, p_tipo text, p_numero int, p_id bigint DEFAULT NULL,
                                                    p_previa boolean DEFAULT false) RETURNS jsonb AS $$
DECLARE
    v_tipo text := lower(trim(COALESCE(p_tipo, '')));
    v_an   arquivo_navios%ROWTYPE;
    v_n    int;
    v_bag  record;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    IF v_tipo = 'navio' THEN
        SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A caixa % já está livre.', p_numero;
        END IF;
        IF NOT p_previa THEN
            PERFORM arquivo_descartar_navio_agora(p_numero, p_quem);
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (' || v_an.navio || ' ' || v_an.viagem || ') marcada como descartada e liberada.');
    ELSIF v_tipo = 'recebimento' THEN
        SELECT count(*) INTO v_n FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em IS NULL;
        IF v_n = 0 THEN
            RAISE EXCEPTION 'A caixa % já está livre.', p_numero;
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_recebimento SET descartado_em = clock_timestamp(), descartado_por = p_quem
            WHERE caixa = p_numero AND descartado_em IS NULL;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (recebimento, ' || v_n || ' load' || CASE WHEN v_n > 1 THEN 's' ELSE '' END
                     || ') marcada como descartada e liberada.');
    ELSIF v_tipo = 'tanque' THEN
        SELECT a.id, c.tanque, c.data_coleta, a.status INTO v_bag FROM arquivo_amostras a JOIN coletas c ON c.id = a.coleta_id
        WHERE a.id = p_id AND a.tipo = 'bag';
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Bag não encontrada.';
        END IF;
        IF v_bag.status = 'Descartado' THEN
            RAISE EXCEPTION 'Essa bag já está descartada.';
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_amostras SET status = 'Descartado', descartado_em = clock_timestamp(), descartado_por = p_quem WHERE id = p_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Bag do tanque ' || v_bag.tanque || ' (coleta de ' || to_char(v_bag.data_coleta, 'DD/MM/YYYY') || ') marcada como descartada.');
    END IF;
    RAISE EXCEPTION 'Tipo de caixa desconhecido.';
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_reabrir(p_quem bigint, p_tipo text, p_numero int, p_id bigint DEFAULT NULL,
                                           p_previa boolean DEFAULT false) RETURNS jsonb AS $$
DECLARE
    v_tipo text := lower(trim(COALESCE(p_tipo, '')));
    v_an   arquivo_navios%ROWTYPE;
    v_em   timestamptz;
    v_n    int;
    v_bag  record;
BEGIN
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    IF v_tipo = 'navio' THEN
        IF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL) THEN
            RAISE EXCEPTION 'A caixa % já está ocupada: não dá para reabrir o descarte.', p_numero;
        END IF;
        SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NOT NULL
        ORDER BY descartado_em DESC, id DESC LIMIT 1;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A caixa % não tem descarte para desfazer.', p_numero;
        END IF;
        IF NOT p_previa THEN
            v_em := v_an.descartado_em;
            UPDATE arquivo_navios SET descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem WHERE id = v_an.id;
            UPDATE arquivo_amostras a SET status = 'Arquivado', descartado_em = NULL, descartado_por = NULL
            FROM coletas c WHERE c.id = a.coleta_id AND a.tipo = 'pote' AND a.status = 'Descartado' AND a.descartado_em = v_em
              AND c.navio_id = v_an.navio_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (' || v_an.navio || ' ' || v_an.viagem || ') volta a ficar ocupada.');
    ELSIF v_tipo = 'recebimento' THEN
        SELECT max(descartado_em) INTO v_em FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em IS NOT NULL;
        IF v_em IS NULL THEN
            RAISE EXCEPTION 'A caixa % não tem descarte para desfazer.', p_numero;
        END IF;
        SELECT count(*) INTO v_n FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em = v_em;
        IF NOT p_previa THEN
            UPDATE arquivo_recebimento SET descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem
            WHERE caixa = p_numero AND descartado_em = v_em;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (recebimento): ' || v_n || ' load' || CASE WHEN v_n > 1 THEN 's' ELSE '' END || ' voltam para a caixa.');
    ELSIF v_tipo = 'tanque' THEN
        SELECT a.id, c.tanque, c.data_coleta, a.status INTO v_bag FROM arquivo_amostras a JOIN coletas c ON c.id = a.coleta_id
        WHERE a.id = p_id AND a.tipo = 'bag';
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Bag não encontrada.';
        END IF;
        IF v_bag.status <> 'Descartado' THEN
            RAISE EXCEPTION 'Essa bag não está descartada.';
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_amostras SET status = 'Arquivado', descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem WHERE id = p_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Bag do tanque ' || v_bag.tanque || ' (coleta de ' || to_char(v_bag.data_coleta, 'DD/MM/YYYY') || ') volta para a caixa.');
    END IF;
    RAISE EXCEPTION 'Tipo de caixa desconhecido.';
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

COMMIT;
