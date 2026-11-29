-- 114 — Lixeira, parte 3 (29/11/2026): apagar a folha E as análises dela; corrigir registro com histórico
--
-- As 112 e 113 já foram aplicadas em bancos (a Lite não reaplica arquivo com o mesmo nome): tudo novo vem aqui, idempotente
-- (CREATE OR REPLACE, ADD COLUMN IF NOT EXISTS).
--   * lixeira_apagar_folha_com_registros / lixeira_previa_folha: "Apagar a folha e as análises dela". Cada registro da folha
--     sai pelo mesmo fecho do Excluir (e recusa igual se algo é usado em outra tela); tudo vira UM item da Lixeira.
--   * lixeira_restaurar_folha(3 args) e lixeira_restaurar: restauram a folha e depois cada registro, na folha de antes.
--   * corrigir_registro: corrige campos que a pessoa digitou (lista por tipo em lixeira_tipos.editaveis), grava quem, quando e o
--     valor antigo em historico_alteracoes e diz se a folha do laudo já foi finalizada.
-- Só ADD/CREATE OR REPLACE. Desfazer: 114_app_lixeira_parte3_desfazer.sql.

BEGIN;

-- A. apagar a folha E as análises dela: cada registro da folha vai para a Lixeira como o Excluir de cada tela faria (mesmo fecho,
--    mesma recusa se algo é usado em outra tela) e tudo entra num item só, junto com a folha.
CREATE OR REPLACE FUNCTION app.lixeira_apagar_folha_com_registros(p_tabela text, p_id bigint, p_rotulo text, p_quem bigint) RETURNS bigint AS $$
DECLARE
    r        record;
    l        record;
    x        record;
    v_ids    bigint[];
    v_alvos  jsonb := '[]'::jsonb;
    a        jsonb;
    v_tipo   text;
    v_existe boolean;
    v_lx     bigint;
    v_regs   jsonb := '[]'::jsonb;
    v_mais   integer := 0;
    v_folha  bigint;
    v_dados  jsonb;
