-- 116 — Importar resultados antigos de TAB e Coliformes por planilha (pedido do Danyllo, 29/11/2026)
--
-- O laboratório tem anos de resultados de TAB e Coliformes em papel e Excel. Para o histórico, a lista de Resultados e os
-- gráficos ("TAB positivos no ano" e o de Coliformes, com filtro de fábrica) mostrarem esses dados, a pessoa baixa o modelo no
-- app, preenche e importa (prévia antes de gravar).
--
-- Desenho (decisão: tabelas PRÓPRIAS, não linhas falsas em loads / compostas / testes):
--   * app.importacoes_resultados: um lote por importação (quem importou, quando, arquivo, quantas linhas).
--   * app.resultados_importados: uma linha por resultado do histórico, ligada ao lote com ON DELETE CASCADE. A chave natural
--     (teste + origem + load/tanque + navio e fase + composta ou lote + data da coleta) é UNIQUE: importar o mesmo arquivo duas
--     vezes não duplica.
--   * bi.testes passa a juntar essas linhas (UNION ALL, todas "Concluído"): lista, gráficos, painéis e Excel já leem dela.
--     Colunas novas NO FIM (fonte App/Importado, valor, observacao, importado_por, importado_em): o Power BI não perde nada.
--     O teste_id das importadas é NEGATIVO (-id): nunca colide com public.testes.
--   * Desfazer um lote inteiro: Lixeira (tipo 'importacoes_resultados'; o fecho leva as linhas junto, a restauração devolve).
--
-- Só ADD/CREATE: nada existente é apagado (a view ganha colunas no fim). Desfazer: 116_app_importar_resultados_desfazer.sql.

BEGIN;

