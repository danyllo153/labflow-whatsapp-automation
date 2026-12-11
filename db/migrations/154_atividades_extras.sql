-- 154 - Atividade extra: uma tarefa avulsa, com prazo, que o Admin dá a uma pessoa (Admin › Pessoas)
--
-- A pessoa pode ter VÁRIAS. Enquanto aberta e a partir da data de início, ela aparece no aviso vermelho "Atividades extras" do
-- Turno/Início, para a pessoa e para quem está no turno com ela. "Feito" grava a data em que foi sanada; "Desfazer" (ou
-- "Reabrir" em Pessoas) volta a atividade para aberta.
--
-- Segurança (padrão da 152): o papel do app (labflow_app_web) só LÊ app.atividades_extras; tudo o que grava passa pelas funções
-- abaixo, SECURITY DEFINER com search_path fixo, que conferem o cargo lá dentro:
--   * criar, editar, excluir: só Admin (igual à tela Pessoas, "gerenciar_pessoas");
--   * concluir e desfazer: a própria pessoa da atividade, ou Admin/Analista.
-- Excluir é "esconder" (excluida_em/excluida_por): a linha fica para o histórico. Quem e quando: colunas próprias (criada_*,
-- concluida_*, desfeita_*, excluida_*) e uma linha em historico_alteracoes (tabela 'atividades_extras') a cada mudança.
-- Desfazer: 154_atividades_extras_desfazer.sql (apaga a tabela e as funções: as atividades cadastradas se perdem).
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 154_atividades_extras.sql

BEGIN;
SET LOCAL lock_timeout = '5s';

CREATE TABLE app.atividades_extras (
    id              bigint GENERATED ALWAYS AS IDENTITY PRIMARY KEY,
    usuario_id      bigint      NOT NULL REFERENCES usuarios (id) ON DELETE CASCADE,
    texto           text        NOT NULL CHECK (length(btrim(texto)) BETWEEN 1 AND 300),
    inicio          date        NOT NULL,
    prazo           date        NOT NULL,
    criada_por      bigint      REFERENCES usuarios (id),
    criada_em       timestamptz NOT NULL DEFAULT now(),
    editada_por     bigint      REFERENCES usuarios (id),
    editada_em      timestamptz,
    sanada_em       date,                      -- o dia em que foi resolvida (a pessoa escolhe; padrão hoje)
    concluida_por   bigint      REFERENCES usuarios (id),
    concluida_em    timestamptz,               -- quando alguém tocou em "Feito"
    desfeita_por    bigint      REFERENCES usuarios (id),
    desfeita_em     timestamptz,               -- a última vez que voltou para aberta
    excluida_por    bigint      REFERENCES usuarios (id),
    excluida_em     timestamptz,
    CONSTRAINT atividades_extras_prazo_check CHECK (prazo >= inicio),
    CONSTRAINT atividades_extras_conclusao_check CHECK ((sanada_em IS NULL) = (concluida_em IS NULL))
);
CREATE INDEX atividades_extras_por_pessoa ON app.atividades_extras (usuario_id) WHERE excluida_em IS NULL;

GRANT SELECT ON app.atividades_extras TO labflow_app_web;

-- RLS no mesmo padrão da 143/146: o papel do app só enxerga (SELECT); quem grava são as funções SECURITY DEFINER (dono da tabela)
ALTER TABLE app.atividades_extras ENABLE ROW LEVEL SECURITY;
DROP POLICY IF EXISTS app_web ON app.atividades_extras;
CREATE POLICY app_web ON app.atividades_extras FOR SELECT TO labflow_app_web USING (true);

-- "Hoje" no fuso do laboratório
CREATE OR REPLACE FUNCTION app.atividade_extra_hoje() RETURNS date AS $$
    SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date
$$ LANGUAGE sql STABLE SET search_path = pg_catalog, pg_temp;

