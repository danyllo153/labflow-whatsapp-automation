-- Desfaz a 112 (Lixeira). ATENCAO: o que estiver na Lixeira se perde (as fotos dos registros excluidos). Restaure o que
-- interessa antes de desfazer. Os registros ja restaurados e os que nunca foram excluidos nao sao afetados. Backup antes.
BEGIN;
DROP FUNCTION IF EXISTS app.lixeira_apagar_folha(text, bigint, text, bigint);
DROP FUNCTION IF EXISTS app.lixeira_restaurar_folha(bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_previa(text, bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_limpar();
DROP FUNCTION IF EXISTS app.lixeira_restaurar(bigint, bigint, jsonb);
DROP FUNCTION IF EXISTS app.lixeira_excluir(text, bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_ocupacao(bigint);
DROP FUNCTION IF EXISTS app.lixeira_nome(oid);
DROP TABLE IF EXISTS app.lixeira_laudo_linhas;
DROP TABLE IF EXISTS app.lixeira_tipos;
DROP TABLE IF EXISTS app.lixeira;
COMMIT;
