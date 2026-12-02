-- 122 - Admin > Usuarios (Lite): editar o nome e excluir (P05 da leva 02/12)
--
-- Excluir NUNCA apaga a linha de `usuarios`: so marca `excluido_em`/`excluido_por`. Assim lancamentos, laudos e historico
-- continuam apontando para a pessoa e mostrando o nome dela (decisao do Danyllo, 02/12). A pessoa some da lista de Pessoas e
-- da tela de entrar, e o cookie antigo dela deixa de valer (o app confere `excluido_em` a cada chamada).
-- O papel do app (labflow_app_web) so le `usuarios`; por isso editar o nome e excluir sao duas funcoes (SECURITY DEFINER) que
-- so mexem nessas colunas. Nao mudam cargo nem telefone. cadastrar_usuario e trocar_cargo NAO mudam.
-- Idempotente. Desfazer: 122_lite_usuarios_editar_excluir_desfazer.sql. Aplicar com o usuario dono do banco (lfadmin na Lite).

BEGIN;

ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS excluido_em  timestamptz;
ALTER TABLE usuarios ADD COLUMN IF NOT EXISTS excluido_por bigint REFERENCES usuarios (id);

-- editar o nome: mesmas regras do cadastro (087): ate 40 caracteres e sem < > ;
CREATE OR REPLACE FUNCTION public.lite_editar_nome_usuario(p_id bigint, p_nome text, p_quem bigint) RETURNS usuarios
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v_nome text := NULLIF(trim(COALESCE(p_nome, '')), '');
    v      usuarios;
BEGIN
    PERFORM usuario_exigir_admin(p_quem);  -- só cargo Admin no banco (como 031/035)
    IF NOT EXISTS (SELECT 1 FROM app.credenciais c JOIN usuarios u ON u.id = c.usuario_id
                    WHERE u.id = p_quem AND c.acesso_ativo AND u.excluido_em IS NULL) THEN
        RAISE EXCEPTION 'Quem pede precisa ter acesso ativo.';
    END IF;
    IF v_nome IS NULL THEN
        RAISE EXCEPTION 'Escreva o nome da pessoa.';
    END IF;
    IF char_length(v_nome) > 40 THEN
        RAISE EXCEPTION 'Nome muito longo (máximo 40 letras).';
    END IF;
    IF v_nome ~ '[<>;[:cntrl:]]' THEN
        RAISE EXCEPTION 'Nome inválido: não use < > ; no nome.';
    END IF;
    SELECT * INTO v FROM usuarios WHERE id = p_id AND excluido_em IS NULL
       AND NOT (telefone = '5500000000001' AND nome = 'Administrador') FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    UPDATE usuarios SET nome = v_nome WHERE id = v.id RETURNING * INTO v;
    RETURN v;
END;
$function$;

-- excluir: marca, nao apaga. Nao exclui a si mesmo nem o ultimo com acesso ativo.
CREATE OR REPLACE FUNCTION public.lite_excluir_usuario(p_id bigint, p_quem bigint) RETURNS usuarios
LANGUAGE plpgsql
SECURITY DEFINER
SET search_path TO 'public', 'pg_temp'
AS $function$
DECLARE
    v      usuarios;
    v_ativos int;
BEGIN
    PERFORM usuario_exigir_admin(p_quem);  -- só cargo Admin no banco (como 031/035)
    IF NOT EXISTS (SELECT 1 FROM app.credenciais c JOIN usuarios u ON u.id = c.usuario_id
                    WHERE u.id = p_quem AND c.acesso_ativo AND u.excluido_em IS NULL) THEN
        RAISE EXCEPTION 'Quem pede precisa ter acesso ativo.';
    END IF;
    IF p_id = p_quem THEN
        RAISE EXCEPTION 'Você não pode excluir a si mesmo.';
    END IF;
    PERFORM pg_advisory_xact_lock(60, hashtext('pessoas'));
    SELECT * INTO v FROM usuarios WHERE id = p_id AND excluido_em IS NULL
       AND NOT (telefone = '5500000000001' AND nome = 'Administrador') FOR UPDATE;
    IF NOT FOUND THEN
        RAISE EXCEPTION 'Pessoa não encontrada.';
    END IF;
    SELECT count(*) INTO v_ativos FROM app.credenciais c JOIN usuarios u ON u.id = c.usuario_id
     WHERE c.acesso_ativo AND u.excluido_em IS NULL AND u.id <> p_id
       AND NOT (u.telefone = '5500000000001' AND u.nome = 'Administrador');
    IF v_ativos < 1 THEN
        RAISE EXCEPTION 'Não dá para excluir a última pessoa com acesso ativo.';
    END IF;
    UPDATE usuarios SET excluido_em = now(), excluido_por = p_quem WHERE id = v.id RETURNING * INTO v;
    RETURN v;
END;
$function$;

REVOKE ALL ON FUNCTION public.lite_editar_nome_usuario(bigint, text, bigint) FROM PUBLIC;
REVOKE ALL ON FUNCTION public.lite_excluir_usuario(bigint, bigint) FROM PUBLIC;
GRANT EXECUTE ON FUNCTION public.lite_editar_nome_usuario(bigint, text, bigint) TO labflow_app_web;
GRANT EXECUTE ON FUNCTION public.lite_excluir_usuario(bigint, bigint) TO labflow_app_web;

COMMIT;
