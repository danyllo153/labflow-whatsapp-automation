-- 127 — app: importar o histórico das bombas (planilha mensal "BOMBAS") para os Tanquinhos de FCOJ (tarefa C34, leva de 02/12/2026)
--
-- A planilha do laboratório tem uma aba por mês, com a coleta de cada bomba (0 a 5), a marca SWAB e os resultados C.T 48h,
-- B.L 72h e B.L 120h (às vezes com "<10": menor que). O botão "Importar planilha" (FCOJ › Tanquinhos) lê isso, mostra a prévia
-- e grava no mesmo desenho dos Tanquinhos do app. Esta migration só acrescenta:
--   * app.importacoes_resultados aceita o teste 'Bombas' (o lote da importação, que a Lixeira já sabe excluir e restaurar:
--     tipo 'importacoes_resultados'; o fecho segue as chaves estrangeiras e leva as coletas e as bombas importadas junto);
--   * app.tanquinhos_fcoj.importacao_id: de que lote a coleta veio (NULL = feita no app), ON DELETE CASCADE;
--   * app.tanquinhos_bombas: o sinal ("<", "=" ou ">") de cada resultado, como no NFC importado, e a chave natural
--     (bombas|data|bomba) UNIQUE: importar o mesmo arquivo de novo não duplica. Só as importadas têm chave.
-- O valor entra igual ao da planilha (sem diluição). As bombas importadas NÃO vão para o laudo (é histórico, a folha já foi
-- feita no papel): a API só distribui para as folhas as bombas sem importação.
-- Idempotente; nenhuma migration anterior é editada. Desfazer: 127_app_importar_bombas_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 127_app_importar_bombas.sql

BEGIN;

ALTER TABLE app.importacoes_resultados DROP CONSTRAINT IF EXISTS importacoes_resultados_teste_check;
ALTER TABLE app.importacoes_resultados
    ADD CONSTRAINT importacoes_resultados_teste_check CHECK (teste IN ('TAB', 'Coliformes', 'NFC recebimento', 'Bombas'));

ALTER TABLE app.tanquinhos_fcoj
    ADD COLUMN IF NOT EXISTS importacao_id bigint REFERENCES app.importacoes_resultados (id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS tanquinhos_fcoj_importacao ON app.tanquinhos_fcoj (importacao_id) WHERE importacao_id IS NOT NULL;

ALTER TABLE app.tanquinhos_bombas
    ADD COLUMN IF NOT EXISTS ct48_sinal  text CHECK (ct48_sinal  IN ('<', '=', '>')),
    ADD COLUMN IF NOT EXISTS bl72_sinal  text CHECK (bl72_sinal  IN ('<', '=', '>')),
    ADD COLUMN IF NOT EXISTS bl120_sinal text CHECK (bl120_sinal IN ('<', '=', '>')),
    ADD COLUMN IF NOT EXISTS chave       text CHECK (chave IS NULL OR length(chave) <= 60);
CREATE UNIQUE INDEX IF NOT EXISTS tanquinhos_bombas_chave ON app.tanquinhos_bombas (chave) WHERE chave IS NOT NULL;

-- o app já lê e grava (124); o sinal e a chave entram no INSERT da importação e o UPDATE de resultado continua só do que está vazio
-- (as permissões de tabela da 124 cobrem as colunas novas)

-- Lixeira: o lote importado leva JUNTO as bombas (a chave de tanquinhos_bombas para tanquinhos_fcoj não tem cascata; a lista "junto"
-- do tipo, da 113, diz que podem ir juntas). As coletas (tanquinhos_fcoj) já vão pela cascata da importação.
UPDATE app.lixeira_tipos SET junto = ARRAY(SELECT DISTINCT x FROM unnest(junto || ARRAY['app.tanquinhos_bombas']) x)
WHERE tipo = 'importacoes_resultados';

-- a Lixeira mostra de onde vem o lote
UPDATE app.lixeira_tipos SET tela = 'Importar resultados' WHERE tipo = 'importacoes_resultados' AND tela = 'Resultados de TAB e Coliformes';

COMMIT;
