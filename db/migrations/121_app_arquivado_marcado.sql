-- 121 — app: "Arquivado" só quando alguém marca; antes disso, "Pendente para arquivar"
--
-- Pedido do Danyllo de 02/12/2026 (P03). Bags dos tanques, potes de NFC e FCOJ do embarque entram no arquivo sozinhos, no
-- momento da coleta ou do embarque, e o app já os mostrava como "Arquivado" sem ninguém ter guardado a amostra na caixa.
-- Agora cada um fica "Pendente para arquivar" até alguém marcar "Arquivado", e fica gravado quem marcou e quando. O recebimento
-- e a carga inicial da planilha não mudam: quem os registra já está dizendo que a amostra foi guardada.
--   * arquivo_marcas: uma linha por item marcado (item = bag, pote ou fcoj; ref_id = o mesmo ref_id de vw_arquivo_itens);
--   * arquivo_marcar_arquivado(): marca um item (Admin e Analista); arquivo_marcar_caixa(): marca de uma vez tudo o que está
--     pendente numa caixa; arquivo_desmarcar_arquivado(): desfaz uma marca feita sem querer.
-- Só CREATE: as views do arquivo não mudam (o app junta a tabela na consulta). O que já estava no arquivo antes desta migration
-- continua sem marca (aparece como pendente até alguém marcar). Desfazer: 121_app_arquivado_marcado_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 121_app_arquivado_marcado.sql

BEGIN;

CREATE TABLE IF NOT EXISTS arquivo_marcas (
    item           text   NOT NULL CHECK (item IN ('bag', 'pote', 'fcoj')),
    ref_id         bigint NOT NULL,
    arquivado_por  bigint REFERENCES usuarios (id),
    arquivado_em   timestamptz NOT NULL DEFAULT now(),
    PRIMARY KEY (item, ref_id)
);

CREATE OR REPLACE FUNCTION arquivo_marcar_arquivado(p_quem bigint, p_item text, p_ref bigint) RETURNS jsonb AS $$
DECLARE
    v_item text := lower(trim(COALESCE(p_item, '')));
    v_desc text;
    v_sit  text;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF v_item NOT IN ('bag', 'pote', 'fcoj') THEN
        RAISE EXCEPTION 'Só bag, pote e FCOJ do embarque precisam ser marcados como arquivados.';
    END IF;
    SELECT i.descricao, i.situacao INTO v_desc, v_sit FROM vw_arquivo_itens i WHERE i.item = v_item AND i.ref_id = p_ref LIMIT 1;
    IF v_desc IS NULL THEN
        RAISE EXCEPTION 'Item não encontrado no arquivo.';
    END IF;
    IF v_sit = 'Descartado' THEN
        RAISE EXCEPTION 'Esse item já foi descartado.';
    END IF;
    IF EXISTS (SELECT 1 FROM arquivo_marcas WHERE item = v_item AND ref_id = p_ref) THEN
        RAISE EXCEPTION 'Esse item já está marcado como arquivado.';
    END IF;
    INSERT INTO arquivo_marcas (item, ref_id, arquivado_por) VALUES (v_item, p_ref, p_quem);
    RETURN jsonb_build_object('ok', true, 'marcados', 1, 'texto', v_desc || ': marcado como arquivado.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_marcar_caixa(p_quem bigint, p_tipo text, p_numero int) RETURNS jsonb AS $$
DECLARE
    v_tipo text := lower(trim(COALESCE(p_tipo, '')));
    v_n    int;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    IF NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = v_tipo AND numero = p_numero) THEN
        RAISE EXCEPTION 'Caixa % não existe.', p_numero;
    END IF;
    WITH novos AS (
        INSERT INTO arquivo_marcas (item, ref_id, arquivado_por)
        SELECT DISTINCT i.item, i.ref_id, p_quem FROM vw_arquivo_itens i
        WHERE i.caixa_tipo = v_tipo AND i.caixa = p_numero AND i.item IN ('bag', 'pote', 'fcoj') AND i.situacao <> 'Descartado'
          AND i.ref_id IS NOT NULL
          AND NOT EXISTS (SELECT 1 FROM arquivo_marcas m WHERE m.item = i.item AND m.ref_id = i.ref_id)
        RETURNING 1)
    SELECT count(*)::int INTO v_n FROM novos;
    IF v_n = 0 THEN
        RAISE EXCEPTION 'Nada pendente para arquivar na caixa %.', p_numero;
    END IF;
    RETURN jsonb_build_object('ok', true, 'marcados', v_n,
        'texto', 'Caixa ' || p_numero || ': ' || v_n || ' item' || CASE WHEN v_n = 1 THEN '' ELSE 's' END || ' marcado' || CASE WHEN v_n = 1 THEN '' ELSE 's' END || ' como arquivado' || CASE WHEN v_n = 1 THEN '' ELSE 's' END || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_desmarcar_arquivado(p_quem bigint, p_item text, p_ref bigint) RETURNS jsonb AS $$
DECLARE
    v_item text := lower(trim(COALESCE(p_item, '')));
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin', 'Analista']);
    DELETE FROM arquivo_marcas WHERE item = v_item AND ref_id = p_ref;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Esse item não estava marcado como arquivado.';
    END IF;
    RETURN jsonb_build_object('ok', true, 'texto', 'Voltou para "Pendente para arquivar".');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

GRANT SELECT ON arquivo_marcas TO labflow_app_web, labflow_leitura;
REVOKE ALL ON FUNCTION arquivo_marcar_arquivado(bigint, text, bigint), arquivo_marcar_caixa(bigint, text, int),
                       arquivo_desmarcar_arquivado(bigint, text, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION arquivo_marcar_arquivado(bigint, text, bigint), arquivo_marcar_caixa(bigint, text, int),
                          arquivo_desmarcar_arquivado(bigint, text, bigint) TO labflow_app_web;

COMMIT;
