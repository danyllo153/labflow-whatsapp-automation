-- Desfaz a 135: bi.contagens e bi.recebimento_nfc voltam à regra antiga (o B.L 72h só "Vence hoje" aos 72h). Some a tabela app.leituras_drop_previa (as leituras prévias dos drops se perdem; as finais ficam).
-- Se o app já conta o B.L 72h a partir dos 48h, volte o app antes.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 135_app_bl72_com_48h_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.leituras_drop_previa;

CREATE OR REPLACE VIEW bi.contagens AS
SELECT CASE vp.origem WHEN 'recebimento' THEN 'Recebimento' ELSE 'Embarque' END AS origem,
       l.numero AS load,
       it.codigo AS item,
       fb.nome AS fabrica,
       trim(nv.nome || ' ' || nv.viagem) AS navio,
       e.linha,
       e.fase,
       CASE WHEN vp.origem = 'embarque' THEN 'A' || vp.numero ELSE vp.numero::text END AS lote_amostra,
       vp.numero,
       CASE vp.analise WHEN 'CT' THEN 'C.T 48h' WHEN 'BL72' THEN 'B.L 72h' ELSE 'B.L 120h' END AS analise,
       vp.prevista,
       (c.id IS NOT NULL) AS lido,
       c.resultado,
       c.sinal,
       c.valor,
       COALESCE(c.alarme, false) AS alarme,
       u.nome AS lido_por,
       (c.lido_em AT TIME ZONE 'America/Sao_Paulo')::date AS data_leitura,
       CASE WHEN c.id IS NOT NULL THEN 'Lido' WHEN vp.prevista < CURRENT_DATE THEN 'Atrasado'
            WHEN vp.prevista = CURRENT_DATE THEN 'Vence hoje' ELSE 'No prazo' END AS situacao
FROM vw_contagens_previstas vp
JOIN loads l ON l.id = vp.load_id
LEFT JOIN itens it ON it.id = l.item_id
LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
LEFT JOIN embarque_amostras ea ON ea.id = vp.embarque_amostra_id
LEFT JOIN embarques e ON e.id = ea.embarque_id
LEFT JOIN navios nv ON nv.id = e.navio_id
LEFT JOIN vw_contagens c ON c.analise = vp.analise
     AND (c.recebimento_lote_id = vp.recebimento_lote_id OR c.embarque_amostra_id = vp.embarque_amostra_id)
LEFT JOIN usuarios u ON u.id = c.lido_por;

CREATE OR REPLACE VIEW bi.recebimento_nfc AS
SELECT l.numero AS load,
       it.codigo AS item,
       fb.nome AS fabrica,
       vn.lote,
       CASE vn.amostra WHEN 'past' THEN 'Pasteurizado' ELSE 'Fresh' END AS amostra,
       vn.diluicao,
       '10^' || vn.diluicao AS diluicao_texto,
       r.data_recebimento,
       CASE vn.analise WHEN 'CT' THEN 'C.T 48h' WHEN 'BL72' THEN 'B.L 72h' ELSE 'B.L 120h' END AS analise,
       vn.prevista,
       (c.id IS NOT NULL) AS lido,
       c.valor_lido,
       c.valor AS valor_final,
       c.sinal,
       c.resultado,
       u.nome AS lido_por,
       (c.lido_em AT TIME ZONE 'America/Sao_Paulo')::date AS data_leitura,
       CASE WHEN c.id IS NOT NULL THEN 'Lido' WHEN vn.prevista < CURRENT_DATE THEN 'Atrasado'
            WHEN vn.prevista = CURRENT_DATE THEN 'Vence hoje' ELSE 'No prazo' END AS situacao,
       -- nova (118): de onde vem o registro (App = feito no app; Importado = planilha do laboratório)
       'App'::text AS fonte
FROM vw_contagens_nfc_previstas vn
JOIN recebimento_nfc r ON r.id = vn.recebimento_nfc_id
JOIN loads l ON l.id = vn.load_id
LEFT JOIN itens it ON it.id = l.item_id
LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
LEFT JOIN vw_contagens_nfc c ON c.analise = vn.analise AND c.recebimento_nfc_id = vn.recebimento_nfc_id
LEFT JOIN usuarios u ON u.id = c.lido_por
UNION ALL
-- resultados antigos importados da planilha do laboratório: uma linha por análise com número (C.T 48h e B.L 120h), sempre lidas
SELECT n.load,
       NULL::text AS item,
       n.fabrica,
       n.lote,
       n.amostra,
       NULL::smallint AS diluicao,
       NULL::text AS diluicao_texto,
       n.data_coleta AS data_recebimento,
       a.analise,
       n.data_coleta + a.dias AS prevista,
       true AS lido,
       a.valor AS valor_lido,
       a.valor AS valor_final,
       a.sinal,
       CASE WHEN a.sinal = '=' THEN trim_scale(a.valor)::text ELSE a.sinal || trim_scale(a.valor)::text END AS resultado,
       NULL::text AS lido_por,
       NULL::date AS data_leitura,
       'Lido'::text AS situacao,
       'Importado'::text AS fonte
FROM app.resultados_nfc_importados n
CROSS JOIN LATERAL (VALUES ('C.T 48h', 2, n.ct_sinal, n.ct), ('B.L 120h', 5, n.bl_sinal, n.bl)) AS a(analise, dias, sinal, valor)
WHERE a.valor IS NOT NULL;

COMMIT;