CREATE TABLE app.importacoes_resultados (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    teste         text        NOT NULL CHECK (teste IN ('TAB', 'Coliformes')),
    arquivo       text        CHECK (arquivo IS NULL OR length(arquivo) <= 120),
    linhas        integer     NOT NULL DEFAULT 0 CHECK (linhas >= 0),
    importado_por bigint      NOT NULL REFERENCES usuarios (id),
    importado_em  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX importacoes_resultados_por_data ON app.importacoes_resultados (importado_em DESC);

CREATE TABLE app.resultados_importados (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    importacao_id  bigint  NOT NULL REFERENCES app.importacoes_resultados (id) ON DELETE CASCADE,
    teste          text    NOT NULL CHECK (teste IN ('TAB', 'Coliformes')),
    chave          text    NOT NULL CHECK (length(chave) <= 400),   -- chave natural normalizada (maiúsculas, sem espaço dobrado)
    linha          integer NOT NULL CHECK (linha >= 2),             -- número da linha na planilha
    data_coleta    date    NOT NULL CHECK (data_coleta >= DATE '2000-01-01'),
    data_resultado date    CHECK (data_resultado IS NULL OR data_resultado >= data_coleta),
    origem         text    NOT NULL CHECK (origem IN ('Recebimento', 'Embarque', 'Tank farm')),
    referencia     text    NOT NULL CHECK (length(referencia) BETWEEN 1 AND 60),   -- load, ou "Tanque N"
    navio_fase     text    CHECK (navio_fase IS NULL OR length(navio_fase) <= 80),
    fabrica        text    CHECK (fabrica IS NULL OR fabrica = upper(fabrica)),
    lote           integer CHECK (lote IS NULL OR lote > 0),
    alvo           text    NOT NULL CHECK (length(alvo) BETWEEN 1 AND 40),         -- "Composta" ou "Lote 3"
    resultado      text    NOT NULL CHECK (resultado IN ('Positivo', 'Negativo')),
    valor          text    CHECK (valor IS NULL OR length(valor) <= 60),
    feito_por      text    CHECK (feito_por IS NULL OR length(feito_por) <= 80),
    observacao     text    CHECK (observacao IS NULL OR length(observacao) <= 300),
    UNIQUE (teste, chave)
);
CREATE INDEX resultados_importados_lote ON app.resultados_importados (importacao_id);
CREATE INDEX resultados_importados_data ON app.resultados_importados (teste, data_coleta);

-- o app lê e grava (a API valida tudo); apagar é só pela Lixeira (funções SECURITY DEFINER)
GRANT SELECT, INSERT ON app.importacoes_resultados, app.resultados_importados TO labflow_app_web;
GRANT UPDATE (linhas) ON app.importacoes_resultados TO labflow_app_web;

-- Lixeira: o lote importado é um tipo que se pode excluir (as linhas vão junto pela chave com CASCADE)
INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo) VALUES
 ('importacoes_resultados', 'app.importacoes_resultados', 'Resultados de TAB e Coliformes',
  $r$'Importação de ' || t.teste || ' · ' || t.linhas || ' resultado(s) · ' || to_char(t.importado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI')$r$);

CREATE OR REPLACE VIEW bi.testes AS
WITH t AS (
  SELECT t.*,
         COALESCE(CASE WHEN t.status = 'No caldo' THEN t.espalhar_prevista
                       WHEN t.status = 'Em confirmação' THEN COALESCE(f.proxima, t.confirmacao_prevista)
                       ELSE t.leitura_prevista END, t.data_feito) AS proxima_etapa
  FROM testes t
  -- composta aberta: a próxima data é a do lote mais adiantado que ainda não terminou
  LEFT JOIN LATERAL (
    SELECT min(CASE WHEN fi.status = 'No caldo' THEN fi.espalhar_prevista ELSE fi.leitura_prevista END) AS proxima
    FROM testes fi
    WHERE fi.teste_pai_id = t.id AND fi.status <> 'Concluída'
  ) f ON t.status = 'Em confirmação'
)
SELECT t.id AS teste_id,
       CASE t.tipo WHEN 'COLIFORMES' THEN 'Coliformes' WHEN 'HOWARD' THEN 'Howard' ELSE 'TAB' END AS teste,
       CASE WHEN t.coleta_id IS NOT NULL THEN 'Tank farm'
            WHEN v.origem = 'embarque' THEN 'Embarque' ELSE 'Recebimento' END AS origem,
       CASE WHEN t.coleta_id IS NOT NULL THEN 'Tanque ' || co.tanque
            WHEN t.recebimento_lote_id IS NOT NULL THEN 'Composta #' || v.id || ', lote ' || rl.lote
            WHEN t.embarque_amostra_id IS NOT NULL THEN 'Composta #' || v.id || ', amostra A' || ea.numero
            ELSE 'Composta #' || v.id END AS alvo,
       v.id AS composta,
       v.load,
       v.item,
       v.fabrica,
       v.rotulo AS embarque,
       CASE WHEN t.recebimento_lote_id IS NOT NULL THEN rl.lote::text
            WHEN t.embarque_amostra_id IS NOT NULL THEN 'A' || ea.numero
            ELSE array_to_string(v.lotes, ',') END AS lotes,
       co.tanque,
       co.data_coleta,
       (t.teste_pai_id IS NOT NULL) AS confirmacao_por_lote,
       CASE WHEN t.tipo = 'COLIFORMES' AND t.status = 'Em confirmação' AND t.teste_pai_id IS NULL THEN 'Positivo, em confirmação'
            ELSE CASE t.status WHEN 'Incubada' THEN 'Incubado' WHEN 'Estriada' THEN 'Estriado'
                               WHEN 'Concluída' THEN 'Concluído' ELSE t.status END END AS status,
       t.resultado,
       t.percentual AS howard_percentual,
       (t.resultado = 'Positivo') AS positivo,
       t.data_feito,
       t.proxima_etapa,
       uf.nome AS feito_por,
       ur.nome AS resultado_por,
       (t.resultado_em AT TIME ZONE 'America/Sao_Paulo')::date AS data_resultado,
       CASE WHEN t.status = 'Concluída' THEN 'Concluído' WHEN t.proxima_etapa < CURRENT_DATE THEN 'Atrasado'
            WHEN t.proxima_etapa = CURRENT_DATE THEN 'Vence hoje' ELSE 'No prazo' END AS situacao,
       t.espalhar_prevista,
       t.leitura_prevista,
       CASE WHEN t.status = 'Em confirmação' THEN t.confirmacao_prevista END AS confirmacao_prevista,
       -- nova (015): código do bot (#12 para a composta, #12.3 para o lote 3 da composta aberta)
       CASE WHEN t.coleta_id IS NOT NULL THEN NULL
            WHEN t.recebimento_lote_id IS NOT NULL THEN '#' || v.id || '.' || rl.lote
            WHEN t.embarque_amostra_id IS NOT NULL THEN '#' || v.id || '.' || ea.numero
            ELSE '#' || v.id END AS codigo,
       -- novas (015): navio abreviado só no embarque ("NAVIO TESTE 1 L2 F3"; vazio fora dele) e o load
       -- (no TAB do tank farm, o tanque), para as tabelas de TAB e Coliformes
       CASE WHEN v.origem = 'embarque'
            THEN regexp_replace(v.rotulo, ' linha (\d+) fase (\d+)$', ' L\1 F\2') END AS navio_fase,
       CASE WHEN t.coleta_id IS NOT NULL THEN 'Tanque ' || co.tanque ELSE v.load::text END AS load_ou_tanque,
       -- novas (038, pedido PB10 do app): quando o TAB foi espalhado / o Coliformes estriado (o plaqueamento) e por quem
       (t.espalhado_em AT TIME ZONE 'America/Sao_Paulo') AS espalhado_em,
       ue.nome AS espalhado_por,
       -- novas (116): de onde vem o registro (App = feito no app; Importado = planilha de resultados antigos)
       'App'::text AS fonte,
       NULL::text AS valor,
       NULL::text AS observacao,
       NULL::text AS importado_por,
       NULL::timestamp AS importado_em
FROM t
LEFT JOIN testes pai ON pai.id = t.teste_pai_id
LEFT JOIN vw_compostas v ON v.id = COALESCE(t.composta_id, pai.composta_id)
LEFT JOIN recebimento_lotes rl ON rl.id = t.recebimento_lote_id
LEFT JOIN embarque_amostras ea ON ea.id = t.embarque_amostra_id
LEFT JOIN coletas co ON co.id = t.coleta_id
LEFT JOIN usuarios uf ON uf.id = t.feito_por
LEFT JOIN usuarios ur ON ur.id = t.resultado_por
LEFT JOIN usuarios ue ON ue.id = t.espalhado_por
UNION ALL
-- resultados antigos importados por planilha (app.resultados_importados): sempre concluídos, sem etapa pendente
SELECT -ri.id AS teste_id,
       ri.teste,
       ri.origem,
       ri.alvo,
       NULL::bigint AS composta,
       CASE WHEN ri.origem = 'Tank farm' THEN NULL ELSE ri.referencia END AS load,
       NULL::text AS item,
       ri.fabrica,
       NULL::text AS embarque,
       ri.lote::text AS lotes,
       CASE WHEN ri.origem = 'Tank farm' THEN regexp_replace(ri.referencia, '^Tanque ', '', 'i') END AS tanque,
       ri.data_coleta,
       false AS confirmacao_por_lote,
       'Concluído'::text AS status,
       ri.resultado,
       NULL::numeric(5,2) AS howard_percentual,
       (ri.resultado = 'Positivo') AS positivo,
       ri.data_coleta AS data_feito,
       ri.data_coleta AS proxima_etapa,
       ri.feito_por,
       NULL::text AS resultado_por,
       ri.data_resultado,
       'Concluído'::text AS situacao,
       NULL::date AS espalhar_prevista,
       NULL::date AS leitura_prevista,
       NULL::date AS confirmacao_prevista,
       NULL::text AS codigo,
       ri.navio_fase,
       ri.referencia AS load_ou_tanque,
       NULL::timestamp AS espalhado_em,
       NULL::text AS espalhado_por,
       'Importado'::text AS fonte,
       ri.valor,
       ri.observacao,
       ui.nome AS importado_por,
       (im.importado_em AT TIME ZONE 'America/Sao_Paulo') AS importado_em
FROM app.resultados_importados ri
JOIN app.importacoes_resultados im ON im.id = ri.importacao_id
LEFT JOIN usuarios ui ON ui.id = im.importado_por;

COMMIT;
