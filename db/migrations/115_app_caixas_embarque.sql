-- 115 — app: caixas do embarque e bags dos tanques terra (faixas por navio, importar a planilha, descartar à mão e desfazer)
--
-- Pedido do Danyllo de 29/11/2026. O arquivo de contra-amostras (105) já guarda cada navio e viagem numa caixa da faixa da
-- família do navio e cada bag do tanque terra na caixa do tanque; esta migration acrescenta o que faltava para o laboratório
-- cuidar disso sozinho pelo app, sem nenhum nome real no repositório:
--   * faixas (família do navio -> caixa de e até): cadastrar, mudar e tirar (Admin), e a importação, uma vez, da planilha do
--     laboratório (faixas e caixas ocupadas); a leitura do arquivo é feita pela API e chega aqui como JSON;
--   * aviso claro quando a faixa do navio está cheia ou o navio não tem faixa, na hora de registrar o embarque ou a coleta;
--   * trocar a caixa do navio à mão (para outra caixa livre);
--   * "Marcar como descartada" (a caixa do navio, do recebimento ou uma bag do tanque), com quem e quando, e desfazer;
--   * liberação automática no dia do descarte (navio e bags ligadas; recebimento desligada, porque hoje o recebimento fica em
--     "Para descartar" até alguém descartar; o Admin liga ou desliga por tipo).
-- Só ADD/CREATE: nenhuma função ou visão existente muda. Desfazer: 115_app_caixas_embarque_desfazer.sql. Aplicar com o
-- administrador do banco, depois de um backup (a LabFlow Lite já guarda a cópia antes de migrar):
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 115_app_caixas_embarque.sql

BEGIN;

-- liberar sozinha no dia do descarte, por tipo de caixa ---------------------------------------------------------------------
CREATE TABLE arquivo_liberacao_auto (
    tipo   text PRIMARY KEY CHECK (tipo IN ('navio', 'recebimento', 'tanque')),
    ativa  boolean NOT NULL
);
INSERT INTO arquivo_liberacao_auto (tipo, ativa) VALUES ('navio', true), ('tanque', true), ('recebimento', false);

-- o que foi reaberto não é liberado sozinho de novo (senão o "desfazer" de um item já vencido não valeria)
ALTER TABLE arquivo_navios ADD COLUMN reaberto_em timestamptz, ADD COLUMN reaberto_por bigint REFERENCES usuarios (id);
ALTER TABLE arquivo_recebimento ADD COLUMN reaberto_em timestamptz, ADD COLUMN reaberto_por bigint REFERENCES usuarios (id);
ALTER TABLE arquivo_amostras ADD COLUMN reaberto_em timestamptz, ADD COLUMN reaberto_por bigint REFERENCES usuarios (id);

-- faixa de caixas de uma família (usada pelo cadastro e pela importação) ------------------------------------------------------
-- p_ajustar: na importação, as caixas que já são do recebimento (121 a 153) saem da ponta da faixa em vez de dar erro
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
        RAISE EXCEPTION 'A faixa % a % pega caixas do recebimento (121 a 153).', v_de, v_ate;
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

