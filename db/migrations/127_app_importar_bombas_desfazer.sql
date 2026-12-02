-- Desfaz a 127: tira as colunas novas dos Tanquinhos e o teste 'Bombas' das importações.
-- ATENCAO: as coletas e bombas IMPORTADAS são apagadas (e a foto delas na Lixeira, se houver). As feitas no app ficam.
-- Backup antes. Se o app já lê as colunas novas, tire isso do app antes.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 127_app_importar_bombas_desfazer.sql

BEGIN;

-- a foto de qualquer importação de bombas na Lixeira sai (a restauração dela dependeria das colunas que vão sumir)
DELETE FROM app.lixeira WHERE tipo = 'importacoes_resultados'
  AND dados @? '$.tabelas[*] ? (@.tabela == "app.importacoes_resultados").linhas[*] ? (@.teste == "Bombas")';

DELETE FROM app.tanquinhos_bombas WHERE chave IS NOT NULL;
DELETE FROM app.tanquinhos_fcoj WHERE importacao_id IS NOT NULL;
DELETE FROM app.importacoes_resultados WHERE teste = 'Bombas';

DROP INDEX IF EXISTS app.tanquinhos_bombas_chave;
ALTER TABLE app.tanquinhos_bombas DROP COLUMN IF EXISTS chave, DROP COLUMN IF EXISTS ct48_sinal,
    DROP COLUMN IF EXISTS bl72_sinal, DROP COLUMN IF EXISTS bl120_sinal;
DROP INDEX IF EXISTS app.tanquinhos_fcoj_importacao;
ALTER TABLE app.tanquinhos_fcoj DROP COLUMN IF EXISTS importacao_id;

ALTER TABLE app.importacoes_resultados DROP CONSTRAINT IF EXISTS importacoes_resultados_teste_check;
ALTER TABLE app.importacoes_resultados
    ADD CONSTRAINT importacoes_resultados_teste_check CHECK (teste IN ('TAB', 'Coliformes', 'NFC recebimento'));

UPDATE app.lixeira_tipos SET tela = 'Resultados de TAB e Coliformes', junto = array_remove(junto, 'app.tanquinhos_bombas') WHERE tipo = 'importacoes_resultados';

COMMIT;
