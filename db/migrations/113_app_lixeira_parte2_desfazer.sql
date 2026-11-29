-- Desfaz a 113: sai o que ela criou. As funções lixeira_excluir e lixeira_restaurar ficam na versão da 113 (reaplique a 112 se
-- quiser a antiga). O que estiver na Lixeira não é apagado. Backup antes.
BEGIN;
DROP FUNCTION IF EXISTS app.lixeira_apagar_folha(text, bigint, text, bigint);
DROP FUNCTION IF EXISTS app.lixeira_restaurar_folha(bigint, bigint);
DROP FUNCTION IF EXISTS app.lixeira_previa(text, bigint, bigint);
ALTER TABLE app.lixeira_tipos DROP COLUMN IF EXISTS junto;
COMMIT;
