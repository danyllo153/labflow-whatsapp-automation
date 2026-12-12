-- 155 - Laudo: "Editar linhas" muda a data da análise na FONTE (o registro), para o app e o laudo ficarem iguais
--
-- Faixa do app (150-199). Idempotente (CREATE OR REPLACE). Desfazer: 155_laudo_mudar_data_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 155_laudo_mudar_data.sql
--
-- O app (labflow_app_web) não escreve nas tabelas do bot; a data de cada linha do laudo passa por esta função, SECURITY DEFINER
-- com search_path fixo, que confere o cargo lá dentro (Admin e Analista) e guarda quem, quando e o valor antigo em
-- historico_alteracoes. Tipos aceitos (lista fechada, a mesma da Lixeira): recebimento_lotes e recebimento_nfc (data do
-- recebimento = data da análise), lotes_meio (recebido_em), coletas_superficie e coletas_agua_processo (a data da coleta; a
-- hora fica). Folha finalizada: recusada AQUI (a linha e a folha dela ficam travadas até o fim da transação), não só na API.
-- Data no futuro: recusada. C.T/B.L já lido NÃO impede (decisão do Danyllo, 11/12); TAB e Coliformes não dependem da data do lote
-- (testes.data_feito é própria), então nada a recusar por eles. Os prazos de leitura (C.T 48h, B.L 72h/120h) saem da data, então mudam junto.

BEGIN;
SET LOCAL lock_timeout = '5s';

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
