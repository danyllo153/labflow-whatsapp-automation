"""N08 e N13: coleta de tanque do navio pela revisão, "recomendado para analisar" e tanque terra prévia × definitivo.

Pedido do Danyllo (02/12/2026). Sem migration: usa as tabelas das migrations 130, 131, 133 e 134 e a função `registrar_coleta` (042).
Tudo liberado para todos (ler = `ver_paginas`, gravar = `registrar_coleta`).

- Coleta de tanque do navio: navio + viagem pelo seletor; só tanques da REVISÃO ATUAL; viagem sem revisão = recusada. Cada tanque é
  uma coleta própria (2P e 2S = 2 coletas); o TT que encheu o tanque é só informação. A coleta grava `navio_viagem_id` e liga as
  amostras previstas do tanque (`navio_amostras.coleta_id`). Prévia e Confirmar, como as outras telas de coleta.
- Coleta de tanque terra: `tipo_tt` 'previa' ou 'definitivo' (obrigatório na coleta nova). Definitivo exige a viagem de destino e
  não exige revisão; prévia pode virar definitiva depois, uma única vez (quem e quando ficam no banco). Com revisão cadastrada, o TT
  é ligado aos tanques que ele encheu na hora. Migration 145: o destino também pode ser "navio que vai embarcar + viagem digitada"
  (sem revisão ainda); quando a viagem nasce (revisão 1), a coleta passa a apontar para ela e o TT liga aos tanques sozinho.
"""

import re
from datetime import date, timedelta
from typing import NamedTuple

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.rows import dict_row
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.destinos_analises import RegraDestino, analises_extras
from labflow_api.montagem_navio import eh_nfc
from labflow_api.permissoes import exigir
from labflow_api.rotas_admin import _recusa_do_banco
from labflow_api.rotas_apps_analise import Gravacao, _com_caixa_do_arquivo, _resposta, _tanques
from labflow_api.rotas_navios_revisao import (
    _como_entrada,
    _coletas_tt,
    _ligar_tt,
    _quadro_tt,
    _revisao_atual,
    _tanques_da_revisao,
    _viagem,
)

roteador = APIRouter(tags=["coleta de tanques (navio e terra)"])

SEM_REVISAO = "Esta viagem ainda não tem revisão: cadastre a revisão em Navios antes de coletar os tanques do navio."


def _nome_para_a_funcao(viagem: dict) -> str:
    """O texto "NOME VIAGEM" que a função do banco (042/137) separa de novo em nome e viagem (viagem com pelo menos um número)."""
    if not any(ch.isdigit() for ch in str(viagem["viagem"])):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"A viagem {viagem['viagem']} não tem número: a coleta de tanque precisa de pelo menos um número na viagem.",
        )
    return f"{viagem['navio']} {viagem['viagem']}"


# ------------------------------------------------------------------------------------------------ N08: coleta do navio
def _tem_item_nfc(tanque: dict) -> bool:
    """O tanque tem o item 129 (NFC) em QUALQUER dos itens. Cada item é dividido por "/" ("2001/129"); o número é o começo da parte
    e tem de ser seguido de espaço ou do fim ("129 SCL" vale; "129A" e "1290" não). Lê os itens, não o `produto` gravado."""
    for item in tanque["itens"]:
        for parte in (item or "").split("/"):
            m = re.match(r"\s*(\d+)(?=\s|$)", parte)
            if m and eh_nfc(m.group(1)):
                return True
    return False


