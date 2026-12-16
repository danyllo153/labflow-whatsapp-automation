-- Desfaz a 160: tira as funções, o gatilho e a tabela das repetições (as REPETIÇÕES JÁ CRIADAS e seus resultados são apagadas:
-- faça backup antes se houver) e volta app.laudo_fcoj_finalizado para a versão da 158. Lote e amostra não mudam.
BEGIN;
SET LOCAL lock_timeout = '5s';

DROP FUNCTION IF EXISTS lancar_repeticao_fcoj(bigint, bigint, text, text, numeric, boolean);
DROP FUNCTION IF EXISTS app.repeticao_fcoj_editar(bigint, bigint, jsonb, text);
DROP FUNCTION IF EXISTS app.repeticao_fcoj_mudar_data(bigint, bigint, date);
DROP FUNCTION IF EXISTS app.repeticao_fcoj_travar(bigint, boolean);
-- Lixeira: o tipo e as repetições que estavam nela (a foto de um lote excluído que levou repetição junto deixa de restaurar essa
-- parte: restaure antes de desfazer, se importar)
DELETE FROM app.lixeira_laudo_linhas WHERE tabela = 'app.repeticoes_fcoj';
DELETE FROM app.lixeira WHERE tipo = 'repeticoes_fcoj';
DELETE FROM app.lixeira_tipos WHERE tipo = 'repeticoes_fcoj';
DROP FUNCTION IF EXISTS criar_repeticao_embarque(bigint, text, int, int, int[], date, boolean);
DROP FUNCTION IF EXISTS criar_repeticao_recebimento(bigint, text, text, int[], date, boolean);

-- a 158 sem a folha das repetições (antes de derrubar a tabela, que a função nova lê)
CREATE OR REPLACE FUNCTION app.laudo_fcoj_finalizado(p_load bigint, p_lote bigint) RETURNS text AS $$
DECLARE
    v_pag   record;
    v_nomes text[] := '{}';
BEGIN
    FOR v_pag IN
        SELECT p.id, p.laudo, p.impresso_em FROM app.paginas_laudo p
        WHERE p.excluida_em IS NULL AND p.id IN (
            SELECT x.pagina_id FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id
            WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote)
            UNION
            SELECT ll.pagina_id FROM app.laudo_linhas ll
            WHERE (ll.laudo IN ('tab', 'howard', 'coliformes') AND ll.ref ~ '^[0-9]{1,15}$' AND ll.ref::bigint IN (
                       SELECT t.id FROM testes t LEFT JOIN testes pai ON pai.id = t.teste_pai_id
                       WHERE coalesce(t.composta_id, pai.composta_id) IN (
                                 SELECT c.id FROM compostas c WHERE c.load_id = p_load
                                   AND (p_lote IS NULL OR EXISTS (SELECT 1 FROM composta_lotes cl WHERE cl.composta_id = c.id AND cl.recebimento_lote_id = p_lote)))
                          OR t.recebimento_lote_id IN (SELECT r.id FROM recebimento_lotes r WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote))))
               OR (ll.laudo = 'contra-recebimento' AND ll.ref ~ '^recebimento:[0-9]{1,15}$' AND substr(ll.ref, 13)::bigint IN (
                       SELECT a.id FROM arquivo_recebimento a WHERE a.load_id = p_load
                         AND (p_lote IS NULL OR (SELECT r.lote FROM recebimento_lotes r WHERE r.id = p_lote) = ANY (a.lotes))))
            UNION
            SELECT d.pagina_id FROM app.incubacao_dias d
            WHERE d.dia IN (SELECT r.data_recebimento FROM recebimento_lotes r WHERE r.load_id = p_load AND (p_lote IS NULL OR r.id = p_lote))
        )
        ORDER BY p.id FOR SHARE OF p
    LOOP
        IF v_pag.impresso_em IS NOT NULL THEN
            v_nomes := v_nomes || CASE v_pag.laudo WHEN 'recebimento-fcoj' THEN 'Recebimento FCOJ' WHEN 'tab' THEN 'TAB' WHEN 'coliformes' THEN 'Coliformes'
                WHEN 'howard' THEN 'Howard' WHEN 'contra-recebimento' THEN 'Contra-amostra do recebimento' WHEN 'incubacao' THEN 'Incubação' ELSE v_pag.laudo END;
        END IF;
    END LOOP;
    RETURN (SELECT string_agg(DISTINCT n, ', ') FROM unnest(v_nomes) n);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

DROP TABLE IF EXISTS app.repeticoes_fcoj;   -- leva o gatilho junto
DROP FUNCTION IF EXISTS app.repeticao_fcoj_apagada();
COMMIT;
