-- 138 (final14, 03/12/2026): conserta o CHECK de app.navio_revisoes.nome_arquivo criado na 130.
-- A 130 usava a expressão '[/\]', que no PostgreSQL é inválida ("brackets [] not balanced"): toda revisão enviada por PDF/.docx
-- (nome_arquivo preenchido) dava erro 500. Aqui o CHECK quebrado sai e entra um válido: até 255 caracteres, sem "/", sem "\" e
-- sem caractere de controle. Não edita a 130. Idempotente (pode rodar de novo).
BEGIN;

ALTER TABLE app.navio_revisoes DROP CONSTRAINT IF EXISTS navio_revisoes_nome_arquivo_check;
ALTER TABLE app.navio_revisoes DROP CONSTRAINT IF EXISTS navio_revisoes_nome_arquivo_valido;
ALTER TABLE app.navio_revisoes ADD CONSTRAINT navio_revisoes_nome_arquivo_valido
    CHECK (nome_arquivo IS NULL OR (char_length(nome_arquivo) <= 255
                                    AND nome_arquivo !~ '[[:cntrl:]/]'
                                    AND position(chr(92) IN nome_arquivo) = 0));

COMMIT;