BEGIN
    IF p_tabela NOT IN ('app.paginas_laudo', 'app.laudos_esterilizacao') THEN
        RAISE EXCEPTION 'Tipo de folha desconhecido.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE id = $1 AND excluida_em IS NULL)', p_tabela) INTO v_existe USING p_id;
    IF NOT v_existe THEN
        RAISE EXCEPTION 'Folha não encontrada.';
    END IF;

    -- 1. quais registros estão na folha (as colunas que apontam para ela, mais o "ref" das linhas de laudo)
    FOR r IN
        SELECT app.lixeira_nome(k.conrelid) AS tab, a2.attname AS col
        FROM pg_constraint k JOIN pg_attribute a2 ON a2.attrelid = k.conrelid AND a2.attnum = k.conkey[1]
        WHERE k.contype = 'f' AND k.confrelid = p_tabela::regclass
    LOOP
        v_ids := '{}';
        IF r.tab = 'app.incubacao_dias' THEN
            CONTINUE;   -- o dia da incubação não é um registro: só o lugar
        ELSIF r.tab = 'app.laudo_linhas' THEN
            FOR l IN SELECT ll.laudo, ll.ref FROM app.laudo_linhas ll WHERE ll.pagina_id = p_id LOOP
                FOR x IN SELECT * FROM app.lixeira_laudo_linhas m WHERE l.laudo LIKE m.laudo_como AND m.laudo_como NOT LIKE 'contra-%' LOOP   -- lista fechada: os contra-* são do Arquivo/Embarque, ficam e só perdem o lugar
                    EXECUTE format('SELECT coalesce(array_agg(t.id), ''{}''::bigint[]) FROM %s t, (SELECT $1::text AS laudo, $2::text AS ref) l WHERE %s', x.tabela, x.condicao)
                        INTO v_ids USING l.laudo, l.ref;
                    SELECT tipo INTO v_tipo FROM app.lixeira_tipos WHERE tabela::regclass = x.tabela::regclass;
                    IF v_tipo IS NOT NULL THEN
                        v_alvos := v_alvos || (SELECT coalesce(jsonb_agg(jsonb_build_object('tipo', v_tipo, 'id', i)), '[]'::jsonb) FROM unnest(v_ids) i);
                    END IF;
                END LOOP;
            END LOOP;
            CONTINUE;
        ELSIF r.tab = 'app.recebimento_laudo' THEN
            SELECT array_agg(recebimento_lote_id) INTO v_ids FROM app.recebimento_laudo WHERE pagina_id = p_id;
            v_tipo := 'recebimento_lotes';
        ELSIF r.tab = 'app.recebimento_nfc_laudo' THEN
            SELECT array_agg(recebimento_nfc_id) INTO v_ids FROM app.recebimento_nfc_laudo WHERE pagina_id = p_id;
            v_tipo := 'recebimento_nfc';
        ELSE
            EXECUTE format('SELECT array_agg(id) FROM %s WHERE %I = $1', r.tab, r.col) INTO v_ids USING p_id;
            SELECT tipo INTO v_tipo FROM app.lixeira_tipos WHERE tabela::regclass = r.tab::regclass;
            IF v_ids IS NOT NULL AND v_tipo IS NULL THEN
                RAISE EXCEPTION 'Não dá para apagar as análises desta folha: "%" não está na lista da Lixeira.', r.tab;
            END IF;
        END IF;
        IF v_ids IS NOT NULL THEN
            v_alvos := v_alvos || (SELECT coalesce(jsonb_agg(jsonb_build_object('tipo', v_tipo, 'id', i)), '[]'::jsonb) FROM unnest(v_ids) i);
        END IF;
    END LOOP;

    -- 2. cada registro pelo mesmo caminho do Excluir (recusa se algo é usado em outra tela); a foto entra no item da folha
    FOR a IN SELECT e FROM (SELECT DISTINCT ON (e2 ->> 'tipo', e2 ->> 'id') e2 AS e FROM jsonb_array_elements(v_alvos) e2 ORDER BY e2 ->> 'tipo', e2 ->> 'id') d LOOP
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE id = $1)', (SELECT tabela FROM app.lixeira_tipos WHERE tipo = a ->> 'tipo')) INTO v_existe USING (a ->> 'id')::bigint;
        CONTINUE WHEN NOT v_existe;   -- já saiu junto com outro (fecho)
        v_lx := app.lixeira_excluir(a ->> 'tipo', (a ->> 'id')::bigint, p_quem);
        SELECT jsonb_build_object('tipo', x2.tipo, 'tela', x2.tela, 'registro_id', x2.registro_id, 'rotulo', x2.rotulo, 'itens', x2.itens, 'dados', x2.dados),
               x2.itens INTO v_dados, v_folha FROM app.lixeira x2 WHERE x2.id = v_lx;
        v_regs := v_regs || jsonb_build_array(v_dados);
        v_mais := v_mais + v_folha;
        DELETE FROM app.lixeira WHERE id = v_lx;
    END LOOP;

    -- 3. a folha (com o que sobrou nela: só o lugar de linhas sem registro) e o item único
    v_folha := app.lixeira_apagar_folha(p_tabela, p_id, p_rotulo, p_quem);
    UPDATE app.lixeira SET dados = jsonb_set(dados, '{folha,registros}', v_regs), itens = itens + v_mais WHERE id = v_folha;
    RETURN v_folha;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- B. prévia do "folha e análises": roda e desfaz; devolve a soma por tabela
CREATE OR REPLACE FUNCTION app.lixeira_previa_folha(p_tabela text, p_id bigint, p_quem bigint) RETURNS jsonb AS $$
DECLARE
    v_lx  bigint;
    v_out jsonb;
BEGIN
    BEGIN
        v_lx := app.lixeira_apagar_folha_com_registros(p_tabela, p_id, 'previa', p_quem);
        SELECT jsonb_build_object('tabelas', coalesce((
                   SELECT jsonb_agg(jsonb_build_object('tabela', s.tabela, 'n', s.n))
                   FROM (SELECT t ->> 'tabela' AS tabela, sum(jsonb_array_length(t -> 'linhas'))::int AS n
                         FROM app.lixeira x, jsonb_array_elements(x.dados -> 'folha' -> 'registros') rg, jsonb_array_elements(rg -> 'dados' -> 'tabelas') t
                         WHERE x.id = v_lx GROUP BY 1) s), '[]'::jsonb))
          INTO v_out;
        RAISE EXCEPTION 'previa' USING ERRCODE = 'P0999';
    EXCEPTION WHEN SQLSTATE 'P0999' THEN
        RETURN v_out;
    END;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- D. corrigir registro: campos que a pessoa digitou ao registrar; grava quem, quando e o valor antigo no histórico
