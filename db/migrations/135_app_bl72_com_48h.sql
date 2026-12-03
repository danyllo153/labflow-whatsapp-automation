-- 135 - B.L 72h lido junto com o C.T 48h (P33, pedido do Danyllo de 02/12/2026)
--
-- O laboratório lê o B.L 72h no mesmo dia do C.T 48h. Nas duas views que alimentam "O que falta ler" e as pendências do Início
-- (bi.contagens: recebimento e embarque de FCOJ; bi.recebimento_nfc: recebimento de NFC), o B.L 72h passa a ser "Vence hoje" a
-- partir de 1 dia antes da data prevista (os 48h) e só fica "Atrasado" depois da prevista (os 72h). O nome continua "B.L 72h" e a
-- coluna prevista continua sendo o prazo (+3 dias). Só muda a regra da coluna situacao: mesmas colunas, na mesma ordem
-- (CREATE OR REPLACE, nada some, sem mexer em dado).
--
-- P35 (mesma data): leitura PRÉVIA do drop em incubação. Antes dos 5 dias o lab já pode anotar "positivo" ou "negativo" do drop;
-- fica guardado em app.leituras_drop_previa e NÃO fecha o drop (a leitura final, 5 dias depois, segue igual em app.leituras_drop).
-- Uma prévia por drop, que pode ser trocada. ON DELETE CASCADE: a Lixeira leva a prévia junto com o drop.
-- Desfazer: 135_app_bl72_com_48h_desfazer.sql.

BEGIN;

CREATE TABLE IF NOT EXISTS app.leituras_drop_previa (
    drop_id   bigint PRIMARY KEY REFERENCES drops (id) ON DELETE CASCADE,
    resultado text NOT NULL CHECK (resultado IN ('Negativo', 'Positivo')),
    lido_por  bigint NOT NULL REFERENCES usuarios (id),
    lido_em   timestamptz NOT NULL DEFAULT clock_timestamp()
);
ALTER TABLE app.leituras_drop_previa ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web_ler ON app.leituras_drop_previa;
CREATE POLICY app_web_ler ON app.leituras_drop_previa FOR SELECT TO labflow_app_web USING (drop_id IS NOT NULL);
DROP POLICY IF EXISTS app_web_incluir ON app.leituras_drop_previa;
CREATE POLICY app_web_incluir ON app.leituras_drop_previa FOR INSERT TO labflow_app_web WITH CHECK (lido_por IS NOT NULL);
DROP POLICY IF EXISTS app_web_editar ON app.leituras_drop_previa;
CREATE POLICY app_web_editar ON app.leituras_drop_previa FOR UPDATE TO labflow_app_web
    USING (drop_id IS NOT NULL) WITH CHECK (lido_por IS NOT NULL);
GRANT SELECT, INSERT ON app.leituras_drop_previa TO labflow_app_web;
GRANT UPDATE (resultado, lido_por, lido_em) ON app.leituras_drop_previa TO labflow_app_web;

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
            WHEN vp.prevista = CURRENT_DATE OR (vp.analise = 'BL72' AND vp.prevista - 1 <= CURRENT_DATE) THEN 'Vence hoje'
            ELSE 'No prazo' END AS situacao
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
            WHEN vn.prevista = CURRENT_DATE OR (vn.analise = 'BL72' AND vn.prevista - 1 <= CURRENT_DATE) THEN 'Vence hoje'
            ELSE 'No prazo' END AS situacao,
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
