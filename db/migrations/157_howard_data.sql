-- 157 - Howard com data escolhida e "Editar linhas" do laudo do Howard
--
-- Faixa do app (150-199). Idempotente (CREATE OR REPLACE). Desfazer: 157_howard_data_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 157_howard_data.sql
--
-- 1) teste_howard(quem, composta, percentual, data): o Howard do app com a DATA DA ANÁLISE escolhida (a teste_acao da 043 grava sempre
--    CURRENT_DATE e segue como está: o bot e a 101 continuam chamando ela). Mesmas regras da teste_acao (cargo Admin/Analista, percentual
--    par de 0 a 100, composta de embarque); data sem valor = hoje em São Paulo; futura = recusada. Se a linha do laudo (app.laudo_linhas)
--    já existe, o dia dela acompanha a data nova.
-- 2) app.laudo_mudar_data ganha o tipo 'testes' (só o Howard): muda testes.data_feito e o dia da linha do laudo; folha finalizada
--    recusada, como nos outros tipos. O resto da função é a da 155, sem mudança.

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION teste_howard(p_quem bigint, p_composta_id bigint, p_percentual numeric, p_data date DEFAULT NULL)
RETURNS jsonb AS $$
DECLARE
    v_hoje date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_data date := COALESCE(p_data, v_hoje);
    v_id   bigint;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF p_percentual IS NULL OR p_percentual < 0 OR p_percentual > 100 OR p_percentual <> trunc(p_percentual) OR (p_percentual::int % 2) <> 0 THEN
        RAISE EXCEPTION 'Howard inválido: use um percentual par de 0 a 100 (50 campos, cada campo positivo vale 2%%).';
    END IF;
    IF v_data > v_hoje THEN
        RAISE EXCEPTION 'A data da análise não pode ser no futuro.';
    END IF;
    IF v_data < v_hoje - 3650 THEN
        RAISE EXCEPTION 'Data da análise inválida.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM compostas WHERE id = p_composta_id AND embarque_id IS NOT NULL) THEN
        RAISE EXCEPTION 'O Howard é da composta de embarque: a composta #% não é de embarque.', p_composta_id;
    END IF;
    IF EXISTS (SELECT 1 FROM testes t JOIN app.laudo_linhas l ON l.laudo = 'howard' AND l.ref = t.id::text
                 JOIN app.paginas_laudo p ON p.id = l.pagina_id
                WHERE t.tipo = 'HOWARD' AND t.composta_id = p_composta_id AND p.impresso_em IS NOT NULL) THEN
        RAISE EXCEPTION 'A folha deste laudo está finalizada (ou a linha não está numa folha). Reabra a folha antes de mudar a data.';
    END IF;
    INSERT INTO testes (tipo, composta_id, status, data_feito, feito_por, percentual, campos_positivos, resultado_em, resultado_por)
    VALUES ('HOWARD', p_composta_id, 'Concluída', v_data, p_quem, p_percentual, (p_percentual / 2)::int, now(), p_quem)
    ON CONFLICT (tipo, composta_id) DO UPDATE
      SET percentual = EXCLUDED.percentual, campos_positivos = EXCLUDED.campos_positivos, data_feito = EXCLUDED.data_feito,
          feito_por = EXCLUDED.feito_por, resultado_em = EXCLUDED.resultado_em, resultado_por = EXCLUDED.resultado_por
    RETURNING id INTO v_id;
    UPDATE app.laudo_linhas SET dia = v_data WHERE laudo = 'howard' AND ref = v_id::text AND dia IS DISTINCT FROM v_data;
    RETURN jsonb_build_object('ok', true, 'howards', 1, 'atualizados', 0, 'ignorados', 0,
        'texto', 'Howard da composta #' || p_composta_id || ': ' || trim_scale(p_percentual) || '% (' || (p_percentual / 2)::int || ' campos positivos de 50).');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION teste_howard(bigint, bigint, numeric, date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION teste_howard(bigint, bigint, numeric, date) TO labflow_app_web, labflow_app;

CREATE OR REPLACE FUNCTION app.laudo_mudar_data(p_quem bigint, p_tipo text, p_id bigint, p_data date) RETURNS jsonb AS $$
DECLARE
    v_cargo  text;
    v_tab    text;
    v_col    text;
    v_ts     boolean := false;
    v_onde   text := '';
    v_antes  date;
    v_hoje   date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_ts_ant timestamptz;
    v_aberta boolean;
    v_aberta_h boolean;
BEGIN
    SELECT cargo INTO v_cargo FROM usuarios WHERE id = p_quem;
    IF v_cargo IS NULL THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    IF v_cargo NOT IN ('Admin', 'Analista') THEN
        RAISE EXCEPTION 'Seu cargo não pode mudar a data de uma linha do laudo.';
    END IF;
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data da análise.';
    END IF;
    IF p_data > v_hoje THEN
        RAISE EXCEPTION 'A data da análise não pode ser no futuro.';
    END IF;
    IF p_data < v_hoje - 3650 THEN
        RAISE EXCEPTION 'Data da análise inválida.';
    END IF;
    IF p_tipo = 'testes' THEN  -- Howard (a linha do laudo é o teste; a data é testes.data_feito)
        SELECT data_feito INTO v_antes FROM public.testes WHERE id = p_id AND tipo = 'HOWARD' AND teste_pai_id IS NULL FOR UPDATE;
        IF v_antes IS NULL THEN
            RAISE EXCEPTION 'Linha não encontrada (talvez outra pessoa a tenha excluído).';
        END IF;
        SELECT p.impresso_em IS NULL INTO v_aberta_h FROM app.laudo_linhas l JOIN app.paginas_laudo p ON p.id = l.pagina_id
         WHERE l.laudo = 'howard' AND l.ref = p_id::text FOR UPDATE OF p;
        IF v_aberta_h IS DISTINCT FROM true THEN
            RAISE EXCEPTION 'A folha deste laudo está finalizada (ou a linha não está numa folha). Reabra a folha antes de mudar a data.';
        END IF;
        IF v_antes = p_data THEN
            RAISE EXCEPTION 'Nada mudou: a data nova é igual à atual.';
        END IF;
        UPDATE public.testes SET data_feito = p_data WHERE id = p_id;
        UPDATE app.laudo_linhas SET dia = p_data WHERE laudo = 'howard' AND ref = p_id::text;
        INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
        VALUES ('corrigido', 'public.testes', p_id, jsonb_build_object('data_feito', v_antes), jsonb_build_object('data_feito', p_data), 'data da análise (Editar linhas do laudo)', p_quem);
        RETURN jsonb_build_object('ok', true, 'antes', v_antes, 'depois', p_data);
    END IF;
    CASE p_tipo
        WHEN 'recebimento_lotes' THEN v_tab := 'public.recebimento_lotes'; v_col := 'data_recebimento';
        WHEN 'recebimento_nfc' THEN v_tab := 'public.recebimento_nfc'; v_col := 'data_recebimento';
        WHEN 'lotes_meio' THEN v_tab := 'app.lotes_meio'; v_col := 'recebido_em'; v_onde := ' AND excluido_em IS NULL';
        WHEN 'coletas_superficie' THEN v_tab := 'app.coletas_superficie'; v_col := 'coletada_em'; v_ts := true; v_onde := ' AND excluida_em IS NULL';
        WHEN 'coletas_agua_processo' THEN v_tab := 'app.coletas_agua_processo'; v_col := 'coletada_em'; v_ts := true; v_onde := ' AND excluida_em IS NULL';
        ELSE RAISE EXCEPTION 'Esse tipo de linha não tem a data mudada por aqui.';
    END CASE;
    IF v_ts THEN
        EXECUTE format('SELECT %I FROM %s WHERE id = $1%s FOR UPDATE', v_col, v_tab, v_onde) INTO v_ts_ant USING p_id;
        v_antes := (v_ts_ant AT TIME ZONE 'America/Sao_Paulo')::date;
    ELSE
        EXECUTE format('SELECT %I FROM %s WHERE id = $1%s FOR UPDATE', v_col, v_tab, v_onde) INTO v_antes USING p_id;
    END IF;
    IF v_antes IS NULL THEN
        RAISE EXCEPTION 'Linha não encontrada (talvez outra pessoa a tenha excluído).';
    END IF;
    -- a folha da linha tem de estar em preenchimento (trava a folha, para ninguém finalizar no meio)
    IF p_tipo IN ('recebimento_lotes', 'recebimento_nfc') THEN
        EXECUTE format('SELECT p.impresso_em IS NULL FROM %s x JOIN app.paginas_laudo p ON p.id = x.pagina_id WHERE x.%I = $1 FOR UPDATE OF p',
                       CASE p_tipo WHEN 'recebimento_lotes' THEN 'app.recebimento_laudo' ELSE 'app.recebimento_nfc_laudo' END,
                       CASE p_tipo WHEN 'recebimento_lotes' THEN 'recebimento_lote_id' ELSE 'recebimento_nfc_id' END) INTO v_aberta USING p_id;
    ELSE
        EXECUTE format('SELECT p.impresso_em IS NULL FROM %s t JOIN app.paginas_laudo p ON p.id = t.pagina_id WHERE t.id = $1 FOR UPDATE OF p', v_tab) INTO v_aberta USING p_id;
    END IF;
    IF v_aberta IS DISTINCT FROM true THEN
        RAISE EXCEPTION 'A folha deste laudo está finalizada (ou a linha não está numa folha). Reabra a folha antes de mudar a data.';
    END IF;
    IF v_antes = p_data THEN
        RAISE EXCEPTION 'Nada mudou: a data nova é igual à atual.';
    END IF;
    IF v_ts THEN  -- a hora da coleta fica; só o dia muda
        EXECUTE format('UPDATE %s SET %I = ($2 + (($3 AT TIME ZONE ''America/Sao_Paulo'')::time)) AT TIME ZONE ''America/Sao_Paulo'' WHERE id = $1', v_tab, v_col)
            USING p_id, p_data, v_ts_ant;
    ELSE
        EXECUTE format('UPDATE %s SET %I = $2 WHERE id = $1', v_tab, v_col) USING p_id, p_data;
    END IF;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', v_tab, p_id, jsonb_build_object(v_col, v_antes), jsonb_build_object(v_col, p_data), 'data da análise (Editar linhas do laudo)', p_quem);
    RETURN jsonb_build_object('ok', true, 'antes', v_antes, 'depois', p_data);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION app.laudo_mudar_data(bigint, text, bigint, date) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.laudo_mudar_data(bigint, text, bigint, date) TO labflow_app_web;

COMMIT;
