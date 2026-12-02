"""Tanquinhos de FCOJ (Contagem e B.L) e Swab SRK (C.T e B.L, diluição 1 por padrão): registrar e ler.

Pedidos P18 e P19 do Danyllo (leva de 02/12/2026, tarefa C19; tabelas da migration 124). As duas telas ficam no menu
Análises FCOJ, junto de Recebimento e Embarque FCOJ.

Regras:
- cada amostra tem identificação (texto livre), data da coleta e os resultados (Contagem/C.T e B.L, números, nunca
  negativos). Contagem e B.L podem ser lidos em dias diferentes: o app aceita um deles e depois completa o que está vazio
  (nunca troca um valor já gravado);
- situação por alerta e ação (no Swab SRK, alerta e limite): vem dos limites em app.limites_fcoj_micro, com VIGÊNCIA (vale da
  data da vigência em diante; o valor que vale para uma amostra é o da data da COLETA dela). Os limites não estão no código
  nem no repositório: o Admin digita em Admin › Limites (C20). Sem limite cadastrado, a situação é "sem limite" e a tela
  não pinta o resultado de verde nem de vermelho;
- passou do limite = maior que o valor (igual não passa), como na água de consumo;
- quem registra: Admin e Analista (registrar_analise); quem vê: todos menos o Coletor; o resultado passa pela prévia antes
  do Confirmar.
"""

from datetime import date
from decimal import Decimal
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_aguas import _hoje
from labflow_api.rotas_paginas import _barrar_coletor

roteador = APIRouter(prefix="/fcoj-micro", tags=["FCOJ: tanquinhos e Swab SRK"])

Qual = Literal["tanquinhos", "swab-srk"]
Situacao = Literal["sem_limite", "ok", "alerta", "acao", "pendente"]

# por análise: a tabela, o nome da análise nos limites e como se chama o segundo nível
ANALISES = {
    "tanquinhos": {"tabela": "app.tanquinhos_fcoj", "limite": "tanquinho", "acao": "Ação", "titulo": "Tanquinhos de FCOJ"},
    "swab-srk": {"tabela": "app.swabs_srk_fcoj", "limite": "swab_srk", "acao": "Limite", "titulo": "Swab SRK"},
}
MAX_LINHAS = 300
MAX_VALOR = 9_999_999_999  # numeric(12, 2)
DIAS_PARA_TRAS = 400  # uma digitação de planilha antiga não passa disto (a importação da "micro bombas" é outra tarefa)

# a ordem de gravidade: o resumo da linha é o pior dos parâmetros
GRAVIDADE = {"pendente": -1, "sem_limite": 0, "ok": 1, "alerta": 2, "acao": 3}


# --- limites -----------------------------------------------------------------------------------------------------------

Historico = dict[tuple[str, str], list[tuple[date, Decimal]]]  # (parametro, nivel) -> [(vigência, valor)] da mais antiga à mais nova


def limites_da_analise(con: psycopg.Connection, analise: str) -> Historico:
    historico: Historico = {}
    for parametro, nivel, vigencia, valor in con.execute(
        "SELECT parametro, nivel, vigencia, valor FROM app.limites_fcoj_micro WHERE analise = %s ORDER BY vigencia", (analise,)
    ).fetchall():
        historico.setdefault((parametro, nivel), []).append((vigencia, valor))
    return historico


def limite_em(historico: Historico, parametro: str, nivel: str, dia: date) -> Decimal | None:
    """O valor que valia no dia: o da vigência mais recente que não é depois do dia. Nenhum, se ainda não havia."""
    valor = None
    for vigencia, v in historico.get((parametro, nivel), []):
        if vigencia <= dia:
            valor = v
    return valor


def classificar(valor: Decimal | None, alerta: Decimal | None, acao: Decimal | None) -> Situacao:
    """Sem resultado: pendente. Sem nenhum limite: sem_limite (a tela não pinta). Senão, passou da ação, passou do alerta ou ok."""
    if valor is None:
        return "pendente"
    if alerta is None and acao is None:
        return "sem_limite"
    if acao is not None and valor > acao:
        return "acao"
    if alerta is not None and valor > alerta:
        return "alerta"
    return "ok"


def resumo(situacoes: list[Situacao]) -> Situacao:
    lidas = [s for s in situacoes if s != "pendente"]
    return max(lidas, key=GRAVIDADE.__getitem__) if lidas else "pendente"


def _texto(situacao: Situacao, nome_da_acao: str) -> str:
    if situacao == "acao":
        return "Passou da ação" if nome_da_acao == "Ação" else "Passou do limite"
    return {"sem_limite": "Sem limite cadastrado", "ok": "Dentro do limite", "alerta": "Alerta", "pendente": "Sem resultado"}[situacao]


# --- modelos -----------------------------------------------------------------------------------------------------------


class Linha(BaseModel):
    id: int | None = None  # None na prévia
    identificacao: str
    coletado_em: date
    diluicao: int | None = None  # só no Swab SRK
    ct: float | None = None
    bl: float | None = None
    ct_situacao: Situacao
    bl_situacao: Situacao
    situacao: Situacao
    texto: str  # "Dentro do limite", "Alerta", "Passou da ação", "Sem limite cadastrado"...
    registrado_por: str | None = None


class Lista(BaseModel):
    titulo: str
    nome_da_acao: str  # "Ação" nos tanquinhos, "Limite" no Swab SRK
    pode_lancar: bool
    tem_limites: bool  # false = ainda ninguém cadastrou limite (a tela avisa e não pinta nada)
    itens: list[Linha]


