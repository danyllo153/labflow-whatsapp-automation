-- 156 — pré-leitura de B.L e de Psicrotróficos marcada só com "OK" (sem número) aparece como OK nas páginas
--
-- A pré-leitura não pede mais o resultado: o analista marca OK (concluir_leitura, já existente) e a leitura passa a "lida",
-- com a hora em lida_em (gatilho da 030): conta em "Digitados hoje" e tira o "Atrasado". Antes, a pré lida sem placas aparecia
-- como "Sem placas". Agora a view mostra "OK" em contagem e "Ok" em resultado. Pré com placas digitadas não muda.
-- A leitura final de B.L e Psicrotróficos continua pedindo o resultado (regra na API); C.T não muda.
-- "Não OK" (sem número) também vale como pré lida: coluna analises.pre_nao_ok (padrão false), gravada pela concluir_leitura
-- (item com "nao_ok": true, só na pré) e mostrada na view como "Não OK" (contagem) e "Não ok" (resultado).
-- A view bi.leituras_nfc é recriada (mesmas colunas, mesma ordem). Desfazer: 156_pre_leitura_ok_desfazer.sql.

BEGIN;
SET LOCAL lock_timeout = '5s';

ALTER TABLE analises ADD COLUMN IF NOT EXISTS pre_nao_ok boolean NOT NULL DEFAULT false;

CREATE OR REPLACE FUNCTION concluir_leitura(p_quem bigint, p_itens jsonb) RETURNS jsonb AS $$
DECLARE
    v_n int;
    v_total int;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF p_itens IS NULL OR jsonb_typeof(p_itens) <> 'array' THEN
        RAISE EXCEPTION 'Diga as leituras.';
    END IF;
    IF EXISTS (SELECT 1 FROM jsonb_array_elements(p_itens) e WHERE COALESCE(e ->> 'etapa', '') NOT IN ('pre', 'final')) THEN
        RAISE EXCEPTION 'Etapa inválida: pre ou final.';
    END IF;
    v_total := jsonb_array_length(p_itens);
    WITH x AS (SELECT (e ->> 'analise_id')::bigint AS id, e ->> 'etapa' AS etapa, COALESCE((e ->> 'nao_ok')::boolean, false) AS nao_ok FROM jsonb_array_elements(p_itens) e),
    u AS (
        UPDATE analises a
        SET status = CASE WHEN x.etapa = 'pre' THEN 'Aguardando Leitura Final' ELSE 'Concluído' END,
            pre_leitura_por = CASE WHEN x.etapa = 'pre' THEN p_quem ELSE a.pre_leitura_por END,
            pre_nao_ok = CASE WHEN x.etapa = 'pre' THEN x.nao_ok ELSE a.pre_nao_ok END,
            leitura_final_por = CASE WHEN x.etapa = 'final' THEN p_quem ELSE a.leitura_final_por END
        FROM x
        WHERE a.id = x.id
          AND ((x.etapa = 'pre' AND a.status = 'Aguardando Pré-Leitura') OR (x.etapa = 'final' AND a.status = 'Aguardando Leitura Final'))
        RETURNING a.id
    )
    SELECT count(*) INTO v_n FROM u;
    RETURN jsonb_build_object('ok', true, 'concluidas', v_n, 'ignoradas', v_total - v_n,
        'texto', v_n || ' leitura' || CASE WHEN v_n = 1 THEN '' ELSE 's' END || ' marcada' || CASE WHEN v_n = 1 THEN '' ELSE 's' END || ' como feita'
              || CASE WHEN v_n = 1 THEN '' ELSE 's' END || '.'
              || CASE WHEN v_total > v_n THEN ' ' || (v_total - v_n) || ' já estava' || CASE WHEN v_total - v_n = 1 THEN '' ELSE 'm' END || ' feita' || CASE WHEN v_total - v_n = 1 THEN '' ELSE 's' END || ' (ou fora de ordem) e ficou como estava.' ELSE '' END);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE VIEW bi.leituras_nfc AS
