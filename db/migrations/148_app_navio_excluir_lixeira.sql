-- 148 — Nossos navios: "Excluir navio" (excluir de vez) passa pela Lixeira (112): o navio e as viagens/revisões vazias dele saem
-- das tabelas e ficam 30 dias na foto da Lixeira, de onde qualquer pessoa restaura. A API só chama quando o navio NÃO tem amostra,
-- coleta, análise, embarque, caixa, água de consumo ou anexo registrado (409 com a sugestão de desativar).
-- Só ADD (depende da 113, coluna junto): registra o tipo 'navios_nossos' em app.lixeira_tipos (o fecho de chaves estrangeiras da 112 acha viagens, revisões,
-- tanques, nomes antigos e contra amostras sozinho). Desfazer: 148_app_navio_excluir_lixeira_desfazer.sql. Idempotente.
--   psql -U $POSTGRES_USER -d labflow -v ON_ERROR_STOP=1 -f 148_app_navio_excluir_lixeira.sql
BEGIN;
SET LOCAL lock_timeout = '3s';

-- "junto" (113): as tabelas que saem com o navio mesmo sem ON DELETE CASCADE. Coletas, embarques, caixas, água e anexos NÃO estão na
-- lista: se algum aparecer, a Lixeira recusa (segunda trava, além da conferência da API).
INSERT INTO app.lixeira_tipos (tipo, tabela, tela, rotulo, junto) VALUES
 ('navios_nossos', 'app.navios_nossos', 'Nossos navios', $r$'Navio ' || t.nome$r$,
  ARRAY['app.navio_nomes', 'app.navio_viagens', 'app.navio_revisoes', 'app.navio_revisao_tanques', 'app.navio_amostras',
        'app.navio_contra_amostras', 'app.navio_tt_ligacoes'])
ON CONFLICT (tipo) DO NOTHING;

COMMIT;
