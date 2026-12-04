-- Desfaz a 145. As coletas que ainda apontam para "navio + viagem sem revisão" voltam a PRÉVIA (sem destino): só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 145_app_tt_destino_sem_revisao_desfazer.sql
-- Com coletas apontando para "navio + viagem sem revisão", o script PARA com erro e mostra quantas são. Para seguir mesmo assim,
-- acrescente: -v forcar=1. Forçado, ele antes copia id, navio e viagem digitada para app.backup_145_tt_destino (a tabela fica).

\if :{?forcar}
\else
\set forcar 0
\endif

BEGIN;

SELECT set_config('labflow.forcar', :'forcar', true);
DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM public.coletas WHERE destino_navio_id IS NOT NULL;
    IF n > 0 AND current_setting('labflow.forcar') <> '1' THEN
        RAISE EXCEPTION '% coleta(s) de tanque terra apontam para navio + viagem sem revisão: desfazer perderia esse destino. Faça o backup e rode de novo com -v forcar=1.', n;
    END IF;
END $$;

CREATE TABLE IF NOT EXISTS app.backup_145_tt_destino AS
    SELECT id, destino_navio_id, destino_viagem_texto, now() AS copiado_em FROM public.coletas WHERE false;
INSERT INTO app.backup_145_tt_destino (id, destino_navio_id, destino_viagem_texto)
    SELECT id, destino_navio_id, destino_viagem_texto FROM public.coletas WHERE destino_navio_id IS NOT NULL;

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
