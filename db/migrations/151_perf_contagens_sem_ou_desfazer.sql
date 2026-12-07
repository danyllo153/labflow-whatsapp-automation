-- Desfaz a 151: bi.contagens volta à definição da 135 (join com OR). Só a view; nenhum dado muda.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 151_perf_contagens_sem_ou_desfazer.sql

BEGIN;
SET LOCAL lock_timeout = '5s';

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

GRANT SELECT ON bi.contagens TO labflow_app_web, labflow_leitura;

COMMIT;
