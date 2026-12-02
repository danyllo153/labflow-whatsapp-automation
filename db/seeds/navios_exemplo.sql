-- Navio fictício para demonstração e testes (só "Navio Exemplo": nenhum navio, viagem, load ou destino real). Idempotente.
-- Depende das migrations 130 e 131. Não faz parte do banco de teste padrão; aplique à mão quando quiser ver a tela.
BEGIN;

INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO EXEMPLO') ON CONFLICT (nome) DO NOTHING;

INSERT INTO app.navio_viagens (navio_id, viagem, destino, sigla)
SELECT id, '901', 'PORTO EXEMPLO', 'PEX' FROM app.navios_nossos WHERE nome = 'NAVIO EXEMPLO'
ON CONFLICT (navio_id, viagem) DO NOTHING;

COMMIT;