CREATE OR REPLACE FUNCTION arquivo_familia_salvar(p_quem bigint, p_nome text, p_de int, p_ate int, p_antigo text DEFAULT NULL)
RETURNS jsonb AS $$
DECLARE
    v_r text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    v_r := arquivo_familia_aplicar(p_nome, p_de, p_ate, p_antigo, false);
    -- navios que já existiam e ainda não tinham caixa passam a ter, na sequência da faixa
    RETURN jsonb_build_object('ok', true, 'situacao', v_r, 'reservadas', arquivo_completar_caixas(),
        'texto', 'Faixa de ' || arquivo_nome_navio(p_nome) || ' (caixas ' || p_de || ' a ' || p_ate || ') ' || v_r || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_familia_remover(p_quem bigint, p_nome text) RETURNS jsonb AS $$
DECLARE
    v_nome text := NULLIF(arquivo_nome_navio(p_nome), '');
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    IF NOT EXISTS (SELECT 1 FROM arquivo_familias WHERE nome = v_nome) THEN
        RAISE EXCEPTION 'A família % não está cadastrada.', COALESCE(v_nome, '');
    END IF;
    IF EXISTS (SELECT 1 FROM arquivo_navios an JOIN arquivo_caixas k ON k.tipo = 'navio' AND k.numero = an.caixa
               WHERE k.familia = v_nome) THEN
        RAISE EXCEPTION 'A família % tem navio guardado (ou já descartado) em alguma caixa: não dá para tirar a faixa.', v_nome;
    END IF;
    DELETE FROM arquivo_caixas WHERE tipo = 'navio' AND familia = v_nome;
    DELETE FROM arquivo_familias WHERE nome = v_nome;
    RETURN jsonb_build_object('ok', true, 'texto', 'Faixa de ' || v_nome || ' tirada.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_liberacao_definir(p_quem bigint, p_tipo text, p_ativa boolean) RETURNS jsonb AS $$
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    UPDATE arquivo_liberacao_auto SET ativa = p_ativa WHERE tipo = lower(trim(COALESCE(p_tipo, '')));
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Tipo de caixa desconhecido.';
    END IF;
    RETURN jsonb_build_object('ok', true, 'texto', 'Liberar sozinha no dia do descarte: ' || CASE WHEN p_ativa THEN 'ligado' ELSE 'desligado' END || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- importar a planilha (uma vez) -------------------------------------------------------------------------------------------
-- p_dados: {"familias": [{"nome", "de", "ate"}], "caixas": [{"caixa", "navio", "viagem", "descarte"}]}, lido pela API
CREATE OR REPLACE FUNCTION arquivo_importar_planilha(p_quem bigint, p_dados jsonb) RETURNS jsonb AS $$
DECLARE
    v_hoje   date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_auto   boolean := COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'navio'), false);
    f        jsonb;
    c        jsonb;
    v_fam    int := 0;
    v_novas  int := 0;
    v_nome   text;
    v_via    text;
    v_cx     int;
    v_dia    date;
    v_sem_dados int := 0; v_fora int := 0; v_sem_data int := 0; v_vencida int := 0; v_ja int := 0; v_ocupada int := 0;
    v_extra  int;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    FOR f IN SELECT * FROM jsonb_array_elements(COALESCE(p_dados -> 'familias', '[]'::jsonb)) LOOP
        IF arquivo_familia_aplicar(f ->> 'nome', (f ->> 'de')::int, (f ->> 'ate')::int, NULL, true) <> 'ignorada' THEN
            v_fam := v_fam + 1;
        END IF;
    END LOOP;
    FOR c IN SELECT * FROM jsonb_array_elements(COALESCE(p_dados -> 'caixas', '[]'::jsonb)) LOOP
        v_nome := NULLIF(arquivo_nome_navio(c ->> 'navio'), '');
        v_via := arquivo_viagem(c ->> 'viagem');
        v_cx := (c ->> 'caixa')::int;
        v_dia := NULLIF(c ->> 'descarte', '')::date;
        IF v_nome IS NULL OR v_via IS NULL THEN
            v_sem_dados := v_sem_dados + 1;
        ELSIF NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'navio' AND numero = v_cx) THEN
            v_fora := v_fora + 1;
        ELSIF v_dia IS NULL THEN
            v_sem_data := v_sem_data + 1;
        ELSIF v_dia <= v_hoje AND v_auto THEN
            v_vencida := v_vencida + 1;  -- com a liberação sozinha ligada, a caixa já estaria livre
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE navio = v_nome AND viagem = v_via) THEN
            v_ja := v_ja + 1;
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = v_cx AND descartado_em IS NULL) THEN
            v_ocupada := v_ocupada + 1;
        ELSE
            INSERT INTO arquivo_navios (caixa, navio, viagem, origem, descarte_carga, registrado_por)
            VALUES (v_cx, v_nome, v_via, 'carga', v_dia, p_quem);
            v_novas := v_novas + 1;
        END IF;
    END LOOP;
    v_extra := arquivo_completar_caixas();
    RETURN jsonb_build_object('ok', true, 'familias', v_fam, 'caixas_importadas', v_novas, 'reservadas', v_extra,
        'ignoradas', jsonb_build_object('sem_navio_ou_viagem', v_sem_dados, 'fora_das_faixas', v_fora, 'sem_data', v_sem_data,
                                        'ja_vencidas', v_vencida, 'ja_existiam', v_ja, 'caixa_ocupada', v_ocupada),
        'texto', v_novas || ' caixas importadas (' || v_fam || ' faixas).');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- a caixa que o navio e a viagem têm (ou vão ter): o aviso do embarque e da coleta ---------------------------------------------
