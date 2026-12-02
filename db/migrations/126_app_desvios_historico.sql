-- 126 - Histórico de desvios importado da planilha do laboratório (pedido P22 do Danyllo, 02/12/2026)
--
-- O laboratório guarda anos de desvios numa planilha (abas "Desvio geral" e "Visão geral"). Para a aba Desvios mostrar esse histórico,
-- a pessoa importa a planilha no app (prévia antes de gravar), como já se faz com os resultados de TAB, Coliformes e NFC (116 e 118).
--
-- Desenho (igual ao da 116: tabelas PRÓPRIAS, nada de linha falsa nos desvios de tanque e de drop, que o app abre e fecha sozinho):
--   * app.importacoes_desvios: um lote por importação (quem importou, quando, arquivo, quantas linhas).
--   * app.desvios_importados: uma linha por desvio da planilha, ligada ao lote com ON DELETE CASCADE. A chave natural (hash do
--     conteúdo normalizado) é UNIQUE: importar o mesmo arquivo de novo não duplica.
--   * Desfazer um lote inteiro: Lixeira (tipo 'importacoes_desvios'; o fecho leva as linhas junto, a restauração devolve).
--   * A fábrica só guarda nome do cadastro (public.fabricas): o que não bate vira "sem fábrica" (a pessoa confirma na prévia).
--
-- Só CREATE (IF NOT EXISTS: pode rodar de novo): nada existente é alterado. Desfazer: 126_app_desvios_historico_desfazer.sql.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 126_app_desvios_historico.sql

BEGIN;

CREATE TABLE IF NOT EXISTS app.importacoes_desvios (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    arquivo       text        CHECK (arquivo IS NULL OR length(arquivo) <= 120),
    linhas        integer     NOT NULL DEFAULT 0 CHECK (linhas >= 0),
    importado_por bigint      NOT NULL REFERENCES usuarios (id),
    importado_em  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS importacoes_desvios_por_data ON app.importacoes_desvios (importado_em DESC);

CREATE TABLE IF NOT EXISTS app.desvios_importados (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    importacao_id    bigint  NOT NULL REFERENCES app.importacoes_desvios (id) ON DELETE CASCADE,
    chave            text    NOT NULL UNIQUE CHECK (length(chave) = 64),             -- sha256 do conteúdo normalizado
    fonte            text    NOT NULL CHECK (fonte IN ('Desvio geral', 'Visão geral')),  -- a aba de onde veio
    linha            integer NOT NULL CHECK (linha >= 1),                             -- número da linha na aba
    data_ocorrencia  date    NOT NULL CHECK (data_ocorrencia >= DATE '2000-01-01'),
    navio            text    CHECK (navio IS NULL OR length(navio) <= 60),            -- navio, "Recebimento" ou tank farm, como veio
    viagem           text    CHECK (viagem IS NULL OR length(viagem) <= 20),
    load             text    CHECK (load IS NULL OR length(load) <= 60),              -- load ou batch
    tanque_terra     text    CHECK (tanque_terra IS NULL OR length(tanque_terra) <= 40),
    produto          text    CHECK (produto IS NULL OR length(produto) <= 40),
    fabrica          text    CHECK (fabrica IS NULL OR (fabrica = upper(fabrica) AND length(fabrica) <= 40)),  -- só do cadastro
    tanque_navio     text    CHECK (tanque_navio IS NULL OR length(tanque_navio) <= 60),
    tanque_armazenado text   CHECK (tanque_armazenado IS NULL OR length(tanque_armazenado) <= 60),
    destino          text    CHECK (destino IS NULL OR length(destino) <= 40),
    item             text    CHECK (item IS NULL OR length(item) <= 20),
    informado        boolean,
    ocorrencia       text    NOT NULL CHECK (length(ocorrencia) BETWEEN 1 AND 500),
    acao_corretiva   text    CHECK (acao_corretiva IS NULL OR length(acao_corretiva) <= 1000),
    situacao         text    CHECK (situacao IS NULL OR length(situacao) <= 40)
);
CREATE INDEX IF NOT EXISTS desvios_importados_lote ON app.desvios_importados (importacao_id);
CREATE INDEX IF NOT EXISTS desvios_importados_data ON app.desvios_importados (data_ocorrencia DESC);

-- o app lê e grava (a API valida tudo); apagar é só pela Lixeira (funções SECURITY DEFINER)
GRANT SELECT, INSERT ON app.importacoes_desvios, app.desvios_importados TO labflow_app_web;
GRANT UPDATE (linhas) ON app.importacoes_desvios TO labflow_app_web;

-- Lixeira: o lote importado é um tipo que se pode excluir (as linhas vão junto pela chave com CASCADE)
INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo) VALUES
 ('importacoes_desvios', 'app.importacoes_desvios', 'Desvios',
  $r$'Importação de desvios · ' || t.linhas || ' registro(s) · ' || to_char(t.importado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI')$r$)
ON CONFLICT (tipo) DO NOTHING;

COMMIT;
