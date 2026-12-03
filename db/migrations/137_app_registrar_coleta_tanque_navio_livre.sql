-- 137 — registrar_coleta aceita tanque de navio com letras, "/" e viagem com letra (pedido do Danyllo, leva 02/12)
--
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 137_app_registrar_coleta_tanque_navio_livre.sql
--
-- Os modelos reais de navio têm tanque 1CF/1CA, 2PF/2PA e OC/OP/OS (migration 134 já guarda assim na revisão) e viagem com letra.
-- CREATE OR REPLACE da MESMA assinatura (a 042 e o GRANT da 069 continuam valendo); só mudam a validação do tanque do navio e a
-- separação de "NOME VIAGEM". Idempotente. Tanque de terra não muda (só número, até 8).
-- Também ajusta registrar_embarque (102) e arquivo_caixa_do_navio (115), que separavam "NOME VIAGEM" só pelo número no fim.
-- registrar_analise e os demais não validam o código do tanque nem a viagem (comparam o texto "NOME VIAGEM" com navios): não mudam.
-- Desfazer: 137_app_registrar_coleta_tanque_navio_livre_desfazer.sql

BEGIN;

CREATE OR REPLACE FUNCTION registrar_coleta(p_quem bigint, p_origem text, p_navio text, p_tanques text[], p_data date,
                                            p_coletado_por text DEFAULT NULL, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_cargo   text;
    v_origem  text := lower(trim(COALESCE(p_origem, '')));
    v_navio   text := upper(trim(COALESCE(p_navio, '')));
    v_nome    text;
    v_viagem  text;
    v_nav_id  bigint;
    v_tq      text[];
    v_por     text := NULLIF(trim(COALESCE(p_coletado_por, '')), '');
    v_dup     text;
    v_texto   text;
    v_n       int;
BEGIN
    v_cargo := tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista', 'Coletor']);
    IF v_origem NOT IN ('terra', 'navio') THEN
        RAISE EXCEPTION 'Origem inválida: terra ou navio.';
    END IF;
    IF v_cargo = 'Coletor' AND v_por IS NOT NULL THEN
        RAISE EXCEPTION 'Coletor registra só a própria coleta: tire o "coletado por".';
    END IF;
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data da coleta.';
    END IF;
    SELECT array_agg(DISTINCT upper(trim(t)) ORDER BY upper(trim(t))) INTO v_tq FROM unnest(p_tanques) t WHERE trim(COALESCE(t, '')) <> '';
    IF v_tq IS NULL THEN
        RAISE EXCEPTION 'Diga os tanques.';
    END IF;
    IF v_origem = 'terra' THEN
        IF EXISTS (SELECT 1 FROM unnest(v_tq) t WHERE t !~ '^\d+$') THEN
            RAISE EXCEPTION 'Tanque de terra é só número (ex.: 42).';
        END IF;
        IF cardinality(v_tq) > 8 THEN
            RAISE EXCEPTION 'Só é possível registrar até 8 tanques de terra por vez (vieram %).', cardinality(v_tq);
        END IF;
    ELSE
        IF v_navio = '' THEN
            RAISE EXCEPTION 'Diga o navio e a viagem (ex.: O.SKY 189).';
        END IF;
        -- 137: o mesmo padrão da 134: 1 a 6 letras/números por nome, nomes separados por "/", até 20 caracteres (1C, 1CF, 2PF/2PA, OC/OP/OS)
        IF EXISTS (SELECT 1 FROM unnest(v_tq) t WHERE length(t) > 20 OR t !~ '^[0-9A-Z]{1,6}(/[0-9A-Z]{1,6}){0,5}$') THEN
            RAISE EXCEPTION 'Tanque de navio: letras e números, até 6 por nome, nomes separados por / (ex.: 1C, 1CF, 2PF/2PA).';
        END IF;
        IF cardinality(v_tq) > 16 THEN
            RAISE EXCEPTION 'Só é possível registrar até 16 tanques de navio por vez (vieram %).', cardinality(v_tq);
        END IF;
        -- 137: a viagem é a última palavra (até 12 letras/números, com pelo menos um número); senão vale a regra antiga (número no fim)
        IF v_navio ~ '\s[0-9A-Z]{0,11}[0-9][0-9A-Z]{0,11}\s*$' AND length(substring(v_navio from '\s([0-9A-Z]+)\s*$')) <= 12 THEN
            v_nome := upper(trim(regexp_replace(v_navio, '\s+[0-9A-Z]+\s*$', '')));
            v_viagem := substring(v_navio from '\s([0-9A-Z]+)\s*$');
        ELSE
            v_nome := upper(trim(regexp_replace(v_navio, '\s*\d+\s*$', '')));
            v_viagem := COALESCE(substring(v_navio from '(\d+)\s*$'), '');
        END IF;
        SELECT id INTO v_nav_id FROM navios WHERE nome = v_nome AND viagem = v_viagem;
    END IF;

    SELECT string_agg('tanque ' || c.tanque || ' (coletado por ' || COALESCE(c.coletado_por, u.nome, 'desconhecido') || ')', ', ' ORDER BY length(c.tanque), c.tanque)
    INTO v_dup
    FROM coletas c LEFT JOIN usuarios u ON u.id = c.registrado_por
    WHERE c.origem = v_origem AND c.data_coleta = p_data AND c.tanque = ANY (v_tq)
      AND (v_origem = 'terra' OR c.navio_id IS NOT DISTINCT FROM v_nav_id);
    IF v_dup IS NOT NULL THEN
        RAISE EXCEPTION 'Coleta já registrada em %: %.', to_char(p_data, 'DD/MM/YYYY'), v_dup;
    END IF;

    v_n := cardinality(v_tq);
    v_texto := CASE WHEN v_origem = 'terra' THEN 'Tanque' || CASE WHEN v_n > 1 THEN 's' ELSE '' END || ' terra '
                    ELSE 'Navio ' || v_navio || ', tanque' || CASE WHEN v_n > 1 THEN 's' ELSE '' END || ' ' END
        || (SELECT string_agg(t, ', ' ORDER BY length(t), t) FROM unnest(v_tq) t)
        || ', coleta de ' || to_char(p_data, 'DD/MM/YYYY') || COALESCE(' (coletado por ' || v_por || ')', '')
        || ': ' || v_n || ' coleta' || CASE WHEN v_n > 1 THEN 's' ELSE '' END
        || ', drops D5 ' || to_char(p_data + 5, 'DD/MM') || ', D10 ' || to_char(p_data + 10, 'DD/MM') || ' e D15 ' || to_char(p_data + 15, 'DD/MM')
        || ' e ' || CASE WHEN v_origem = 'terra' THEN 'bag' ELSE 'pote' END || CASE WHEN v_n > 1 THEN 's' ELSE '' END
        || ' no arquivo até ' || to_char(p_data + 365, 'DD/MM/YYYY') || '.';
    IF p_previa THEN
        RETURN jsonb_build_object('ok', true, 'previa', true, 'tanques', to_jsonb(v_tq), 'texto', v_texto);
    END IF;

    IF v_origem = 'navio' AND v_nav_id IS NULL THEN
        INSERT INTO navios (nome, viagem) VALUES (v_nome, v_viagem)
        ON CONFLICT (nome, viagem) DO UPDATE SET nome = EXCLUDED.nome RETURNING id INTO v_nav_id;
    END IF;
    WITH novas AS (
        INSERT INTO coletas (origem, navio_id, tanque, data_coleta, registrado_por, coletado_por)
        SELECT v_origem, v_nav_id, t, p_data, p_quem, v_por FROM unnest(v_tq) t
        RETURNING id, data_coleta
    ), d AS (
        INSERT INTO drops (coleta_id, dia, data_prevista)
        SELECT n.id, x.dia, n.data_coleta + x.dia FROM novas n CROSS JOIN (VALUES (5), (10), (15)) AS x(dia)
    )
    INSERT INTO arquivo_amostras (coleta_id, tipo, data_descarte)
    SELECT id, CASE WHEN v_origem = 'terra' THEN 'bag' ELSE 'pote' END, data_coleta + 365 FROM novas;
    RETURN jsonb_build_object('ok', true, 'previa', false, 'tanques', to_jsonb(v_tq), 'coletas', v_n, 'drops', 3 * v_n,
                              'arquivos', v_n, 'texto', v_texto);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- o embarque e o aviso da caixa do arquivo separam "NOME VIAGEM" do mesmo jeito (viagem com letra)
CREATE OR REPLACE FUNCTION registrar_embarque(p_quem bigint, p_navio text, p_linha int, p_fase int, p_load text, p_item text,
                                              p_amostras int[], p_data date, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_navio  text := upper(trim(COALESCE(p_navio, '')));
    v_nome   text;
    v_viagem text;
    -- "43783/43784": vários loads na mesma linha e fase (o primeiro é o principal, dono das amostras); "2503/1233": um item
    -- por load, na mesma ordem (um item só vale para todos)
    v_loads  text[] := ARRAY(SELECT trim(x) FROM unnest(string_to_array(COALESCE(p_load, ''), '/')) x WHERE trim(x) <> '');
    v_itens  text[] := ARRAY(SELECT trim(x) FROM unnest(string_to_array(COALESCE(p_item, ''), '/')) x WHERE trim(x) <> '');
    v_load   text;
    v_item   text;
    v_k      int;
    v_lx     bigint;
    v_extras text := '';
    v_novos  text[] := '{}';
    v_am     int[];
    v_nav    bigint;
    v_em     bigint;
    v_it     bigint;
    v_ld     bigint;
    v_novo   boolean;
    v_exist  jsonb;
    v_novas  int[];
    v_outros text;
    v_texto  text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    -- 137: a viagem é a última palavra (até 12 letras/números, com pelo menos um número); senão vale a regra antiga (número no fim)
    IF v_navio ~ '\s[0-9A-Z]{0,11}[0-9][0-9A-Z]{0,11}\s*$' AND length(substring(v_navio from '\s([0-9A-Z]+)\s*$')) <= 12 THEN
        v_nome := upper(trim(regexp_replace(v_navio, '\s+[0-9A-Z]+\s*$', '')));
        v_viagem := substring(v_navio from '\s([0-9A-Z]+)\s*$');
    ELSE
        v_nome := upper(trim(regexp_replace(v_navio, '\s*\d+\s*$', '')));
        v_viagem := COALESCE(substring(v_navio from '(\d+)\s*$'), '');
    END IF;
    IF v_nome = '' OR v_viagem = '' THEN
        RAISE EXCEPTION 'Informe o navio com a viagem (ex.: O.SKY 133).';
    END IF;
    IF p_linha IS NULL OR p_linha < 1 OR p_fase IS NULL OR p_fase < 1 THEN
        RAISE EXCEPTION 'Linha e fase são números a partir de 1.';
    END IF;
    IF cardinality(v_loads) = 0 OR cardinality(v_itens) = 0
       OR EXISTS (SELECT 1 FROM unnest(v_loads || v_itens) x WHERE x !~ '^[A-Za-z0-9]+$') THEN
        RAISE EXCEPTION 'Load e item são só letras e números (ex.: load 77010 item 444, ou load 43783/43784 item 2503/1233).';
    END IF;
    IF cardinality(v_itens) > 1 AND cardinality(v_itens) <> cardinality(v_loads) THEN
        RAISE EXCEPTION 'Diga um item por load, na mesma ordem (ex.: load 43783/43784 item 2503/1233), ou um item só para todos.';
    END IF;
    IF cardinality(v_loads) > 10 OR (SELECT count(DISTINCT x) FROM unnest(v_loads) x) <> cardinality(v_loads) THEN
        RAISE EXCEPTION 'Diga cada load uma vez só (até 10 na mesma linha e fase).';
    END IF;
    v_load := v_loads[1];
    v_item := v_itens[1];
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data do embarque.';
    END IF;
    SELECT array_agg(DISTINCT n ORDER BY n) INTO v_am FROM unnest(p_amostras) n WHERE n IS NOT NULL;
    IF v_am IS NULL OR v_am[1] < 1 THEN
        RAISE EXCEPTION 'Diga as amostras (ex.: 1-10 ou A1-A5,A7).';
    END IF;
    IF cardinality(v_am) > 200 THEN
        RAISE EXCEPTION 'Máximo de 200 amostras por vez.';
    END IF;

    SELECT id INTO v_nav FROM navios WHERE nome = v_nome AND viagem = v_viagem;
    SELECT id INTO v_em FROM embarques WHERE navio_id = v_nav AND linha = p_linha AND fase = p_fase;
    SELECT l.id INTO v_ld FROM loads l JOIN itens i ON i.id = l.item_id WHERE l.numero = v_load AND i.codigo = v_item;
    v_novo := v_ld IS NULL;
    SELECT COALESCE(jsonb_agg(jsonb_build_object('numero', ea.numero, 'load', l2.numero) ORDER BY ea.numero), '[]'::jsonb)
    INTO v_exist FROM embarque_amostras ea JOIN loads l2 ON l2.id = ea.load_id
    WHERE ea.embarque_id = v_em AND ea.numero = ANY (v_am);
    SELECT array_agg(n ORDER BY n) INTO v_novas FROM unnest(v_am) n
    WHERE NOT EXISTS (SELECT 1 FROM embarque_amostras ea WHERE ea.embarque_id = v_em AND ea.numero = n);
    SELECT string_agg(DISTINCT i.codigo, ', ') INTO v_outros FROM loads l JOIN itens i ON i.id = l.item_id
    WHERE l.numero = v_load AND i.codigo <> v_item;

    v_texto := v_nome || ' ' || v_viagem || ' linha ' || p_linha || ' fase ' || p_fase || ', load ' || v_load || ' (item ' || v_item || '): '
        || CASE WHEN v_novas IS NULL THEN 'todas essas amostras já estavam registradas, nada novo.'
                ELSE 'amostras ' || (SELECT string_agg('A' || n, ', ' ORDER BY n) FROM unnest(v_novas) n) || ' (' || cardinality(v_novas)
                     || '), embarque de ' || to_char(p_data, 'DD/MM/YYYY') || '.' END
        || CASE WHEN v_novo THEN ' O load ' || v_load || ' não está cadastrado: entra agora, sem fábrica.' ELSE '' END
        || COALESCE(' Já existe o load ' || v_load || ' com outro item (' || v_outros || ').', '');
    -- os outros loads da linha e fase (a "receita" embarcada): ficam em embarque_loads; as amostras são do principal
    FOR v_k IN 2 .. cardinality(v_loads) LOOP
        v_extras := v_extras || CASE WHEN v_extras = '' THEN '' ELSE ', ' END || v_loads[v_k] || ' (item ' || v_itens[LEAST(v_k, cardinality(v_itens))] || ')';
        IF NOT EXISTS (SELECT 1 FROM loads l JOIN itens i ON i.id = l.item_id WHERE l.numero = v_loads[v_k] AND i.codigo = v_itens[LEAST(v_k, cardinality(v_itens))]) THEN
            v_novos := v_novos || v_loads[v_k];
        END IF;
    END LOOP;
    IF v_extras <> '' THEN
        v_texto := v_texto || ' Na mesma linha e fase também: ' || v_extras || '; as amostras ficam no load ' || v_load || ' (principal).'
            || CASE WHEN cardinality(v_novos) > 0 THEN ' Não cadastrados, entram agora sem fábrica: ' || array_to_string(v_novos, ', ') || '.' ELSE '' END;
    END IF;
    IF NOT p_previa AND v_novas IS NOT NULL THEN
        INSERT INTO navios (nome, viagem) VALUES (v_nome, v_viagem)
        ON CONFLICT (nome, viagem) DO UPDATE SET nome = EXCLUDED.nome RETURNING id INTO v_nav;
        INSERT INTO embarques (navio_id, linha, fase, criado_por) VALUES (v_nav, p_linha, p_fase, p_quem)
        ON CONFLICT (navio_id, linha, fase) DO UPDATE SET linha = EXCLUDED.linha RETURNING id INTO v_em;
        IF v_novo THEN
            INSERT INTO itens (codigo) VALUES (v_item) ON CONFLICT (codigo) DO UPDATE SET codigo = EXCLUDED.codigo RETURNING id INTO v_it;
            INSERT INTO loads (numero, item_id, criado_por) VALUES (v_load, v_it, p_quem) RETURNING id INTO v_ld;
        END IF;
        INSERT INTO embarque_amostras (embarque_id, load_id, numero, data_embarque, registrado_por)
        SELECT v_em, v_ld, n, p_data, p_quem FROM unnest(v_novas) n
        ON CONFLICT (embarque_id, numero) DO NOTHING;
    END IF;
    IF NOT p_previa AND v_em IS NOT NULL AND v_ld IS NOT NULL THEN
        -- o principal é o primeiro load que a linha e fase recebeu; os outros entram como parte da receita
        INSERT INTO embarque_loads (embarque_id, load_id, principal, criado_por)
        VALUES (v_em, v_ld, NOT EXISTS (SELECT 1 FROM embarque_loads WHERE embarque_id = v_em AND principal), p_quem)
        ON CONFLICT (embarque_id, load_id) DO NOTHING;
        FOR v_k IN 2 .. cardinality(v_loads) LOOP
            v_item := v_itens[LEAST(v_k, cardinality(v_itens))];
            SELECT l.id INTO v_lx FROM loads l JOIN itens i ON i.id = l.item_id WHERE l.numero = v_loads[v_k] AND i.codigo = v_item;
            IF v_lx IS NULL THEN
                INSERT INTO itens (codigo) VALUES (v_item) ON CONFLICT (codigo) DO UPDATE SET codigo = EXCLUDED.codigo RETURNING id INTO v_it;
                INSERT INTO loads (numero, item_id, criado_por) VALUES (v_loads[v_k], v_it, p_quem) RETURNING id INTO v_lx;
            END IF;
            INSERT INTO embarque_loads (embarque_id, load_id, principal, criado_por) VALUES (v_em, v_lx, false, p_quem)
            ON CONFLICT (embarque_id, load_id) DO NOTHING;
        END LOOP;
    END IF;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'novas', COALESCE(to_jsonb(v_novas), '[]'::jsonb), 'existentes', v_exist,
        'load_novo', v_novo AND v_novas IS NOT NULL, 'outros_itens', v_outros, 'outros_loads', to_jsonb(v_loads[2:]),
        'loads_novos', to_jsonb(v_novos), 'texto', v_texto);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_caixa_do_navio(p_texto text) RETURNS jsonb AS $$
DECLARE
    v_txt  text := trim(COALESCE(p_texto, ''));
    v_nome text := NULLIF(arquivo_nome_navio(CASE WHEN upper(v_txt) ~ '\s[0-9A-Z]{0,11}[0-9][0-9A-Z]{0,11}\s*$' AND length(substring(upper(v_txt) FROM '\s([0-9A-Z]+)\s*$')) <= 12
                                                  THEN regexp_replace(v_txt, '\s+\S+\s*$', '') ELSE regexp_replace(v_txt, '\s*\d+\s*$', '') END), '');
    v_via  text := arquivo_viagem(CASE WHEN upper(v_txt) ~ '\s[0-9A-Z]{0,11}[0-9][0-9A-Z]{0,11}\s*$' AND length(substring(upper(v_txt) FROM '\s([0-9A-Z]+)\s*$')) <= 12
                                       THEN substring(upper(v_txt) FROM '\s([0-9A-Z]+)\s*$') ELSE substring(v_txt FROM '(\d+)\s*$') END);
    v_cx   int;
    v_fam  arquivo_familias%ROWTYPE;
BEGIN
    IF v_nome IS NULL OR v_via IS NULL THEN
        RETURN jsonb_build_object('estado', 'sem_viagem', 'texto', NULL);
    END IF;
    SELECT caixa INTO v_cx FROM arquivo_navios WHERE navio = v_nome AND viagem = v_via;
    IF FOUND THEN
        RETURN jsonb_build_object('estado', 'reservada', 'caixa', v_cx, 'texto', 'Caixa do arquivo: ' || v_cx || '.');
    END IF;
    SELECT * INTO v_fam FROM arquivo_familias WHERE nome = arquivo_familia(v_nome);
    IF NOT FOUND THEN
        RETURN jsonb_build_object('estado', 'sem_faixa',
            'texto', 'ATENÇÃO: ' || v_nome || ' não tem faixa de caixas no arquivo. O registro segue sem caixa; peça ao Admin para cadastrar a faixa em Arquivo, Faixas.');
    END IF;
    SELECT k.numero INTO v_cx FROM arquivo_caixas k
    WHERE k.tipo = 'navio' AND k.familia = v_fam.nome
      AND NOT EXISTS (SELECT 1 FROM arquivo_navios a WHERE a.caixa = k.numero AND a.descartado_em IS NULL)
    ORDER BY k.numero LIMIT 1;
    IF v_cx IS NULL THEN
        RETURN jsonb_build_object('estado', 'cheia', 'faixa', v_fam.nome,
            'texto', 'ATENÇÃO: a faixa de ' || v_fam.nome || ' (caixas ' || v_fam.caixa_de || ' a ' || v_fam.caixa_ate
                     || ') está cheia: não há caixa livre. O registro segue sem caixa; descarte uma caixa da faixa ou aumente a faixa em Arquivo, Faixas.');
    END IF;
    RETURN jsonb_build_object('estado', 'proxima', 'caixa', v_cx, 'texto', 'Caixa do arquivo: ' || v_cx || ' (a próxima livre da faixa).');
END;
$$ LANGUAGE plpgsql STABLE SET search_path = public, pg_temp;

GRANT EXECUTE ON FUNCTION registrar_coleta(bigint, text, text, text[], date, text, boolean) TO labflow_app_web;

COMMIT;
