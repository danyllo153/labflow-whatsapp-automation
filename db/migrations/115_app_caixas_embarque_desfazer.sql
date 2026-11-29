-- ATENÇÃO: este desfazer APAGA arquivo_liberar_vencidas() e arquivo_caixa_do_navio(), que o app chama (a lista do Arquivo, as
-- bags e o registro de embarque e de coleta de navio). Por isso é preciso VOLTAR O APP para a versão anterior ANTES de rodar este
-- arquivo; com o app novo no ar, essas telas dão erro até a 115 ser aplicada de novo.
-- Desfaz a 115 (caixas do embarque e bags): as funções, a tabela de liberação sozinha e as colunas "reaberto" saem.
-- O que foi descartado ou reaberto continua como está (descartado_em/descartado_por não mudam); só se perde quem reabriu.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 115_app_caixas_embarque_desfazer.sql

BEGIN;

DROP FUNCTION arquivo_reabrir(bigint, text, int, bigint, boolean);
DROP FUNCTION arquivo_descartar_manual(bigint, text, int, bigint, boolean);
DROP FUNCTION arquivo_liberar_vencidas();
DROP FUNCTION arquivo_descartar_navio_agora(int, bigint);
DROP FUNCTION arquivo_trocar_caixa_navio(bigint, int, int, boolean);
DROP FUNCTION arquivo_caixa_do_navio(text);
DROP FUNCTION arquivo_importar_planilha(bigint, jsonb);
DROP FUNCTION arquivo_liberacao_definir(bigint, text, boolean);
DROP FUNCTION arquivo_familia_remover(bigint, text);
DROP FUNCTION arquivo_familia_salvar(bigint, text, int, int, text);
DROP FUNCTION arquivo_familia_aplicar(text, int, int, text, boolean);
ALTER TABLE arquivo_amostras DROP COLUMN reaberto_em, DROP COLUMN reaberto_por;
ALTER TABLE arquivo_recebimento DROP COLUMN reaberto_em, DROP COLUMN reaberto_por;
ALTER TABLE arquivo_navios DROP COLUMN reaberto_em, DROP COLUMN reaberto_por;
DROP TABLE arquivo_liberacao_auto;

COMMIT;