class NovoResultado(BaseModel):
    identificacao: str = Field(min_length=1, max_length=40)
    coletado_em: date
    ct: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)
    bl: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)
    diluicao: int = Field(default=1, ge=1, le=100000)  # o Swab SRK usa; os tanquinhos ignoram
    previa: bool = True  # true só mostra o que vai para o banco; false grava


class Completar(BaseModel):
    ct: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)
    bl: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)


# --- leitura -----------------------------------------------------------------------------------------------------------


def _decimal(n: float | None) -> Decimal | None:
    return None if n is None else Decimal(str(n)).quantize(Decimal("0.01"))


def _linha(qual: str, historico: Historico, id_: int | None, identificacao: str, dia: date, diluicao: int | None,
           ct: Decimal | None, bl: Decimal | None, quem: str | None) -> Linha:
    nome_da_acao = ANALISES[qual]["acao"]
    s_ct = classificar(ct, limite_em(historico, "ct", "alerta", dia), limite_em(historico, "ct", "acao", dia))
    s_bl = classificar(bl, limite_em(historico, "bl", "alerta", dia), limite_em(historico, "bl", "acao", dia))
    geral = resumo([s_ct, s_bl])
    return Linha(
        id=id_, identificacao=identificacao, coletado_em=dia, diluicao=diluicao,
        ct=None if ct is None else float(ct), bl=None if bl is None else float(bl),
        ct_situacao=s_ct, bl_situacao=s_bl, situacao=geral, texto=_texto(geral, nome_da_acao), registrado_por=quem,
    )


def _lista(con: psycopg.Connection, qual: str, pessoa: PessoaLogada) -> Lista:
    cfg = ANALISES[qual]
    historico = limites_da_analise(con, cfg["limite"])
    colunas = "t.id, t.identificacao, t.coletado_em, t.ct, t.bl, u.nome" + (", t.diluicao" if qual == "swab-srk" else "")
    linhas = con.execute(
        f"SELECT {colunas} FROM {cfg['tabela']} t LEFT JOIN usuarios u ON u.id = t.registrado_por "
        "ORDER BY t.coletado_em DESC, t.id DESC LIMIT %s",
        (MAX_LINHAS,),
    ).fetchall()
    itens = [
        _linha(qual, historico, r[0], r[1], r[2], r[6] if qual == "swab-srk" else None, r[3], r[4], r[5]) for r in linhas
    ]
    return Lista(
        titulo=cfg["titulo"], nome_da_acao=cfg["acao"], pode_lancar=pode(pessoa.cargo, "registrar_analise"),
        tem_limites=bool(historico), itens=itens,
    )


@roteador.get("/{qual}", response_model=Lista)
def ver(
    qual: Qual, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Lista:
    _barrar_coletor(pessoa)
    return _lista(con, qual, pessoa)


# --- registrar e completar ---------------------------------------------------------------------------------------------


def _conferir_data(con: psycopg.Connection, dia: date) -> None:
    hoje = _hoje(con)
    if dia > hoje:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da coleta não pode ser no futuro.")
    if (hoje - dia).days > DIAS_PARA_TRAS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da coleta está muito antiga. Confira o ano.")


@roteador.post("/{qual}", response_model=Linha)
def registrar(
    qual: Qual,
    pedido: NovoResultado,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Linha:
    _barrar_coletor(pessoa)
    nome = pedido.identificacao.strip()
    if not nome:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escreva a identificação da amostra.")
    if pedido.ct is None and pedido.bl is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Preencha pelo menos um resultado (Contagem ou B.L).")
    _conferir_data(con, pedido.coletado_em)
    cfg = ANALISES[qual]
    ct, bl = _decimal(pedido.ct), _decimal(pedido.bl)
    id_ = None
    if not pedido.previa:
        if qual == "swab-srk":
            id_ = con.execute(
                "INSERT INTO app.swabs_srk_fcoj (identificacao, coletado_em, diluicao, ct, bl, registrado_por) "
                "VALUES (%s, %s, %s, %s, %s, %s) RETURNING id",
                (nome, pedido.coletado_em, pedido.diluicao, ct, bl, pessoa.usuario_id),
            ).fetchone()[0]
        else:
            id_ = con.execute(
                f"INSERT INTO {cfg['tabela']} (identificacao, coletado_em, ct, bl, registrado_por) "
                "VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (nome, pedido.coletado_em, ct, bl, pessoa.usuario_id),
            ).fetchone()[0]
    return _linha(
        qual, limites_da_analise(con, cfg["limite"]), id_, nome, pedido.coletado_em,
        pedido.diluicao if qual == "swab-srk" else None, ct, bl, pessoa.nome,
    )


@roteador.put("/{qual}/{amostra_id}", response_model=Lista)
def completar(
    qual: Qual,
    amostra_id: int,
    pedido: Completar,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Lista:
    """Preenche o que ainda está vazio (Contagem ou B.L lido depois). Valor já gravado não se troca por aqui."""
    _barrar_coletor(pessoa)
    cfg = ANALISES[qual]
    if pedido.ct is None and pedido.bl is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Preencha o resultado que falta.")
    atual = con.execute(f"SELECT ct, bl FROM {cfg['tabela']} WHERE id = %s FOR UPDATE", (amostra_id,)).fetchone()
    if atual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Amostra não encontrada.")
    if (pedido.ct is not None and atual[0] is not None) or (pedido.bl is not None and atual[1] is not None):
        raise HTTPException(status.HTTP_409_CONFLICT, "Esse resultado já foi registrado. Para trocar, peça a correção ao Admin.")
    con.execute(
        f"UPDATE {cfg['tabela']} SET ct = coalesce(ct, %s), bl = coalesce(bl, %s) WHERE id = %s",
        (_decimal(pedido.ct), _decimal(pedido.bl), amostra_id),
    )
    return _lista(con, qual, pessoa)
