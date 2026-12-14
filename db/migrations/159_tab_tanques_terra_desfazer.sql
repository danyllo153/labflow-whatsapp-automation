-- Desfaz a 159: tira tab_tanques_feito. Os TABs de tanque já gravados ficam como estão (são linhas normais de testes, as mesmas do bot).
BEGIN;
SET LOCAL lock_timeout = '5s';
DROP FUNCTION IF EXISTS tab_tanques_feito(bigint, bigint[], date, boolean);
COMMIT;
