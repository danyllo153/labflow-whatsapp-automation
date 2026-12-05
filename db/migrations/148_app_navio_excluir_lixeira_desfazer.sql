-- Desfaz a 148: tira 'navios_nossos' da lista de tipos da Lixeira. Se há navio excluído na Lixeira, o script PARA com erro e
-- mostra quantos são (restaure antes, ou faça backup: a foto deles se perde). Para seguir mesmo assim: -v forcar=1.
-- Faça backup do banco antes (scripts/backup-db.sh).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 148_app_navio_excluir_lixeira_desfazer.sql

\if :{?forcar}
\else
\set forcar 0
\endif

BEGIN;
SET LOCAL lock_timeout = '3s';

SELECT set_config('labflow.forcar', :'forcar', true);
DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM app.lixeira WHERE tipo = 'navios_nossos';
    IF n > 0 AND current_setting('labflow.forcar') <> '1' THEN
        RAISE EXCEPTION '% navio(s) excluído(s) estão na Lixeira: desfazer apaga a foto deles. Restaure ou confira e rode de novo com -v forcar=1.', n;
    END IF;
END $$;

DELETE FROM app.lixeira WHERE tipo = 'navios_nossos';
DELETE FROM app.lixeira_tipos WHERE tipo = 'navios_nossos';
COMMIT;
