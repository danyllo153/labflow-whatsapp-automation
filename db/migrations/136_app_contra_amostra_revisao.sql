-- 136 (P36, 02/12/2026): contra amostra do navio pela revisão.
--
-- Pedido do Danyllo: o laudo de contra amostra do embarque mostrava o código do tanque (1C, 2P...) na coluna "Número dos Loads".
-- Agora cada revisão de viagem gera, na caixa do navio, uma linha por tanque (app.navio_contra_amostras):
--   * NFC: quantidade 1, load(s) do tanque na revisão, libera 1 ano depois da partida;
--   * FCOJ: loads do tanque e quantidade de amostras (as do navio para o tanque), libera 2 anos depois da partida;
--   * partida = 5 dias depois da leitura do ÚLTIMO drop dos tanques coletados do navio (app.navio_ultimo_drop_lido). Enquanto esse
--     drop não foi lido, a liberação fica "a definir" (data vazia no laudo, a caixa não vence e não pode ser descartada) e se
--     preenche sozinha quando ele for lido. A data inicial escolhida à mão na caixa (109) continua valendo no lugar da partida.
--   * app.navio_contra_amostra_gerar(viagem, quem) reserva a caixa do navio (arquivo_navios, ligada pela viagem), cria as linhas que
--     faltam e ajusta as que mudaram na revisão atual, sem duplicar ao repetir. O que já foi marcado como arquivado, ou está numa
--     caixa descartada, não muda; o tanque que saiu da revisão fica "fora da revisão atual" (some do laudo se não foi arquivado).
--   * ref_id das linhas novas no arquivo é NEGATIVO (-id): não colide com arquivo_amostras nem embarques, e as marcas de
--     "Arquivado" (121) funcionam igual. As linhas antigas (pote por coleta, FCOJ por embarque) da mesma viagem somem da caixa quando a
--     revisão já gerou as novas, para não duplicar.
--   * vw_arquivo_itens e vw_arquivo_caixas refeitas a partir da 109; arquivo_descartar a partir da 120 (recusa caixa sem data).
-- Idempotente nas tabelas e funções. Desfazer: 136_app_contra_amostra_revisao_desfazer.sql.
BEGIN;

CREATE TABLE IF NOT EXISTS app.navio_contra_amostras (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    viagem_id  bigint NOT NULL REFERENCES app.navio_viagens (id),
    tq_navio   text   NOT NULL CHECK (tq_navio ~ '^[0-9A-Za-z]{1,6}(/[0-9A-Za-z]{1,6}){0,5}$' AND length(tq_navio) <= 20),
    tipo       text   NOT NULL CHECK (tipo IN ('NFC', 'FCOJ')),
    loads      text   CHECK (loads IS NULL OR length(loads) <= 60),   -- "43783/43784"
    quantidade integer NOT NULL CHECK (quantidade BETWEEN 1 AND 99),
    data_ref   date   NOT NULL,                                       -- a data da revisão em que a linha nasceu
    revisao_id bigint NOT NULL REFERENCES app.navio_revisoes (id),    -- a última revisão que confirmou a linha
    fora_da_revisao_atual boolean NOT NULL DEFAULT false,
    criada_em  timestamptz NOT NULL DEFAULT clock_timestamp(),
    UNIQUE (viagem_id, tq_navio)
);

ALTER TABLE app.navio_contra_amostras ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web ON app.navio_contra_amostras;
CREATE POLICY app_web ON app.navio_contra_amostras FOR ALL TO labflow_app_web
    USING (current_user = 'labflow_app_web') WITH CHECK (current_user = 'labflow_app_web');
GRANT SELECT ON app.navio_contra_amostras TO labflow_app_web;

