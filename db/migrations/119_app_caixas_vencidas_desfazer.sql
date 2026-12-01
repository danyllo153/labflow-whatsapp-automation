-- Desfaz a 119: a importação volta a pular a caixa já vencida quando a liberação sozinha está ligada, a função de liberar volta
-- a descartar as vencidas e as chaves voltam ao que a 115 deixou (navio e tanque ligadas; recebimento desligada).
-- ATENÇÃO: com as chaves ligadas, a próxima abertura da tela do Arquivo descarta sozinhas as caixas vencidas. Backup antes.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 119_app_caixas_vencidas_desfazer.sql

BEGIN;

UPDATE arquivo_liberacao_auto SET ativa = (tipo IN ('navio', 'tanque'));

CREATE OR REPLACE FUNCTION arquivo_importar_planilha(p_quem bigint, p_dados jsonb) RETURNS jsonb AS $$
DECLARE
    v_hoje   date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_auto   boolean := COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'navio'), false);
    f        jsonb;
    c        jsonb;
    v_fam    int := 0;
    v_novas  int := 0;
    v_nome   text;
    v_via    text;
    v_cx     int;
    v_dia    date;
    v_sem_dados int := 0; v_fora int := 0; v_sem_data int := 0; v_vencida int := 0; v_ja int := 0; v_ocupada int := 0;
    v_extra  int;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    PERFORM pg_advisory_xact_lock(hashtext('arquivo_navios'));
    FOR f IN SELECT * FROM jsonb_array_elements(COALESCE(p_dados -> 'familias', '[]'::jsonb)) LOOP
        IF arquivo_familia_aplicar(f ->> 'nome', (f ->> 'de')::int, (f ->> 'ate')::int, NULL, true) <> 'ignorada' THEN
            v_fam := v_fam + 1;
        END IF;
    END LOOP;
    FOR c IN SELECT * FROM jsonb_array_elements(COALESCE(p_dados -> 'caixas', '[]'::jsonb)) LOOP
        v_nome := NULLIF(arquivo_nome_navio(c ->> 'navio'), '');
        v_via := arquivo_viagem(c ->> 'viagem');
        v_cx := (c ->> 'caixa')::int;
        v_dia := NULLIF(c ->> 'descarte', '')::date;
        IF v_nome IS NULL OR v_via IS NULL THEN
            v_sem_dados := v_sem_dados + 1;
        ELSIF NOT EXISTS (SELECT 1 FROM arquivo_caixas WHERE tipo = 'navio' AND numero = v_cx) THEN
            v_fora := v_fora + 1;
        ELSIF v_dia IS NULL THEN
            v_sem_data := v_sem_data + 1;
        ELSIF v_dia <= v_hoje AND v_auto THEN
            v_vencida := v_vencida + 1;  -- com a liberação sozinha ligada, a caixa já estaria livre
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE navio = v_nome AND viagem = v_via) THEN
            v_ja := v_ja + 1;
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = v_cx AND descartado_em IS NULL) THEN
            v_ocupada := v_ocupada + 1;
        ELSE
            INSERT INTO arquivo_navios (caixa, navio, viagem, origem, descarte_carga, registrado_por)
            VALUES (v_cx, v_nome, v_via, 'carga', v_dia, p_quem);
            v_novas := v_novas + 1;
        END IF;
    END LOOP;
    v_extra := arquivo_completar_caixas();
    RETURN jsonb_build_object('ok', true, 'familias', v_fam, 'caixas_importadas', v_novas, 'reservadas', v_extra,
        'ignoradas', jsonb_build_object('sem_navio_ou_viagem', v_sem_dados, 'fora_das_faixas', v_fora, 'sem_data', v_sem_data,
                                        'ja_vencidas', v_vencida, 'ja_existiam', v_ja, 'caixa_ocupada', v_ocupada),
        'texto', v_novas || ' caixas importadas (' || v_fam || ' faixas).');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

CREATE OR REPLACE FUNCTION arquivo_liberar_vencidas() RETURNS int AS $$
DECLARE
    v_hoje date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
    v_n    int := 0;
    v_k    int;
    r      record;
BEGIN
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'navio'), false) THEN
        FOR r IN SELECT k.numero FROM vw_arquivo_caixas k WHERE k.tipo = 'navio' AND k.situacao = 'Vencida'
                 AND NOT EXISTS (SELECT 1 FROM arquivo_navios an WHERE an.caixa = k.numero AND an.descartado_em IS NULL
                                 AND an.reaberto_em IS NOT NULL) LOOP
            v_n := v_n + arquivo_descartar_navio_agora(r.numero, NULL);
        END LOOP;
    END IF;
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'tanque'), false) THEN
        UPDATE arquivo_amostras SET status = 'Descartado', descartado_em = clock_timestamp(), descartado_por = NULL
        WHERE tipo = 'bag' AND status = 'Arquivado' AND data_descarte <= v_hoje AND reaberto_em IS NULL;
        GET DIAGNOSTICS v_k = ROW_COUNT;
        v_n := v_n + v_k;
    END IF;
    IF COALESCE((SELECT ativa FROM arquivo_liberacao_auto WHERE tipo = 'recebimento'), false) THEN
        UPDATE arquivo_recebimento r SET descartado_em = clock_timestamp(), descartado_por = NULL
        WHERE r.descartado_em IS NULL AND r.reaberto_em IS NULL
          AND NOT EXISTS (SELECT 1 FROM arquivo_recebimento o WHERE o.caixa = r.caixa AND o.descartado_em IS NULL AND o.data_descarte > v_hoje);
        GET DIAGNOSTICS v_k = ROW_COUNT;
        v_n := v_n + v_k;
    END IF;
    RETURN v_n;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

COMMIT;
