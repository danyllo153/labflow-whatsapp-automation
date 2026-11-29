-- 111 - esterilizacao, material asseptico e branco do dia (fluxo laminar): quem fez de verdade (responsavel_id)
--
-- Pedido do Danyllo de 29/11/2026: ao salvar um ciclo, a tela deixa escolher "Quem fez" (a pessoa logada ja vem escolhida) para
-- ninguem precisar sair e entrar com outro nome. feita_por continua sendo quem estava logado (auditoria); responsavel_id e o
-- nome que vai no laudo e na lista do turno (coalesce(responsavel_id, feita_por)). Coluna nova, vazia nas linhas antigas.
-- Desfazer: 111_esterilizacao_responsavel_desfazer.sql. Aplicar depois de um backup (a LabFlow Lite ja guarda a copia em
-- dados\backup antes de migrar).

BEGIN;

ALTER TABLE app.esterilizacoes ADD COLUMN responsavel_id bigint REFERENCES usuarios (id);
ALTER TABLE app.material_asseptico ADD COLUMN responsavel_id bigint REFERENCES usuarios (id);
ALTER TABLE app.fluxo_laminar ADD COLUMN responsavel_id bigint REFERENCES usuarios (id);

COMMIT;
