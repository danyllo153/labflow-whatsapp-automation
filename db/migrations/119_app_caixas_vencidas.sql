-- 119 — app: caixa vencida da planilha nasce vermelha e nenhuma caixa se descarta sozinha
--
-- Pedido do Danyllo de 30/11/2026: a planilha do arquivo de contra-amostras já tem caixas vencidas; ao importar, elas ficavam
-- cinzas (livres) e, ao abrir a tela, o app descartava sozinho as vencidas. Agora:
--   * a importação cria a caixa mesmo que a data de descarte já tenha passado: ela fica vencida (vermelha, em "Para descartar");
--   * a liberação sozinha no dia do descarte sai de cena: as três chaves ficam desligadas e arquivo_liberar_vencidas() não faz
--     mais nada (a assinatura continua, para o que já a chama). Descartar é sempre um clique de alguém ("Marcar como descartada").
-- Idempotente (CREATE OR REPLACE e UPDATE). Nenhuma migration anterior foi editada. Desfazer: 119_app_caixas_vencidas_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 119_app_caixas_vencidas.sql

BEGIN;

UPDATE arquivo_liberacao_auto SET ativa = false WHERE ativa;

-- importar a planilha: a caixa vencida também entra (antes era pulada quando a liberação sozinha estava ligada)
CREATE OR REPLACE FUNCTION arquivo_importar_planilha(p_quem bigint, p_dados jsonb) RETURNS jsonb AS $$
DECLARE
    v_hoje   date := (now() AT TIME ZONE 'America/Sao_Paulo')::date;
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
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE navio = v_nome AND viagem = v_via) THEN
            v_ja := v_ja + 1;
        ELSIF EXISTS (SELECT 1 FROM arquivo_navios WHERE caixa = v_cx AND descartado_em IS NULL) THEN
            v_ocupada := v_ocupada + 1;
        ELSE
            INSERT INTO arquivo_navios (caixa, navio, viagem, origem, descarte_carga, registrado_por)
            VALUES (v_cx, v_nome, v_via, 'carga', v_dia, p_quem);
            v_novas := v_novas + 1;
            IF v_dia <= v_hoje THEN
                v_vencida := v_vencida + 1;  -- entra já vencida: aparece em vermelho, em "Para descartar"
            END IF;
        END IF;
    END LOOP;
    v_extra := arquivo_completar_caixas();
    RETURN jsonb_build_object('ok', true, 'familias', v_fam, 'caixas_importadas', v_novas, 'vencidas', v_vencida, 'reservadas', v_extra,
        'ignoradas', jsonb_build_object('sem_navio_ou_viagem', v_sem_dados, 'fora_das_faixas', v_fora, 'sem_data', v_sem_data,
                                        'ja_existiam', v_ja, 'caixa_ocupada', v_ocupada),
        'texto', v_novas || ' caixas importadas (' || v_fam || ' faixas)'
            || CASE WHEN v_vencida > 0 THEN ', ' || v_vencida || ' já vencida(s), em vermelho' ELSE '' END || '.');
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

-- não libera mais nada sozinha: a caixa vencida fica vermelha até alguém marcar como descartada
CREATE OR REPLACE FUNCTION arquivo_liberar_vencidas() RETURNS int AS $$
BEGIN
    RETURN 0;
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, pg_temp;

COMMIT;