def _disponiveis(con: psycopg.Connection, viagem_id: int) -> dict:
    v = _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    base = {"viagem_id": viagem_id, "navio": v["navio"], "viagem": v["viagem"], "situacao": v["situacao"]}
    if atual is None:
        return {**base, "tem_revisao": False, "revisao": None, "tanques": [], "tt": {"coletados": [], "faltando": []}}
    db = _tanques_da_revisao(con, atual["id"])
    coletados = {
        r["tq_navio"]: r
        for r in con.cursor(row_factory=dict_row).execute(
            """SELECT DISTINCT ON (a.tq_navio) a.tq_navio, a.coleta_id, c.data_coleta
               FROM app.navio_amostras a JOIN public.coletas c ON c.id = a.coleta_id
               WHERE a.viagem_id = %s AND a.coleta_id IS NOT NULL AND NOT a.fora_da_revisao_atual
               ORDER BY a.tq_navio, c.data_coleta DESC, a.id""",
            (viagem_id,),
        )
    }
    tanques = [
        {
            "codigo": r["tq_navio"],
            "produto": r["produto"],
            "item": "/".join(r["itens"]) or r["item"],
            "tt": "/".join(r["tts"]) or r["tt"],
            "destino": r["nome_destino"],
            "destino_cor": r["destino_cor"],
            "coletado": r["tq_navio"] in coletados,
            "data_coleta": coletados[r["tq_navio"]]["data_coleta"] if r["tq_navio"] in coletados else None,
        }
        for r in db
        # pedido do cliente (03/12): a lista de coleta mostra só os tanques com o item 129 (NFC); lê TODOS os itens do tanque
        # ("2001/129" aparece: mostrar a mais é mais seguro do que esconder um NFC)
        if not r["vazio"] and _tem_item_nfc(r)
    ]
    return {
        **base,
        "tem_revisao": True,
        "revisao": {"numero": atual["numero"], "data": atual["data_revisao"]},
        "tanques": tanques,
        "sem_nfc": not tanques,  # a revisão não tem nenhum tanque NFC (item 129): a tela mostra a mensagem
        "mensagem": None if tanques else "Esta revisão não tem tanques NFC (129).",
        "tt": _quadro_tt(_como_entrada(db), _coletas_tt(con, viagem_id)),
    }


