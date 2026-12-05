-- Desfaz a 149: tira a regra por análise e volta o UNIQUE de 1 amostra = 1 composta em composta_lotes.embarque_amostra_id.
-- Se houver amostra em 2 ou mais compostas (TAB 1x1 + Coliformes em 5, por exemplo), o script PARA com erro e mostra quantas são.
-- Para seguir mesmo assim: -v forcar=1. Aí cada amostra fica só na composta de menor número; os outros vínculos (composta e amostra)
-- vão antes para public.backup_149_composta_lotes (nada se perde, mas essas compostas ficam sem a amostra).
-- Faça backup do banco antes (scripts/backup-db.sh).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 149_embarque_tab_1x1_compostas_desfazer.sql

\if :{?forcar}
\else
\set forcar 0
\endif

BEGIN;
SET LOCAL lock_timeout = '3s';

SELECT set_config('labflow.forcar', :'forcar', true);
DO $$
DECLARE n integer;
BEGIN
    SELECT count(*) INTO n FROM (SELECT embarque_amostra_id FROM public.composta_lotes WHERE embarque_amostra_id IS NOT NULL
                                  GROUP BY 1 HAVING count(*) > 1) x;
    IF n > 0 AND current_setting('labflow.forcar') <> '1' THEN
        RAISE EXCEPTION '% amostra(s) estão em mais de uma composta: voltar o UNIQUE tira o vínculo extra delas (ficam guardados em backup_149_composta_lotes). Confira e rode de novo com -v forcar=1.', n;
    END IF;
END $$;

DROP TRIGGER IF EXISTS testes_conferir ON public.testes;
DROP TRIGGER IF EXISTS compostas_testes_conferir ON app.compostas_testes;
DROP TRIGGER IF EXISTS composta_lotes_conferir ON public.composta_lotes;
DROP FUNCTION IF EXISTS criar_compostas_embarque_analises(bigint, text, int, int, jsonb, boolean, boolean, boolean, boolean);
DROP FUNCTION IF EXISTS trg_marcas_conferir();
DROP FUNCTION IF EXISTS trg_lotes_conferir();
DROP FUNCTION IF EXISTS trg_testes_conferir();
DROP FUNCTION IF EXISTS composta_conferir_analises(bigint, text[]);
DROP FUNCTION IF EXISTS embarque_amostra_conflitos(bigint[], text[], bigint);
DROP FUNCTION IF EXISTS composta_analises(bigint);
DROP FUNCTION IF EXISTS nome_da_analise(text);

CREATE TABLE IF NOT EXISTS public.backup_149_composta_lotes (
    composta_id         bigint NOT NULL,
    embarque_amostra_id bigint NOT NULL,
    guardado_em         timestamptz NOT NULL DEFAULT now()
);
WITH sobra AS (
    DELETE FROM public.composta_lotes cl
    WHERE cl.embarque_amostra_id IS NOT NULL
      AND cl.composta_id <> (SELECT min(c2.composta_id) FROM public.composta_lotes c2 WHERE c2.embarque_amostra_id = cl.embarque_amostra_id)
    RETURNING cl.composta_id, cl.embarque_amostra_id
)
INSERT INTO public.backup_149_composta_lotes (composta_id, embarque_amostra_id) SELECT composta_id, embarque_amostra_id FROM sobra;

DROP INDEX IF EXISTS public.composta_lotes_composta_amostra_key;
DROP INDEX IF EXISTS public.composta_lotes_embarque_amostra_idx;
DO $$
BEGIN
    IF NOT EXISTS (SELECT 1 FROM pg_constraint WHERE conrelid = 'public.composta_lotes'::regclass AND conname = 'composta_lotes_embarque_amostra_id_key') THEN
        ALTER TABLE public.composta_lotes ADD CONSTRAINT composta_lotes_embarque_amostra_id_key UNIQUE (embarque_amostra_id);
    END IF;
END $$;
COMMIT;
