-- Desfaz a 158: tira a função. O que já foi corrigido continua como está (o histórico guarda os valores antigos).
BEGIN;
SET LOCAL lock_timeout = '5s';
DROP FUNCTION IF EXISTS app.laudo_fcoj_finalizado(bigint, bigint);
DROP FUNCTION IF EXISTS app.laudo_editar_linha(bigint, text, bigint, jsonb, text);
COMMIT;
