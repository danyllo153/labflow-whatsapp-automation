"""Filtro por navio e viagem nas páginas TAB e Coliformes (N12, P15). Sem migration: só lê o que a 131 já criou.

Os testes que entram no navio (e na viagem) escolhidos:
  * embarque: a composta (ou a amostra A1, A2...) do embarque da viagem, ligado por `navio_viagem_id` (migration 131);
  * coleta de navio e tanque terra definitivo: a coleta ligada à viagem pelo mesmo campo;
  * os antigos sem ligação (`navio_viagem_id` nulo) entram quando o navio e a viagem escritos neles batem com os da viagem, pelo nome
    atual, por um nome antigo ou por um apelido (a mesma regra de `app.navio_ligar_antigas`; zeros à esquerda da viagem não contam);
  * os resultados importados por planilha (teste_id negativo) só guardam o texto "NAVIO VIAGEM L1 F1": casam pelo mesmo nome + viagem.
Quem já está ligado a OUTRA viagem nunca entra pelo nome. O navio e a viagem chegam como número e vão por parâmetro do SQL.
"""

import psycopg

# cinco partes (viagens do filtro, nomes, embarques, coletas) e a junção com os testes; os 4 %s são os da CTE `v`
_ZEROS = r"'^0+(?=.)'"

CONDICAO_NAVIO = rf"""teste_id IN (
 WITH v AS (
   SELECT vi.id, vi.navio_id, regexp_replace(vi.viagem, {_ZEROS}, '') AS viagem
   FROM app.navio_viagens vi
   WHERE (%s::bigint IS NULL OR vi.id = %s) AND (%s::bigint IS NULL OR vi.navio_id = %s)
 ), n0 AS (
   SELECT v.id AS viagem_id, v.viagem, x.nome FROM v JOIN app.navios_nossos x ON x.id = v.navio_id
   UNION SELECT v.id, v.viagem, o.nome FROM v JOIN app.navio_nomes o ON o.navio_id = v.navio_id
 ), nomes AS (
   SELECT viagem_id, viagem, nome FROM n0
   UNION SELECT n0.viagem_id, n0.viagem, a.apelido FROM n0 JOIN public.navio_apelidos a ON a.nome = n0.nome
 ), emb AS (
   SELECT e.id FROM public.embarques e WHERE e.navio_viagem_id IN (SELECT id FROM v)
   UNION SELECT e.id FROM public.embarques e JOIN public.navios nv ON nv.id = e.navio_id
         JOIN nomes m ON m.nome = upper(trim(nv.nome)) AND m.viagem = regexp_replace(trim(nv.viagem), {_ZEROS}, '')
         WHERE e.navio_viagem_id IS NULL
 ), col AS (
   SELECT c.id FROM public.coletas c WHERE c.navio_viagem_id IN (SELECT id FROM v)
   UNION SELECT c.id FROM public.coletas c JOIN public.navios nv ON nv.id = c.navio_id
         JOIN nomes m ON m.nome = upper(trim(nv.nome)) AND m.viagem = regexp_replace(trim(nv.viagem), {_ZEROS}, '')
         WHERE c.origem = 'navio' AND c.navio_viagem_id IS NULL
 )
 SELECT t.id FROM public.testes t
   LEFT JOIN public.testes pai ON pai.id = t.teste_pai_id
   LEFT JOIN public.compostas c ON c.id = COALESCE(t.composta_id, pai.composta_id)
   LEFT JOIN public.embarque_amostras ea ON ea.id = t.embarque_amostra_id
  WHERE c.embarque_id IN (SELECT id FROM emb) OR ea.embarque_id IN (SELECT id FROM emb) OR t.coleta_id IN (SELECT id FROM col)
 UNION ALL
 SELECT -ri.id FROM app.resultados_importados ri
   CROSS JOIN LATERAL (SELECT regexp_match(
       regexp_replace(upper(trim(ri.navio_fase)), '\s+L\s*[0-9]+\s*F\s*[0-9]+$', ''), '^(.*\S)\s+(\S+)$') AS p) q
   JOIN nomes m ON m.nome = q.p[1] AND m.viagem = regexp_replace(q.p[2], {_ZEROS}, '')
  WHERE ri.origem = 'Embarque' AND ri.navio_fase IS NOT NULL
)"""


def valores(navio_id: int | None, viagem_id: int | None) -> tuple[int | None, ...]:
    return (viagem_id, viagem_id, navio_id, navio_id)


def rotulos(con: psycopg.Connection, navio_id: int | None, viagem_id: int | None) -> tuple[str | None, str | None]:
    """Nome do navio e da viagem, para dizer no Excel e na impressão o que foi filtrado."""
    navio = viagem = None
    if viagem_id is not None:
        linha = con.execute(
            "SELECT n.nome, v.viagem FROM app.navio_viagens v JOIN app.navios_nossos n ON n.id = v.navio_id WHERE v.id = %s", (viagem_id,)
        ).fetchone()
        if linha:
            navio, viagem = linha
    if navio is None and navio_id is not None:
        linha = con.execute("SELECT nome FROM app.navios_nossos WHERE id = %s", (navio_id,)).fetchone()
        navio = linha[0] if linha else None
    return navio, viagem
