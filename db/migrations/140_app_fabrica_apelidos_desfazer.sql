-- Desfaz a 140 (apelidos de fábrica). Apaga os apelidos aprendidos: depois disso o quadro "Fábricas fora do padrão" volta a perguntar.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 140_app_fabrica_apelidos_desfazer.sql
BEGIN;

DROP TABLE IF EXISTS app.fabrica_apelidos;

COMMIT;