-- Criar ----------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.atividade_extra_criar(p_quem bigint, p_usuario_id bigint, p_texto text, p_inicio date, p_prazo date)
RETURNS jsonb AS $$
DECLARE
    v_texto  text := btrim(COALESCE(p_texto, ''));
    v_inicio date := COALESCE(p_inicio, app.atividade_extra_hoje());
    v_id     bigint;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    IF v_texto = '' THEN
        RAISE EXCEPTION 'Escreva o que fazer.';
    END IF;
    IF length(v_texto) > 300 THEN
        RAISE EXCEPTION 'O texto passa de 300 caracteres.';
    END IF;
    IF p_prazo IS NULL THEN
        RAISE EXCEPTION 'Diga a data limite.';
    END IF;
    IF p_prazo < v_inicio THEN
        RAISE EXCEPTION 'A data limite não pode ser antes da data de início.';
    END IF;
    IF NOT EXISTS (SELECT 1 FROM usuarios WHERE id = p_usuario_id AND excluido_em IS NULL) THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    INSERT INTO app.atividades_extras (usuario_id, texto, inicio, prazo, criada_por)
    VALUES (p_usuario_id, v_texto, v_inicio, p_prazo, p_quem) RETURNING id INTO v_id;
    RETURN jsonb_build_object('ok', true, 'id', v_id);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Editar ---------------------------------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.atividade_extra_editar(p_quem bigint, p_id bigint, p_texto text, p_inicio date, p_prazo date)
RETURNS jsonb AS $$
DECLARE
    v_texto text := btrim(COALESCE(p_texto, ''));
    a       app.atividades_extras;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    SELECT * INTO a FROM app.atividades_extras WHERE id = p_id AND excluida_em IS NULL FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Atividade extra não encontrada.';
    END IF;
    IF v_texto = '' THEN
        RAISE EXCEPTION 'Escreva o que fazer.';
    END IF;
    IF length(v_texto) > 300 THEN
        RAISE EXCEPTION 'O texto passa de 300 caracteres.';
    END IF;
    IF p_inicio IS NULL OR p_prazo IS NULL THEN
        RAISE EXCEPTION 'Diga a data de início e a data limite.';
    END IF;
    IF p_prazo < p_inicio THEN
        RAISE EXCEPTION 'A data limite não pode ser antes da data de início.';
    END IF;
    UPDATE app.atividades_extras SET texto = v_texto, inicio = p_inicio, prazo = p_prazo, editada_por = p_quem, editada_em = now()
    WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, quem)
    VALUES ('corrigido', 'atividades_extras', p_id,
            jsonb_build_object('texto', a.texto, 'inicio', a.inicio, 'prazo', a.prazo),
            jsonb_build_object('texto', v_texto, 'inicio', p_inicio, 'prazo', p_prazo), p_quem);
    RETURN jsonb_build_object('ok', true, 'id', p_id);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Excluir (esconde; a linha fica) --------------------------------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.atividade_extra_excluir(p_quem bigint, p_id bigint) RETURNS jsonb AS $$
DECLARE
    a app.atividades_extras;
BEGIN
    PERFORM tanque_exigir_cargo(p_quem, ARRAY['Admin']);
    SELECT * INTO a FROM app.atividades_extras WHERE id = p_id AND excluida_em IS NULL FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Atividade extra não encontrada.';
    END IF;
    UPDATE app.atividades_extras SET excluida_por = p_quem, excluida_em = now() WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, quem)
    VALUES ('excluido', 'atividades_extras', p_id,
            jsonb_build_object('usuario_id', a.usuario_id, 'texto', a.texto, 'inicio', a.inicio, 'prazo', a.prazo), p_quem);
    RETURN jsonb_build_object('ok', true, 'id', p_id);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Concluir ("Feito"): a própria pessoa ou Admin/Analista ---------------------------------------------------------------
CREATE OR REPLACE FUNCTION app.atividade_extra_concluir(p_quem bigint, p_id bigint, p_sanada date DEFAULT NULL) RETURNS jsonb AS $$
DECLARE
    v_cargo  text;
    v_sanada date := COALESCE(p_sanada, app.atividade_extra_hoje());
    a        app.atividades_extras;