ALTER TABLE app.lixeira_tipos ADD COLUMN IF NOT EXISTS editaveis text[] NOT NULL DEFAULT '{}';
UPDATE app.lixeira_tipos SET editaveis = ARRAY['lote', 'recebido_em', 'conservacao', 'ph', 'observacao'] WHERE tipo = 'lotes_meio';
UPDATE app.lixeira_tipos SET editaveis = ARRAY['texto'] WHERE tipo = 'registros_turno';
UPDATE app.lixeira_tipos SET editaveis = ARRAY['caixa', 'data_arquivada'] WHERE tipo = 'arquivo_recebimento';

CREATE OR REPLACE FUNCTION app.corrigir_registro(p_tipo text, p_id bigint, p_campos jsonb, p_quem bigint) RETURNS jsonb AS $$
DECLARE
    v_tipo   app.lixeira_tipos;
    v_tab    text;
    v_chave  text;
    v_antes  jsonb;
    v_depois jsonb;
    v_ant    jsonb := '{}'::jsonb;
    v_dep    jsonb := '{}'::jsonb;
    v_novo   jsonb;
    v_rotulo text;
    v_final  boolean := false;
    v_col    text;
    v_sets   text;
BEGIN
    IF p_quem IS NULL OR NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT * INTO v_tipo FROM app.lixeira_tipos WHERE tipo = p_tipo;
    IF NOT FOUND OR cardinality(v_tipo.editaveis) = 0 THEN
        RAISE EXCEPTION 'Este tipo de registro não pode ser corrigido por aqui.';
    END IF;
    IF p_campos IS NULL OR jsonb_typeof(p_campos) <> 'object' OR p_campos = '{}'::jsonb THEN
        RAISE EXCEPTION 'Diga o que corrigir.';
    END IF;
    FOR v_chave IN SELECT jsonb_object_keys(p_campos) LOOP
        IF NOT v_chave = ANY (v_tipo.editaveis) THEN
            RAISE EXCEPTION 'Esse campo não pode ser corrigido: %.', v_chave;
        END IF;
    END LOOP;
    v_tab := app.lixeira_nome(v_tipo.tabela::regclass::oid);
    EXECUTE format('SELECT to_jsonb(t) FROM %s t WHERE t.id = $1 FOR UPDATE', v_tab) INTO v_antes USING p_id;
    IF v_antes IS NULL THEN
        RAISE EXCEPTION 'Registro não encontrado (talvez outra pessoa o tenha excluído).';
    END IF;
    -- regras de cada tipo (o que o registro já pedia ao ser digitado)
    IF p_tipo = 'arquivo_recebimento' THEN
        IF p_campos ? 'caixa' AND ((p_campos ->> 'caixa') !~ '^\d+$' OR (p_campos ->> 'caixa')::int NOT BETWEEN 121 AND 153) THEN
            RAISE EXCEPTION 'As caixas do recebimento vão de 121 a 153.';
        END IF;
    END IF;
    IF p_tipo = 'registros_turno' AND (p_campos ? 'texto') THEN
        v_novo := jsonb_build_object('texto', btrim(regexp_replace(p_campos ->> 'texto', '\s+', ' ', 'g')));
        IF (v_novo ->> 'texto') = '' OR length(v_novo ->> 'texto') > 200 THEN
            RAISE EXCEPTION 'Escreva o que foi feito (até 200 letras).';
        END IF;
        p_campos := p_campos || v_novo;
    END IF;
    IF p_tipo = 'lotes_meio' THEN
        FOREACH v_col IN ARRAY ARRAY['lote', 'conservacao', 'ph', 'observacao'] LOOP
            IF p_campos ? v_col THEN
                p_campos := jsonb_set(p_campos, ARRAY[v_col], coalesce(to_jsonb(nullif(btrim(p_campos ->> v_col), '')), 'null'::jsonb));
            END IF;
        END LOOP;
        IF p_campos ? 'recebido_em' AND (p_campos ->> 'recebido_em')::date > current_date THEN
            RAISE EXCEPTION 'A data de recebimento não pode ser no futuro.';
        END IF;
    END IF;
    SELECT string_agg(format('%I = r.%I', k, k), ', ') INTO v_sets FROM jsonb_object_keys(p_campos) k;
    IF p_tipo = 'arquivo_recebimento' AND p_campos ? 'data_arquivada' THEN
        v_sets := v_sets || ', data_descarte = r.data_arquivada + 7';   -- cada load vence 7 dias depois de arquivado
    END IF;
    BEGIN
        EXECUTE format('UPDATE %s t SET %s FROM jsonb_populate_record(NULL::%s, $2) r WHERE t.id = $1', v_tab, v_sets, v_tab) USING p_id, p_campos;
    EXCEPTION
        WHEN invalid_text_representation OR invalid_datetime_format OR datetime_field_overflow OR numeric_value_out_of_range THEN
            RAISE EXCEPTION 'Valor inválido: confira as datas e os números.';
        WHEN not_null_violation THEN
            RAISE EXCEPTION 'Esse campo não pode ficar vazio.';
        WHEN check_violation THEN
            RAISE EXCEPTION 'Valor fora do permitido (tamanho ou formato): confira os campos.';
        WHEN foreign_key_violation THEN
            RAISE EXCEPTION 'Essa caixa não existe.';
        WHEN unique_violation THEN
            RAISE EXCEPTION 'Já existe outro registro com esses valores.';
    END;
    EXECUTE format('SELECT to_jsonb(t) FROM %s t WHERE t.id = $1', v_tab) INTO v_depois USING p_id;
    FOR v_chave IN SELECT k FROM unnest(ARRAY(SELECT jsonb_object_keys(p_campos))
                       || CASE WHEN p_tipo = 'arquivo_recebimento' AND p_campos ? 'data_arquivada' THEN ARRAY['data_descarte'] ELSE ARRAY[]::text[] END) k LOOP
        IF v_antes -> v_chave IS DISTINCT FROM v_depois -> v_chave THEN
            v_ant := v_ant || jsonb_build_object(v_chave, v_antes -> v_chave);
            v_dep := v_dep || jsonb_build_object(v_chave, v_depois -> v_chave);
        END IF;
    END LOOP;
    IF v_ant = '{}'::jsonb THEN
        RAISE EXCEPTION 'Nada mudou: os valores novos são iguais aos atuais.';
    END IF;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', v_tipo.tabela, p_id, v_ant, v_dep, NULL, p_quem);
    EXECUTE format('SELECT %s FROM %s t WHERE t.id = $1', v_tipo.rotulo, v_tab) INTO v_rotulo USING p_id;
    -- a folha onde o registro está já foi finalizada? (coluna da folha no próprio registro, ou a linha de laudo)
    SELECT a2.attname INTO v_col FROM pg_constraint k JOIN pg_attribute a2 ON a2.attrelid = k.conrelid AND a2.attnum = k.conkey[1]
    WHERE k.contype = 'f' AND k.conrelid = v_tipo.tabela::regclass AND k.confrelid = 'app.paginas_laudo'::regclass LIMIT 1;
    IF v_col IS NOT NULL THEN
        EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s t JOIN app.paginas_laudo p ON p.id = t.%I WHERE t.id = $1 AND p.impresso_em IS NOT NULL)', v_tab, v_col) INTO v_final USING p_id;
    END IF;
    IF NOT v_final THEN
        SELECT bool_or(f) INTO v_final FROM (
            SELECT (SELECT EXISTS (SELECT 1 FROM app.laudo_linhas l JOIN app.paginas_laudo p ON p.id = l.pagina_id WHERE l.laudo LIKE m.laudo_como AND p.impresso_em IS NOT NULL
                     AND app.corrigir_linha_bate(m.tabela, m.condicao, p_id, l.laudo, l.ref))) AS f
            FROM app.lixeira_laudo_linhas m WHERE m.tabela::regclass = v_tipo.tabela::regclass) q;
    END IF;
    RETURN jsonb_build_object('rotulo', v_rotulo, 'folha_finalizada', coalesce(v_final, false));
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- a linha de laudo (laudo, ref) é a do registro t.id? (usa a mesma condição da Lixeira)
CREATE OR REPLACE FUNCTION app.corrigir_linha_bate(p_tabela text, p_condicao text, p_id bigint, p_laudo text, p_ref text) RETURNS boolean AS $$
DECLARE v boolean;
BEGIN
    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s t, (SELECT $2::text AS laudo, $3::text AS ref) l WHERE t.id = $1 AND (%s))', p_tabela, p_condicao)
        INTO v USING p_id, p_laudo, p_ref;
    RETURN v;
