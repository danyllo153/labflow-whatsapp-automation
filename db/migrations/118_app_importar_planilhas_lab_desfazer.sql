-- Desfaz a 118: bi.recebimento_nfc volta ao desenho da 027 (sem a coluna fonte e sem os resultados importados), a tabela do NFC
-- importado some e as constraints voltam ao da 116. ATENCAO: somem as importações de NFC recebimento e as importações de TAB e
-- Coliformes com alvo maior que 40 caracteres (as da planilha do laboratório), e as entradas da Lixeira dessas importações (as de TAB/Coliformes curtas ficam). Backup antes. Se o app
-- já lê a coluna fonte ou importa NFC, tire isso do app antes.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 118_app_importar_planilhas_lab_desfazer.sql

BEGIN;

-- Só as entradas da Lixeira que passariam a ser impossíveis de restaurar sem a 118 (importação de NFC recebimento ou com alvo > 40
-- caracteres); as importações de TAB e Coliformes do desenho antigo (da 116) continuam na Lixeira e restauráveis.
DELETE FROM app.lixeira l
 WHERE l.tipo = 'importacoes_resultados'
   AND EXISTS (
       SELECT 1
         FROM jsonb_array_elements(l.dados -> 'tabelas') t, jsonb_array_elements(t -> 'linhas') r
        WHERE (t ->> 'tabela' LIKE '%importacoes_resultados' AND r ->> 'teste' = 'NFC recebimento')
           OR (t ->> 'tabela' LIKE '%resultados_importados' AND length(r ->> 'alvo') > 40));

DROP VIEW IF EXISTS bi.recebimento_nfc;
CREATE VIEW bi.recebimento_nfc AS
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
            WHEN vn.prevista = CURRENT_DATE THEN 'Vence hoje' ELSE 'No prazo' END AS situacao
FROM vw_contagens_nfc_previstas vn
JOIN recebimento_nfc r ON r.id = vn.recebimento_nfc_id
JOIN loads l ON l.id = vn.load_id
LEFT JOIN itens it ON it.id = l.item_id
LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
LEFT JOIN vw_contagens_nfc c ON c.analise = vn.analise AND c.recebimento_nfc_id = vn.recebimento_nfc_id
LEFT JOIN usuarios u ON u.id = c.lido_por;
GRANT SELECT ON bi.recebimento_nfc TO labflow_leitura, labflow_app_web;

DROP TABLE IF EXISTS app.resultados_nfc_importados;
DELETE FROM app.importacoes_resultados WHERE teste = 'NFC recebimento';
DELETE FROM app.importacoes_resultados
 WHERE id IN (SELECT importacao_id FROM app.resultados_importados WHERE length(alvo) > 40);

ALTER TABLE app.importacoes_resultados DROP CONSTRAINT IF EXISTS importacoes_resultados_teste_check;
ALTER TABLE app.importacoes_resultados
    ADD CONSTRAINT importacoes_resultados_teste_check CHECK (teste IN ('TAB', 'Coliformes'));
ALTER TABLE app.resultados_importados DROP CONSTRAINT IF EXISTS resultados_importados_alvo_check;
ALTER TABLE app.resultados_importados
    ADD CONSTRAINT resultados_importados_alvo_check CHECK (length(alvo) BETWEEN 1 AND 40);

COMMIT;