BEGIN
    SELECT cargo INTO v_cargo FROM usuarios WHERE id = p_quem;
    IF v_cargo IS NULL THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT * INTO a FROM app.atividades_extras WHERE id = p_id AND excluida_em IS NULL FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Atividade extra não encontrada.';
    END IF;
    IF a.usuario_id <> p_quem AND v_cargo NOT IN ('Admin', 'Analista') THEN
        RAISE EXCEPTION 'Só a própria pessoa, o Analista ou o Admin dão a atividade extra como feita.';
    END IF;
    IF a.concluida_em IS NOT NULL THEN
        RAISE EXCEPTION 'Essa atividade extra já foi dada como feita.';
    END IF;
    IF v_sanada > app.atividade_extra_hoje() THEN
        RAISE EXCEPTION 'A data em que foi feita não pode ser no futuro.';
    END IF;
    IF v_sanada < a.inicio THEN
        RAISE EXCEPTION 'A data em que foi feita não pode ser antes do início da atividade.';
    END IF;
    UPDATE app.atividades_extras SET sanada_em = v_sanada, concluida_por = p_quem, concluida_em = now() WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', 'atividades_extras', p_id, jsonb_build_object('situacao', 'aberta'),
            jsonb_build_object('situacao', 'feita', 'sanada_em', v_sanada), 'feita', p_quem);
    RETURN jsonb_build_object('ok', true, 'id', p_id, 'sanada_em', v_sanada);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

-- Desfazer ("Desfazer" no aviso, "Reabrir" em Pessoas): volta para aberta ----------------------------------------------
CREATE OR REPLACE FUNCTION app.atividade_extra_desfazer(p_quem bigint, p_id bigint) RETURNS jsonb AS $$
DECLARE
    v_cargo text;
    a       app.atividades_extras;
BEGIN
    SELECT cargo INTO v_cargo FROM usuarios WHERE id = p_quem;
    IF v_cargo IS NULL THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT * INTO a FROM app.atividades_extras WHERE id = p_id AND excluida_em IS NULL FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Atividade extra não encontrada.';
    END IF;
    IF a.usuario_id <> p_quem AND v_cargo NOT IN ('Admin', 'Analista') THEN
        RAISE EXCEPTION 'Só a própria pessoa, o Analista ou o Admin reabrem a atividade extra.';
    END IF;
    IF a.concluida_em IS NULL THEN
        RAISE EXCEPTION 'Essa atividade extra já está aberta.';
    END IF;
    UPDATE app.atividades_extras SET sanada_em = NULL, concluida_por = NULL, concluida_em = NULL, desfeita_por = p_quem, desfeita_em = now()
    WHERE id = p_id;
    INSERT INTO historico_alteracoes (tipo, tabela, registro_id, antes, depois, motivo, quem)
    VALUES ('corrigido', 'atividades_extras', p_id, jsonb_build_object('situacao', 'feita', 'sanada_em', a.sanada_em),
            jsonb_build_object('situacao', 'aberta'), 'reaberta', p_quem);
    RETURN jsonb_build_object('ok', true, 'id', p_id);
END;
$$ LANGUAGE plpgsql SECURITY DEFINER SET search_path = public, app, pg_temp;

REVOKE EXECUTE ON FUNCTION app.atividade_extra_criar(bigint, bigint, text, date, date), app.atividade_extra_editar(bigint, bigint, text, date, date),
    app.atividade_extra_excluir(bigint, bigint), app.atividade_extra_concluir(bigint, bigint, date), app.atividade_extra_desfazer(bigint, bigint),
    app.atividade_extra_hoje() FROM PUBLIC;
GRANT EXECUTE ON FUNCTION app.atividade_extra_criar(bigint, bigint, text, date, date), app.atividade_extra_editar(bigint, bigint, text, date, date),
    app.atividade_extra_excluir(bigint, bigint), app.atividade_extra_concluir(bigint, bigint, date), app.atividade_extra_desfazer(bigint, bigint),
    app.atividade_extra_hoje() TO labflow_app_web;

COMMIT;
