-- 139 - Desvio em análise digitado no app (pedido do laboratório, 03/12/2026)
--
-- Hoje o desvio em análise é escrito à mão numa folha. A aba nova de Desvios deixa o analista digitar os campos da folha, guardar
-- como rascunho ("em análise"), voltar a editar e, no fim, FINALIZAR: o desvio vira laudo (PDF no layout da folha) e entra no
-- histórico de desvios (migration 126).
--
-- Desenho:
--   * app.desvios_em_analise: uma linha por desvio digitado, com os 13 campos da folha, a situação ('em_analise' ou 'finalizado') e
--     quem criou, quem finalizou e quando. `historico_chave` guarda a chave (sha256) da linha criada no histórico ao finalizar
--     (sem chave estrangeira de propósito: o lote do histórico pode ir para a Lixeira e voltar sem quebrar este registro).
--   * app.desvios_importados.fonte passa a aceitar 'Desvio em análise' (a terceira origem, além das abas "Desvio geral" e "Visão
--     geral" da planilha). Só o CHECK da coluna muda; nenhuma linha existente é alterada. Nada da 126 foi editado.
--   * RLS ligada, política só para o papel do app (sem USING (true)); o acesso fino (login, cargo) é conferido na API.
--
-- Idempotente (pode rodar de novo). Desfazer: 139_app_desvios_em_analise_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 139_app_desvios_em_analise.sql

BEGIN;

CREATE TABLE IF NOT EXISTS app.desvios_em_analise (
    id               bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    local_ocorrencia text    NOT NULL DEFAULT '' CHECK (length(local_ocorrencia) <= 60),
    load_batch       text    NOT NULL DEFAULT '' CHECK (length(load_batch) <= 30),
    lote             text    NOT NULL DEFAULT '' CHECK (length(lote) <= 20),
    fabrica          text    NOT NULL DEFAULT '' CHECK (length(fabrica) <= 40),
    tq_tmg           text    NOT NULL DEFAULT '' CHECK (length(tq_tmg) <= 40),
    tq_navio         text    NOT NULL DEFAULT '' CHECK (length(tq_navio) <= 60),
    analista_id      bigint  NOT NULL REFERENCES public.usuarios (id),
    analises         text    NOT NULL DEFAULT '' CHECK (length(analises) <= 200),
    inicio           date    CHECK (inicio IS NULL OR inicio >= DATE '2000-01-01'),
    fim              date    CHECK (fim IS NULL OR fim >= DATE '2000-01-01'),
    ocorrencia       text    NOT NULL DEFAULT '' CHECK (length(ocorrencia) <= 4000),
    planejamento     text    NOT NULL DEFAULT '' CHECK (length(planejamento) <= 4000),
    conclusao        text    NOT NULL DEFAULT '' CHECK (length(conclusao) <= 4000),
    situacao         text    NOT NULL DEFAULT 'em_analise' CHECK (situacao IN ('em_analise', 'finalizado')),
    historico_chave  text    CHECK (historico_chave IS NULL OR length(historico_chave) = 64),
    criado_por       bigint  NOT NULL REFERENCES public.usuarios (id),
    criado_em        timestamptz NOT NULL DEFAULT clock_timestamp(),
    atualizado_em    timestamptz NOT NULL DEFAULT clock_timestamp(),
    finalizado_por   bigint  REFERENCES public.usuarios (id),
    finalizado_em    timestamptz,
    CHECK (inicio IS NULL OR fim IS NULL OR fim >= inicio),
    -- finalizar exige Conclusão e Fim (prazo final)
    CHECK (situacao <> 'finalizado' OR (length(trim(conclusao)) > 0 AND fim IS NOT NULL AND finalizado_em IS NOT NULL))
);
CREATE INDEX IF NOT EXISTS desvios_em_analise_situacao ON app.desvios_em_analise (situacao, atualizado_em DESC);

ALTER TABLE app.desvios_em_analise ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web ON app.desvios_em_analise;
CREATE POLICY app_web ON app.desvios_em_analise FOR ALL TO labflow_app_web
    USING (current_user = 'labflow_app_web') WITH CHECK (current_user = 'labflow_app_web');

-- o app lê, cria e edita (só campos da folha e a situação); apagar não: nada se perde
GRANT SELECT, INSERT ON app.desvios_em_analise TO labflow_app_web;
GRANT UPDATE (local_ocorrencia, load_batch, lote, fabrica, tq_tmg, tq_navio, analista_id, analises, inicio, fim, ocorrencia,
              planejamento, conclusao, situacao, historico_chave, atualizado_em, finalizado_por, finalizado_em)
    ON app.desvios_em_analise TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

-- Finalizado não muda mais, nem por SQL direto: o INSERT só cria 'em_analise' e nenhum UPDATE passa quando a linha já está 'finalizado'.
-- A finalização da API (UPDATE de em_analise para finalizado, na mesma transação) continua valendo.
CREATE OR REPLACE FUNCTION app.desvios_em_analise_travar() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
    IF TG_OP = 'INSERT' THEN
        IF NEW.situacao <> 'em_analise' THEN
            RAISE EXCEPTION 'Um desvio em análise nasce "em_analise"; só se finaliza depois, pela finalização.' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.situacao = 'finalizado' THEN
        RAISE EXCEPTION 'Esse desvio já foi finalizado e não pode mais ser alterado.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$f$;
DROP TRIGGER IF EXISTS desvios_em_analise_travar ON app.desvios_em_analise;
CREATE TRIGGER desvios_em_analise_travar BEFORE INSERT OR UPDATE ON app.desvios_em_analise
    FOR EACH ROW EXECUTE FUNCTION app.desvios_em_analise_travar();

-- a terceira origem do histórico (o CHECK da 126 aceitava só as duas abas da planilha)
DO $$
DECLARE nome text;
BEGIN
    FOR nome IN
        SELECT c.conname FROM pg_constraint c
        WHERE c.conrelid = 'app.desvios_importados'::regclass AND c.contype = 'c' AND pg_get_constraintdef(c.oid) LIKE '%fonte%'
    LOOP
        EXECUTE format('ALTER TABLE app.desvios_importados DROP CONSTRAINT %I', nome);
    END LOOP;
    ALTER TABLE app.desvios_importados
        ADD CONSTRAINT desvios_importados_fonte_check CHECK (fonte IN ('Desvio geral', 'Visão geral', 'Desvio em análise'));
END $$;

COMMIT;
