-- 150 — Desempenho (leva 2): índices nas colunas que as telas usam para juntar e filtrar e que ainda não tinham índice.
-- O PostgreSQL não cria índice sozinho para chave estrangeira: compostas(load_id, embarque_id), testes(composta_id, coleta_id) e
-- coletas(navio_id) só tinham o UNIQUE com outra coluna na frente (testes: tipo primeiro; coletas: origem primeiro), que não serve
-- para buscar só por elas. coletas(data_coleta) não tinha nenhum. Só ADD, sem mudar dado, sem mudar tela. Idempotente.
-- Desfazer: 150_perf_indices_compostas_testes_coletas_desfazer.sql
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 150_perf_indices_compostas_testes_coletas.sql
BEGIN;
SET LOCAL lock_timeout = '3s';

CREATE INDEX IF NOT EXISTS compostas_por_embarque ON public.compostas (embarque_id);
CREATE INDEX IF NOT EXISTS compostas_por_load     ON public.compostas (load_id);
CREATE INDEX IF NOT EXISTS testes_por_composta    ON public.testes (composta_id);
CREATE INDEX IF NOT EXISTS testes_por_coleta      ON public.testes (coleta_id);
CREATE INDEX IF NOT EXISTS coletas_por_data       ON public.coletas (data_coleta);
CREATE INDEX IF NOT EXISTS coletas_por_navio      ON public.coletas (navio_id);

COMMIT;
