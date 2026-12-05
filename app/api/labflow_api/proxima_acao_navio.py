"""S10: a próxima ação de uma viagem de navio, para o cartão da aba Navios (função pura, sem banco, sem rota).

Entrada: as contagens que a rota de viagens já calcula (amostras previstas pela revisão atual, coletadas e analisadas).
Saída: uma frase curta com o que falta ("faltam 3 coletas"), ou "Concluída" quando tudo foi feito.
Quando coletas e análises dos tanques estão em dia, entra o detalhe por composta do embarque (TAB, inclusive o individual 1x1,
Coliformes e Howard): "Falta TAB da composta #12 (+3)". O banco diz quais compostas ainda não têm o teste; a ordem de urgência é daqui.
"""

from collections.abc import Iterable

# a ordem em que o laboratório precisa agir: TAB (espalhar no mesmo dia), depois Coliformes, depois Howard
_URGENCIA = {"TAB": 0, "COLIFORMES": 1, "HOWARD": 2}
_NOME = {"TAB": "TAB", "COLIFORMES": "Coliformes", "HOWARD": "Howard"}


def _plural(n: int, singular: str, plural: str) -> str:
    return f"falta 1 {singular}" if n == 1 else f"faltam {n} {plural}"


def _texto_composta(pendentes: Iterable[tuple[str, int]]) -> str | None:
    """`pendentes` = (análise, id da composta). Devolve o mais urgente e quantas outras faltam, ou None se não falta nada."""
    ordenadas = sorted(set(pendentes), key=lambda p: (_URGENCIA.get(p[0], 9), p[1]))
    if not ordenadas:
        return None
    analise, composta = ordenadas[0]
    texto = f"Falta {_NOME.get(analise, analise)} da composta #{composta}"
    return texto + (f" (+{len(ordenadas) - 1})" if len(ordenadas) > 1 else "")


def proxima_acao(
    situacao: str, tem_revisao: bool, amostras: int, coletadas: int, analisadas: int, pendentes: Iterable[tuple[str, int]] = ()
) -> str:
    if situacao != "em andamento":
        return "Viagem encerrada"
    if not tem_revisao:
        return "Falta subir a revisão do navio"
    if amostras <= 0:
        return "A revisão não tem amostras: confira os tanques"
    sem_coleta = max(amostras - coletadas, 0)
    if sem_coleta:
        return _plural(sem_coleta, "coleta", "coletas")
    sem_analise = max(amostras - analisadas, 0)
    if sem_analise:
        return _plural(sem_analise, "análise", "análises")
    return _texto_composta(pendentes) or "Concluída"


_ZEROS = r"'^0+(?=.)'"

# As compostas do embarque de cada viagem pela mesma regra do filtro das páginas TAB/Coliformes (testes_por_navio): `embarques.navio_viagem_id`
# ou, nos antigos sem ligação, o nome do navio (atual, antigo ou apelido) + a viagem. Pendente = análise esperada pela composta
# (composta_analises, 149: marca da composta, ou Coliformes + Howard nas sem marca) sem teste dessa análise e não apagada (146).
SQL_PENDENTES = rf"""
WITH v AS (
  SELECT vi.id, vi.navio_id, regexp_replace(vi.viagem, {_ZEROS}, '') AS viagem FROM app.navio_viagens vi WHERE vi.id = ANY(%s)
), n0 AS (
  SELECT v.id AS viagem_id, v.viagem, x.nome FROM v JOIN app.navios_nossos x ON x.id = v.navio_id
  UNION SELECT v.id, v.viagem, o.nome FROM v JOIN app.navio_nomes o ON o.navio_id = v.navio_id
), nomes AS (
  SELECT viagem_id, viagem, nome FROM n0
  UNION SELECT n0.viagem_id, n0.viagem, a.apelido FROM n0 JOIN public.navio_apelidos a ON a.nome = n0.nome
), emb AS (
  SELECT e.navio_viagem_id AS viagem_id, e.id AS embarque_id FROM public.embarques e WHERE e.navio_viagem_id IN (SELECT id FROM v)
  UNION SELECT m.viagem_id, e.id FROM public.embarques e JOIN public.navios nv ON nv.id = e.navio_id
        JOIN nomes m ON m.nome = upper(trim(nv.nome)) AND m.viagem = regexp_replace(trim(nv.viagem), {_ZEROS}, '')
        WHERE e.navio_viagem_id IS NULL
)
SELECT DISTINCT emb.viagem_id, a.analise, c.id AS composta_id
FROM emb
JOIN public.compostas c ON c.embarque_id = emb.embarque_id
CROSS JOIN LATERAL unnest(public.composta_analises(c.id)) AS a(analise)
WHERE NOT EXISTS (SELECT 1 FROM public.testes t WHERE t.composta_id = c.id AND t.tipo = a.analise)
  AND NOT EXISTS (SELECT 1 FROM public.compostas_ocultas o WHERE o.composta_id = c.id AND o.tipo = a.analise)
"""


def pendencias_por_viagem(con, viagem_ids: list[int]) -> dict[int, list[tuple[str, int]]]:
    """viagem -> [(análise, id da composta)] das compostas do embarque que ainda não têm o teste. Os ids vão por parâmetro do SQL."""
    saida: dict[int, list[tuple[str, int]]] = {}
    if not viagem_ids:
        return saida
    for viagem_id, analise, composta_id in con.execute(SQL_PENDENTES, (viagem_ids,)):
        saida.setdefault(viagem_id, []).append((analise, composta_id))
    return saida
