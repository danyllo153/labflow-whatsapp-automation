-- Desfaz a 138: tira o CHECK novo. NÃO recria o da 130 (ele era inválido e travava toda gravação com nome de arquivo).
BEGIN;
ALTER TABLE app.navio_revisoes DROP CONSTRAINT IF EXISTS navio_revisoes_nome_arquivo_valido;
COMMIT;
