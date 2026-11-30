-- Desfaz a 113: volta a Lixeira à versão da 112. Backup antes.
-- RECUSA enquanto houver folha de laudo na Lixeira (a 112 não sabe restaurá-la): restaure ou espere sair de lá antes.
BEGIN;
DO $$
BEGIN
    IF EXISTS (SELECT 1 FROM app.lixeira WHERE tipo IN ('folha_laudo', 'folha_esterilizacao')) THEN
        RAISE EXCEPTION 'Há folha de laudo na Lixeira: restaure ou espere sair de lá antes de desfazer a 113.';
    END IF;
END $$;

-- as versões da 112 de lixeira_excluir e lixeira_restaurar voltam ANTES de cair a coluna junto e as funções novas
CREATE OR REPLACE FUNCTION app.lixeira_excluir(p_tipo text, p_id bigint, p_quem bigint) RETURNS bigint AS $$
DECLARE
    v_tipo      app.lixeira_tipos;
    v_raiz      text;
    v_ctid      tid;
    v_rotulo    text;
    v_set       jsonb;
    v_fronteira jsonb;
    v_prox      jsonb;
    v_tab       text;
    v_ids       tid[];
    v_ja        tid[];
    v_novos     tid[];
    v_fk        record;
    v_cond      text;
    v_rel       jsonb;
    v_relig     jsonb := '[]'::jsonb;
    v_total     integer;
    v_restantes text[];
    v_ordem     text[] := '{}';
    v_prox_tab  text;
    v_colpag    text;
    v_linhas    jsonb;
    v_tabelas   jsonb := '[]'::jsonb;
    v_extras    jsonb := '[]'::jsonb;
    v_x         record;
    v_eco       jsonb;
    v_pk        text[];
    v_novo_id   bigint;
