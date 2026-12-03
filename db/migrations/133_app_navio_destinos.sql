-- 133 — app: cadastro de Destinos dos navios (tarefa N16, pedido de 02/12/2026). Desfazer: 133_app_navio_destinos_desfazer.sql.
-- Idempotente (pode rodar de novo). Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 133_app_navio_destinos.sql
--
-- - app.navio_destinos: cada destino tem nome, COR (#RRGGBB), grupo/país (ex.: "EUA" -> Howard nos tanques FCOJ),
--   a regra "TAB individual (sem composta)" (só FCOJ; NFC não muda) e `ativo`. A tabela nasce VAZIA: nomes, cores e regras
--   reais só entram pelo app (o repositório é público; testes usam "DESTINO A" e "DESTINO B").
-- - Sem DELETE: desativar é trocar `ativo`. O app só pode alterar nome, cor, grupo, tab_individual e ativo (GRANT por coluna).
--   Mudar a regra de um destino NÃO mexe em amostras já montadas (a montagem só lê a regra na hora de montar).
-- - Defesa em profundidade no banco: cor só #RRGGBB (nada de CSS livre), nome/grupo sem "<", ">" nem caracteres de controle.
-- - Se a tabela de tanques da revisão (130) já existir, ganha `destino_id` (nulo): liga o destino em texto ao cadastro pelo nome
--   quando bater (sem diferenciar maiúscula nem espaço nas pontas); o texto original fica como o histórico da época.
-- - RLS ligada, com políticas só para o papel do app (sem USING (true)); o cargo é conferido na API
--   (ler = ver_paginas; escrever = registrar_coleta).

BEGIN;

CREATE TABLE IF NOT EXISTS app.navio_destinos (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    nome           text NOT NULL
                   CHECK (char_length(nome) BETWEEN 1 AND 60 AND nome = btrim(nome) AND nome !~ '[[:cntrl:]<>]'),
    cor            text NOT NULL CHECK (cor ~ '^#[0-9A-Fa-f]{6}$'),
    grupo          text CHECK (grupo IS NULL OR (char_length(grupo) BETWEEN 1 AND 40 AND grupo = btrim(grupo)
                                                 AND grupo !~ '[[:cntrl:]<>]')),
    tab_individual boolean NOT NULL DEFAULT false,
    ativo          boolean NOT NULL DEFAULT true,
    criado_por     bigint NOT NULL REFERENCES usuarios (id),
    criado_em      timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS navio_destinos_nome_unico ON app.navio_destinos (lower(nome));

ALTER TABLE app.navio_destinos ENABLE ROW LEVEL SECURITY;

DROP POLICY IF EXISTS app_web_ler ON app.navio_destinos;
CREATE POLICY app_web_ler ON app.navio_destinos FOR SELECT TO labflow_app_web USING (id IS NOT NULL);
DROP POLICY IF EXISTS app_web_incluir ON app.navio_destinos;
CREATE POLICY app_web_incluir ON app.navio_destinos FOR INSERT TO labflow_app_web WITH CHECK (criado_por IS NOT NULL);
DROP POLICY IF EXISTS app_web_editar ON app.navio_destinos;
CREATE POLICY app_web_editar ON app.navio_destinos FOR UPDATE TO labflow_app_web
    USING (id IS NOT NULL) WITH CHECK (criado_por IS NOT NULL);

GRANT SELECT, INSERT ON app.navio_destinos TO labflow_app_web;
GRANT UPDATE (nome, cor, grupo, tab_individual, ativo) ON app.navio_destinos TO labflow_app_web;

-- Ligação com a revisão do navio (tabela da 130): só se ela já existir, para a ordem de aplicação não importar.
DO $$
BEGIN
    IF to_regclass('app.navio_revisao_tanques') IS NOT NULL THEN
        ALTER TABLE app.navio_revisao_tanques
            ADD COLUMN IF NOT EXISTS destino_id bigint REFERENCES app.navio_destinos (id);
        GRANT INSERT (destino_id) ON app.navio_revisao_tanques TO labflow_app_web;
        UPDATE app.navio_revisao_tanques t SET destino_id = d.id
        FROM app.navio_destinos d
        WHERE t.destino_id IS NULL AND t.destino IS NOT NULL AND lower(btrim(t.destino)) = lower(d.nome);
    END IF;
END $$;

COMMIT;
