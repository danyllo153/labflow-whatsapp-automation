-- Desfaz a 143_app_pendencias_proximo_turno.sql: apaga a tabela das pendências para o próximo turno. Backup antes (apaga o que foi passado).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 143_app_pendencias_proximo_turno_desfazer.sql
-- Com pendências gravadas, o script PARA com erro (nada se apaga sem querer). Para apagar mesmo, depois do backup, acrescente: -v forcar=1

\if :{?forcar}
\else
\set forcar 0
\endif

BEGIN;

SELECT set_config('labflow.forcar', :'forcar', true);
DO $$
BEGIN
    IF to_regclass('app.pendencias_turno') IS NOT NULL AND current_setting('labflow.forcar') <> '1'
       AND EXISTS (SELECT 1 FROM app.pendencias_turno) THEN
        RAISE EXCEPTION 'app.pendencias_turno tem linhas: desfazer apagaria as pendências passadas. Faça o backup e rode de novo com -v forcar=1.';
    END IF;
END $$;

DROP TRIGGER IF EXISTS pendencias_turno_travar ON app.pendencias_turno;
DROP FUNCTION IF EXISTS app.pendencias_turno_travar();
DROP TABLE IF EXISTS app.pendencias_turno;

COMMIT;