-- estado: reservada / proxima / cheia / sem_faixa / sem_viagem
CREATE OR REPLACE FUNCTION arquivo_caixa_do_navio(p_texto text) RETURNS jsonb AS $$
DECLARE
    v_txt  text := trim(COALESCE(p_texto, ''));
    v_nome text := NULLIF(arquivo_nome_navio(regexp_replace(v_txt, '\s*\d+\s*$', '')), '');
    v_via  text := arquivo_viagem(substring(v_txt FROM '(\d+)\s*$'));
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

-- trocar a caixa do navio à mão -------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_trocar_caixa_navio(p_quem bigint, p_numero int, p_nova int, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_an   arquivo_navios%ROWTYPE;
    v_fam  text;
    v_fam2 text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'A caixa % está vazia: não há o que mudar de caixa.', p_numero;
    END IF;
    IF p_nova = p_numero THEN
        RAISE EXCEPTION 'Escolha outra caixa.';
    END IF;
    SELECT familia INTO v_fam2 FROM arquivo_caixas WHERE tipo = 'navio' AND numero = p_nova;
    IF v_fam2 IS NULL THEN
        RAISE EXCEPTION 'A caixa % não é uma caixa de navio (cadastre a faixa em Arquivo, Faixas).', p_nova;
    END IF;
    IF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = p_nova AND descartado_em IS NULL) THEN
        RAISE EXCEPTION 'A caixa % já está ocupada.', p_nova;
    END IF;
    SELECT familia INTO v_fam FROM arquivo_caixas WHERE tipo = 'navio' AND numero = p_numero;
    IF NOT p_previa THEN
        UPDATE arquivo_navios SET caixa = p_nova WHERE id = v_an.id;
    END IF;
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'caixa', p_nova,
        'texto', v_an.navio || ' ' || v_an.viagem || ' passa da caixa ' || p_numero || ' para a caixa ' || p_nova
                 || CASE WHEN v_fam2 IS DISTINCT FROM v_fam THEN ' (atenção: é da faixa de ' || v_fam2 || ', fora da faixa do navio)' ELSE '' END || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- descartar (internas: não conferem cargo; as públicas abaixo conferem) --------------------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_descartar_navio_agora(p_numero int, p_quem bigint) RETURNS int AS $$
DECLARE
    v_an arquivo_navios%ROWTYPE;
BEGIN
    SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL;
    IF NOT FOUND THEN
        RETURN 0;
    END IF;
    UPDATE arquivo_navios SET descartado_em = clock_timestamp(), descartado_por = p_quem WHERE id = v_an.id
    RETURNING descartado_em INTO v_an.descartado_em;
    UPDATE arquivo_amostras a SET status = 'Descartado', descartado_em = v_an.descartado_em, descartado_por = p_quem
    FROM coletas c WHERE c.id = a.coleta_id AND a.tipo = 'pote' AND a.status = 'Arquivado' AND c.navio_id = v_an.navio_id;
    RETURN 1;
END;
$$ LANGUAGE plpgsql SET search_path = public, pg_temp;

-- quem e quando: o descarte feito à mão guarda quem foi; o automático deixa "quem" vazio
CREATE OR REPLACE FUNCTION arquivo_liberar_vencidas() RETURNS int AS $$
DECLARE
    v_hoje date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_n    int := 0;
    v_k    int;
    r      record;
