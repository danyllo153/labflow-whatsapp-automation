-- Desfaz a 145. As coletas que ainda apontam para "navio + viagem sem revisão" voltam a PRÉVIA (sem destino): só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 145_app_tt_destino_sem_revisao_desfazer.sql

BEGIN;

-- o gatilho da 131 proíbe definitivo -> prévia; aqui é o desfazer e ele é desligado só durante estes UPDATEs
ALTER TABLE public.coletas DISABLE TRIGGER coletas_tt_virar_definitiva;
UPDATE public.coletas SET tipo_tt = 'previa', virou_definitiva_em = NULL, virou_definitiva_por = NULL,
                          destino_navio_id = NULL, destino_viagem_texto = NULL
 WHERE destino_navio_id IS NOT NULL;
ALTER TABLE public.coletas ENABLE TRIGGER coletas_tt_virar_definitiva;

ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_tt_destino_check;
ALTER TABLE public.coletas ADD CONSTRAINT coletas_tt_destino_check CHECK (
    tipo_tt IS NULL OR (tipo_tt = 'definitivo') = (navio_viagem_id IS NOT NULL));
ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_destino_sem_revisao_check;
DROP INDEX IF EXISTS public.coletas_por_destino_sem_revisao;
ALTER TABLE public.coletas DROP COLUMN IF EXISTS destino_viagem_texto, DROP COLUMN IF EXISTS destino_navio_id;

COMMIT;
