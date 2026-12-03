-- 129 — app: destinatários do e-mail do Relatório do dia (Admin › Destinatários do e-mail)
--
-- Pedido P31 do Danyllo (02/12/2026, tarefa C40). Desfazer: 129_app_email_destinatarios_desfazer.sql.
-- Idempotente (pode rodar de novo). Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 129_app_email_destinatarios.sql
--
-- - email_destinatarios: quem recebe o rascunho de e-mail gerado em "Gerar e-mail" (o app NÃO envia nada). A tabela nasce
--   VAZIA: nenhum e-mail real fica no repositório (público); o Admin cadastra depois de instalar.
-- - O e-mail é validado também no banco (defesa em profundidade contra injeção de cabeçalho): sem espaço, quebra de linha,
--   ";" nem vírgula, no máximo 254 caracteres, um "@" só, e único sem diferenciar maiúscula de minúscula.
-- - Sem DELETE: "desativar" é trocar `ativo` (o app só pode alterar essa coluna); o histórico de quem cadastrou fica.
-- - RLS ligada, com políticas só para o papel do app (sem USING (true)); o acesso fino é por cargo (Admin), no código da API.

BEGIN;

CREATE TABLE IF NOT EXISTS app.email_destinatarios (
    id         bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    email      text NOT NULL
               CHECK (char_length(email) BETWEEN 3 AND 254
                      AND email ~ '^[!-~]+$'                                  -- só ASCII imprimível
                      AND email ~ '^[^@[:space:];,<>"()]+@[^@[:space:];,<>"()]+$'
                      AND translate(email, chr(92) || '[]', '') = email),   -- sem barra invertida nem colchetes
    nome       text CHECK (nome IS NULL OR (char_length(nome) BETWEEN 1 AND 120 AND nome !~ '[[:cntrl:]]')),
    ativo      boolean NOT NULL DEFAULT true,
    criado_por bigint NOT NULL REFERENCES usuarios (id),
    criado_em  timestamptz NOT NULL DEFAULT clock_timestamp()
);
CREATE UNIQUE INDEX IF NOT EXISTS email_destinatarios_email_unico ON app.email_destinatarios (lower(email));

ALTER TABLE app.email_destinatarios ENABLE ROW LEVEL SECURITY;

-- Política USING (id IS NOT NULL): app de um laboratório só, sem divisão por empresa; a RLS limita ao papel do app e o controle
-- por cargo (só o Admin) fica na API.
DROP POLICY IF EXISTS app_web_ler ON app.email_destinatarios;
CREATE POLICY app_web_ler ON app.email_destinatarios FOR SELECT TO labflow_app_web USING (id IS NOT NULL);
DROP POLICY IF EXISTS app_web_incluir ON app.email_destinatarios;
CREATE POLICY app_web_incluir ON app.email_destinatarios FOR INSERT TO labflow_app_web WITH CHECK (criado_por IS NOT NULL);
DROP POLICY IF EXISTS app_web_desativar ON app.email_destinatarios;
CREATE POLICY app_web_desativar ON app.email_destinatarios FOR UPDATE TO labflow_app_web
    USING (id IS NOT NULL) WITH CHECK (criado_por IS NOT NULL);

GRANT SELECT, INSERT ON app.email_destinatarios TO labflow_app_web;
GRANT UPDATE (ativo) ON app.email_destinatarios TO labflow_app_web;

COMMIT;
