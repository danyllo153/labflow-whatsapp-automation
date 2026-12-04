-- Desfaz a 146: volta a view vw_pendencias_do_dia da 106 e apaga as marcas. As compostas ocultas voltam a aparecer em "Para fazer".
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 146_app_compostas_ocultas_desfazer.sql

-- Com compostas escondidas (marcas), o script PARA com erro e mostra quantas são. Para seguir mesmo assim, acrescente:
-- -v forcar=1. Forçado, ele antes copia as marcas para app.backup_146_compostas_ocultas (a tabela fica).

\if :{?forcar}
\else
\set forcar 0
\endif

BEGIN;

SELECT set_config('labflow.forcar', :'forcar', true);
DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM public.compostas_ocultas;
    IF n > 0 AND current_setting('labflow.forcar') <> '1' THEN
        RAISE EXCEPTION '% composta(s) escondida(s) por "Folha e análises": desfazer perderia essas marcas. Faça o backup e rode de novo com -v forcar=1.', n;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS app.backup_146_compostas_ocultas AS
    SELECT composta_id, tipo, lixeira_id, criado_em, now() AS copiado_em FROM public.compostas_ocultas WHERE false;
INSERT INTO app.backup_146_compostas_ocultas (composta_id, tipo, lixeira_id, criado_em)
    SELECT composta_id, tipo, lixeira_id, criado_em FROM public.compostas_ocultas;

CREATE OR REPLACE VIEW vw_pendencias_do_dia AS
WITH hoje AS (SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date AS d),
tt AS (
    SELECT t.id, t.tipo, t.status, t.teste_pai_id, COALESCE(t.composta_id, pai.composta_id) AS composta_id,
           COALESCE(rl.lote, ea.numero) AS lote_filho, co.tanque, co.origem AS coleta_origem, co.data_coleta,
           CASE WHEN t.status = 'No caldo' THEN t.espalhar_prevista
                WHEN t.status = 'Em confirmação' THEN t.confirmacao_prevista
                ELSE t.leitura_prevista END AS prevista
    FROM testes t
    LEFT JOIN testes pai ON pai.id = t.teste_pai_id
    LEFT JOIN recebimento_lotes rl ON rl.id = t.recebimento_lote_id
    LEFT JOIN embarque_amostras ea ON ea.id = t.embarque_amostra_id
    LEFT JOIN coletas co ON co.id = t.coleta_id
    WHERE t.tipo IN ('TAB', 'COLIFORMES') AND t.status <> 'Concluída'
),
itens AS (
    -- etapas de TAB e Coliformes que vencem hoje ou já venceram
    SELECT CASE tt.tipo WHEN 'TAB' THEN 'TAB' ELSE 'Coliformes' END AS grupo,
           CASE WHEN tt.teste_pai_id IS NOT NULL THEN 'Coliformes: confirmação lote a lote'
                WHEN tt.tipo = 'TAB' AND tt.status = 'No caldo' THEN 'TAB: espalhar e incubar'
                WHEN tt.tipo = 'TAB' AND tt.status = 'Em confirmação' THEN 'TAB: confirmação (PCA)'
                WHEN tt.tipo = 'TAB' THEN 'TAB: ler'
                WHEN tt.status = 'No caldo' THEN 'Coliformes: estriar (tirar do caldo)'
                ELSE 'Coliformes: ler' END AS etapa,
           CASE WHEN tt.coleta_origem IS NOT NULL
                THEN 'tanque ' || tt.tanque || ' coleta ' || to_char(tt.data_coleta, 'DD/MM')
                ELSE '#' || tt.composta_id || COALESCE('.' || tt.lote_filho, '') || ' ' || v.rotulo
                     || CASE WHEN tt.lote_filho IS NULL
                             THEN CASE WHEN v.origem = 'embarque' THEN ' amostras ' ELSE ' lotes ' END || lista_compacta(v.lotes)
                             ELSE '' END END AS alvo,
           tt.prevista, 'testes'::text AS tabela, tt.id AS ref_id
    FROM tt LEFT JOIN vw_compostas v ON v.id = tt.composta_id, hoje
    WHERE tt.prevista <= hoje.d
    UNION ALL
    -- composta esperando o Coliformes obrigatório (104)
    SELECT 'Compostas', 'Coliformes por fazer (obrigatório)',
           '#' || p.composta_id || ' ' || p.rotulo || CASE WHEN p.origem = 'embarque' THEN ' amostras ' ELSE ' lotes ' END
               || lista_compacta(p.lotes),
           (p.criada_em AT TIME ZONE 'America/Sao_Paulo')::date, 'compostas', p.composta_id
    FROM vw_coliformes_pendentes p WHERE p.obrigatorio
    UNION ALL
    -- composta do recebimento sem TAB (as criadas a partir de 26/10/2026; as antigas do piloto ficam de fora)
    SELECT 'Compostas', 'TAB por fazer', '#' || v.id || ' ' || v.rotulo || ' lotes ' || lista_compacta(v.lotes),
           (c.criada_em AT TIME ZONE 'America/Sao_Paulo')::date, 'compostas', v.id
    FROM vw_compostas v JOIN compostas c ON c.id = v.id
    WHERE v.origem = 'recebimento' AND c.criada_em >= timestamptz '2026-10-26 00:00 America/Sao_Paulo'
      AND NOT EXISTS (SELECT 1 FROM testes t WHERE t.tipo = 'TAB' AND t.composta_id = v.id)
    UNION ALL
    -- tanque com o frasco Normal analisado e o Stress por fazer (o Stress leva a data que o analista disser)
    SELECT 'Tanques', 'Tanque: Stress por fazer',
           CASE WHEN c.origem = 'navio' THEN n.nome || ' ' || n.viagem || ' ' ELSE '' END || 'tanque ' || c.tanque
               || ' coleta ' || to_char(c.data_coleta, 'DD/MM'),
           min(a.data_analise) + 1, 'coletas', c.id
    FROM coletas c
    JOIN analises a ON a.coleta_id = c.id AND a.frasco = 'Normal'
    LEFT JOIN navios n ON n.id = c.navio_id
    WHERE NOT EXISTS (SELECT 1 FROM analises s WHERE s.coleta_id = c.id AND s.frasco = 'Stress')
    GROUP BY c.id, c.origem, n.nome, n.viagem, c.tanque, c.data_coleta
)
SELECT i.grupo, i.etapa, i.alvo, i.prevista, i.prevista < (SELECT d FROM hoje) AS atrasado, i.tabela, i.ref_id
FROM itens i;

DROP TABLE IF EXISTS public.compostas_ocultas;

COMMIT;