BEGIN
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'navio'), false) THEN
        FOR r IN SELECT k.numero FROM vw_arquivo_caixas k WHERE k.tipo = 'navio' AND k.situacao = 'Vencida'
                 AND NOT EXISTS (SELECT 1 FROM arquivo_navios an WHERE an.caixa = k.numero AND an.descartado_em IS NULL
                                 AND an.reaberto_em IS NOT NULL) LOOP
            v_n := v_n + arquivo_descartar_navio_agora(r.numero, NULL);
        END LOOP;
    END IF;
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'tanque'), false) THEN
        UPDATE arquivo_amostras SET status = 'Descartado', descartado_em = clock_timestamp(), descartado_por = NULL
        WHERE tipo = 'bag' AND status = 'Arquivado' AND data_descarte <= v_hoje AND reaberto_em IS NULL;
        GET DIAGNOSTICS v_k = ROW_COUNT;
        v_n := v_n + v_k;
    END IF;
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'recebimento'), false) THEN
        UPDATE arquivo_recebimento r SET descartado_em = clock_timestamp(), descartado_por = NULL
        WHERE r.descartado_em IS NULL AND r.reaberto_em IS NULL
          AND NOT EXISTS (SELECT 1 FROM arquivo_recebimento o WHERE o.caixa = r.caixa AND o.descartado_em IS NULL AND o.data_descarte > v_hoje);
        GET DIAGNOSTICS v_k = ROW_COUNT;
        v_n := v_n + v_k;
    END IF;
    RETURN v_n;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- marcar como descartada, mesmo antes da data (a caixa do navio, a caixa do recebimento ou uma bag) ----------------------------
CREATE OR REPLACE FUNCTION arquivo_descartar_manual(p_quem bigint, p_tipo text, p_numero int, p_id bigint DEFAULT NULL,
                                                    p_previa boolean DEFAULT false) RETURNS jsonb AS $$
DECLARE
    v_tipo text := lower(trim(COALESCE(p_tipo, '')));
    v_an   arquivo_navios%ROWTYPE;
    v_n    int;
    v_bag  record;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF v_tipo = 'navio' THEN
        SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A caixa % já está livre.', p_numero;
        END IF;
        IF NOT p_previa THEN
            PERFORM arquivo_descartar_navio_agora(p_numero, p_quem);
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (' || v_an.navio || ' ' || v_an.viagem || ') marcada como descartada e liberada.');
    ELSIF v_tipo = 'recebimento' THEN
        SELECT count(*) INTO v_n FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em IS NULL;
        IF v_n = 0 THEN
            RAISE EXCEPTION 'A caixa % já está livre.', p_numero;
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_recebimento SET descartado_em = clock_timestamp(), descartado_por = p_quem
            WHERE caixa = p_numero AND descartado_em IS NULL;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (recebimento, ' || v_n || ' load' || CASE WHEN v_n > 1 THEN 's' ELSE '' END
                     || ') marcada como descartada e liberada.');
    ELSIF v_tipo = 'tanque' THEN
        SELECT a.id, c.tanque, c.data_coleta, a.status INTO v_bag FROM arquivo_amostras a JOIN coletas c ON c.id = a.coleta_id
        WHERE a.id = p_id AND a.tipo = 'bag';
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Bag não encontrada.';
        END IF;
        IF v_bag.status = 'Descartado' THEN
            RAISE EXCEPTION 'Essa bag já está descartada.';
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_amostras SET status = 'Descartado', descartado_em = clock_timestamp(), descartado_por = p_quem WHERE id = p_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Bag do tanque ' || v_bag.tanque || ' (coleta de ' || to_char(v_bag.data_coleta, 'DD/MM/YYYY') || ') marcada como descartada.');
    END IF;
    RAISE EXCEPTION 'Tipo de caixa desconhecido.';
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- desfazer o descarte (reabrir): a caixa precisa estar livre -----------------------------------------------------------------------
CREATE OR REPLACE FUNCTION arquivo_reabrir(p_quem bigint, p_tipo text, p_numero int, p_id bigint DEFAULT NULL,
                                           p_previa boolean DEFAULT false) RETURNS jsonb AS $$
