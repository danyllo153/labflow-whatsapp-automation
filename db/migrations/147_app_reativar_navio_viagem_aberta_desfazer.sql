-- Desfaz a 147: desativa SÓ os navios que ela reativou (ids em app.backup_147_navios_reativados). A tabela fica.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 147_app_reativar_navio_viagem_aberta_desfazer.sql
-- Com navios reativados pela 147, o script PARA com erro e mostra quantos são. Para seguir mesmo assim, acrescente: -v forcar=1.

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
    IF to_regclass('app.backup_147_navios_reativados') IS NULL THEN RETURN; END IF;
    SELECT count(*) INTO n FROM app.backup_147_navios_reativados b JOIN app.navios_nossos x ON x.id = b.navio_id AND x.ativo;
    IF n > 0 AND current_setting('labflow.forcar') <> '1' THEN
        RAISE EXCEPTION '% navio(s) foram reativados pela 147: desfazer volta a desativá-los (somem dos seletores). Confira e rode de novo com -v forcar=1.', n;
    END IF;
END $$;

DO $$
BEGIN
    IF to_regclass('app.backup_147_navios_reativados') IS NOT NULL THEN
        UPDATE app.navios_nossos x SET ativo = false FROM app.backup_147_navios_reativados b WHERE b.navio_id = x.id AND x.ativo;
    END IF;
END $$;
COMMIT;
