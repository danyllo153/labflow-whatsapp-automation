-- 118 - Importar direto as planilhas do laboratório (pedido do Danyllo, 30/11/2026)
--
-- O "Importar resultados" (116) passa a ler também as planilhas que o laboratório já usa (Análise de TAB, Coliformes e Controle de
-- Log NFC), sem passar pelo nosso modelo. Para isso:
--   * app.importacoes_resultados aceita o tipo 'NFC recebimento' (contagem total 48h e bolores/leveduras 120h);
--   * o alvo ("Composta" ou "Lote N") passa a caber até 80 caracteres: na planilha do laboratório a composta guarda o texto dos lotes
--     como veio ("Composta, lotes 1-3,5,6", "Composta, lotes Bomba 1");
--   * app.resultados_nfc_importados: uma linha por lote e amostra de NFC (load, fábrica como veio, lote, Fresh/Pasteurizado, C.T 48h e
--     B.L 120h com o sinal "<", "=" ou ">"). Ligada ao lote da importação com ON DELETE CASCADE (a Lixeira leva e devolve junto);
--     a chave natural é UNIQUE: importar o mesmo arquivo de novo não duplica;
--   * bi.recebimento_nfc (histórico, gráfico e tabela do NFC) passa a juntar essas linhas (UNION ALL, sempre "Lido", sem leitor e
--     sem data de leitura: a planilha não diz). Coluna nova NO FIM: fonte (App ou Importado).
-- Só ADD / CREATE OR REPLACE; pode rodar de novo. Não mexe nas migrations até a 117. Desfazer: 118_app_importar_planilhas_lab_desfazer.sql.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 118_app_importar_planilhas_lab.sql

BEGIN;

ALTER TABLE app.importacoes_resultados DROP CONSTRAINT IF EXISTS importacoes_resultados_teste_check;
ALTER TABLE app.importacoes_resultados
    ADD CONSTRAINT importacoes_resultados_teste_check CHECK (teste IN ('TAB', 'Coliformes', 'NFC recebimento'));

ALTER TABLE app.resultados_importados DROP CONSTRAINT IF EXISTS resultados_importados_alvo_check;
ALTER TABLE app.resultados_importados
    ADD CONSTRAINT resultados_importados_alvo_check CHECK (length(alvo) BETWEEN 1 AND 80);

CREATE TABLE IF NOT EXISTS app.resultados_nfc_importados (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    importacao_id bigint  NOT NULL REFERENCES app.importacoes_resultados (id) ON DELETE CASCADE,
    chave         text    NOT NULL UNIQUE CHECK (length(chave) <= 200),   -- NFC recebimento|load|lote|amostra|data da coleta
    linha         integer NOT NULL CHECK (linha >= 1),                    -- linha na aba "Geral"
    data_coleta   date    NOT NULL CHECK (data_coleta >= DATE '2000-01-01'),
    load          text    NOT NULL CHECK (length(load) BETWEEN 1 AND 60),
    fabrica       text    CHECK (fabrica IS NULL OR (fabrica = upper(fabrica) AND length(fabrica) <= 40)),  -- como veio (sigla ou nome)
    lote          integer NOT NULL CHECK (lote BETWEEN 1 AND 9999),
    amostra       text    NOT NULL CHECK (amostra IN ('Fresh', 'Pasteurizado')),
    ct_sinal      text    CHECK (ct_sinal IS NULL OR ct_sinal IN ('<', '=', '>')),
    ct            numeric CHECK (ct IS NULL OR ct >= 0),                  -- C.T 48h (contagem total)
    bl_sinal      text    CHECK (bl_sinal IS NULL OR bl_sinal IN ('<', '=', '>')),
    bl            numeric CHECK (bl IS NULL OR bl >= 0),                  -- B.L 120h (bolores e leveduras)
    CHECK (ct IS NOT NULL OR bl IS NOT NULL),
    CHECK ((ct IS NULL) = (ct_sinal IS NULL) AND (bl IS NULL) = (bl_sinal IS NULL))
);
CREATE INDEX IF NOT EXISTS resultados_nfc_importados_lote ON app.resultados_nfc_importados (importacao_id);
CREATE INDEX IF NOT EXISTS resultados_nfc_importados_data ON app.resultados_nfc_importados (data_coleta);

-- o app lê e grava (a API valida tudo); apagar é só pela Lixeira (funções SECURITY DEFINER)
GRANT SELECT, INSERT ON app.resultados_nfc_importados TO labflow_app_web;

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