BEGIN
    IF p_quem IS NULL OR NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT * INTO v_tipo FROM app.lixeira_tipos WHERE tipo = p_tipo;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Este tipo de registro não pode ser excluído por aqui.';
    END IF;
    v_raiz := app.lixeira_nome(v_tipo.tabela::regclass::oid);
    EXECUTE format('SELECT ctid FROM %s WHERE id = $1 FOR UPDATE', v_raiz) INTO v_ctid USING p_id;
    IF v_ctid IS NULL THEN
        RAISE EXCEPTION 'Registro não encontrado (talvez outra pessoa já o tenha excluído).';
    END IF;
    EXECUTE format('SELECT %s FROM %s t WHERE t.id = $1', v_tipo.rotulo, v_raiz) INTO v_rotulo USING p_id;

    -- 6.1 o fecho: o registro e tudo que depende dele, por qualquer chave estrangeira (cascata ou não)
    v_set := jsonb_build_object(v_raiz, jsonb_build_array(v_ctid::text));
    v_fronteira := v_set;
    WHILE v_fronteira <> '{}'::jsonb LOOP
        v_prox := '{}'::jsonb;
        FOR v_tab IN SELECT jsonb_object_keys(v_fronteira) LOOP
            v_ids := ARRAY(SELECT jsonb_array_elements_text(v_fronteira -> v_tab))::tid[];
            FOR v_fk IN
                SELECT k.conrelid, k.confdeltype, k.conkey, k.confkey, app.lixeira_nome(k.conrelid) AS filho
                FROM pg_constraint k WHERE k.contype = 'f' AND k.confrelid = v_tab::regclass
            LOOP
                SELECT string_agg(format('c.%I = p.%I', ac.attname, ap.attname), ' AND ') INTO v_cond
                FROM unnest(v_fk.conkey, v_fk.confkey) AS u(cc, pc)
                JOIN pg_attribute ac ON ac.attrelid = v_fk.conrelid AND ac.attnum = u.cc
                JOIN pg_attribute ap ON ap.attrelid = v_tab::regclass AND ap.attnum = u.pc;
                v_ja := ARRAY(SELECT jsonb_array_elements_text(coalesce(v_set -> v_fk.filho, '[]'::jsonb) || coalesce(v_prox -> v_fk.filho, '[]'::jsonb)))::tid[];
                IF v_fk.confdeltype IN ('n', 'd') THEN
                    -- SET NULL / SET DEFAULT: a linha fica, mas perde o vínculo; guardo para refazer na restauração
                    EXECUTE format(
                        'SELECT coalesce(jsonb_agg(to_jsonb(c)), ''[]''::jsonb) FROM %s c JOIN %s p ON %s WHERE p.ctid = ANY($1) AND NOT (c.ctid = ANY($2))',
                        v_fk.filho, v_tab, v_cond) INTO v_rel USING v_ids, v_ja;
                    IF jsonb_array_length(v_rel) > 0 THEN
                        v_relig := v_relig || jsonb_build_object(
                            'tabela', v_fk.filho,
                            'colunas', (SELECT jsonb_agg(a.attname) FROM unnest(v_fk.conkey) u(cc) JOIN pg_attribute a ON a.attrelid = v_fk.conrelid AND a.attnum = u.cc),
                            'linhas', v_rel);
                    END IF;
                ELSE
                    EXECUTE format(
                        'SELECT coalesce(array_agg(DISTINCT c.ctid), ''{}''::tid[]) FROM %s c JOIN %s p ON %s WHERE p.ctid = ANY($1) AND NOT (c.ctid = ANY($2))',
                        v_fk.filho, v_tab, v_cond) INTO v_novos USING v_ids, v_ja;
                    IF cardinality(v_novos) > 0 THEN
                        v_prox := jsonb_set(v_prox, ARRAY[v_fk.filho],
                            coalesce(v_prox -> v_fk.filho, '[]'::jsonb) || to_jsonb(ARRAY(SELECT x::text FROM unnest(v_novos) x)), true);
                    END IF;
                END IF;
            END LOOP;
        END LOOP;
        FOR v_tab IN SELECT jsonb_object_keys(v_prox) LOOP
            v_set := jsonb_set(v_set, ARRAY[v_tab], coalesce(v_set -> v_tab, '[]'::jsonb) || (v_prox -> v_tab), true);
        END LOOP;
        v_fronteira := v_prox;
        SELECT sum(jsonb_array_length(value)) INTO v_total FROM jsonb_each(v_set);
        IF v_total > 20000 THEN
            RAISE EXCEPTION 'Este registro tem registros demais ligados a ele para excluir de uma vez (% linhas).', v_total;
        END IF;
    END LOOP;
    SELECT sum(jsonb_array_length(value)) INTO v_total FROM jsonb_each(v_set);

    -- 6.2 a ordem: pais antes de filhos (desvios por último, para o gatilho das leituras não mexer neles ao restaurar)
    v_restantes := ARRAY(SELECT jsonb_object_keys(v_set));
    WHILE cardinality(v_restantes) > 0 LOOP
        SELECT t INTO v_prox_tab FROM unnest(v_restantes) t
        WHERE NOT EXISTS (
            SELECT 1 FROM pg_constraint k
            WHERE k.contype = 'f' AND k.conrelid = t::regclass AND k.confrelid <> k.conrelid
              AND app.lixeira_nome(k.confrelid) = ANY(v_restantes))
        ORDER BY (t LIKE '%desvios\_%'), t LIMIT 1;
        IF v_prox_tab IS NULL THEN
            RAISE EXCEPTION 'Ciclo de dependências entre as tabelas: não dá para excluir com segurança.';
        END IF;
        v_ordem := v_ordem || v_prox_tab;
        v_restantes := array_remove(v_restantes, v_prox_tab);
    END LOOP;

    -- 6.3 a foto de cada tabela (com o nome do laudo de cada linha que está numa folha)
    FOREACH v_tab IN ARRAY v_ordem LOOP
        v_ids := ARRAY(SELECT jsonb_array_elements_text(v_set -> v_tab))::tid[];
        SELECT a.attname INTO v_colpag FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
        WHERE k.contype = 'f' AND k.conrelid = v_tab::regclass AND k.confrelid = 'app.paginas_laudo'::regclass LIMIT 1;
        EXECUTE format(
            'SELECT coalesce(jsonb_agg(%s ORDER BY u.n), ''[]''::jsonb) FROM unnest($1) WITH ORDINALITY u(c, n) JOIN %s t ON t.ctid = u.c',
            CASE WHEN v_colpag IS NULL THEN 'to_jsonb(t)'
                 ELSE format('to_jsonb(t) || jsonb_build_object(''__laudo'', (SELECT pl.laudo FROM app.paginas_laudo pl WHERE pl.id = t.%I))', v_colpag) END,
            v_tab) INTO v_linhas USING v_ids;
        v_tabelas := v_tabelas || jsonb_build_object('tabela', v_tab, 'linhas', v_linhas);
    END LOOP;

    -- 6.4 as linhas de laudo ligadas só pelo "ref": saem da folha (a foto guarda a posição)
    FOR v_x IN SELECT * FROM app.lixeira_laudo_linhas WHERE tabela::regclass::oid IN (SELECT t::regclass::oid FROM unnest(v_ordem) t) LOOP
        v_tab := app.lixeira_nome(v_x.tabela::regclass::oid);
        v_ids := ARRAY(SELECT jsonb_array_elements_text(v_set -> v_tab))::tid[];
        EXECUTE format(
            'WITH apagadas AS (DELETE FROM app.laudo_linhas l USING %s t WHERE t.ctid = ANY($1) AND l.laudo LIKE $2 AND (%s) RETURNING to_jsonb(l) AS j) '
            'SELECT coalesce(jsonb_agg(j), ''[]''::jsonb) FROM apagadas', v_tab, v_x.condicao) INTO v_eco USING v_ids, v_x.laudo_como;
        v_extras := v_extras || v_eco;
    END LOOP;

    -- 6.5 apagar, dos filhos para os pais
    FOR i IN REVERSE cardinality(v_ordem)..1 LOOP
        v_ids := ARRAY(SELECT jsonb_array_elements_text(v_set -> v_ordem[i]))::tid[];
        EXECUTE format('DELETE FROM %s WHERE ctid = ANY($1)', v_ordem[i]) USING v_ids;
    END LOOP;

    INSERT INTO app.lixeira (tipo, tela, registro_id, rotulo, itens, dados, excluido_por)
    VALUES (p_tipo, v_tipo.tela, p_id, v_rotulo, v_total,
            jsonb_build_object('versao', 1, 'tabelas', v_tabelas, 'laudo_linhas', v_extras, 'religacoes', v_relig), p_quem)
    RETURNING id INTO v_novo_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('excluido', v_tipo.tabela, p_id, jsonb_build_object('rotulo', v_rotulo, 'lixeira_id', v_novo_id), NULL, 'lixeira', p_quem);
    RETURN v_novo_id;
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
                        RAISE EXCEPTION 'Não dá para restaurar: já existe outro registro igual (mesmo número ou mesma chave).';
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
                    RAISE EXCEPTION 'Não dá para restaurar: já existe outro registro igual (mesmo número ou mesma chave).';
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

DROP FUNCTION IF EXISTS app.lixeira_apagar_folha(text, bigint, text, bigint);
DROP FUNCTION IF EXISTS app.lixeira_restaurar_folha(bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_previa(text, bigint, bigint);
ALTER TABLE app.lixeira_tipos DROP COLUMN IF EXISTS junto;
COMMIT;