@roteador.get("/analises/tanques-navio/viagens/{viagem_id}/coleta")
def tanques_para_coletar(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Os tanques NFC (item 129) da revisão atual (viram botões), o que já foi coletado e o quadro TT coletados × faltando (só leitura)."""
    return _disponiveis(con, viagem_id)


class ColetaNavio(BaseModel):
    viagem_id: int
    tanques: list[str] = Field(min_length=1, max_length=16)
    data: date
    coletado_por: str = Field(default="", max_length=60)
    previa: bool = True


@roteador.post("/analises/tanques-navio/coleta", response_model=Gravacao)
def registrar_coleta_navio(
    pedido: ColetaNavio,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    v = _viagem(con, pedido.viagem_id)
    atual = _revisao_atual(con, pedido.viagem_id)
    if atual is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, SEM_REVISAO)
    validos = {r["tq_navio"] for r in _tanques_da_revisao(con, atual["id"]) if not r["vazio"]}
    tanques = _tanques(" ".join(pedido.tanques))
    fora = [t for t in tanques if t not in validos]
    if fora:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, f"Tanque {', '.join(fora)} não está na revisão atual desta viagem."
        )
    nome = _nome_para_a_funcao(v)
    try:
        with con.transaction():
            r = con.execute(
                "SELECT registrar_coleta(%s, 'navio', %s, %s, %s, %s, %s)",
                (pessoa.usuario_id, nome, tanques, pedido.data, pedido.coletado_por or None, pedido.previa),
            ).fetchone()[0]
            if not pedido.previa:
                _ligar_coleta_a_viagem(con, pedido, v, tanques)
    except psycopg.errors.RaiseException as erro:
        raise _recusa_do_banco(erro) from None
    return _com_caixa_do_arquivo(con, _resposta(r, pedido.previa), nome)


def _ligar_coleta_a_viagem(con: psycopg.Connection, pedido: ColetaNavio, v: dict, tanques: list[str]) -> None:
    """Grava a viagem nas coletas recém-criadas e liga a elas as amostras previstas de cada tanque."""
    achadas = con.execute(
        """SELECT c.id, c.tanque FROM public.coletas c JOIN public.navios n ON n.id = c.navio_id
           WHERE c.origem = 'navio' AND c.data_coleta = %s AND c.tanque = ANY(%s)
             AND n.nome = %s AND n.viagem = %s AND c.navio_viagem_id IS NULL""",
        (pedido.data, tanques, v["navio"], v["viagem"]),
    ).fetchall()
    if len(achadas) != len(tanques):
        raise HTTPException(status.HTTP_409_CONFLICT, "Não foi possível ligar a coleta à viagem: nada foi gravado.")
    con.execute("UPDATE public.coletas SET navio_viagem_id = %s WHERE id = ANY(%s)", (pedido.viagem_id, [i for i, _ in achadas]))
    for cid, tq in achadas:
        con.execute(
            """UPDATE app.navio_amostras SET coleta_id = %s
               WHERE viagem_id = %s AND tq_navio = %s AND coleta_id IS NULL AND NOT fora_da_revisao_atual""",
            (cid, pedido.viagem_id, tq),
        )


def exigir_revisao_do_navio(con: psycopg.Connection, texto: str) -> None:
    """Rota antiga (navio digitado como "NOME VIAGEM"): coleta de tanque do navio só com a revisão da viagem cadastrada."""
    t = re.sub(r"\s+", " ", (texto or "").strip().upper())
    achou = re.search(r"\s([0-9A-Z]*\d[0-9A-Z]*)$", t)
    if achou and len(achou.group(1)) <= 12:
        nome, viagem = t[: achou.start()].strip(), achou.group(1)
    else:
        achou = re.search(r"\s*(\d+)$", t)
        nome, viagem = (t[: achou.start()].strip(), achou.group(1)) if achou else (t, "")
    tem = con.execute(
        """SELECT 1 FROM app.navio_viagens v JOIN app.navios_nossos n ON n.id = v.navio_id
           WHERE regexp_replace(v.viagem, '^0+(?=.)', '') = regexp_replace(%s, '^0+(?=.)', '')
             AND (n.nome = %s OR EXISTS (SELECT 1 FROM app.navio_nomes o WHERE o.navio_id = n.id AND o.nome = %s))
             AND EXISTS (SELECT 1 FROM app.navio_revisoes r WHERE r.viagem_id = v.id AND r.atual)""",
        (viagem, nome, nome),
    ).fetchone()
    if tem is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, SEM_REVISAO)


# ------------------------------------------------------------------------------------------------ N08: recomendado
@roteador.get("/analises/tanques-navio/viagens/{viagem_id}/recomendado")
def recomendado_para_analisar(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Tanques já coletados e ainda não analisados. NFC (item 129): Normal e Stress (Stress 24 h depois do Normal).
    FCOJ: as análises extras do destino (Coliformes, Howard, TAB individual)."""
    v = _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    base = {"viagem_id": viagem_id, "navio": v["navio"], "viagem": v["viagem"], "tanques": []}
    if atual is None:
        return base
    por_codigo = {r["tq_navio"]: r for r in _tanques_da_revisao(con, atual["id"])}
    linhas = con.cursor(row_factory=dict_row).execute(
        """SELECT a.tq_navio, a.tipo, a.numero, c.data_coleta,
                  (SELECT min(x.data_analise) FROM public.analises x WHERE x.coleta_id = a.coleta_id AND x.frasco = a.tipo) AS data_analise
           FROM app.navio_amostras a JOIN public.coletas c ON c.id = a.coleta_id
           WHERE a.viagem_id = %s AND a.coleta_id IS NOT NULL AND NOT a.fora_da_revisao_atual
           ORDER BY a.id""",
        (viagem_id,),
    ).fetchall()
    ordem = {k: i for i, k in enumerate(por_codigo)}
    grupos: dict[str, dict] = {}
    for a in linhas:
        if a["tq_navio"] not in por_codigo:
            continue
        g = grupos.setdefault(a["tq_navio"], {"normal": [], "stress": None, "data_coleta": a["data_coleta"]})
        item = {"numero": a["numero"], "analisada": a["data_analise"] is not None, "data_analise": a["data_analise"]}
        if a["tipo"] == "Stress":
            g["stress"] = item
        else:
            g["normal"].append(item)
    saida = []
    for codigo in sorted(grupos, key=lambda k: ordem.get(k, 999)):
        g, r = grupos[codigo], por_codigo[codigo]
        nfc = eh_nfc(r["item"])
        normal_ok = bool(g["normal"]) and all(n["analisada"] for n in g["normal"])
        recomendado: list[str] = []
        stress_a_partir = None
        if g["normal"] and not normal_ok:
            recomendado.append("Normal")
        if nfc and g["stress"] is not None and not g["stress"]["analisada"]:
            if normal_ok:
                stress_a_partir = min(n["data_analise"] for n in g["normal"]) + timedelta(days=1)
            recomendado.append("Stress")
        if not recomendado:
            continue
        regra = RegraDestino(grupo=r["destino_grupo"], tab_individual=bool(r["destino_tab"])) if r["nome_destino"] else None
        saida.append(
            {
                "codigo": codigo,
                "produto": r["produto"],
                "item": "/".join(r["itens"]) or r["item"],
                "destino": r["nome_destino"],
                "destino_cor": r["destino_cor"],
                "data_coleta": g["data_coleta"],
                "nfc": nfc,
                "recomendado": recomendado,
                "stress_a_partir": stress_a_partir,
                "extras": [] if nfc else analises_extras(regra, r["item"]),
            }
        )
    return {**base, "tanques": saida}


# ------------------------------------------------------------------------------------------------ N13: tanque terra
MAX_VIAGEM_SEM_REVISAO = 20
_PROIBIDO_VIAGEM = re.compile(r"[\x00-\x1f\x7f<>]")


class DestinoTT(NamedTuple):
    """Para onde vai a coleta de tanque terra NOVA: viagem cadastrada, ou navio + viagem digitada (sem revisão ainda), ou prévia."""

    viagem_id: int | None = None
    navio_id: int | None = None
    viagem_texto: str | None = None


def limpar_viagem_sem_revisao(texto: str | None) -> str:
    """A viagem digitada: sem espaço nas pontas, de 1 a 20 caracteres, sem < > nem caractere de controle (o banco repete a regra)."""
    t = (texto or "").strip()
    if not t or len(t) > MAX_VIAGEM_SEM_REVISAO or _PROIBIDO_VIAGEM.search(t):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Viagem: de 1 a {MAX_VIAGEM_SEM_REVISAO} caracteres, sem os sinais < e > nem quebra de linha.",
        )
    return t


