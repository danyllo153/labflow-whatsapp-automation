-- 112 — Lixeira: excluir qualquer registro pelo app e restaurar (pedido do Danyllo, 29/11/2026)
--
-- Como funciona (decisão: LIXEIRA COM FOTO, não coluna "excluido_em" em cada tabela):
--   * O fecho segue SÓ as chaves com ON DELETE CASCADE (e as da lista "junto" do tipo). Filho sem cascata de outra tela (ex.:
--     o load que está num embarque, o lote de meio já usado) segura: a exclusão é recusada com a explicação e nada muda.
--   * Excluir tira o registro de VERDADE das tabelas (então some de listas, painéis, laudos, arquivo e views, sem depender de
--     lembrar um filtro em cada consulta) e guarda, na mesma transação, uma foto em JSON do registro e de TUDO que depende
--     dele (lotes, compostas, testes, contagens, arquivo em caixa...), achado pelo catálogo de chaves estrangeiras
--     (pg_constraint), não por uma lista escrita à mão: tabela nova no futuro entra sozinha.
--   * Restaurar reinsere as linhas com os MESMOS ids, na ordem certa (pais antes de filhos) e refaz os vínculos soltos
--     (coluna que virou NULL pelo ON DELETE SET NULL). Tudo ou nada: se algo não encaixa (ex.: já existe outro load com o
--     mesmo número), nada muda e a mensagem diz o motivo.
--   * Folha de laudo: a linha volta na folha de antes se ela ainda está aberta e tem vaga; se a folha já foi finalizada
--     (ou ficou cheia, ou foi apagada), volta numa folha aberta. Nos laudos que decidem o lugar sozinhos (recebimento FCOJ e
--     NFC) a API só chama a regra deles de novo, que põe a linha na folha aberta certa (em geral, a mesma de antes).
--   * Some de vez depois de 30 dias: app.lixeira_limpar(), chamada na abertura do app e ao abrir a Lixeira.
--
-- Segurança: o papel do app (labflow_app_web) só LÊ app.lixeira e só chama as funções abaixo; elas são SECURITY DEFINER com
-- search_path fixo, só aceitam os tipos de app.lixeira_tipos (lista fechada, só esta migration mexe) e montam o SQL com
-- format(%I/%s) sobre nomes que vêm do catálogo. O JSON da foto nunca é gravável pelo app (senão a restauração viraria uma
-- porta para inserir linhas em qualquer tabela).
--
-- Só ADD/CREATE: nada existente é apagado ou alterado. Desfazer: 112_app_lixeira_desfazer.sql. Quem aplica precisa poder
-- criar funções que gravam nas tabelas do bot (na Lite, o superusuário do banco local).

BEGIN;

-- 1. a lixeira -----------------------------------------------------------------------------------------------------------
CREATE TABLE app.lixeira (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo            text        NOT NULL,                  -- chave de app.lixeira_tipos (ex.: 'loads')
    tela            text        NOT NULL,                  -- onde o registro estava (texto para a pessoa)
    registro_id     bigint      NOT NULL,                  -- id do registro que a pessoa mandou excluir
    rotulo          text        NOT NULL,                  -- o que era ("Load 43333 · FCOJ")
    itens           integer     NOT NULL,                  -- quantos registros foram junto (ele e o que dependia dele)
    dados           jsonb       NOT NULL,                  -- a foto; formato versão 1
    excluido_por    bigint      NOT NULL REFERENCES usuarios (id),
    excluido_em     timestamptz NOT NULL DEFAULT now()
);
CREATE INDEX lixeira_por_data ON app.lixeira (excluido_em);

-- 2. os tipos que se podem excluir (lista fechada; "rotulo" é uma expressão SQL sobre a linha t) -----------------------------
CREATE TABLE app.lixeira_tipos (
    tipo    text PRIMARY KEY,
    tabela  text NOT NULL,       -- esquema.tabela; a chave primária é sempre "id"
    tela    text NOT NULL,
    rotulo  text NOT NULL,
    -- filhos ligados por chave SEM cascata que são PARTE do registro na mesma tela e vão junto. Qualquer outro filho sem
    -- cascata (dado de outra tela ou análise) SEGURA a exclusão: a função recusa e diz o que segura.
    junto   text[] NOT NULL DEFAULT '{}'
);

INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo) VALUES
 ('loads', 'public.loads', 'Recebimento',
  $r$'Load ' || t.numero || coalesce(' · ' || (SELECT i.codigo FROM public.itens i WHERE i.id = t.item_id), '')$r$),
 ('recebimento_lotes', 'public.recebimento_lotes', 'Recebimento',
  $r$'Lote ' || t.lote || ' do load ' || coalesce((SELECT l.numero FROM public.loads l WHERE l.id = t.load_id), '?')$r$),
 ('recebimento_nfc', 'public.recebimento_nfc', 'Recebimento NFC',
  $r$'NFC · load ' || coalesce((SELECT l.numero FROM public.loads l WHERE l.id = t.load_id), '?') || ' · lote ' || t.lote || ' · amostra ' || t.amostra$r$),
 ('compostas', 'public.compostas', 'Compostas',
  $r$'Composta #' || t.id || coalesce(' do load ' || (SELECT l.numero FROM public.loads l WHERE l.id = t.load_id), ' do embarque')$r$),
 ('testes', 'public.testes', 'Testes',
  $r$t.tipo || ' · ' || to_char(t.data_feito, 'DD/MM/YYYY') || ' (#' || t.id || ')'$r$),
 ('coletas', 'public.coletas', 'Coletas',
  $r$'Coleta ' || CASE WHEN t.origem = 'navio' THEN coalesce((SELECT n.nome || ' ' || n.viagem FROM public.navios n WHERE n.id = t.navio_id) || ' · ', '') ELSE '' END
     || 'tanque ' || t.tanque || ' · ' || to_char(t.data_coleta, 'DD/MM/YYYY')$r$),
 ('analises', 'public.analises', 'Tanques',
  $r$'Análise ' || t.sub_analise || ' ' || t.metodo || ' (' || t.frasco || ') · ' || to_char(t.data_analise, 'DD/MM/YYYY')$r$),
 ('drops', 'public.drops', 'Drops',
  $r$'Drop D' || t.dia || ' · previsto ' || to_char(t.data_prevista, 'DD/MM/YYYY')$r$),
 ('desvios_drop', 'public.desvios_drop', 'Desvios',
  $r$'Desvio de drop #' || t.id || ' · ' || to_char(t.data_abertura, 'DD/MM/YYYY')$r$),
 ('desvios_tanque', 'public.desvios_tanque', 'Desvios',
  $r$'Desvio de tanque #' || t.id || ' · ' || to_char(t.data_abertura, 'DD/MM/YYYY')$r$),
 ('embarques', 'public.embarques', 'Embarque',
  $r$'Embarque ' || coalesce((SELECT n.nome || ' ' || n.viagem FROM public.navios n WHERE n.id = t.navio_id), '?') || ' · linha ' || t.linha || ' fase ' || t.fase$r$),
 ('embarque_amostras', 'public.embarque_amostras', 'Embarque',
  $r$'Amostra ' || t.numero || ' do embarque · ' || to_char(t.data_embarque, 'DD/MM/YYYY')$r$),
 ('arquivo_amostras', 'public.arquivo_amostras', 'Arquivo',
  $r$'Contra-amostra (' || t.tipo || ') #' || t.id || ' · descarte ' || to_char(t.data_descarte, 'DD/MM/YYYY')$r$),
 ('arquivo_recebimento', 'public.arquivo_recebimento', 'Arquivo',
  $r$'Contra-amostra do load ' || coalesce((SELECT l.numero FROM public.loads l WHERE l.id = t.load_id), '?') || ' · caixa ' || t.caixa$r$),
 ('arquivo_navios', 'public.arquivo_navios', 'Arquivo',
  $r$'Caixa do navio ' || t.navio || ' ' || t.viagem$r$),
 ('esterilizacoes', 'app.esterilizacoes', 'Esterilização',
  $r$'Esterilização ' || t.tipo || ' · ciclo ' || t.ciclo || ' · ' || to_char(t.dia, 'DD/MM/YYYY')$r$),
 ('registros_turno', 'app.registros_turno', 'Turno',
  $r$'Registro do turno: ' || left(t.texto, 60)$r$),
 ('leituras_estufa', 'app.leituras_estufa', 'Estufas',
  $r$'Leitura de estufa #' || t.id || ' · ' || to_char(t.dia, 'DD/MM/YYYY')$r$),
 ('material_asseptico', 'app.material_asseptico', 'Material asséptico',
  $r$'Material asséptico · ' || to_char(t.dia, 'DD/MM/YYYY')$r$),
 ('fluxo_laminar', 'app.fluxo_laminar', 'Fluxo laminar',
  $r$'Fluxo laminar · ' || to_char(t.dia, 'DD/MM/YYYY')$r$),
 ('lotes_meio', 'app.lotes_meio', 'Meios e lotes',
  $r$'Lote de meio ' || t.meio || ' · ' || t.lote$r$),
 ('coletas_agua_processo', 'app.coletas_agua_processo', 'Água do processo',
  $r$'Água do processo · ' || to_char(t.coletada_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI')$r$),
 ('coletas_superficie', 'app.coletas_superficie', 'Superfícies',
  $r$'Superfície ' || t.tipo || ' · ' || t.ponto || ' · ' || to_char(t.coletada_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY')$r$),
 ('coletas_agua_consumo', 'app.coletas_agua_consumo', 'Água de consumo',
  $r$'Água de consumo ' || t.tipo || ' · ' || t.unidade || ' · ' || to_char(t.coletada_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY')$r$);

UPDATE app.lixeira_tipos SET junto = ARRAY['app.leituras_drop'] WHERE tipo IN ('coletas', 'drops');
UPDATE app.lixeira_tipos SET junto = ARRAY['app.resultados_agua_consumo'] WHERE tipo = 'coletas_agua_consumo';

-- 3. linhas de laudo sem chave estrangeira: app.laudo_linhas guarda só o "ref" (texto) do que mostra. Ao excluir o registro, a
--    linha sai da folha (nem a folha já impressa fica com um buraco); ao restaurar, volta (regra da folha acima).
--    "condicao": SQL sobre l (app.laudo_linhas) e t (a linha excluída).
CREATE TABLE app.lixeira_laudo_linhas (
    tabela      text NOT NULL,
    laudo_como  text NOT NULL,      -- LIKE sobre app.laudo_linhas.laudo
    condicao    text NOT NULL,
    PRIMARY KEY (tabela, laudo_como)
);
INSERT INTO app.lixeira_laudo_linhas (tabela, laudo_como, condicao) VALUES
 ('public.testes',              'tab',               $c$l.ref = t.id::text$c$),
 ('public.testes',              'coliformes',        $c$l.ref = t.id::text$c$),
 ('public.testes',              'howard',            $c$l.ref = t.id::text$c$),
 ('public.coletas',             'nfc-tanques',       $c$l.ref = t.id::text$c$),
 ('public.embarque_amostras',   'embarque-fcoj',     $c$l.ref = t.id::text$c$),
 ('public.embarques',           'contra-embarque',   $c$l.ref = 'fcoj:' || t.id$c$),
 ('public.arquivo_amostras',    'contra-embarque',   $c$l.ref = 'pote:' || t.id$c$),
 ('public.arquivo_recebimento', 'contra-recebimento', $c$l.ref = 'recebimento:' || t.id$c$),
 ('app.coletas_agua_consumo',   'agua-consumo-%',    $c$l.ref ~ ('^c' || t.id || '(p.*)?$')$c$);

-- 4. permissões: o app lê; quem escreve são as funções ---------------------------------------------------------------------
GRANT SELECT ON app.lixeira, app.lixeira_tipos TO labflow_app_web;
REVOKE INSERT, UPDATE, DELETE, TRUNCATE ON app.lixeira, app.lixeira_tipos, app.lixeira_laudo_linhas FROM labflow_app_web;

-- 5. funções de apoio ---------------------------------------------------------------------------------------------------------

-- esquema.tabela com aspas, a chave de cada tabela dentro da foto
CREATE FUNCTION app.lixeira_nome(p_oid oid) RETURNS text AS $$
    SELECT format('%I.%I', n.nspname, c.relname) FROM pg_class c JOIN pg_namespace n ON n.oid = c.relnamespace WHERE c.oid = p_oid;
$$ LANGUAGE sql STABLE SET search_path = public, pg_temp;

-- quantas linhas já tem uma folha de laudo (somando todas as tabelas que apontam para ela)
CREATE FUNCTION app.lixeira_ocupacao(p_pagina bigint) RETURNS bigint AS $$
DECLARE
    r record;
    v_total bigint := 0;
    v_n bigint;
BEGIN
    FOR r IN
        SELECT app.lixeira_nome(k.conrelid) AS tab, a.attname AS col
        FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
        WHERE k.contype = 'f' AND k.confrelid = 'app.paginas_laudo'::regclass
    LOOP
        EXECUTE format('SELECT count(*) FROM %s WHERE %I = $1', r.tab, r.col) INTO v_n USING p_pagina;
        v_total := v_total + v_n;
    END LOOP;
    RETURN v_total;
END;
$$ LANGUAGE plpgsql STABLE SECURITY DEFINER SET search_path = public, app, pg_temp;

-- 6. excluir ------------------------------------------------------------------------------------------------------------------
CREATE FUNCTION app.lixeira_excluir(p_tipo text, p_id bigint, p_quem bigint) RETURNS bigint AS $$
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
    v_bloq      jsonb := '{}'::jsonb;
    v_msg       text;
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
                        IF v_fk.confdeltype = 'c' OR v_fk.filho = ANY(SELECT app.lixeira_nome(x::regclass::oid) FROM unnest(v_tipo.junto) x) THEN
                            v_prox := jsonb_set(v_prox, ARRAY[v_fk.filho],
                                coalesce(v_prox -> v_fk.filho, '[]'::jsonb) || to_jsonb(ARRAY(SELECT x::text FROM unnest(v_novos) x)), true);
                        ELSE   -- NO ACTION / RESTRICT de outra tela: segura (confere no fim, pois pode entrar por outro caminho)
                            v_bloq := jsonb_set(v_bloq, ARRAY[v_fk.filho],
                                coalesce(v_bloq -> v_fk.filho, '[]'::jsonb) || to_jsonb(ARRAY(SELECT x::text FROM unnest(v_novos) x)), true);
                        END IF;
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

    -- 6.1b o que segura: filho sem cascata que ficou de fora do fecho
    FOR v_tab IN SELECT jsonb_object_keys(v_bloq) LOOP
        v_novos := ARRAY(
            SELECT x::tid FROM jsonb_array_elements_text(v_bloq -> v_tab) x
            WHERE NOT (x::tid = ANY(ARRAY(SELECT jsonb_array_elements_text(coalesce(v_set -> v_tab, '[]'::jsonb)))::tid[])));
        CONTINUE WHEN cardinality(v_novos) = 0;
        IF v_tab = 'app.uso_lote_meio' THEN
            EXECUTE 'SELECT string_agg(to_char(desde, ''DD/MM/YYYY'') || coalesce('' a '' || to_char("ate", ''DD/MM/YYYY''), '' em diante''), ''; '' ORDER BY desde) FROM app.uso_lote_meio WHERE ctid = ANY($1)'
                INTO v_msg USING v_novos;
            RAISE EXCEPTION 'Não dá para excluir %: o lote já foi usado (%). Lote usado fica no histórico das análises.', v_rotulo, v_msg;
        END IF;
        RAISE EXCEPTION 'Não dá para excluir %: ele está ligado a % registro(s) de "%" (outra tela ou análise). Exclua antes esses registros.',
            v_rotulo, cardinality(v_novos),
            CASE v_tab WHEN 'public.embarque_amostras' THEN 'amostra do embarque' WHEN 'public.embarque_loads' THEN 'load do embarque'
                       WHEN 'app.leituras_drop' THEN 'leitura de drop' ELSE replace(v_tab, '"', '') END;
    END LOOP;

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

-- 6b. prévia: roda o fecho de verdade, lê o que iria junto e DESFAZ tudo (subtransação). Recusa igual à de excluir.
CREATE FUNCTION app.lixeira_previa(p_tipo text, p_id bigint, p_quem bigint) RETURNS jsonb AS $$
DECLARE
    v_lx   bigint;
    v_out  jsonb;
BEGIN
    BEGIN
        v_lx := app.lixeira_excluir(p_tipo, p_id, p_quem);
        SELECT jsonb_build_object('rotulo', x.rotulo, 'tabelas', (
                   SELECT jsonb_agg(jsonb_build_object('tabela', t ->> 'tabela', 'n', jsonb_array_length(t -> 'linhas')
                                    - CASE WHEN t ->> 'tabela' = app.lixeira_nome((SELECT tabela::regclass::oid FROM app.lixeira_tipos WHERE tipo = p_tipo)) THEN 1 ELSE 0 END))
                   FROM jsonb_array_elements(x.dados -> 'tabelas') t))
          INTO v_out FROM app.lixeira x WHERE x.id = v_lx;
        RAISE EXCEPTION 'previa' USING ERRCODE = 'P0999';
    EXCEPTION WHEN SQLSTATE 'P0999' THEN
        RETURN v_out;
    END;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- 6c. apagar FOLHA de laudo (Apagar na lista de páginas): a folha vai para a Lixeira com as linhas que estavam nela (só o lugar; os
--     registros das análises continuam como estão e ficam "fora do laudo", como sempre foi). Restaurar devolve a folha com o mesmo id,
--     o estado de finalizada e os nomes do "quem vai no laudo", e põe as linhas de volta SE ainda estiverem sem folha.
CREATE FUNCTION app.lixeira_apagar_folha(p_tabela text, p_id bigint, p_rotulo text, p_quem bigint) RETURNS bigint AS $$
DECLARE
    v_row    jsonb;
    v_linhas jsonb := '[]'::jsonb;
    v_ls     jsonb;
    v_nomes  jsonb := '[]'::jsonb;
    v_pk     text[];
    v_n      integer := 0;
    v_novo   bigint;
    r        record;
BEGIN
    IF p_tabela NOT IN ('app.paginas_laudo', 'app.laudos_esterilizacao') THEN
        RAISE EXCEPTION 'Tipo de folha desconhecido.';
    END IF;
    IF p_quem IS NULL OR NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_quem) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    EXECUTE format('SELECT to_jsonb(t) FROM %s t WHERE t.id = $1 AND t.excluida_em IS NULL FOR UPDATE', p_tabela) INTO v_row USING p_id;
    IF v_row IS NULL THEN
        RAISE EXCEPTION 'Folha não encontrada.';
    END IF;
    -- a incubação não deixa mexer em linha de folha finalizada: reabre (a foto já guardou o estado de antes)
    EXECUTE format('UPDATE %s SET impresso_por = NULL, impresso_em = NULL WHERE id = $1', p_tabela) USING p_id;
    FOR r IN
        SELECT app.lixeira_nome(k.conrelid) AS tab, a.attname AS col, k.conrelid
        FROM pg_constraint k JOIN pg_attribute a ON a.attrelid = k.conrelid AND a.attnum = k.conkey[1]
        WHERE k.contype = 'f' AND k.confrelid = p_tabela::regclass
    LOOP
        SELECT array_agg(a.attname ORDER BY x.ord) INTO v_pk
        FROM pg_index i CROSS JOIN LATERAL unnest(i.indkey::int2[]) WITH ORDINALITY x(attnum, ord)
        JOIN pg_attribute a ON a.attrelid = i.indrelid AND a.attnum = x.attnum
        WHERE i.indrelid = r.conrelid AND i.indisprimary;
        IF v_pk IS NULL THEN
            RAISE EXCEPTION 'A tabela % não tem chave primária: não dá para guardar o lugar das linhas.', r.tab;
        END IF;
        EXECUTE format('SELECT coalesce(jsonb_agg(jsonb_build_object(%s)), %L::jsonb) FROM %s WHERE %I = $1',
                       (SELECT string_agg(format('%L, %I', c, c), ', ') FROM unnest(v_pk) c), '[]', r.tab, r.col) INTO v_ls USING p_id;
        IF jsonb_array_length(v_ls) > 0 THEN
            v_linhas := v_linhas || jsonb_build_array(jsonb_build_object('tabela', r.tab, 'coluna', r.col, 'pks', v_ls));
            v_n := v_n + jsonb_array_length(v_ls);
            EXECUTE format('UPDATE %s SET %I = NULL WHERE %I = $1', r.tab, r.col, r.col) USING p_id;
        END IF;
    END LOOP;
    IF p_tabela = 'app.paginas_laudo' THEN
        SELECT coalesce(jsonb_agg(to_jsonb(n)), '[]'::jsonb) INTO v_nomes FROM app.nomes_no_laudo n WHERE n.pagina_id = p_id;
        DELETE FROM app.nomes_no_laudo WHERE pagina_id = p_id;
    END IF;
    EXECUTE format('DELETE FROM %s WHERE id = $1', p_tabela) USING p_id;
    INSERT INTO app.lixeira (tipo, tela, registro_id, rotulo, itens, dados, excluido_por)
    VALUES (CASE p_tabela WHEN 'app.paginas_laudo' THEN 'folha_laudo' ELSE 'folha_esterilizacao' END, 'Laudos', p_id, p_rotulo, 1 + v_n,
            jsonb_build_object('versao', 1, 'folha', jsonb_build_object('tabela', p_tabela, 'linha', v_row, 'linhas', v_linhas, 'nomes', v_nomes)), p_quem)
    RETURNING id INTO v_novo;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('excluido', p_tabela, p_id, jsonb_build_object('rotulo', p_rotulo, 'lixeira_id', v_novo), NULL, 'lixeira', p_quem);
    RETURN v_novo;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

CREATE FUNCTION app.lixeira_restaurar_folha(p_id bigint, p_quem bigint) RETURNS jsonb AS $$
DECLARE
    v_reg    app.lixeira;
    v_f      jsonb;
    v_tabela text;
    v_g      jsonb;
    v_pk     jsonb;
    v_onde   text;
    v_fora   bigint;
    v_row    jsonb;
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
    IF v_row ->> 'impresso_em' IS NOT NULL THEN
        EXECUTE format('UPDATE %s SET impresso_por = $2, impresso_em = $3 WHERE id = $1', v_tabela)
            USING (v_row ->> 'id')::bigint, (v_row ->> 'impresso_por')::bigint, (v_row ->> 'impresso_em')::timestamptz;
    END IF;
    DELETE FROM app.lixeira WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('recuperado', v_tabela, v_reg.registro_id, NULL, jsonb_build_object('rotulo', v_reg.rotulo), 'lixeira', p_quem);
    RETURN jsonb_build_object('rotulo', v_reg.rotulo, 'tela', v_reg.tela, 'sem_folha', '[]'::jsonb, 'laudos', '[]'::jsonb);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- 7. restaurar --------------------------------------------------------------------------------------------------------------------
-- p_capacidades: {"nome do laudo": linhas por folha}, que a API monta dos laudos que ela conhece. Devolve o que a API ainda
-- precisa acertar: as linhas que perderam a folha ("sem_folha") e o nome do que voltou.
CREATE FUNCTION app.lixeira_restaurar(p_id bigint, p_quem bigint, p_capacidades jsonb DEFAULT '{}'::jsonb) RETURNS jsonb AS $$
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

-- 8. limpeza: passou de 30 dias, some de vez ---------------------------------------------------------------------------------
CREATE FUNCTION app.lixeira_limpar() RETURNS integer AS $$
DECLARE v_n integer;
BEGIN
    DELETE FROM app.lixeira WHERE excluido_em < now() - interval '30 days';
    GET DIAGNOSTICS v_n = ROW_COUNT;
    RETURN v_n;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE ALL ON FUNCTION app.lixeira_nome(oid), app.lixeira_ocupacao(bigint), app.lixeira_excluir(text, bigint, bigint),
    app.lixeira_restaurar(bigint, bigint, jsonb), app.lixeira_limpar(), app.lixeira_previa(text, bigint, bigint),
    app.lixeira_apagar_folha(text, bigint, text, bigint), app.lixeira_restaurar_folha(bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.lixeira_nome(oid), app.lixeira_ocupacao(bigint), app.lixeira_excluir(text, bigint, bigint),
    app.lixeira_restaurar(bigint, bigint, jsonb), app.lixeira_limpar(), app.lixeira_previa(text, bigint, bigint),
    app.lixeira_apagar_folha(text, bigint, text, bigint) TO labflow_app_web;
GRANT USAGE ON SCHEMA app TO labflow_app_web;

COMMIT;