-- a leitura do último drop dos tanques coletados do navio ------------------------------------------------------------------
-- Tanques coletados: coletas de navio ligadas à viagem (navio_viagem_id) ou às amostras dela (navio_amostras.coleta_id).
-- Último drop de cada coleta = o de maior dia (D15). Só há data quando TODAS as coletas têm esse drop concluído; a data é o
-- dia (de São Paulo) da última leitura. Sem coleta, ou com algum último drop ainda pendente: NULL ("a definir").
CREATE OR REPLACE FUNCTION app.navio_ultimo_drop_lido(p_viagem_id bigint) RETURNS date AS $$
    WITH cs AS (
        SELECT c.id FROM public.coletas c
        WHERE c.origem = 'navio'
          AND (c.navio_viagem_id = p_viagem_id
               OR c.id IN (SELECT na.coleta_id FROM app.navio_amostras na WHERE na.viagem_id = p_viagem_id AND na.coleta_id IS NOT NULL))
    ), ult AS (
        SELECT DISTINCT ON (d.coleta_id) d.coleta_id, d.status, d.concluido_em
        FROM public.drops d JOIN cs ON cs.id = d.coleta_id
        ORDER BY d.coleta_id, d.dia DESC
    )
    SELECT CASE WHEN (SELECT count(*) FROM cs) = 0
                  OR (SELECT count(*) FROM ult) < (SELECT count(*) FROM cs)
                  OR EXISTS (SELECT 1 FROM ult WHERE status <> 'Concluído' OR concluido_em IS NULL)
                THEN NULL
                ELSE (SELECT max(concluido_em AT TIME ZONE 'America/Sao_Paulo')::date FROM ult) END;
$$ LANGUAGE sql STABLE SET search_path = pg_catalog, public, app;

-- gera ou ajusta a contra amostra da viagem a partir da revisão atual ----------------------------------------------------------
CREATE OR REPLACE FUNCTION app.navio_contra_amostra_gerar(p_viagem_id bigint, p_quem bigint) RETURNS jsonb AS $$
DECLARE
    v_rev      record;
    v_viagem   record;
    v_an       public.arquivo_navios%ROWTYPE;
    v_nomes    text[];
    v_atual    text;
    v_fam      text;
    v_caixa    int;
    v_tipo     text;
    v_loads    text;
    v_qtd      int;
    v_ex       app.navio_contra_amostras%ROWTYPE;
    v_item     text;
    r          record;
    v_criadas  int := 0;
    v_ajust    int := 0;
    v_fora     int := 0;
    v_sem      int := 0;
    v_n        int;
