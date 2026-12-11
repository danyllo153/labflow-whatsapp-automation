-- Desfaz a 155: tira a função. As datas já mudadas continuam como estão (o histórico guarda o valor antigo).
BEGIN;
SET LOCAL lock_timeout = '5s';
DROP FUNCTION IF EXISTS app.laudo_mudar_data(bigint, text, bigint, date);
COMMIT;