END;
$$ LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, app, pg_temp;

CREATE OR REPLACE FUNCTION app.lixeira_restaurar_folha(p_id bigint, p_quem bigint, p_capacidades jsonb) RETURNS jsonb AS $$
DECLARE
    v_reg    app.lixeira;
    v_f      jsonb;
    v_tabela text;
    v_g      jsonb;
    v_pk     jsonb;
    v_onde   text;
    v_fora   bigint;
    v_row    jsonb;
    v_regs   jsonb;
    v_rg     jsonb;
    v_novo   bigint;
    v_res    jsonb;
    v_sem    jsonb := '[]'::jsonb;
    v_lau    jsonb := '[]'::jsonb;
BEGIN
    SELECT * INTO v_reg FROM app.lixeira WHERE id = p_id FOR UPDATE;
    v_f := v_reg.dados -> 'folha';
    v_tabela := v_f ->> 'tabela';
    IF v_tabela NOT IN ('app.paginas_laudo', 'app.laudos_esterilizacao') THEN
        RAISE EXCEPTION 'Formato da Lixeira desconhecido: não dá para restaurar este item.';
    END IF;
    v_row := v_f -> 'linha';
    EXECUTE format('SELECT count(*) FROM %s WHERE id = $1', v_tabela) INTO v_fora USING (v_row ->> 'id')::bigint;
    IF v_fora > 0 THEN
        RAISE EXCEPTION 'Não dá para restaurar: a folha já existe.';
    END IF;
    -- as linhas que estavam nela têm de continuar sem folha (se alguma já foi para outra folha, nada muda)
    FOR v_g IN SELECT jsonb_array_elements(v_f -> 'linhas') LOOP
        FOR v_pk IN SELECT jsonb_array_elements(v_g -> 'pks') LOOP
            SELECT string_agg(format('t.%I = r.%I', k, k), ' AND ') INTO v_onde FROM jsonb_object_keys(v_pk) k;
            EXECUTE format('SELECT count(*) FROM %s t, jsonb_populate_record(NULL::%s, $1) r WHERE %s AND t.%I IS NOT NULL',
                           v_g ->> 'tabela', v_g ->> 'tabela', v_onde, v_g ->> 'coluna') INTO v_fora USING v_pk;
            IF v_fora > 0 THEN
                RAISE EXCEPTION 'Não dá para restaurar: uma ou mais linhas desta folha já foram para outra folha. Tire-as de lá antes ou deixe como está.';
            END IF;
        END LOOP;
    END LOOP;
    -- a folha volta aberta (a incubação não deixa mexer nas linhas de folha finalizada); o estado de antes volta no fim
    EXECUTE format('INSERT INTO %s OVERRIDING SYSTEM VALUE SELECT (jsonb_populate_record(NULL::%s, $1)).*', v_tabela, v_tabela)
        USING v_row || '{"impresso_em": null, "impresso_por": null}'::jsonb;
    FOR v_g IN SELECT jsonb_array_elements(v_f -> 'linhas') LOOP
        FOR v_pk IN SELECT jsonb_array_elements(v_g -> 'pks') LOOP
            SELECT string_agg(format('t.%I = r.%I', k, k), ' AND ') INTO v_onde FROM jsonb_object_keys(v_pk) k;
            EXECUTE format('UPDATE %s t SET %I = $2 FROM jsonb_populate_record(NULL::%s, $1) r WHERE %s AND t.%I IS NULL',
                           v_g ->> 'tabela', v_g ->> 'coluna', v_g ->> 'tabela', v_onde, v_g ->> 'coluna') USING v_pk, (v_row ->> 'id')::bigint;
        END LOOP;
    END LOOP;
    IF v_tabela = 'app.paginas_laudo' AND jsonb_array_length(v_f -> 'nomes') > 0 THEN
        INSERT INTO app.nomes_no_laudo SELECT * FROM jsonb_populate_recordset(NULL::app.nomes_no_laudo, v_f -> 'nomes') ON CONFLICT DO NOTHING;
    END IF;
    -- as análises que saíram junto (modo "folha e análises"): voltam pelo mesmo caminho do restaurar de cada tela, já com a folha no lugar
    v_regs := coalesce(v_f -> 'registros', '[]'::jsonb);
    FOR v_rg IN SELECT e FROM jsonb_array_elements(v_regs) WITH ORDINALITY q(e, o) ORDER BY o DESC LOOP
        INSERT INTO app.lixeira (tipo, tela, registro_id, rotulo, itens, dados, excluido_por)
        VALUES (v_rg ->> 'tipo', v_rg ->> 'tela', (v_rg ->> 'registro_id')::bigint, v_rg ->> 'rotulo', (v_rg ->> 'itens')::int, v_rg -> 'dados', p_quem)
        RETURNING id INTO v_novo;
        v_res := app.lixeira_restaurar(v_novo, p_quem, p_capacidades);
        v_sem := v_sem || coalesce(v_res -> 'sem_folha', '[]'::jsonb);
        v_lau := v_lau || coalesce(v_res -> 'laudos', '[]'::jsonb);
    END LOOP;
    IF v_row ->> 'impresso_em' IS NOT NULL THEN
        EXECUTE format('UPDATE %s SET impresso_por = $2, impresso_em = $3 WHERE id = $1', v_tabela)
            USING (v_row ->> 'id')::bigint, (v_row ->> 'impresso_por')::bigint, (v_row ->> 'impresso_em')::timestamptz;
    END IF;
    DELETE FROM app.lixeira WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('recuperado', v_tabela, v_reg.registro_id, NULL, jsonb_build_object('rotulo', v_reg.rotulo), 'lixeira', p_quem);
    RETURN jsonb_build_object('rotulo', v_reg.rotulo, 'tela', v_reg.tela, 'sem_folha', v_sem, 'laudos', v_lau);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