def definir_tipo_da_coleta_terra(
    con: psycopg.Connection,
    tipo_tt: str | None,
    viagem_id: int | None,
    navio_id: int | None = None,
    viagem_texto: str | None = None,
) -> DestinoTT:
    """Valida o "prévia ou destino" da coleta de tanque terra NOVA. O destino é a viagem cadastrada OU navio + viagem digitada."""
    if tipo_tt not in ("previa", "definitivo"):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY, "Coleta de tanque terra: escolha o navio de destino ou marque Prévia."
        )
    sem_revisao = navio_id is not None or viagem_texto is not None
    if tipo_tt == "previa":
        if viagem_id is not None or sem_revisao:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Prévia não tem navio de destino: escolha um dos dois.")
        return DestinoTT()
    if viagem_id is not None and sem_revisao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha só um destino: navio atracado ou navio que vai embarcar.")
    if viagem_id is not None:
        _viagem(con, viagem_id)  # 404 se não existe
        return DestinoTT(viagem_id=viagem_id)
    if not sem_revisao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o navio e a viagem de destino do tanque terra.")
    if navio_id is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o navio que vai embarcar.")
    texto = limpar_viagem_sem_revisao(viagem_texto)
    achado = con.execute("SELECT ativo FROM app.navios_nossos WHERE id = %s", (navio_id,)).fetchone()
    if achado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
    if not achado[0]:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Navio desativado: reative em Nossos navios.")
    # se a viagem digitada já existe para o navio (a revisão já foi criada), o destino é ela mesma, sem esperar
    existente = con.execute(
        """SELECT id FROM app.navio_viagens
           WHERE navio_id = %s AND upper(regexp_replace(viagem, '^0+(?=.)', '')) = upper(regexp_replace(%s, '^0+(?=.)', ''))""",
        (navio_id, texto),
    ).fetchone()
    if existente:
        return DestinoTT(viagem_id=existente[0])
    return DestinoTT(navio_id=navio_id, viagem_texto=texto)


