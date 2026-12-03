-- 137 — registrar_coleta aceita tanque de navio com letras, "/" e viagem com letra (pedido do Danyllo, leva 02/12)
--
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 137_app_registrar_coleta_tanque_navio_livre.sql
--
-- Os modelos reais de navio têm tanque 1CF/1CA, 2PF/2PA e OC/OP/OS (migration 134 já guarda assim na revisão) e viagem com letra.
-- CREATE OR REPLACE da MESMA assinatura (a 042 e o GRANT da 069 continuam valendo); só mudam a validação do tanque do navio e a
-- separação de "NOME VIAGEM". Idempotente. Tanque de terra não muda (só número, até 8).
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

GRANT EXECUTE ON FUNCTION registrar_coleta(bigint, text, text, text[], date, text, boolean) TO labflow_app_web;

COMMIT;
