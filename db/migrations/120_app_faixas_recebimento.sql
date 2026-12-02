-- 120 — app: as caixas do recebimento viram faixas configuráveis (Admin › Faixas), em vez de 121 a 153 fixo
--
-- Pedido do Danyllo de 02/12/2026 (P04). As caixas do recebimento deixam de ser "121 a 153" escrito no código: o Admin marca
-- quais caixas (ou intervalos) são do recebimento, como já faz com as faixas dos navios. A tabela de caixas do arquivo
-- (arquivo_caixas, tipo 'recebimento') já é a lista de verdade: arquivar, descartar e consultar sempre leram dela. O que esta
-- migration faz:
--   * arquivo_recebimento_faixas_texto(): "121 a 153" (ou "121 a 145, 150 a 153", ou "nenhuma definida") para as mensagens;
--   * arquivo_recebimento_faixa_salvar(): o Admin acrescenta um intervalo de caixas ao recebimento (não pega caixa de navio);
--   * arquivo_recebimento_faixa_tirar(): o Admin tira um intervalo, mas uma caixa que tem (ou já teve) amostra NÃO sai: a função
--     recusa e diz quais caixas, sem mudar nada;
--   * as funções que tinham "121 a 153" no texto ou na regra (arquivar, descartar, consulta do bot, corrigir registro e a faixa
--     do navio) são refeitas iguais, lendo as faixas do banco.
-- A carga inicial é o que vale hoje (caixas 121 a 153, já na tabela): nada muda até o Admin ajustar. Contagem de caixas igual
-- antes e depois. Idempotente (CREATE OR REPLACE). Nenhuma migration anterior foi editada. Desfazer: 120_app_faixas_recebimento_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 120_app_faixas_recebimento.sql

BEGIN;

CREATE OR REPLACE FUNCTION arquivo_recebimento_faixas_texto() RETURNS text AS $$
    SELECT COALESCE(string_agg(CASE WHEN y.de = y.ate THEN y.de::text ELSE y.de || ' a ' || y.ate END, ', ' ORDER BY y.de),
                    'nenhuma definida ainda: peça ao Admin em Admin › Faixas')
    FROM (SELECT min(x.numero) AS de, max(x.numero) AS ate
          FROM (SELECT k.numero, k.numero - row_number() OVER (ORDER BY k.numero)::int AS grupo
                FROM arquivo_caixas k WHERE k.tipo = 'recebimento') x
          GROUP BY x.grupo) y;
$$ LANGUAGE sql STABLE SET search_path = public, pg_temp;