BEGIN
    SELECT nv.id, nv.viagem, nv.navio_id INTO v_viagem FROM app.navio_viagens nv WHERE nv.id = p_viagem_id;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Viagem não encontrada.';
    END IF;
    SELECT rv.id, rv.data_revisao INTO v_rev FROM app.navio_revisoes rv WHERE rv.viagem_id = p_viagem_id AND rv.atual;
    IF NOT FOUND THEN
        RETURN jsonb_build_object('ok', false, 'motivo', 'sem_revisao', 'criadas', 0, 'ajustadas', 0, 'fora', 0, 'caixa', NULL);
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));

    -- a caixa do navio e viagem: a já ligada, a que veio pelo nome (bot ou planilha) ou a próxima livre da família
    SELECT * INTO v_an FROM public.arquivo_navios WHERE navio_viagem_id = p_viagem_id
    ORDER BY (descartado_em IS NULL) DESC, id LIMIT 1;
    IF NOT FOUND THEN
        SELECT arquivo_nome_navio(x.nome) INTO v_atual FROM app.navios_nossos x WHERE x.id = v_viagem.navio_id;
        v_nomes := ARRAY(SELECT arquivo_nome_navio(x.nome) FROM app.navios_nossos x WHERE x.id = v_viagem.navio_id
                         UNION SELECT arquivo_nome_navio(o.nome) FROM app.navio_nomes o WHERE o.navio_id = v_viagem.navio_id);
        UPDATE public.arquivo_navios SET navio_viagem_id = p_viagem_id
        WHERE id = (SELECT a.id FROM public.arquivo_navios a
                    WHERE a.navio = ANY (v_nomes) AND a.viagem = arquivo_viagem(v_viagem.viagem) AND a.navio_viagem_id IS NULL
                    ORDER BY a.id LIMIT 1)
        RETURNING * INTO v_an;
        IF NOT FOUND AND v_atual IS NOT NULL AND arquivo_viagem(v_viagem.viagem) IS NOT NULL THEN
            v_fam := arquivo_familia(v_atual);
            IF v_fam IS NOT NULL THEN
                SELECT k.numero INTO v_caixa FROM public.arquivo_caixas k
                WHERE k.tipo = 'navio' AND k.familia = v_fam
                  AND NOT EXISTS (SELECT 1 FROM public.arquivo_navios a WHERE a.caixa = k.numero AND a.descartado_em IS NULL)
                ORDER BY k.numero LIMIT 1;
                IF v_caixa IS NOT NULL THEN
                    INSERT INTO public.arquivo_navios (caixa, navio, viagem, navio_viagem_id, registrado_por)
                    VALUES (v_caixa, v_atual, arquivo_viagem(v_viagem.viagem), p_viagem_id, p_quem)
                    ON CONFLICT (navio, viagem) DO NOTHING
                    RETURNING * INTO v_an;
                END IF;
            END IF;
        END IF;
    END IF;
    IF v_an.id IS NOT NULL AND v_an.descartado_em IS NOT NULL THEN
        RETURN jsonb_build_object('ok', false, 'motivo', 'caixa_descartada', 'criadas', 0, 'ajustadas', 0, 'fora', 0, 'caixa', v_an.caixa);
    END IF;

    -- uma linha por tanque da revisão (vazio e sem produto não entram)
    FOR r IN SELECT t.tq_navio, t.produto, t.loads FROM app.navio_revisao_tanques t
             WHERE t.revisao_id = v_rev.id AND NOT t.vazio ORDER BY t.id LOOP
        IF r.produto IS NULL THEN
            v_sem := v_sem + 1;
            CONTINUE;
        END IF;
        v_tipo := CASE WHEN r.produto = 'NFC' THEN 'NFC' ELSE 'FCOJ' END;
        v_loads := NULLIF(array_to_string(r.loads, '/'), '');
        v_qtd := CASE WHEN v_tipo = 'NFC' THEN 1 ELSE greatest(1, (
            SELECT count(*)::int FROM app.navio_amostras a
            WHERE a.viagem_id = p_viagem_id AND a.tq_navio = r.tq_navio AND a.tipo = 'Normal' AND NOT a.fora_da_revisao_atual)) END;
        SELECT * INTO v_ex FROM app.navio_contra_amostras WHERE viagem_id = p_viagem_id AND tq_navio = r.tq_navio;
        IF NOT FOUND THEN
            INSERT INTO app.navio_contra_amostras (viagem_id, tq_navio, tipo, loads, quantidade, data_ref, revisao_id)
            VALUES (p_viagem_id, r.tq_navio, v_tipo, v_loads, v_qtd, v_rev.data_revisao, v_rev.id);
            v_criadas := v_criadas + 1;
        ELSE
            v_item := CASE v_ex.tipo WHEN 'NFC' THEN 'pote' ELSE 'fcoj' END;
            IF NOT EXISTS (SELECT 1 FROM public.arquivo_marcas m WHERE m.item = v_item AND m.ref_id = -v_ex.id) THEN
                IF (v_ex.tipo, v_ex.loads, v_ex.quantidade) IS DISTINCT FROM (v_tipo, v_loads, v_qtd) THEN
                    UPDATE app.navio_contra_amostras SET tipo = v_tipo, loads = v_loads, quantidade = v_qtd WHERE id = v_ex.id;
                    v_ajust := v_ajust + 1;
                END IF;
            END IF;
            UPDATE app.navio_contra_amostras SET fora_da_revisao_atual = false, revisao_id = v_rev.id WHERE id = v_ex.id;
        END IF;
    END LOOP;

    -- o tanque que saiu da revisão: nada é apagado; fica fora (só aparece se já foi arquivado)
    UPDATE app.navio_contra_amostras c SET fora_da_revisao_atual = true
    WHERE c.viagem_id = p_viagem_id AND NOT c.fora_da_revisao_atual
      AND NOT EXISTS (SELECT 1 FROM app.navio_revisao_tanques t
                      WHERE t.revisao_id = v_rev.id AND NOT t.vazio AND t.produto IS NOT NULL AND t.tq_navio = c.tq_navio);
    GET DIAGNOSTICS v_fora = ROW_COUNT;

    SELECT count(*)::int INTO v_n FROM app.navio_contra_amostras WHERE viagem_id = p_viagem_id AND NOT fora_da_revisao_atual;
    RETURN jsonb_build_object('ok', true, 'criadas', v_criadas, 'ajustadas', v_ajust, 'fora', v_fora, 'linhas', v_n,
                              'sem_produto', v_sem, 'caixa', v_an.caixa);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = pg_catalog, public, app, pg_temp;
