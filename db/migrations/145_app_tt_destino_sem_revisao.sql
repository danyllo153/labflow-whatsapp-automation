-- 145 — app: tanque terra com destino "navio que vai embarcar + viagem" ainda SEM revisão (pedido do cliente, 03/12/2026).
-- Desfazer: 145_app_tt_destino_sem_revisao_desfazer.sql. Idempotente. Nenhuma migration anterior foi editada.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 145_app_tt_destino_sem_revisao.sql
--
-- O lab coleta o tanque terra ANTES de embarcar, quase sempre antes de existir a revisão (e a viagem cadastrada). Então a coleta
-- definitiva pode apontar para:
--   (a) uma viagem cadastrada (navio_viagem_id, como na 131), ou
--   (b) o navio cadastrado + a viagem DIGITADA (destino_navio_id + destino_viagem_texto, até 20 caracteres), sem revisão ainda.
-- Quando a viagem for criada (revisão 1), o app troca (b) por (a) sozinho (navio_viagem_id preenchido, os dois campos de texto
-- voltam a nulo) e o tanque terra liga aos tanques da revisão sem ninguém redigitar. Navio inexistente é recusado pela chave
-- estrangeira (e pela API). Sem texto livre perigoso: nada de "<", ">" nem caractere de controle.

BEGIN;

ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS destino_navio_id bigint REFERENCES app.navios_nossos (id);
ALTER TABLE public.coletas ADD COLUMN IF NOT EXISTS destino_viagem_texto text;
CREATE INDEX IF NOT EXISTS coletas_por_destino_sem_revisao ON public.coletas (destino_navio_id) WHERE destino_navio_id IS NOT NULL;

ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_destino_sem_revisao_check;
ALTER TABLE public.coletas ADD CONSTRAINT coletas_destino_sem_revisao_check CHECK (
    -- navio e viagem digitada andam juntos; a viagem: 1 a 20 caracteres, sem espaço nas pontas, sem < > nem controle
    (destino_navio_id IS NULL) = (destino_viagem_texto IS NULL)
    AND (destino_viagem_texto IS NULL
         OR (char_length(destino_viagem_texto) BETWEEN 1 AND 20 AND destino_viagem_texto = btrim(destino_viagem_texto)
             AND destino_viagem_texto !~ '[[:cntrl:]<>]'))
    -- só a coleta definitiva tem destino, e é um só: viagem cadastrada OU navio + viagem digitada
    AND (destino_navio_id IS NULL OR (tipo_tt = 'definitivo' AND navio_viagem_id IS NULL))
);

-- a regra "definitivo exige destino" da 131 passa a aceitar os dois jeitos (a constraint é recriada; a migration 131 não muda)
ALTER TABLE public.coletas DROP CONSTRAINT IF EXISTS coletas_tt_destino_check;
ALTER TABLE public.coletas ADD CONSTRAINT coletas_tt_destino_check CHECK (
    tipo_tt IS NULL OR (tipo_tt = 'definitivo') = (navio_viagem_id IS NOT NULL OR destino_navio_id IS NOT NULL));

-- o papel do app só grava o destino; RLS de public.coletas segue a das migrations vizinhas (nada novo a ligar)
GRANT UPDATE (destino_navio_id, destino_viagem_texto) ON public.coletas TO labflow_app_web;

COMMIT;
