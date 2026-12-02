-- 128 - Importar a físico-química (pH e CRL) da água de consumo por planilha (P25, pedido do Danyllo, 02/12/2026)
--
-- A físico-química só existe nos pontos da coleta SEMANAL. A pessoa importa a planilha do laboratório (aba "Coleta Semanal":
-- blocos "UNIDADE TMG - data" e "UNIDADE SANTOS - data", com ponto, pH e CRL) e cada bloco vira uma coleta semanal da unidade,
-- com pH e cloro já preenchidos (o E.coli continua sendo digitado em Leituras).
--   * app.importacoes_agua_fq: um lote por importação (quem, quando, arquivo, quantas coletas).
--   * app.coletas_agua_consumo.importacao_id: a coleta que nasceu da importação, ligada ao lote com ON DELETE CASCADE (a Lixeira
--     leva e devolve junto, com as linhas de resultado). Coleta digitada à mão tem importacao_id nulo.
--   * índice único parcial: no máximo UMA coleta importada por unidade e dia (importar o mesmo arquivo de novo não duplica).
--   * Lixeira: o lote é um tipo (importacoes_agua_fq); desfazer = excluir o lote.
-- Só ADD/CREATE: nada existente é apagado ou alterado. Desfazer: 128_app_importar_agua_fq_desfazer.sql.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 128_app_importar_agua_fq.sql

BEGIN;

CREATE TABLE IF NOT EXISTS app.importacoes_agua_fq (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    arquivo       text        CHECK (arquivo IS NULL OR length(arquivo) <= 120),
    coletas       integer     NOT NULL DEFAULT 0 CHECK (coletas >= 0),
    importado_por bigint      NOT NULL REFERENCES usuarios (id),
    importado_em  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE INDEX IF NOT EXISTS importacoes_agua_fq_por_data ON app.importacoes_agua_fq (importado_em DESC);

ALTER TABLE app.coletas_agua_consumo
    ADD COLUMN IF NOT EXISTS importacao_id bigint REFERENCES app.importacoes_agua_fq (id) ON DELETE CASCADE;
CREATE INDEX IF NOT EXISTS coletas_agua_consumo_importacao ON app.coletas_agua_consumo (importacao_id) WHERE importacao_id IS NOT NULL;
CREATE UNIQUE INDEX IF NOT EXISTS coletas_agua_consumo_fq_importada_dia
    ON app.coletas_agua_consumo (unidade, ((coletada_em AT TIME ZONE 'America/Sao_Paulo')::date))
    WHERE importacao_id IS NOT NULL AND excluida_em IS NULL;

-- o app lê e grava (a API valida tudo); apagar é só pela Lixeira (funções SECURITY DEFINER)
GRANT SELECT, INSERT ON app.importacoes_agua_fq TO labflow_app_web;
GRANT UPDATE (coletas) ON app.importacoes_agua_fq TO labflow_app_web;

INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo, junto) VALUES
 ('importacoes_agua_fq', 'app.importacoes_agua_fq', 'Água de consumo',
  $r$'Importação de pH e CRL · ' || t.coletas || ' coleta(s) · ' || to_char(t.importado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI')$r$,
  ARRAY['app.coletas_agua_consumo', 'app.resultados_agua_consumo'])
ON CONFLICT (tipo) DO NOTHING;

COMMIT;
