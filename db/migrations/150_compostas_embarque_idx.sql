-- 150 — Índice em compostas(embarque_id): a "Próxima ação" do navio (pendencias_por_viagem) e outras consultas buscam as compostas de um embarque.
-- A 008 criou a coluna com FOREIGN KEY, mas o Postgres NÃO cria índice para chave estrangeira; a tabela só tinha o índice da chave primária (id).
-- Só índice: nenhuma tabela, coluna, política ou GRANT muda. Parcial (embarque_id IS NOT NULL) porque as compostas de recebimento têm embarque_id nulo.
-- Desfazer: 150_compostas_embarque_idx_desfazer.sql. Idempotente.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 150_compostas_embarque_idx.sql

BEGIN;
SET LOCAL lock_timeout = '3s';

CREATE INDEX IF NOT EXISTS compostas_embarque_idx ON public.compostas (embarque_id) WHERE embarque_id IS NOT NULL;

COMMIT;