REVOKE ALL ON FUNCTION app.navio_contra_amostra_gerar(bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.navio_contra_amostra_gerar(bigint, bigint) TO labflow_app_web;
REVOKE ALL ON FUNCTION app.navio_ultimo_drop_lido(bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.navio_ultimo_drop_lido(bigint) TO labflow_app_web, labflow_app;

-- views e descarte (refeitos a partir da 109 e da 120) -------------------------------------------------------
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
      AND NOT EXISTS (SELECT 1 FROM app.navio_contra_amostras ca
                      WHERE ca.tipo = 'NFC' AND NOT ca.fora_da_revisao_atual AND ca.tq_navio = c.tanque
                        AND ca.viagem_id = COALESCE(c.navio_viagem_id,
                                (SELECT na.viagem_id FROM app.navio_amostras na WHERE na.coleta_id = c.id LIMIT 1)))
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
    WHERE NOT EXISTS (SELECT 1 FROM app.navio_contra_amostras ca
                      WHERE ca.tipo = 'FCOJ' AND NOT ca.fora_da_revisao_atual AND ca.viagem_id = e.navio_viagem_id)
    UNION ALL
    -- contra amostra pela revisão (136, P36): uma linha por tanque; NFC (pote) 1 ano, FCOJ 2 anos, contados da partida
    -- (último drop dos tanques coletados + 5 dias); sem o último drop lido, a liberação fica em branco (a definir)
    SELECT 'navio', an.caixa, CASE ca.tipo WHEN 'NFC' THEN 'pote' ELSE 'fcoj' END, -ca.id,
           CASE ca.tipo WHEN 'NFC' THEN 'NFC tanque ' ELSE 'FCOJ tanque ' END || ca.tq_navio, an.navio, an.viagem, ca.tq_navio,
           ca.loads, NULL, ca.quantidade, ca.data_ref,
           CASE WHEN p.partida IS NULL THEN NULL
                ELSE (p.partida + CASE ca.tipo WHEN 'NFC' THEN interval '1 year' ELSE interval '2 years' END)::date END,
           an.descartado_em IS NOT NULL, an.descartado_em
    FROM app.navio_contra_amostras ca
    JOIN LATERAL (SELECT x.* FROM arquivo_navios x WHERE x.navio_viagem_id = ca.viagem_id
                  ORDER BY (x.descartado_em IS NULL) DESC, x.id LIMIT 1) an ON true
    JOIN LATERAL (SELECT COALESCE(an.inicio_manual, app.navio_ultimo_drop_lido(ca.viagem_id) + 5) AS partida) p ON true
    WHERE NOT ca.fora_da_revisao_atual
       OR EXISTS (SELECT 1 FROM arquivo_marcas m WHERE m.item = CASE ca.tipo WHEN 'NFC' THEN 'pote' ELSE 'fcoj' END AND m.ref_id = -ca.id)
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
       CASE WHEN k.tipo = 'navio' THEN CASE WHEN s.indefinidas > 0 THEN NULL ELSE s.maior END ELSE s.menor END AS descarte_em,
       CASE WHEN COALESCE(s.itens, 0) = 0 AND an.id IS NULL THEN 'Disponível'
            WHEN k.tipo = 'navio' AND s.indefinidas = 0 AND s.maior <= (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN 'Vencida'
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
           min(i.data_descarte) AS menor, count(*) FILTER (WHERE i.situacao = 'Vencido')::int AS vencidos,
           count(*) FILTER (WHERE i.data_descarte IS NULL AND i.item IN ('pote', 'fcoj'))::int AS indefinidas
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

COMMIT;
