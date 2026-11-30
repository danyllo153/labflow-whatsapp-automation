-- 117 - Lite: todas as pessoas valem como Admin (pedido do Danyllo, 30/11/2026: "todos como admin, sem funções separadas").
-- O app da Lite já trata todo mundo como Admin (dependencias.cargo_efetivo); esta migration deixa o BANCO igual, para que
-- quem já existia (cadastrado como Analista, Consultor ou Coletor) também seja Admin nas funções do banco.
-- ATENÇÃO: aplicar só no banco da Lite. Na Completa (servidor com bot) os cargos continuam separados; não aplicar lá.
-- Idempotente: pode rodar de novo. O cargo de antes fica guardado em app.cargo_antes_117 (só na 1ª vez de cada pessoa).
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 117_lite_todos_admin.sql
-- Desfazer: 117_lite_todos_admin_desfazer.sql (devolve o cargo guardado).

BEGIN;

CREATE TABLE IF NOT EXISTS app.cargo_antes_117 (
    usuario_id bigint PRIMARY KEY,
    cargo      text NOT NULL
);

INSERT INTO app.cargo_antes_117 (usuario_id, cargo)
SELECT id, cargo FROM usuarios WHERE cargo <> 'Admin'
ON CONFLICT (usuario_id) DO NOTHING;

UPDATE usuarios SET cargo = 'Admin' WHERE cargo <> 'Admin';

COMMIT;
