-- Desfaz a 124 (Tanquinhos de FCOJ, o laudo deles e os limites). Apaga o que o app gravou: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 124_app_tanquinhos_fcoj_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.tanquinhos_laudo;
DROP TABLE IF EXISTS app.tanquinhos_bombas;
DROP TABLE IF EXISTS app.tanquinhos_fcoj;
DROP TABLE IF EXISTS app.limites_fcoj_micro;
DELETE FROM app.nomes_no_laudo WHERE laudo = 'tanquinhos-fcoj';
DELETE FROM app.paginas_laudo WHERE laudo = 'tanquinhos-fcoj';

DO $$
DECLARE d text;
BEGIN
    SELECT pg_get_constraintdef(oid) INTO d FROM pg_constraint
    WHERE conname = 'paginas_laudo_laudo_check' AND conrelid = 'app.paginas_laudo'::regclass;
    IF d LIKE '%tanquinhos-fcoj%' THEN
        EXECUTE 'ALTER TABLE app.paginas_laudo DROP CONSTRAINT paginas_laudo_laudo_check';
        EXECUTE 'ALTER TABLE app.paginas_laudo ADD CONSTRAINT paginas_laudo_laudo_check '
             || replace(d, ' ''tanquinhos-fcoj''::text,', '');
    END IF;
END $$;

COMMIT;
