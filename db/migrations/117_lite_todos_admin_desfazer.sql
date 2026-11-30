-- Desfaz a 117: quem foi promovido a Admin volta ao cargo que tinha (guardado em app.cargo_antes_117) e a tabela some.
-- Quem já era Admin antes continua Admin; quem foi cadastrado depois da 117 continua como está.
--   psql -U labflow_app -d labflow -v ON_ERROR_STOP=1 -f 117_lite_todos_admin_desfazer.sql

BEGIN;

DO $$
BEGIN
    IF to_regclass('app.cargo_antes_117') IS NOT NULL THEN
        UPDATE usuarios u SET cargo = a.cargo FROM app.cargo_antes_117 a WHERE a.usuario_id = u.id;
    END IF;
END $$;
DROP TABLE IF EXISTS app.cargo_antes_117;

COMMIT;