DECLARE
    v_tipo text := lower(trim(COALESCE(p_tipo, '')));
    v_an   arquivo_navios%ROWTYPE;
    v_em   timestamptz;
    v_n    int;
    v_bag  record;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    IF v_tipo = 'navio' THEN
        IF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NULL) THEN
            RAISE EXCEPTION 'A caixa % já está ocupada: não dá para reabrir o descarte.', p_numero;
        END IF;
        SELECT * INTO v_an FROM arquivo_navios WHERE caixa = p_numero AND descartado_em IS NOT NULL
        ORDER BY descartado_em DESC, id DESC LIMIT 1;
        IF NOT FOUND THEN
            RAISE EXCEPTION 'A caixa % não tem descarte para desfazer.', p_numero;
        END IF;
        IF NOT p_previa THEN
            v_em := v_an.descartado_em;
            UPDATE arquivo_navios SET descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem WHERE id = v_an.id;
            UPDATE arquivo_amostras a SET status = 'Arquivado', descartado_em = NULL, descartado_por = NULL
            FROM coletas c WHERE c.id = a.coleta_id AND a.tipo = 'pote' AND a.status = 'Descartado' AND a.descartado_em = v_em
              AND c.navio_id = v_an.navio_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (' || v_an.navio || ' ' || v_an.viagem || ') volta a ficar ocupada.');
    ELSIF v_tipo = 'recebimento' THEN
        SELECT max(descartado_em) INTO v_em FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em IS NOT NULL;
        IF v_em IS NULL THEN
            RAISE EXCEPTION 'A caixa % não tem descarte para desfazer.', p_numero;
        END IF;
        SELECT count(*) INTO v_n FROM arquivo_recebimento WHERE caixa = p_numero AND descartado_em = v_em;
        IF NOT p_previa THEN
            UPDATE arquivo_recebimento SET descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem
            WHERE caixa = p_numero AND descartado_em = v_em;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Caixa ' || p_numero || ' (recebimento): ' || v_n || ' load' || CASE WHEN v_n > 1 THEN 's' ELSE '' END || ' voltam para a caixa.');
    ELSIF v_tipo = 'tanque' THEN
        SELECT a.id, c.tanque, c.data_coleta, a.status INTO v_bag FROM arquivo_amostras a JOIN coletas c ON c.id = a.coleta_id
        WHERE a.id = p_id AND a.tipo = 'bag';
        IF NOT FOUND THEN
            RAISE EXCEPTION 'Bag não encontrada.';
        END IF;
        IF v_bag.status <> 'Descartado' THEN
            RAISE EXCEPTION 'Essa bag não está descartada.';
        END IF;
        IF NOT p_previa THEN
            UPDATE arquivo_amostras SET status = 'Arquivado', descartado_em = NULL, descartado_por = NULL, reaberto_em = clock_timestamp(), reaberto_por = p_quem WHERE id = p_id;
        END IF;
        RETURN jsonb_build_object('ok', true, 'previa', p_previa,
            'texto', 'Bag do tanque ' || v_bag.tanque || ' (coleta de ' || to_char(v_bag.data_coleta, 'DD/MM/YYYY') || ') volta para a caixa.');
    END IF;
    RAISE EXCEPTION 'Tipo de caixa desconhecido.';
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- permissões do app: só lê a configuração e chama as funções públicas ------------------------------------------------------------
GRANT SELECT ON arquivo_liberacao_auto, arquivo_familias TO labflow_app_web;
REVOKE ALL ON FUNCTION arquivo_familia_aplicar(text, int, int, text, boolean), arquivo_descartar_navio_agora(int, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION
    arquivo_familia_salvar(bigint, text, int, int, text), arquivo_familia_remover(bigint, text),
    arquivo_liberacao_definir(bigint, text, boolean), arquivo_importar_planilha(bigint, jsonb), arquivo_caixa_do_navio(text),
    arquivo_trocar_caixa_navio(bigint, int, int, boolean), arquivo_liberar_vencidas(),
    arquivo_descartar_manual(bigint, text, int, bigint, boolean), arquivo_reabrir(bigint, text, int, bigint, boolean)
TO labflow_app_web;

COMMIT;
