-- 159 - TAB dos tanques terra no app (Iniciar análise) e no laudo do TAB
--
-- Faixa do app (150-199). Idempotente (CREATE OR REPLACE). Desfazer: 159_tab_tanques_terra_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 159_tab_tanques_terra.sql
--
-- A regra é a do bot (LabFlow.json, "tab feito dos tanques terra ... coleta ..."; função tab_feito_nfc da 048): o TAB de um tanque de
-- terra é uma linha de testes (tipo TAB, coleta_id da coleta de terra, status 'No caldo', data_feito, espalhar_prevista = data + 5),
-- uma por coleta; a coleta que já tem TAB fica como está (volta em ja_tinham). Depois segue o mesmo caminho das compostas
-- (teste_acao: espalhar, confirmar, negativos, resultado) e o laudo do TAB já lista o tanque (testes.coleta_id) depois das compostas.
--
-- tab_tanques_feito(quem, coleta_ids, data, previa): a porta do APP (a coleta já existe: o app escolhe na lista; registrar a coleta
-- junto, "completo", continua só no bot). tab_feito_nfc e teste_feito NÃO mudam: o bot segue igual. Cargo Admin/Analista (a mesma
-- tanque_exigir_cargo). Só coleta de TERRA (a de navio tem outro caminho). Trava as coletas (FOR UPDATE) para duas pessoas não
-- criarem o TAB do mesmo tanque ao mesmo tempo.

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE OR REPLACE FUNCTION tab_tanques_feito(p_quem bigint, p_coleta_ids bigint[], p_data date, p_previa boolean DEFAULT false)
RETURNS jsonb AS $$
DECLARE
    v_ids    bigint[];
    v_inex   text;
    v_navio  text;
    v_ja     text;
    v_novos  bigint[];
    v_nomes  text;
    v_esp    date;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF p_data IS NULL THEN
        RAISE EXCEPTION 'Diga a data.';
    END IF;
    IF p_data > (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN
        RAISE EXCEPTION 'A data do TAB dos tanques não pode ser no futuro.';
    END IF;
    SELECT array_agg(DISTINCT x ORDER BY x) INTO v_ids FROM unnest(p_coleta_ids) x WHERE x IS NOT NULL;
    IF v_ids IS NULL THEN
        RAISE EXCEPTION 'Diga os tanques.';
    END IF;
    PERFORM 1 FROM coletas WHERE id = ANY (v_ids) ORDER BY id FOR UPDATE;
    SELECT string_agg('#' || x, ', ' ORDER BY x) INTO v_inex FROM unnest(v_ids) x WHERE x NOT IN (SELECT id FROM coletas);
    IF v_inex IS NOT NULL THEN
        RAISE EXCEPTION 'Coleta % não existe.', v_inex;
    END IF;
    SELECT string_agg(c.tanque, ', ' ORDER BY length(c.tanque), c.tanque) INTO v_navio FROM coletas c WHERE c.id = ANY (v_ids) AND c.origem <> 'terra';
    IF v_navio IS NOT NULL THEN
        RAISE EXCEPTION 'O tanque % não é de terra: esse TAB é só dos tanques terra.', v_navio;
    END IF;
    SELECT string_agg('TQ ' || c.tanque || ' (coleta ' || to_char(c.data_coleta, 'DD/MM') || ')', ', ' ORDER BY c.data_coleta, length(c.tanque), c.tanque)
      INTO v_ja FROM coletas c WHERE c.id = ANY (v_ids) AND EXISTS (SELECT 1 FROM testes t WHERE t.tipo = 'TAB' AND t.coleta_id = c.id);
    SELECT array_agg(x ORDER BY x) INTO v_novos FROM unnest(v_ids) x
    WHERE NOT EXISTS (SELECT 1 FROM testes t WHERE t.tipo = 'TAB' AND t.coleta_id = x);
    v_esp := p_data + 5;
    IF NOT p_previa AND v_novos IS NOT NULL THEN
        INSERT INTO testes (tipo, coleta_id, status, data_feito, feito_por, espalhar_prevista)
        SELECT 'TAB', x, 'No caldo', p_data, p_quem, v_esp FROM unnest(v_novos) x;
    END IF;
    SELECT string_agg('TQ ' || c.tanque || ' (coleta ' || to_char(c.data_coleta, 'DD/MM') || ')', ', ' ORDER BY c.data_coleta, length(c.tanque), c.tanque)
      INTO v_nomes FROM coletas c WHERE c.id = ANY (COALESCE(v_novos, '{}'));
    RETURN jsonb_build_object('ok', true, 'previa', p_previa, 'criados', COALESCE(to_jsonb(v_novos), '[]'::jsonb), 'ja_tinham', v_ja,
        'espalhar_em', to_char(v_esp, 'DD/MM/YYYY'),
        'texto', CASE WHEN v_novos IS NULL THEN 'Todos os tanques já tinham TAB; nada novo.'
                      ELSE 'TAB de tanque terra no caldo em ' || to_char(p_data, 'DD/MM/YYYY') || ': ' || v_nomes || '; espalhar em ' || to_char(v_esp, 'DD/MM/YYYY') || '.' END
                 || COALESCE(' Já tinham (ficam como estão): ' || v_ja || '.', ''));
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

REVOKE ALL ON FUNCTION tab_tanques_feito(bigint, bigint[], date, boolean) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION tab_tanques_feito(bigint, bigint[], date, boolean) TO labflow_app_web, labflow_app;

COMMIT;
