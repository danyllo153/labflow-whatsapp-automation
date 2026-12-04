-- 147 — app: navio desativado com viagem EM ANDAMENTO e revisão atual volta a ficar ativo (bug do cliente, 04/12/2026)
-- Desfazer: 147_app_reativar_navio_viagem_aberta_desfazer.sql (desativa só os navios que esta migration reativou). Idempotente.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 147_app_reativar_navio_viagem_aberta.sql
--
-- Problema: o cliente reabriu a viagem/revisão, mas o navio dela seguia desativado em "Nossos navios", e o seletor "Navio"
-- (Embarque › Registrar, Coletas › Tanque navio...) só lista navio ativo. O app novo reativa o navio ao reabrir a viagem;
-- esta migration conserta quem já ficou assim: só reativa o navio que tem viagem em andamento COM revisão atual. Nada é apagado.
-- Antes de reativar, guarda os ids em app.backup_147_navios_reativados (é o que o desfazer usa).
BEGIN;
SET LOCAL lock_timeout = '3s';

CREATE TABLE IF NOT EXISTS app.backup_147_navios_reativados (
    navio_id     bigint PRIMARY KEY,
    reativado_em timestamptz NOT NULL DEFAULT now()
);

INSERT INTO app.backup_147_navios_reativados (navio_id)
SELECT n.id FROM app.navios_nossos n
 WHERE NOT n.ativo
   AND EXISTS (SELECT 1 FROM app.navio_viagens v JOIN app.navio_revisoes r ON r.viagem_id = v.id AND r.atual
                WHERE v.navio_id = n.id AND v.situacao = 'em andamento')
ON CONFLICT (navio_id) DO NOTHING;

UPDATE app.navios_nossos n SET ativo = true
 WHERE NOT n.ativo
   AND EXISTS (SELECT 1 FROM app.navio_viagens v JOIN app.navio_revisoes r ON r.viagem_id = v.id AND r.atual
                WHERE v.navio_id = n.id AND v.situacao = 'em andamento');
COMMIT;
