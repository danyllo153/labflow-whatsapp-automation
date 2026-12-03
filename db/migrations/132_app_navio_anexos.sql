-- 132 — app: anexos da viagem do navio (tarefa N14, pedido de 02/12/2026). Desfazer: 132_app_navio_anexos_desfazer.sql.
-- Idempotente (pode rodar de novo). Nenhuma migration anterior foi editada. Depende da 130 (app.navio_viagens).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 132_app_navio_anexos.sql
--
-- - app.navio_anexos: o que a aba Anexos da página do navio guarda. O que já pertence à viagem (laudos e desvios das amostras
--   dela) NÃO é gravado: a lista automática é calculada na hora. Aqui só entram as ligações feitas à mão e os PDFs enviados:
--     tipo 'desvio'  -> desvio_id (bi.desvios.desvio_id; desvio de tanque = id + 1.000.000, como na view) ligado à mão;
--     tipo 'laudo'   -> pagina_id (app.paginas_laudo) ligada à mão;  (folha excluída some da lista)
--     tipo 'arquivo' -> PDF enviado (até 10 MB, começa com %PDF-), guardado no banco como o modelo de laudo e o PDF da caixa
--                       (app.modelos_documento, app.arquivo_laudo_pdf); nunca vai para o Git nem para uma pasta do app.
-- - Sem DELETE: "desligar" preenche desligado_em/desligado_por; o desvio, o laudo e o PDF continuam onde estavam (o PDF
--   desligado fica guardado e pode ser religado pelo Admin no banco).
-- - Nome do arquivo sem pasta (sem / \ nem caracteres de controle), até 120 letras.
-- - GRANT por coluna e RLS só para o papel do app (sem USING (true)); o cargo é conferido na API
--   (ler = ver_paginas; ligar, enviar e desligar = registrar_coleta).

BEGIN;

CREATE TABLE IF NOT EXISTS app.navio_anexos (
    id            bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    viagem_id     bigint NOT NULL REFERENCES app.navio_viagens (id),
    tipo          text NOT NULL CHECK (tipo IN ('desvio', 'laudo', 'arquivo')),
    desvio_id     bigint,
    pagina_id     bigint,   -- app.paginas_laudo.id, SEM chave estrangeira: a Lixeira (112) trata toda tabela que aponta para a folha
    nome_arquivo  text CHECK (nome_arquivo IS NULL OR (char_length(nome_arquivo) BETWEEN 1 AND 120
                                                       AND nome_arquivo !~ '[[:cntrl:]<>/]'
                                                       AND position(chr(92) IN nome_arquivo) = 0 AND position('..' IN nome_arquivo) = 0)),
    pdf           bytea CHECK (pdf IS NULL OR (octet_length(pdf) BETWEEN 5 AND 10485760
                                               AND substring(pdf FROM 1 FOR 5) = '\x255044462d'::bytea)),
    criado_por    bigint NOT NULL REFERENCES usuarios (id),
    criado_em     timestamptz NOT NULL DEFAULT clock_timestamp(),
    desligado_em  timestamptz,
    desligado_por bigint REFERENCES usuarios (id),
    CHECK ((tipo = 'desvio'  AND desvio_id IS NOT NULL AND pagina_id IS NULL AND pdf IS NULL AND nome_arquivo IS NULL)
        OR (tipo = 'laudo'   AND pagina_id IS NOT NULL AND desvio_id IS NULL AND pdf IS NULL AND nome_arquivo IS NULL)
        OR (tipo = 'arquivo' AND pdf IS NOT NULL AND nome_arquivo IS NOT NULL AND desvio_id IS NULL AND pagina_id IS NULL)),
    CHECK ((desligado_em IS NULL) = (desligado_por IS NULL))
);
-- a mesma coisa não liga duas vezes à mesma viagem enquanto estiver ligada
CREATE UNIQUE INDEX IF NOT EXISTS navio_anexos_desvio_unico ON app.navio_anexos (viagem_id, desvio_id)
    WHERE tipo = 'desvio' AND desligado_em IS NULL;
CREATE UNIQUE INDEX IF NOT EXISTS navio_anexos_laudo_unico ON app.navio_anexos (viagem_id, pagina_id)
    WHERE tipo = 'laudo' AND desligado_em IS NULL;
CREATE INDEX IF NOT EXISTS navio_anexos_da_viagem ON app.navio_anexos (viagem_id, id);

ALTER TABLE app.navio_anexos ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS app_web_ler ON app.navio_anexos;
CREATE POLICY app_web_ler ON app.navio_anexos FOR SELECT TO labflow_app_web USING (viagem_id IS NOT NULL);
DROP POLICY IF EXISTS app_web_incluir ON app.navio_anexos;
CREATE POLICY app_web_incluir ON app.navio_anexos FOR INSERT TO labflow_app_web
    WITH CHECK (criado_por IS NOT NULL AND desligado_em IS NULL);
DROP POLICY IF EXISTS app_web_desligar ON app.navio_anexos;
CREATE POLICY app_web_desligar ON app.navio_anexos FOR UPDATE TO labflow_app_web
    USING (desligado_em IS NULL) WITH CHECK (desligado_por IS NOT NULL);

GRANT SELECT (id, viagem_id, tipo, desvio_id, pagina_id, nome_arquivo, pdf, criado_por, criado_em, desligado_em, desligado_por)
    ON app.navio_anexos TO labflow_app_web;
GRANT INSERT (viagem_id, tipo, desvio_id, pagina_id, nome_arquivo, pdf, criado_por) ON app.navio_anexos TO labflow_app_web;
GRANT UPDATE (desligado_em, desligado_por) ON app.navio_anexos TO labflow_app_web;

COMMIT;
