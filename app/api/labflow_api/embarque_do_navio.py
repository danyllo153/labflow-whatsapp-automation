"""Quem coleta e quem lança o resultado de cada tanque do navio (planta, painel do tanque, Amostras e cartão da viagem).

Regra do usuário (14/12/2026):
  * só os tanques de item 129 (NFC) são coletados por nós no navio: para eles a situação é Falta coletar -> Coletada -> Analisada;
  * os de item diferente de 129 chegam ao laboratório por outro caminho. Nunca mostram "Falta coletar": mostram **Falta analisar**
    e passam a **Analisado** sozinhos quando o resultado é lançado no Embarque FCOJ.

O "129" já existe em `montagem_navio.ITEM_NFC` (usado em destinos e previsão): é reaproveitado aqui, sem constante nova.

Ligação com o Embarque FCOJ (a mesma que o app já usa para as compostas e para o filtro por navio, sem migration):
  * o embarque é da viagem: `embarques.navio_viagem_id` (131) ou, nos antigos sem ligação, o nome do navio (atual, antigo ou apelido)
    + a viagem (zeros à esquerda não contam);
  * o tanque é o da revisão atual: linha (`L08` -> 8) e fase iguais às do embarque, e pelo menos um load do tanque (com o mesmo item)
    entre os loads do embarque (`embarque_loads`, 102);
  * resultado lançado: toda amostra (A1, A2...) desse embarque tem ao menos uma contagem (C.T 48h, B.L 72h ou B.L 120h) lançada,
    a mesma regra do "Analisada" da coleta própria (basta existir resultado).
"""

import re
from collections.abc import Iterable

import psycopg
from psycopg.rows import dict_row

from labflow_api.montagem_navio import eh_nfc

SITUACAO_FALTA_COLETAR = "Falta coletar"
SITUACAO_FALTA_ANALISAR = "Falta analisar"
SITUACAO_ANALISADO = "Analisado"

_ZEROS = r"'^0+(?=.)'"

_SQL_EMBARQUES = rf"""
WITH v AS (
  SELECT vi.id, vi.navio_id, regexp_replace(vi.viagem, {_ZEROS}, '') AS viagem FROM app.navio_viagens vi WHERE vi.id = %s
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
)
SELECT e.id, e.linha, e.fase,
       coalesce((SELECT array_agg(upper(l.numero) || '|' || upper(i.codigo)) FROM public.embarque_loads el
                 JOIN public.loads l ON l.id = el.load_id JOIN public.itens i ON i.id = l.item_id WHERE el.embarque_id = e.id), '{{}}') AS loads,
       (SELECT count(*) FROM public.embarque_amostras ea WHERE ea.embarque_id = e.id) AS amostras,
       (SELECT count(*) FROM public.embarque_amostras ea WHERE ea.embarque_id = e.id
          AND EXISTS (SELECT 1 FROM public.contagens c WHERE c.embarque_amostra_id = ea.id)) AS com_resultado
FROM public.embarques e WHERE e.id IN (SELECT id FROM emb)
"""


def coletado_no_navio(item: object) -> bool:
    """True = tanque coletado por nós no navio (item 129). False = chega por outro caminho; o resultado vem do Embarque FCOJ."""
    return eh_nfc(item)


def _chave(valor: object) -> str:
    return re.sub(r"[^0-9A-Za-z]", "", str(valor or "")).upper()


def _numero(valor: object) -> int | None:
    """"L08" -> 8; "2" -> 2; sem número -> None."""
    m = re.search(r"\d+", str(valor or ""))
    return int(m.group()) if m else None


def tanques_analisados(con: psycopg.Connection, viagem_id: int, tanques: Iterable[dict]) -> set[str]:
    """Códigos (`tq_navio`) dos tanques da revisão cujo resultado já foi lançado no Embarque FCOJ.

    `tanques`: dicts com `tq_navio`, `loads`, `item`/`itens`, `linha` e `fase` (o formato de `_tanques_da_revisao`)."""
    embarques = con.cursor(row_factory=dict_row).execute(_SQL_EMBARQUES, (viagem_id,)).fetchall()
    por_local: dict[tuple[int | None, int | None], list[dict]] = {}
    for e in embarques:
        por_local.setdefault((e["linha"], e["fase"]), []).append(e)
    saida: set[str] = set()
    for t in tanques:
        if coletado_no_navio(t.get("item")):
            continue
        linha, fase = _numero(t.get("linha")), t.get("fase")
        loads = {_chave(x) for x in (t.get("loads") or []) if _chave(x)}
        itens = {_chave(x) for x in ((t.get("itens") or []) or [t.get("item")]) if _chave(x)}
        if linha is None or fase is None or not loads:
            continue
        for e in por_local.get((linha, int(fase)), []):
            ligado = False
            for par in e["loads"]:
                numero, _, item = par.partition("|")
                if _chave(numero) in loads and (not itens or _chave(item) in itens):
                    ligado = True
                    break
            if ligado and e["amostras"] > 0 and e["com_resultado"] == e["amostras"]:
                saida.add(t["tq_navio"])
                break
    return saida


def situacao_do_tanque(item: object, *, analisada_na_coleta: bool, coletada: bool, analisado_no_embarque: bool) -> str:
    """Situação da amostra de um tanque (nunca a de "Fora da revisão atual", que quem chama resolve antes)."""
    if coletado_no_navio(item):
        return "Analisada" if analisada_na_coleta else ("Coletada" if coletada else SITUACAO_FALTA_COLETAR)
    if analisada_na_coleta or analisado_no_embarque:
        return SITUACAO_ANALISADO
    return "Coletada" if coletada else SITUACAO_FALTA_ANALISAR


def ajustar_contagens(con: psycopg.Connection, viagem_id: int, revisao_tanques: list[dict], contagens: dict) -> dict:
    """Cartão da viagem ("faltam N coletas"): amostra de tanque que não é 129 não é coletada por nós, então conta como coletada;
    conta como analisada quando o resultado já foi lançado no Embarque FCOJ. `contagens`: amostras, coletadas, analisadas."""
    nao_129 = {t["tq_navio"] for t in revisao_tanques if not t["vazio"] and not coletado_no_navio(t["item"])}
    if not nao_129:
        return contagens
    feitos = tanques_analisados(con, viagem_id, revisao_tanques)
    linhas = con.execute(
        """SELECT a.tq_navio, a.coleta_id IS NOT NULL,
                  EXISTS (SELECT 1 FROM public.analises x WHERE x.coleta_id = a.coleta_id AND x.frasco = a.tipo)
           FROM app.navio_amostras a WHERE a.viagem_id = %s AND NOT a.fora_da_revisao_atual AND a.tq_navio = ANY(%s)""",
        (viagem_id, list(nao_129)),
    ).fetchall()
    coletadas, analisadas = contagens["coletadas"], contagens["analisadas"]
    for tq, coletada, analisada in linhas:
        if not coletada:
            coletadas += 1
        if tq in feitos and not analisada:
            analisadas += 1
    return {**contagens, "coletadas": coletadas, "analisadas": analisadas}
