-- 143 - Pendências para o próximo turno (pedido do laboratório, 03/12/2026)
--
-- Na tela Turno, ao lado de "O que foi feito", o analista passa pendências ao turno seguinte: um texto livre, "Preparar <meio>"
-- (com ou sem plaquear) e "Esterilizar <item>". No turno seguinte elas aparecem em "Para fazer agora" como HERDADAS, com a caixinha
-- de Feito. Marcou = resolvida (grava quem e quando). Se ninguém marcar, a pendência continua herdada de turno em turno até alguém
-- resolver: ela nunca vira "não feito" como as atividades fixas.
--
-- Desenho:
--   * app.pendencias_turno: uma linha por pendência. Nasce no turno/dia em que foi passada (criada_turno_id, criada_dia, criada_por,
--     criada_em) e é resolvida uma vez (resolvida_turno_id, resolvida_dia, resolvida_por, resolvida_em, tudo junto ou nada).
--   * 'tipo' diz de onde veio (livre, preparar ou esterilizar); o texto já fica pronto ("Preparar OSA e plaquear").
--   * Ninguém apaga: sem DELETE para o app e uma trava no banco. Resolver é UPDATE só das quatro colunas de resolução, uma vez;
--     depois de resolvida a linha não muda mais, nem por SQL direto (mesmo padrão da 139 e da 141).
--   * RLS ligada, política só para o papel do app; o acesso fino (login, cargo) é conferido na API.
--
-- Idempotente (pode rodar de novo). Desfazer: 143_app_pendencias_proximo_turno_desfazer.sql.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 143_app_pendencias_proximo_turno.sql

BEGIN;

CREATE TABLE IF NOT EXISTS app.pendencias_turno (
    id                  bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    tipo                text     NOT NULL CHECK (tipo IN ('livre', 'preparar', 'esterilizar')),
    texto               text     NOT NULL CHECK (length(trim(texto)) BETWEEN 1 AND 200),
    criada_turno_id     smallint NOT NULL REFERENCES app.turnos (id),
    criada_dia          date     NOT NULL,                      -- dia do turno (a Madrugada conta no dia em que começou)
    criada_por          bigint   NOT NULL REFERENCES public.usuarios (id),
    criada_em           timestamptz NOT NULL DEFAULT clock_timestamp(),
    envio               uuid     NOT NULL,                      -- um valor por clique em "Passar como pendência" (a linha do tempo mostra um registro por envio)
    resolvida_turno_id  smallint REFERENCES app.turnos (id),
    resolvida_dia       date,
    resolvida_por       bigint   REFERENCES public.usuarios (id),
    resolvida_em        timestamptz,
    CHECK ((resolvida_turno_id IS NULL) = (resolvida_dia IS NULL)
       AND (resolvida_turno_id IS NULL) = (resolvida_por IS NULL)
       AND (resolvida_turno_id IS NULL) = (resolvida_em IS NULL))
);
-- as que ainda esperam alguém (o que o turno seguinte herda)
CREATE INDEX IF NOT EXISTS pendencias_turno_abertas ON app.pendencias_turno (criada_em) WHERE resolvida_em IS NULL;
CREATE INDEX IF NOT EXISTS pendencias_turno_envio ON app.pendencias_turno (envio);
CREATE INDEX IF NOT EXISTS pendencias_turno_criadas ON app.pendencias_turno (criada_dia, criada_turno_id);
CREATE INDEX IF NOT EXISTS pendencias_turno_resolvidas ON app.pendencias_turno (resolvida_dia, resolvida_turno_id) WHERE resolvida_em IS NOT NULL;

ALTER TABLE app.pendencias_turno ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web ON app.pendencias_turno;
CREATE POLICY app_web ON app.pendencias_turno FOR ALL TO labflow_app_web
    USING (current_user = 'labflow_app_web') WITH CHECK (current_user = 'labflow_app_web');

-- o app lê, cria e resolve (só as colunas de resolução); apagar não: nada se perde
GRANT SELECT, INSERT ON app.pendencias_turno TO labflow_app_web;
GRANT UPDATE (resolvida_turno_id, resolvida_dia, resolvida_por, resolvida_em) ON app.pendencias_turno TO labflow_app_web;
GRANT USAGE, SELECT ON ALL SEQUENCES IN SCHEMA app TO labflow_app_web;

-- Resolvida não muda mais e ninguém apaga, nem por SQL direto. O INSERT nasce em aberto (sem resolução).
CREATE OR REPLACE FUNCTION app.pendencias_turno_travar() RETURNS trigger LANGUAGE plpgsql AS $f$
BEGIN
    IF TG_OP = 'DELETE' THEN
        RAISE EXCEPTION 'Pendência de turno não se apaga: ela fica guardada com quem passou e quem resolveu.' USING ERRCODE = 'check_violation';
    ELSIF TG_OP = 'INSERT' THEN
        IF NEW.resolvida_em IS NOT NULL THEN
            RAISE EXCEPTION 'Uma pendência nasce em aberto; ela só se resolve depois.' USING ERRCODE = 'check_violation';
        END IF;
        RETURN NEW;
    END IF;
    IF OLD.resolvida_em IS NOT NULL THEN
        RAISE EXCEPTION 'Essa pendência já foi resolvida e não pode mais ser alterada.' USING ERRCODE = 'check_violation';
    END IF;
    IF NEW.id <> OLD.id OR NEW.tipo <> OLD.tipo OR NEW.texto <> OLD.texto OR NEW.criada_turno_id <> OLD.criada_turno_id
       OR NEW.criada_dia <> OLD.criada_dia OR NEW.criada_por <> OLD.criada_por OR NEW.criada_em <> OLD.criada_em OR NEW.envio <> OLD.envio THEN
        RAISE EXCEPTION 'Só a resolução da pendência pode ser gravada.' USING ERRCODE = 'check_violation';
    END IF;
    RETURN NEW;
END
$f$;
DROP TRIGGER IF EXISTS pendencias_turno_travar ON app.pendencias_turno;
CREATE TRIGGER pendencias_turno_travar BEFORE INSERT OR UPDATE OR DELETE ON app.pendencias_turno
    FOR EACH ROW EXECUTE FUNCTION app.pendencias_turno_travar();

COMMIT;
