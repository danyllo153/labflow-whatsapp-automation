-- 140 (03/12/2026): apelidos de fábrica aprendidos na importação de planilhas.
-- Quando a planilha traz a fábrica por outro nome (ex.: o nome por extenso) e a pessoa escolhe o código do cadastro no quadro
-- "Fábricas fora do padrão do sistema", o app grava aqui "esse nome = esse código". Nas próximas importações o nome já entra resolvido.
-- Nenhum nome real fica no repositório: os apelidos nascem só no banco do laboratório, pela escolha de quem importa.
-- Desfazer: 140_app_fabrica_apelidos_desfazer.sql. Idempotente. Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 140_app_fabrica_apelidos.sql
BEGIN;

CREATE TABLE IF NOT EXISTS app.fabrica_apelidos (
    id             bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    apelido        text NOT NULL CHECK (length(apelido) BETWEEN 1 AND 40 AND apelido = upper(btrim(apelido))),  -- normalizado: maiúsculas, sem acento
    fabrica_id     bigint NOT NULL REFERENCES public.fabricas (id) ON DELETE CASCADE,
    criado_por     bigint REFERENCES public.usuarios (id),
    criado_em      timestamptz NOT NULL DEFAULT clock_timestamp(),
    atualizado_por bigint REFERENCES public.usuarios (id),
    atualizado_em  timestamptz
);
CREATE UNIQUE INDEX IF NOT EXISTS fabrica_apelidos_apelido_unico ON app.fabrica_apelidos (apelido);

-- RLS: política só para o papel do app, sem USING (true)
ALTER TABLE app.fabrica_apelidos ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web ON app.fabrica_apelidos;
CREATE POLICY app_web ON app.fabrica_apelidos FOR ALL TO labflow_app_web
    USING (current_user = 'labflow_app_web') WITH CHECK (current_user = 'labflow_app_web');

-- o app lê, grava, troca só a fábrica (nunca o apelido, quem criou nem quando) e remove (a tela de apelidos tem "Remover")
GRANT SELECT, INSERT, DELETE ON app.fabrica_apelidos TO labflow_app_web;
GRANT UPDATE (fabrica_id, atualizado_por, atualizado_em) ON app.fabrica_apelidos TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

COMMIT;
