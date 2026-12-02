-- Desfaz a 130 (cadastro de navios, viagens e revisões). Apaga o que o app gravou: só com backup, e depois de desfazer a 131.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 130_app_navios_cadastro_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.navio_revisao_tanques;
DROP TRIGGER IF EXISTS navios_nossos_nome_livre ON app.navios_nossos;
DROP TABLE IF EXISTS app.navio_revisoes;
DROP TABLE IF EXISTS app.navio_viagens;
DROP TABLE IF EXISTS app.navio_nomes;
DROP TABLE IF EXISTS app.navios_nossos;
DROP FUNCTION IF EXISTS app.navio_nome_livre();

COMMIT;
