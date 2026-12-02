-- Desfaz a 131. Apaga as amostras e ligações que o app gravou e a marca prévia/definitivo: só com backup.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 131_app_navios_amostras_ligacoes_desfazer.sql

BEGIN;

DROP TABLE IF EXISTS app.navio_tt_ligacoes;
DROP TABLE IF EXISTS app.navio_amostras;
DROP FUNCTION IF EXISTS app.navio_ligar_antigas(bigint);
DROP TRIGGER IF EXISTS coletas_tt_virar_definitiva ON public.coletas;
DROP FUNCTION IF EXISTS public.coletas_tt_virar_definitiva();
ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_virou_definitiva_check;
ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_tt_destino_check;
ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_tipo_tt_check;
ALTER TABLE public.coletas DROP COLUMN IF EXISTS virou_definitiva_por, DROP COLUMN IF EXISTS virou_definitiva_em, DROP COLUMN IF EXISTS tipo_tt;
ALTER TABLE public.coletas DROP COLUMN IF EXISTS navio_viagem_id;
ALTER TABLE public.embarques DROP COLUMN IF EXISTS navio_viagem_id;
ALTER TABLE public.arquivo_navios DROP COLUMN IF EXISTS navio_viagem_id;
ALTER TABLE app.coletas_agua_consumo DROP COLUMN IF EXISTS navio_viagem_id;

COMMIT;
