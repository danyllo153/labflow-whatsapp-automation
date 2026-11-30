-- 110 — bot: guardar quem registrou cada item do arquivo (contra-amostra)
--
-- Pedido do Danyllo de 29/11/2026: o banco passa a saber quem registrou cada item do arquivo, para os laudos de contra-amostra
-- (e o que mais precisar de "quem fez") não dependerem só de quem imprimiu a folha. Só colunas novas, vazias nas linhas
-- antigas: nada some e nenhuma função ou visão muda.
--  * arquivo_amostras (pote de NFC e bag dos tanques): registrado_por vem da coleta (coletas.registrado_por), na carga das
--    linhas antigas e, por gatilho, em toda linha nova (as funções que inserem não precisam mudar);
--  * arquivo_navios (a caixa do navio): registrado_por fica vazio e pode ser preenchido por quem reservar a caixa;
--  * arquivo_recebimento já tem registrado_por (105).
-- Faixa do bot (100–149). Desfazer: 110_arquivo_registrado_por_desfazer.sql. Aplicar com o administrador do banco, depois de um
-- backup (a LabFlow Lite já guarda a cópia em dados\backup antes de migrar):
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 110_arquivo_registrado_por.sql

BEGIN;

ALTER TABLE arquivo_amostras ADD COLUMN registrado_por bigint REFERENCES usuarios (id);
ALTER TABLE arquivo_navios ADD COLUMN registrado_por bigint REFERENCES usuarios (id);

UPDATE arquivo_amostras a SET registrado_por = c.registrado_por FROM coletas c WHERE c.id = a.coleta_id AND a.registrado_por IS NULL;

CREATE OR REPLACE FUNCTION arquivo_amostra_quem() RETURNS trigger AS $$
BEGIN
    IF NEW.registrado_por IS NULL THEN
        SELECT c.registrado_por INTO NEW.registrado_por FROM coletas c WHERE c.id = NEW.coleta_id;
    END IF;
    RETURN NEW;
END;
$$ LANGUAGE plpgsql SET search_path = public, pg_temp;

CREATE TRIGGER arquivo_amostra_quem BEFORE INSERT ON arquivo_amostras FOR EACH ROW EXECUTE FUNCTION arquivo_amostra_quem();

COMMIT;
