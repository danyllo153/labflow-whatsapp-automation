-- Desfaz a 111: a coluna sai (o responsavel escolhido se perde; os registros ficam com quem estava logado). Backup antes.
BEGIN;
ALTER TABLE app.fluxo_laminar DROP COLUMN responsavel_id;
ALTER TABLE app.material_asseptico DROP COLUMN responsavel_id;
ALTER TABLE app.esterilizacoes DROP COLUMN responsavel_id;
COMMIT;
