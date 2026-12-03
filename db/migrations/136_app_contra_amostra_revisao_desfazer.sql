-- 136 desfazer: volta as views (109) e o descarte (120) e apaga a tabela e as funções da contra amostra pela revisão.
-- ATENÇÃO: apaga as linhas geradas pela revisão (app.navio_contra_amostras). As caixas reservadas em arquivo_navios ficam.
BEGIN;

CREATE OR REPLACE VIEW vw_arquivo_itens AS
WITH hoje AS (SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date AS d),
itens AS (
    -- bags do tanque terra: caixa = número do tanque
    SELECT 'tanque'::text AS caixa_tipo, k.numero AS caixa, 'bag'::text AS item, a.id AS ref_id,
           'tanque ' || c.tanque AS descricao, NULL::text AS navio, NULL::text AS viagem, c.tanque, NULL::text AS load,
           NULL::text AS lotes, 1 AS quantidade, c.data_coleta AS data_ref, a.data_descarte,
           a.status = 'Descartado' AS descartado, a.descartado_em
    FROM arquivo_amostras a
    JOIN coletas c ON c.id = a.coleta_id
    LEFT JOIN arquivo_caixas k ON k.tipo = 'tanque' AND c.tanque ~ '^\d{1,4}$' AND k.numero = c.tanque::int
    WHERE a.tipo = 'bag'
    UNION ALL
    -- potes de NFC do navio: um por tanque do navio, na caixa do navio e viagem
    SELECT 'navio', an.caixa, 'pote', a.id, 'NFC tanque ' || c.tanque, n.nome, n.viagem, c.tanque, NULL, NULL, 1,
           c.data_coleta, (COALESCE(an.inicio_manual, u.inicio_auto) + interval '1 year')::date,
           a.status = 'Descartado' OR an.descartado_em IS NOT NULL,
           COALESCE(a.descartado_em, an.descartado_em)
    FROM arquivo_amostras a
    JOIN coletas c ON c.id = a.coleta_id
    JOIN navios n ON n.id = c.navio_id
    LEFT JOIN arquivo_navios an ON an.navio_id = n.id
    LEFT JOIN vw_arquivo_inicio_navio u ON u.navio_id = n.id
    WHERE a.tipo = 'pote'
    UNION ALL
    -- FCOJ do embarque: uma linha por linha e fase (os loads juntos, a quantidade de amostras), 2 anos
    SELECT 'navio', an.caixa, 'fcoj', e.id, 'FCOJ linha ' || e.linha || ' fase ' || e.fase, n.nome, n.viagem, NULL,
           COALESCE((SELECT string_agg(l.numero, '/' ORDER BY el.principal DESC, l.numero) FROM embarque_loads el
                     JOIN loads l ON l.id = el.load_id WHERE el.embarque_id = e.id),
                    (SELECT string_agg(DISTINCT l.numero, '/') FROM embarque_amostras ea JOIN loads l ON l.id = ea.load_id
                     WHERE ea.embarque_id = e.id)),
           NULL, s.qtd, s.dia, (COALESCE(an.inicio_manual, u.inicio_auto) + interval '2 years')::date, an.descartado_em IS NOT NULL,
           an.descartado_em
    FROM embarques e
    JOIN navios n ON n.id = e.navio_id
    JOIN LATERAL (SELECT count(*)::int AS qtd, min(ea.data_embarque) AS dia FROM embarque_amostras ea
                  WHERE ea.embarque_id = e.id) s ON s.qtd > 0
    LEFT JOIN arquivo_navios an ON an.navio_id = n.id
    LEFT JOIN vw_arquivo_inicio_navio u ON u.navio_id = n.id
    UNION ALL
    -- caixas da carga inicial (planilha): só navio, viagem e a data de descarte
    SELECT 'navio', an.caixa, 'carga', an.id, 'carga inicial', an.navio, an.viagem, NULL, NULL, NULL, NULL,
           NULL, an.descarte_carga, an.descartado_em IS NOT NULL, an.descartado_em
    FROM arquivo_navios an
    WHERE an.origem = 'carga'
    UNION ALL
    -- recebimento: load e lotes, 7 dias depois de arquivado
    SELECT 'recebimento', r.caixa, 'recebimento', r.id, 'load ' || l.numero, NULL, NULL, NULL, l.numero,
           lista_compacta(r.lotes), cardinality(r.lotes), r.data_arquivada, r.data_descarte, r.descartado_em IS NOT NULL,
           r.descartado_em
    FROM arquivo_recebimento r
    JOIN loads l ON l.id = r.load_id
)
SELECT i.caixa_tipo, i.caixa, i.item, i.ref_id, i.descricao, i.navio, i.viagem, i.tanque, i.load, i.lotes, i.quantidade,
       i.data_ref, i.data_descarte,
       CASE WHEN i.descartado THEN 'Descartado' WHEN i.data_descarte <= (SELECT d FROM hoje) THEN 'Vencido' ELSE 'Arquivado' END
           AS situacao,
       i.descartado_em
FROM itens i;

CREATE OR REPLACE VIEW vw_arquivo_caixas AS
SELECT k.tipo, k.numero, k.familia, an.navio, an.viagem,
       COALESCE(s.itens, 0) AS itens_arquivados,
       COALESCE(s.amostras, 0) AS amostras,
       CASE WHEN k.tipo = 'navio' THEN s.maior ELSE s.menor END AS descarte_em,
       CASE WHEN COALESCE(s.itens, 0) = 0 AND an.id IS NULL THEN 'Disponível'
            WHEN k.tipo = 'navio' AND s.maior <= (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN 'Vencida'
            WHEN k.tipo <> 'navio' AND s.vencidos > 0 THEN 'Vencida'
            ELSE 'Em uso' END AS situacao,
       COALESCE(s.vencidos, 0) AS itens_vencidos,
       u.ultima_amostra,
       COALESCE(an.inicio_manual, u.inicio_auto) AS inicio_em,
       an.inicio_manual IS NOT NULL AS inicio_fixado
FROM arquivo_caixas k
LEFT JOIN arquivo_navios an ON k.tipo = 'navio' AND an.caixa = k.numero AND an.descartado_em IS NULL
LEFT JOIN vw_arquivo_inicio_navio u ON u.navio_id = an.navio_id
LEFT JOIN LATERAL (
    SELECT count(*)::int AS itens, sum(i.quantidade)::int AS amostras, max(i.data_descarte) AS maior,
           min(i.data_descarte) AS menor, count(*) FILTER (WHERE i.situacao = 'Vencido')::int AS vencidos
    FROM vw_arquivo_itens i
    WHERE i.caixa_tipo = k.tipo AND i.caixa = k.numero AND i.situacao <> 'Descartado'
      AND (k.tipo <> 'navio' OR (i.navio IS NOT DISTINCT FROM an.navio OR arquivo_nome_navio(i.navio) = an.navio)
                                AND arquivo_viagem(i.viagem) = an.viagem)
) s ON true;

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
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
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

DROP FUNCTION IF EXISTS app.navio_contra_amostra_gerar(bigint, bigint);
DROP FUNCTION IF EXISTS app.navio_ultimo_drop_lido(bigint);
DELETE FROM arquivo_marcas WHERE ref_id < 0;
DROP TABLE IF EXISTS app.navio_contra_amostras;

COMMIT;
