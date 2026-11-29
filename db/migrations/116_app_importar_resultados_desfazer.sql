-- Desfaz a 116: bi.testes volta ao desenho da 038 (sem as colunas fonte, valor, observacao, importado_por, importado_em e sem os
-- resultados importados) e as tabelas dos resultados importados somem. ATENCAO: os resultados importados se perdem (e a foto deles
-- na Lixeira, se houver). Backup antes. Se o app já lê as colunas novas, tire isso do app antes.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 116_app_importar_resultados_desfazer.sql

BEGIN;

DELETE FROM app.lixeira WHERE tipo = 'importacoes_resultados';
DELETE FROM app.lixeira_tipos WHERE tipo = 'importacoes_resultados';
DROP VIEW IF EXISTS bi.testes;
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
       ue.nome AS espalhado_por
FROM t
LEFT JOIN testes pai ON pai.id = t.teste_pai_id
LEFT JOIN vw_compostas v ON v.id = COALESCE(t.composta_id, pai.composta_id)
LEFT JOIN recebimento_lotes rl ON rl.id = t.recebimento_lote_id
LEFT JOIN embarque_amostras ea ON ea.id = t.embarque_amostra_id
LEFT JOIN coletas co ON co.id = t.coleta_id
LEFT JOIN usuarios uf ON uf.id = t.feito_por
LEFT JOIN usuarios ur ON ur.id = t.resultado_por
LEFT JOIN usuarios ue ON ue.id = t.espalhado_por;

GRANT SELECT ON bi.testes TO labflow_leitura, labflow_app_web;

DROP TABLE IF EXISTS app.resultados_importados;
DROP TABLE IF EXISTS app.importacoes_resultados;

COMMIT;