def gravar_tipo_da_coleta_terra(
    con: psycopg.Connection, pessoa: PessoaLogada, tanques: list[str], data: date, tipo_tt: str, destino: DestinoTT
) -> int:
    """Depois da função do banco: marca as coletas de terra recém-criadas e, com revisão, liga o TT aos tanques do navio."""
    ids = [
        i
        for (i,) in con.execute(
            """SELECT id FROM public.coletas WHERE origem = 'terra' AND data_coleta = %s AND tanque = ANY(%s)
                 AND tipo_tt IS NULL AND registrado_por = %s""",
            (data, tanques, pessoa.usuario_id),
        )
    ]
    if len(ids) != len(tanques):
        raise HTTPException(status.HTTP_409_CONFLICT, "Não foi possível marcar a coleta como prévia ou definitiva: nada foi gravado.")
    con.execute(
        "UPDATE public.coletas SET tipo_tt = %s, navio_viagem_id = %s, destino_navio_id = %s, destino_viagem_texto = %s WHERE id = ANY(%s)",
        (tipo_tt, destino.viagem_id, destino.navio_id, destino.viagem_texto, ids),
    )
    return _ligar_se_tiver_revisao(con, pessoa, destino.viagem_id)


def _ligar_se_tiver_revisao(con: psycopg.Connection, pessoa: PessoaLogada, viagem_id: int | None) -> int:
    if viagem_id is None:
        return 0
    atual = _revisao_atual(con, viagem_id)
    return _ligar_tt(con, viagem_id, atual["id"], pessoa) if atual else 0


class Definitiva(BaseModel):
    viagem_id: int | None = None
    # navio que vai embarcar (sem revisão ainda) + viagem digitada: a mesma regra do registro da coleta (migration 145)
    destino_navio_id: int | None = None
    destino_viagem: str | None = Field(default=None, max_length=200)


@roteador.post("/coletas/{coleta_id}/definitiva")
def virar_definitiva(
    coleta_id: int,
    corpo: Definitiva,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Prévia vira definitiva escolhendo o navio de destino. Acontece uma vez; quem e quando ficam registrados."""
    linha = con.execute("SELECT origem, tipo_tt FROM public.coletas WHERE id = %s", (coleta_id,)).fetchone()
    if linha is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Coleta não encontrada.")
    origem, tipo = linha
    if origem != "terra":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Só coleta de tanque terra tem prévia e definitivo.")
    if tipo == "definitivo":
        raise HTTPException(status.HTTP_409_CONFLICT, "Esta coleta já é definitiva.")
    if tipo != "previa":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Só coleta marcada como prévia vira definitiva.")
    destino = definir_tipo_da_coleta_terra(con, "definitivo", corpo.viagem_id, corpo.destino_navio_id, corpo.destino_viagem)
    with con.transaction():
        # AND tipo_tt = 'previa': dois pedidos juntos não trocam o destino (o segundo não muda linha nenhuma)
        mudou = con.execute(
            """UPDATE public.coletas SET tipo_tt = 'definitivo', navio_viagem_id = %s, destino_navio_id = %s, destino_viagem_texto = %s,
                      virou_definitiva_por = %s WHERE id = %s AND tipo_tt = 'previa'""",
            (destino.viagem_id, destino.navio_id, destino.viagem_texto, pessoa.usuario_id, coleta_id),
        ).rowcount
        if mudou == 0:
            raise HTTPException(status.HTTP_409_CONFLICT, "Esta coleta já é definitiva.")
        ligadas = _ligar_se_tiver_revisao(con, pessoa, destino.viagem_id)
    return {"coleta_id": coleta_id, "tipo_tt": "definitivo", "viagem_id": destino.viagem_id, "sem_revisao": destino.navio_id is not None, "ligadas": ligadas}