WITH l AS (
  SELECT a.id, a.coleta_id, a.frasco, a.sub_analise, a.metodo, a.data_analise, a.pre_leitura_prevista, a.leitura_final_prevista,
         a.status, a.registrado_por, a.pre_leitura_por, a.leitura_final_por, a.registrado_em, a.repeticao_de,
         'Pré-leitura'::text AS etapa, a.pre_leitura_prevista AS prevista,
         a.status <> 'Aguardando Pré-Leitura'::text AS lida, a.pre_leitura_por AS lida_por_id,
         CASE a.sub_analise WHEN 'BL'::text THEN 'B.L 72h'::text ELSE 'Psicrotróficos 120h'::text END AS linha_relatorio,
         'pre'::text AS etapa_placas, a.pre_leitura_em AS lida_em, a.pre_nao_ok AS nao_ok_marcado
  FROM analises a
  WHERE a.pre_leitura_prevista IS NOT NULL
  UNION ALL
  SELECT a.id, a.coleta_id, a.frasco, a.sub_analise, a.metodo, a.data_analise, a.pre_leitura_prevista, a.leitura_final_prevista,
         a.status, a.registrado_por, a.pre_leitura_por, a.leitura_final_por, a.registrado_em, a.repeticao_de,
         'Leitura final'::text, a.leitura_final_prevista, a.status = 'Concluído'::text, a.leitura_final_por,
         CASE a.sub_analise WHEN 'CT'::text THEN 'C.T 48h'::text WHEN 'BL'::text THEN 'B.L 120h'::text ELSE 'Psicrotróficos 240h'::text END,
         'final'::text, a.leitura_final_em, false
  FROM analises a
)
SELECT l.id AS analise_id,
       l.coleta_id,
       CASE c.origem WHEN 'terra'::text THEN 'Terra'::text ELSE 'Navio'::text END AS origem,
       c.tanque,
       TRIM(BOTH FROM (n.nome || ' '::text) || n.viagem) AS navio,
       c.data_coleta,
       l.frasco,
       CASE l.sub_analise WHEN 'CT'::text THEN 'C.T'::text WHEN 'BL'::text THEN 'B.L'::text ELSE 'Psicrotróficos'::text END AS analise,
       l.metodo,
       l.etapa,
       l.linha_relatorio,
       l.data_analise,
       l.prevista,
       l.lida,
       u.nome AS lida_por,
       CASE WHEN l.lida THEN 'Lido'::text
            WHEN l.prevista < CURRENT_DATE THEN 'Atrasado'::text
            WHEN l.prevista = CURRENT_DATE THEN 'Vence hoje'::text
            ELSE 'No prazo'::text END AS situacao,
       pl.placa_1,
       pl.placa_2,
       pl.placa_3,
       CASE WHEN s.contagem IS NULL AND l.lida AND l.etapa_placas = 'pre' AND COALESCE(s.placas_lidas, 0) = 0
            THEN CASE WHEN l.nao_ok_marcado THEN 'Não OK'::text ELSE 'OK'::text END
            ELSE s.contagem END AS contagem,
       s.maior,
       CASE WHEN s.situacao = ANY (ARRAY['Ok'::text, 'Não ok'::text, 'Sem limite'::text]) THEN s.situacao
            WHEN l.lida AND l.etapa_placas = 'pre' AND COALESCE(s.placas_lidas, 0) = 0
                 THEN CASE WHEN l.nao_ok_marcado THEN 'Não ok'::text ELSE 'Ok'::text END  -- pré só com OK / Não OK
            WHEN l.lida AND COALESCE(s.placas_lidas, 0) = 0 THEN 'Sem placas'::text
            ELSE 'Pendente'::text END AS resultado,
       l.repeticao_de IS NOT NULL AS repeticao,
       CASE WHEN dt.id IS NULL THEN NULL::text
            WHEN dt.status = 'Em repetição'::text THEN 'Em repetição'::text
            WHEN dt.resultado = 'Ok'::text THEN 'Repetição ok'::text
            ELSE 'Repetição não ok'::text END AS desvio,
       l.lida_em
FROM l
JOIN coletas c ON c.id = l.coleta_id
LEFT JOIN navios n ON n.id = c.navio_id
LEFT JOIN usuarios u ON u.id = l.lida_por_id
LEFT JOIN vw_situacao_nfc s ON s.analise_id = l.id AND s.etapa = l.etapa_placas
LEFT JOIN desvios_tanque dt ON dt.analise_id = l.id AND dt.etapa = l.etapa_placas
LEFT JOIN LATERAL (
  SELECT max(CASE WHEN p.placa = 1 THEN CASE p.sinal WHEN '<'::text THEN 0::numeric ELSE p.valor END ELSE NULL::numeric END) AS placa_1,
         max(CASE WHEN p.placa = 2 THEN CASE p.sinal WHEN '<'::text THEN 0::numeric ELSE p.valor END ELSE NULL::numeric END) AS placa_2,
         max(CASE WHEN p.placa = 3 THEN CASE p.sinal WHEN '<'::text THEN 0::numeric ELSE p.valor END ELSE NULL::numeric END) AS placa_3
  FROM leituras_placas p
  WHERE p.analise_id = l.id AND p.etapa = l.etapa_placas
) pl ON true;

COMMIT;
