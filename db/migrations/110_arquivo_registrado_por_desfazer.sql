-- Desfaz a 110 (quem registrou cada item do arquivo): as colunas e o gatilho saem (o que foi guardado nelas se perde; backup antes).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 110_arquivo_registrado_por_desfazer.sql

BEGIN;

DROP TRIGGER arquivo_amostra_quem ON arquivo_amostras;
DROP FUNCTION arquivo_amostra_quem();
ALTER TABLE arquivo_navios DROP COLUMN registrado_por;
ALTER TABLE arquivo_amostras DROP COLUMN registrado_por;

COMMIT;