-- acrescentar um intervalo de caixas ao recebimento (Admin) -----------------------------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_recebimento_faixa_salvar(p_quem bigint, p_de int, p_ate int) RETURNS jsonb AS $$
DECLARE
    v_nova  int;
    v_outra text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    IF p_de IS NULL OR p_ate IS NULL OR p_de < 1 OR p_ate < p_de THEN
        RAISE EXCEPTION 'A faixa está errada: "de" tem de ser menor ou igual a "até" (a partir da 1).';
    END IF;
    IF p_ate - p_de > 999 THEN
        RAISE EXCEPTION 'A faixa é grande demais (no máximo 1000 caixas de uma vez).';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    SELECT familia INTO v_outra FROM arquivo_caixas WHERE tipo = 'navio' AND numero BETWEEN p_de AND p_ate LIMIT 1;
    IF v_outra IS NULL THEN
        SELECT nome INTO v_outra FROM arquivo_familias WHERE caixa_de <= p_ate AND caixa_ate >= p_de LIMIT 1;
    END IF;
    IF v_outra IS NOT NULL THEN
        RAISE EXCEPTION 'A faixa % a % pega caixas da faixa do navio %: ajuste uma das duas.', p_de, p_ate, v_outra;
    END IF;
    INSERT INTO arquivo_caixas (tipo, numero) SELECT 'recebimento', g FROM generate_series(p_de, p_ate) g
    ON CONFLICT (tipo, numero) DO NOTHING;
    GET DIAGNOSTICS v_nova = ROW_COUNT;
    RETURN jsonb_build_object('ok', true, 'novas', v_nova, 'faixas', arquivo_recebimento_faixas_texto(),
        'texto', 'Caixas ' || p_de || ' a ' || p_ate || ' são do recebimento (' || v_nova || ' nova' || CASE WHEN v_nova = 1 THEN '' ELSE 's' END
                 || '). Recebimento agora: ' || arquivo_recebimento_faixas_texto() || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- tirar um intervalo de caixas do recebimento (Admin); caixa com amostra não sai --------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_recebimento_faixa_tirar(p_quem bigint, p_de int, p_ate int) RETURNS jsonb AS $$
DECLARE
    v_com     text;
    v_tiradas int;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    IF p_de IS NULL OR p_ate IS NULL OR p_de < 1 OR p_ate < p_de THEN
        RAISE EXCEPTION 'A faixa está errada: "de" tem de ser menor ou igual a "até" (a partir da 1).';
    END IF;
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    SELECT string_agg(x.caixa::text, ', ' ORDER BY x.caixa) INTO v_com FROM (
        SELECT DISTINCT r.caixa FROM arquivo_recebimento r WHERE r.caixa BETWEEN p_de AND p_ate) x;
    IF v_com IS NOT NULL THEN
        RAISE EXCEPTION 'Não dá para tirar: a(s) caixa(s) % tem(têm) amostra (em uso ou já descartada). Nada foi alterado.', v_com;
    END IF;
    DELETE FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero BETWEEN p_de AND p_ate;
    GET DIAGNOSTICS v_tiradas = ROW_COUNT;
    IF v_tiradas = 0 THEN
        RAISE EXCEPTION 'Nenhuma caixa de % a % é do recebimento.', p_de, p_ate;
    END IF;
    RETURN jsonb_build_object('ok', true, 'tiradas', v_tiradas, 'faixas', arquivo_recebimento_faixas_texto(),
        'texto', v_tiradas || ' caixa' || CASE WHEN v_tiradas = 1 THEN '' ELSE 's' END || ' saiu(saíram) do recebimento. Recebimento agora: '
                 || arquivo_recebimento_faixas_texto() || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- as funções que tinham 121 a 153 escrito, agora lendo as faixas do banco ---------------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_arquivar_recebimento(p_quem bigint, p_load text, p_item text, p_lotes int[], p_caixa int,
                                                        p_data date DEFAULT NULL, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_load  text := trim(COALESCE(p_load, ''));
    v_item  text := NULLIF(trim(COALESCE(p_item, '')), '');
    v_dia   date := COALESCE(p_data, (now() AT TIME ZONE 'America/Sao_Paulo')::date);
    v_n     int;
    v_ld    bigint;
    v_lotes int[];
    v_erro  text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero = p_caixa) THEN
        RAISE EXCEPTION 'As caixas do recebimento são: % (a sugerida agora é a %).', arquivo_recebimento_faixas_texto(), arquivo_caixa_recebimento_sugerida();
    END IF;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_lotes FROM unnest(p_lotes) x WHERE x IS NOT NULL;
    IF v_lotes IS NULL THEN
        RAISE EXCEPTION 'Diga os lotes, ex.: arquivei load 43599 lotes 1-12 caixa 121.';
    END IF;
    IF v_dia > (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN
        RAISE EXCEPTION 'A data do arquivamento não pode ser no futuro.';
    END IF;
    SELECT count(*), min(l.id) INTO v_n, v_ld FROM loads l JOIN itens it ON it.id = l.item_id
    WHERE l.numero = v_load AND (v_item IS NULL OR it.codigo = v_item);
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Load % não encontrado. Registre o recebimento primeiro.', v_load || COALESCE(' item ' || v_item, '');
    ELSIF v_n > 1 THEN
        RAISE EXCEPTION 'Existe mais de um load %. Informe o item: arquivei load % item 444 lotes 1-5 caixa 121.', v_load, v_load;
    END IF;
    SELECT string_agg('lote ' || x || ' não foi recebido', '; ' ORDER BY x) INTO v_erro FROM unnest(v_lotes) x
    WHERE NOT EXISTS (SELECT 1 FROM recebimento_lotes rl WHERE rl.load_id = v_ld AND rl.lote = x);
    IF v_erro IS NULL THEN
        SELECT string_agg('lote ' || x || ' já está na caixa ' || r.caixa, '; ' ORDER BY x) INTO v_erro
        FROM unnest(v_lotes) x JOIN arquivo_recebimento r ON r.load_id = v_ld AND r.descartado_em IS NULL AND x = ANY (r.lotes);
    END IF;
    IF v_erro IS NOT NULL THEN
        RAISE EXCEPTION 'Nada arquivado: %.', v_erro;
    END IF;
    IF NOT p_previa THEN
        INSERT INTO arquivo_recebimento (caixa, load_id, lotes, data_arquivada, data_descarte, registrado_por)
        VALUES (p_caixa, v_ld, v_lotes, v_dia, v_dia + 7, p_quem);
    END IF;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'caixa', p_caixa,
        'texto', 'Caixa ' || p_caixa || ' (recebimento): load ' || v_load || ' lotes ' || lista_compacta(v_lotes)
                 || ', arquivado em ' || to_char(v_dia, 'DD/MM/YYYY') || ', descarte em ' || to_char(v_dia + 7, 'DD/MM/YYYY') || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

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

CREATE OR REPLACE FUNCTION arquivo_consulta(p_dados jsonb) RETURNS text AS $$
DECLARE
    v_acao  text := p_dados ->> 'consulta';
    v_tipo  text := p_dados ->> 'tipo';
    v_num   int := NULLIF(p_dados ->> 'numero', '')::int;
    v_nome  text := arquivo_nome_navio(p_dados ->> 'navio');
    v_via   text := arquivo_viagem(p_dados ->> 'viagem');
    v_fam   text;
    v_txt   text;
    v_cx    record;
BEGIN
    IF v_acao = 'descartar' THEN
        SELECT string_agg(linha, E'\n' ORDER BY ordem, numero) INTO v_txt FROM (
            SELECT CASE k.tipo WHEN 'tanque' THEN 1 WHEN 'navio' THEN 2 ELSE 3 END AS ordem, k.numero,
                   '🔴 ' || CASE k.tipo WHEN 'tanque' THEN 'Tanque ' || k.numero || ': ' || k.itens_vencidos || ' bag'
                                 || CASE WHEN k.itens_vencidos > 1 THEN 's' ELSE '' END
                                 WHEN 'navio' THEN 'Caixa ' || k.numero || ' (' || k.navio || ' ' || k.viagem || '), venceu em '
                                 || to_char(k.descarte_em, 'DD/MM/YYYY')
                                 ELSE 'Caixa ' || k.numero || ' (recebimento): ' || k.itens_vencidos || ' load'
                                 || CASE WHEN k.itens_vencidos > 1 THEN 's' ELSE '' END END AS linha
            FROM vw_arquivo_caixas k WHERE k.situacao = 'Vencida') x;
        RETURN COALESCE('🗑️ Para descartar (vencido):' || E'\n' || v_txt
                        || E'\n\nDepois de descartar, registre: descartei caixa N (navio ou recebimento) · descartei bags do tanque N',
                        '✅ Nada vencido no arquivo de contra-amostras.');

    ELSIF v_acao = 'caixa' THEN
        IF v_tipo IS NULL THEN
            v_tipo := CASE WHEN EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero = v_num) THEN 'recebimento' ELSE 'navio' END;
        END IF;
        SELECT * INTO v_cx FROM vw_arquivo_caixas WHERE tipo = v_tipo AND numero = v_num;
        IF NOT FOUND THEN
            RETURN '❌ Caixa ' || v_num || ' não existe no arquivo ' || CASE v_tipo WHEN 'tanque' THEN 'dos tanques'
                   WHEN 'recebimento' THEN 'do recebimento' ELSE 'de navios' END || '.';
        END IF;
        IF v_cx.situacao = 'Disponível' THEN
            RETURN '📦 Caixa ' || v_num || ' (' || CASE v_tipo WHEN 'navio' THEN v_cx.familia ELSE v_tipo END || '): disponível (vazia).';
        END IF;
        SELECT string_agg('• ' || i.descricao || COALESCE(' load ' || i.load, '') || COALESCE(' lotes ' || i.lotes, '')
                          || COALESCE(' · ' || i.quantidade || ' amostra' || CASE WHEN i.quantidade > 1 THEN 's' ELSE '' END, '')
                          || COALESCE(' · descarte ' || to_char(i.data_descarte, 'DD/MM/YYYY'), '')
                          || CASE WHEN i.situacao = 'Vencido' THEN ' 🔴' ELSE '' END, E'\n' ORDER BY i.data_ref, i.descricao)
        INTO v_txt FROM vw_arquivo_itens i
        WHERE i.caixa_tipo = v_tipo AND i.caixa = v_num AND i.situacao <> 'Descartado'
          AND (v_tipo <> 'navio' OR (arquivo_nome_navio(i.navio) = v_cx.navio AND arquivo_viagem(i.viagem) = v_cx.viagem));
        RETURN '📦 Caixa ' || v_num || CASE v_tipo WHEN 'navio' THEN ' · ' || v_cx.navio || ' ' || v_cx.viagem
                                        WHEN 'tanque' THEN ' · bags do tanque ' || v_num ELSE ' · recebimento' END
               || ' · ' || lower(v_cx.situacao)
               || COALESCE(' · data inicial ' || to_char(v_cx.inicio_em, 'DD/MM/YYYY')
                           || CASE WHEN v_cx.inicio_fixado THEN ' (escolhida à mão)' ELSE ' (última amostra + 5 dias)' END, '')
               || COALESCE(' · ' || CASE WHEN v_tipo = 'navio' THEN 'libera em ' ELSE 'próximo descarte ' END
                           || to_char(v_cx.descarte_em, 'DD/MM/YYYY'), '')
               || E'\n' || COALESCE(v_txt, 'sem amostras registradas');

    ELSIF v_acao = 'navio' THEN
        IF v_nome IS NULL THEN
            RETURN '❌ Diga o navio e a viagem, ex.: qual caixa do navio O.SKY 189?';
        END IF;
        SELECT string_agg('📦 Caixa ' || an.caixa || ': ' || an.navio || ' ' || an.viagem
                          || CASE WHEN an.descartado_em IS NOT NULL THEN ' (descartada em '
                                  || to_char(an.descartado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY') || ')' ELSE '' END,
                          E'\n' ORDER BY an.viagem::text)
        INTO v_txt FROM arquivo_navios an WHERE an.navio = v_nome AND (v_via IS NULL OR an.viagem = v_via);
        IF v_txt IS NULL THEN
            v_fam := arquivo_familia(v_nome);
            RETURN '❌ ' || v_nome || COALESCE(' ' || v_via, '') || ' ainda não tem caixa.'
                   || CASE WHEN v_fam IS NULL THEN ' O navio não está numa família do arquivo: peça ao Admin para cadastrar.'
                           ELSE ' A caixa é reservada quando a primeira coleta ou embarque da viagem for registrado.' END;
        END IF;
        RETURN v_txt;

    ELSIF v_acao = 'disponiveis' THEN
        IF v_tipo = 'navio' THEN
            v_fam := arquivo_familia(v_nome);
            IF v_fam IS NULL THEN
                RETURN '❌ Não conheço a família ' || COALESCE(v_nome, '') || ' no arquivo.';
            END IF;
        END IF;
        SELECT count(*), lista_compacta(array_agg(numero ORDER BY numero)) INTO v_cx FROM vw_arquivo_caixas
        WHERE tipo = COALESCE(v_tipo, 'recebimento') AND situacao = 'Disponível' AND (v_fam IS NULL OR familia = v_fam);
        RETURN '📦 Caixas disponíveis ' || CASE COALESCE(v_tipo, 'recebimento') WHEN 'navio' THEN 'da ' || v_fam
                                             WHEN 'tanque' THEN 'dos tanques' ELSE 'do recebimento' END
               || ': ' || COALESCE(v_cx.lista_compacta, 'nenhuma')
               || CASE WHEN COALESCE(v_tipo, 'recebimento') = 'recebimento'
                       THEN E'\nSugerida para o próximo arquivamento: ' || COALESCE(arquivo_caixa_recebimento_sugerida()::text, '—')
                       ELSE '' END;
    END IF;
    RAISE EXCEPTION 'Consulta do arquivo desconhecida.';
END;
$$ LANGUAGE plpgsql STABLE SET search_path = public, pg_temp;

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
        IF p_campos ? 'caixa' AND ((p_campos ->> 'caixa') !~ '^\d{1,6}$'
           OR NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento'
                          AND numero = CASE WHEN (p_campos ->> 'caixa') ~ '^\d{1,6}$' THEN (p_campos ->> 'caixa')::int END)) THEN
            RAISE EXCEPTION 'As caixas do recebimento são: %.', arquivo_recebimento_faixas_texto();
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

CREATE OR REPLACE FUNCTION arquivo_familia_aplicar(p_nome text, p_de int, p_ate int, p_antigo text DEFAULT NULL,
                                                   p_ajustar boolean DEFAULT false) RETURNS text AS $$
DECLARE
    v_nome  text := NULLIF(arquivo_nome_navio(p_nome), '');
    v_ant   text := NULLIF(arquivo_nome_navio(p_antigo), '');
    v_de    int := p_de;
    v_ate   int := p_ate;
    v_outra text;
    v_existe boolean;
BEGIN
    IF v_nome IS NULL THEN
        RAISE EXCEPTION 'Diga o nome do navio (ex.: O.ALFA).';
    END IF;
    IF v_de IS NULL OR v_ate IS NULL OR v_de < 1 OR v_ate < v_de THEN
        RAISE EXCEPTION 'A faixa de caixas está errada: "de" tem de ser menor ou igual a "até" (a partir da 1).';
    END IF;
    IF p_ajustar THEN
        WHILE v_de <= v_ate AND EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero = v_de) LOOP
            v_de := v_de + 1;
        END LOOP;
        WHILE v_ate >= v_de AND EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero = v_ate) LOOP
            v_ate := v_ate - 1;
        END LOOP;
        IF v_ate < v_de THEN
            RETURN 'ignorada';
        END IF;
    END IF;
    IF EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'recebimento' AND numero BETWEEN v_de AND v_ate) THEN
        RAISE EXCEPTION 'A faixa % a % pega caixas do recebimento (%).', v_de, v_ate, arquivo_recebimento_faixas_texto();
    END IF;
    SELECT nome INTO v_outra FROM arquivo_familias
    WHERE nome <> COALESCE(v_ant, v_nome) AND nome <> v_nome AND caixa_de <= v_ate AND caixa_ate >= v_de LIMIT 1;
    IF v_outra IS NULL THEN
        SELECT familia INTO v_outra FROM arquivo_caixas
        WHERE tipo = 'navio' AND numero BETWEEN v_de AND v_ate AND familia <> v_nome AND familia IS DISTINCT FROM v_ant LIMIT 1;
    END IF;
    IF v_outra IS NOT NULL THEN
        RAISE EXCEPTION 'A faixa % a % já tem caixas da família %.', v_de, v_ate, v_outra;
    END IF;

    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    IF v_ant IS NOT NULL AND v_ant <> v_nome THEN
        IF EXISTS (SELECT 1 FROM arquivo_familias WHERE nome = v_nome) THEN
            RAISE EXCEPTION 'Já existe a família %.', v_nome;
        END IF;
        UPDATE arquivo_familias SET nome = v_nome WHERE nome = v_ant;  -- as caixas acompanham (ON UPDATE CASCADE)
    END IF;
    SELECT EXISTS (SELECT 1 FROM arquivo_familias WHERE nome = v_nome) INTO v_existe;
    IF v_existe THEN
        IF EXISTS (SELECT 1 FROM arquivo_caixas k WHERE k.tipo = 'navio' AND k.familia = v_nome AND (k.numero < v_de OR k.numero > v_ate)
                   AND EXISTS (SELECT 1 FROM arquivo_navios an WHERE an.caixa = k.numero)) THEN
            RAISE EXCEPTION 'Há navio guardado (ou já descartado) em caixas fora da nova faixa: a faixa não pode encolher até elas.';
        END IF;
        DELETE FROM arquivo_caixas WHERE tipo = 'navio' AND familia = v_nome AND (numero < v_de OR numero > v_ate);
        UPDATE arquivo_familias SET caixa_de = v_de, caixa_ate = v_ate WHERE nome = v_nome;
    ELSE
        INSERT INTO arquivo_familias (nome, caixa_de, caixa_ate) VALUES (v_nome, v_de, v_ate);
    END IF;
    INSERT INTO arquivo_caixas (tipo, numero, familia)
    SELECT 'navio', g, v_nome FROM generate_series(v_de, v_ate) g
    WHERE NOT EXISTS (SELECT 1 FROM arquivo_caixas k WHERE k.tipo = 'navio' AND k.numero = g);
    RETURN CASE WHEN v_existe THEN 'alterada' ELSE 'criada' END;
END;
$$ LANGUAGE plpgsql SET search_path = public, pg_temp;

-- permissões: o app chama só as funções públicas (a conferência do cargo Admin é delas) --------------------------------------
REVOKE ALL ON FUNCTION arquivo_recebimento_faixas_texto(), arquivo_recebimento_faixa_salvar(bigint, int, int),
                       arquivo_recebimento_faixa_tirar(bigint, int, int) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION arquivo_recebimento_faixas_texto(), arquivo_recebimento_faixa_salvar(bigint, int, int),
                          arquivo_recebimento_faixa_tirar(bigint, int, int) TO labflow_app_web;
GRANT EXECUTE ON FUNCTION arquivo_recebimento_faixas_texto() TO labflow_app;

COMMIT;