CREATE OR REPLACE FUNCTION app.lixeira_restaurar(p_id bigint, p_quem bigint, p_capacidades jsonb DEFAULT '{}'::jsonb) RETURNS jsonb AS $$
DECLARE
    v_reg      app.lixeira;
    v_t        jsonb;
    v_tab      text;
    v_linhas   jsonb;
    v_cols     text;
    v_row      jsonb;
    v_fk       record;
    v_pai      bigint;
    v_laudo    text;
    v_aberta   boolean;
    v_cap      integer;
    v_pk       text[];
    v_colocar  jsonb := '[]'::jsonb;
    v_x        jsonb;
    v_rel      jsonb;
    v_set      text;
    v_where    text;
    v_refazer  jsonb := '[]'::jsonb;
BEGIN
    IF p_quem IS NULL OR NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT * INTO v_reg FROM app.lixeira WHERE id = p_id FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Esse item não está mais na Lixeira (já foi restaurado ou passou de 30 dias).';
    END IF;
    IF v_reg.tipo IN ('folha_laudo', 'folha_esterilizacao') THEN
        RETURN app.lixeira_restaurar_folha(p_id, p_quem, p_capacidades);
    END IF;
    IF (v_reg.dados ->> 'versao')::int <> 1 THEN
        RAISE EXCEPTION 'Formato da Lixeira desconhecido: não dá para restaurar este item.';
    END IF;

    FOR v_t IN SELECT jsonb_array_elements(v_reg.dados -> 'tabelas') LOOP
        v_tab := v_t ->> 'tabela';
        v_linhas := v_t -> 'linhas';
        SELECT string_agg(quote_ident(attname), ', ' ORDER BY attnum) INTO v_cols
        FROM pg_attribute WHERE attrelid = v_tab::regclass AND attnum > 0 AND NOT attisdropped AND attgenerated = '';
        SELECT array_agg(a.attname ORDER BY k.ord) INTO v_pk
        FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
        WHERE i.indrelid = v_tab::regclass AND i.indisprimary;

        -- só o lugar da linha na folha (a regra de cada laudo refaz, numa folha aberta, quando a API chama o "preparar" dele)
        IF v_tab IN ('app.recebimento_laudo', 'app.recebimento_nfc_laudo', 'app.incubacao_dias') THEN
            v_refazer := v_refazer || (SELECT coalesce(jsonb_agg(DISTINCT r ->> '__laudo'), '[]'::jsonb) FROM jsonb_array_elements(v_linhas) r);
            CONTINUE;
        END IF;

        -- colunas que apontam para uma folha (laudo) ou para o laudo da esterilização
        IF EXISTS (SELECT 1 FROM pg_constraint k WHERE k.contype = 'f' AND k.conrelid = v_tab::regclass
                   AND k.confrelid IN ('app.paginas_laudo'::regclass, 'app.laudos_esterilizacao'::regclass)) THEN
            FOR v_row IN SELECT jsonb_array_elements(v_linhas) LOOP
                FOR v_fk IN
                    SELECT a.attname AS col, k.confrelid = 'app.paginas_laudo'::regclass AS e_pagina, app.lixeira_nome(k.confrelid) AS pai
                    FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
                    WHERE k.contype = 'f' AND k.conrelid = v_tab::regclass
                      AND k.confrelid IN ('app.paginas_laudo'::regclass, 'app.laudos_esterilizacao'::regclass)
                LOOP
                    v_pai := (v_row ->> v_fk.col)::bigint;
                    CONTINUE WHEN v_pai IS NULL;
                    v_laudo := v_row ->> '__laudo';
                    EXECUTE format('SELECT EXISTS (SELECT 1 FROM %s WHERE id = $1 AND impresso_em IS NULL AND excluida_em IS NULL)', v_fk.pai)
                        INTO v_aberta USING v_pai;
                    IF v_aberta AND v_fk.e_pagina AND v_laudo IS NOT NULL AND p_capacidades ? v_laudo THEN
                        v_cap := (p_capacidades ->> v_laudo)::int;
                        v_aberta := app.lixeira_ocupacao(v_pai) < v_cap;
                    END IF;
                    IF NOT v_aberta THEN
                        v_row := jsonb_set(v_row, ARRAY[v_fk.col], 'null'::jsonb);
                        v_colocar := v_colocar || jsonb_build_object('tabela', v_tab, 'coluna', v_fk.col, 'laudo', v_laudo,
                            'pk', (SELECT jsonb_object_agg(c, v_row -> c) FROM unnest(v_pk) c));
                    END IF;
                END LOOP;
                BEGIN
                    EXECUTE format('INSERT INTO %s (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM jsonb_populate_record(NULL::%s, $1)', v_tab, v_cols, v_cols, v_tab)
                        USING v_row;
                EXCEPTION
                    WHEN unique_violation THEN
                        RAISE EXCEPTION 'Não dá para restaurar: já existe outro com o mesmo número.';
                    WHEN foreign_key_violation THEN
                        RAISE EXCEPTION 'Não dá para restaurar: algo a que este registro pertencia não existe mais (restaure primeiro o registro principal).';
                END;
            END LOOP;
        ELSE
            BEGIN
                EXECUTE format('INSERT INTO %s (%s) OVERRIDING SYSTEM VALUE SELECT %s FROM jsonb_populate_recordset(NULL::%s, $1)', v_tab, v_cols, v_cols, v_tab)
                    USING v_linhas;
            EXCEPTION
                WHEN unique_violation THEN
                    RAISE EXCEPTION 'Não dá para restaurar: já existe outro com o mesmo número.';
                WHEN foreign_key_violation THEN
                    RAISE EXCEPTION 'Não dá para restaurar: algo a que este registro pertencia não existe mais (restaure primeiro o registro principal).';
            END;
        END IF;

        IF v_tab = 'public.compostas' THEN
            -- o gatilho de INSERT recalcula esta coluna; a foto manda
            UPDATE public.compostas c SET coliformes_obrigatorio = (r ->> 'coliformes_obrigatorio')::boolean
            FROM jsonb_array_elements(v_linhas) r WHERE c.id = (r ->> 'id')::bigint;
        END IF;
    END LOOP;

    -- as linhas de laudo (app.laudo_linhas): voltam na folha de antes só se ela está aberta e tem vaga
    FOR v_x IN SELECT jsonb_array_elements(v_reg.dados -> 'laudo_linhas') LOOP
        v_pai := (v_x ->> 'pagina_id')::bigint;
        v_laudo := v_x ->> 'laudo';
        SELECT EXISTS (SELECT 1 FROM app.paginas_laudo WHERE id = v_pai AND impresso_em IS NULL AND excluida_em IS NULL) INTO v_aberta;
        IF v_aberta AND p_capacidades ? v_laudo THEN
            v_aberta := app.lixeira_ocupacao(v_pai) < (p_capacidades ->> v_laudo)::int;
        END IF;
        IF v_aberta AND NOT EXISTS (SELECT 1 FROM app.laudo_linhas WHERE laudo = v_laudo AND ref = v_x ->> 'ref') THEN
            INSERT INTO app.laudo_linhas SELECT * FROM jsonb_populate_record(NULL::app.laudo_linhas, v_x);
        END IF;   -- senão a folha refaz a linha sozinha, numa folha aberta, quando for aberta
    END LOOP;

    -- vínculos que o ON DELETE SET NULL tinha soltado
    FOR v_rel IN SELECT jsonb_array_elements(v_reg.dados -> 'religacoes') LOOP
        v_tab := v_rel ->> 'tabela';
        SELECT array_agg(a.attname ORDER BY k.ord) INTO v_pk
        FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY k(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = k.attnum
        WHERE i.indrelid = v_tab::regclass AND i.indisprimary;
        CONTINUE WHEN v_pk IS NULL;
        SELECT string_agg(format('%I = r.%I', c, c), ', ') INTO v_set FROM jsonb_array_elements_text(v_rel -> 'colunas') c;
        SELECT string_agg(format('t.%I = r.%I', c, c), ' AND ') INTO v_where FROM unnest(v_pk) c;
        SELECT v_where || ' AND ' || string_agg(format('t.%I IS NULL', c), ' AND ') INTO v_where FROM jsonb_array_elements_text(v_rel -> 'colunas') c;
        FOR v_x IN SELECT jsonb_array_elements(v_rel -> 'linhas') LOOP
            BEGIN
                EXECUTE format('UPDATE %s t SET %s FROM jsonb_populate_record(NULL::%s, $1) r WHERE %s', v_tab, v_set, v_tab, v_where) USING v_x;
            EXCEPTION WHEN foreign_key_violation THEN
                NULL;   -- o pai não voltou: o vínculo continua solto
            END;
        END LOOP;
    END LOOP;

    DELETE FROM app.lixeira WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    SELECT 'recuperado', t.tabela, v_reg.registro_id, NULL, jsonb_build_object('rotulo', v_reg.rotulo), 'lixeira', p_quem
    FROM app.lixeira_tipos t WHERE t.tipo = v_reg.tipo;
    RETURN jsonb_build_object('rotulo', v_reg.rotulo, 'tela', v_reg.tela, 'sem_folha', v_colocar, 'laudos', (
        SELECT coalesce(jsonb_agg(DISTINCT n), '[]'::jsonb)
        FROM (SELECT l ->> 'laudo' AS n FROM jsonb_array_elements(v_reg.dados -> 'laudo_linhas') l
              UNION SELECT x FROM jsonb_array_elements_text(v_refazer) x) z WHERE n IS NOT NULL));
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION app.lixeira_apagar_folha_com_registros(text, bigint, text, bigint), app.lixeira_previa_folha(text, bigint, bigint),
    app.lixeira_restaurar_folha(bigint, bigint, jsonb), app.lixeira_restaurar(bigint, bigint, jsonb),
    app.corrigir_registro(text, bigint, jsonb, bigint), app.corrigir_linha_bate(text, text, bigint, text, text) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.lixeira_apagar_folha_com_registros(text, bigint, text, bigint), app.lixeira_previa_folha(text, bigint, bigint),
    app.lixeira_restaurar(bigint, bigint, jsonb), app.corrigir_registro(text, bigint, jsonb, bigint) TO labflow_app_web;

COMMIT;
