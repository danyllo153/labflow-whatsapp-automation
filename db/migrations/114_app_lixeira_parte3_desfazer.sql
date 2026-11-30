-- Desfaz a 114. RECUSA enquanto houver na Lixeira folha que levou análises junto (a 113 não sabe restaurá-la).
-- lixeira_restaurar volta à versão da 113 antes de cair a função de 3 argumentos. Backup antes.
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.lixeira WHERE tipo IN ('folha_laudo', 'folha_esterilizacao') AND jsonb_array_length(coalesce(dados -> 'folha' -> 'registros', '[]'::jsonb)) > 0) THEN
        RAISE EXCEPTION 'Há folha com análises na Lixeira: restaure ou espere sair de lá antes de desfazer a 114.';
    END IF;
END $$;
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
        RETURN app.lixeira_restaurar_folha(p_id, p_quem);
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
DROP FUNCTION IF EXISTS app.lixeira_restaurar_folha(bigint, bigint, jsonb);
DROP FUNCTION IF EXISTS app.lixeira_previa_folha(text, bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_apagar_folha_com_registros(text, bigint, text, bigint);
DROP FUNCTION IF EXISTS app.corrigir_registro(text, bigint, jsonb, bigint);
DROP FUNCTION IF EXISTS app.corrigir_linha_bate(text, text, bigint, text, text);
ALTER TABLE app.lixeira_tipos DROP COLUMN IF EXISTS editaveis;
COMMIT;
