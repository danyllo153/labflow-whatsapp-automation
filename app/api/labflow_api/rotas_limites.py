"""Admin › Limites: o Admin digita os limites (alerta e ação) dos Tanquinhos de FCOJ e do Swab SRK, com vigência.

Pedido do Danyllo (resposta 4 do PEDIDO-0212; tarefa C20; tabela app.limites_fcoj_micro, migration 124). Os números NÃO
estão no código nem no repositório (público): a tabela nasce vazia e o Admin digita os valores reais depois de instalar.

Regras:
- só o Admin lê e grava (configurar_turnos); o app nunca apaga limite (sem DELETE no banco);
- cada gravação vale da data de vigência em diante e o valor antigo continua na tabela (histórico); a amostra é avaliada
  pelo limite que valia na data da coleta dela (ver rotas_fcoj_micro);
- gravar de novo com a mesma data de vigência é recusado (409): nada é sobrescrito, o histórico fica inteiro; use outra data;
- número negativo, texto, infinito e NaN são recusados; a ação não pode ser menor que o alerta;
- a vigência vai de 2020 até 1 ano à frente (vigência futura vale quando chegar o dia).
"""

from datetime import date, datetime, timedelta
from decimal import Decimal
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_aguas import _hoje
from labflow_api.rotas_fcoj_micro import MAX_VALOR, limite_em, limites_da_analise

roteador = APIRouter(prefix="/admin/limites", tags=["limites"])

Analise = Literal["tanquinho", "swab_srk"]
Parametro = Literal["ct", "bl"]

NOMES = {
    "tanquinho": {"titulo": "Tanquinhos de FCOJ", "ct": "Contagem", "bl": "B.L", "acao": "Ação"},
    "swab_srk": {"titulo": "Swab SRK", "ct": "C.T", "bl": "B.L", "acao": "Limite"},
}
PRIMEIRA_VIGENCIA = date(2020, 1, 1)


class Valor(BaseModel):
    valor: float
    vigencia: date
    criado_por: str | None
    criado_em: datetime


class Nivel(BaseModel):
    nivel: Literal["alerta", "acao"]
    rotulo: str
    vigente: Valor | None  # o que vale hoje; None = sem limite cadastrado
    historico: list[Valor]  # todos, o mais novo primeiro (inclui os que ainda vão começar)


class DoParametro(BaseModel):
    parametro: Parametro
    rotulo: str
    niveis: list[Nivel]


class DaAnalise(BaseModel):
    analise: Analise
    titulo: str
    parametros: list[DoParametro]


class Limites(BaseModel):
    analises: list[DaAnalise]


class Mudanca(BaseModel):
    analise: Analise
    parametro: Parametro
    vigencia: date
    alerta: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)
    acao: float | None = Field(default=None, ge=0, le=MAX_VALOR, allow_inf_nan=False)  # no Swab SRK é o "limite"


def _montar(con: psycopg.Connection) -> Limites:
    hoje = _hoje(con)
    linhas = con.execute(
        "SELECT l.analise, l.parametro, l.nivel, l.valor, l.vigencia, u.nome, l.criado_em "
        "FROM app.limites_fcoj_micro l LEFT JOIN usuarios u ON u.id = l.criado_por ORDER BY l.vigencia DESC, l.id DESC"
    ).fetchall()
    por: dict[tuple[str, str, str], list[Valor]] = {}
    for analise, parametro, nivel, valor, vigencia, nome, criado_em in linhas:
        por.setdefault((analise, parametro, nivel), []).append(
            Valor(valor=float(valor), vigencia=vigencia, criado_por=nome, criado_em=criado_em)
        )
    analises = []
    for analise, nomes in NOMES.items():
        parametros = []
        for parametro in ("ct", "bl"):
            niveis = []
            for nivel, rotulo in (("alerta", "Alerta"), ("acao", nomes["acao"])):
                historico = por.get((analise, parametro, nivel), [])
                vigente = next((v for v in historico if v.vigencia <= hoje), None)  # já vem do mais novo para o mais antigo
                niveis.append(Nivel(nivel=nivel, rotulo=rotulo, vigente=vigente, historico=historico))
            parametros.append(DoParametro(parametro=parametro, rotulo=nomes[parametro], niveis=niveis))
        analises.append(DaAnalise(analise=analise, titulo=nomes["titulo"], parametros=parametros))
    return Limites(analises=analises)


@roteador.get("", response_model=Limites)
def ver(pessoa: PessoaLogada = Depends(exigir("configurar_turnos")), con: psycopg.Connection = Depends(obter_conexao)) -> Limites:
    return _montar(con)


@roteador.put("", response_model=Limites)
def gravar(
    pedido: Mudanca,
    pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Limites:
    hoje = _hoje(con)
    if pedido.alerta is None and pedido.acao is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Digite o alerta ou a ação (ou os dois).")
    if pedido.vigencia < PRIMEIRA_VIGENCIA or pedido.vigencia > hoje + timedelta(days=365):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data de vigência está fora do intervalo aceito. Confira o ano.")
    novos = {"alerta": pedido.alerta, "acao": pedido.acao}
    historico = limites_da_analise(con, pedido.analise)
    # o par que vai valer na vigência: o que está sendo gravado, ou o que já valia nesse dia
    alerta = Decimal(str(pedido.alerta)) if pedido.alerta is not None else limite_em(historico, pedido.parametro, "alerta", pedido.vigencia)
    acao = Decimal(str(pedido.acao)) if pedido.acao is not None else limite_em(historico, pedido.parametro, "acao", pedido.vigencia)
    if alerta is not None and acao is not None and acao < alerta:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{NOMES[pedido.analise]['acao']} não pode ser menor que o alerta.")
    escritos = [n for n, v in novos.items() if v is not None]
    if con.execute(
        "SELECT 1 FROM app.limites_fcoj_micro WHERE analise = %s AND parametro = %s AND nivel = ANY(%s) AND vigencia = %s",
        (pedido.analise, pedido.parametro, escritos, pedido.vigencia),
    ).fetchone():
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe limite com essa vigência; use outra data.")
    for nivel in escritos:
        con.execute(
            """INSERT INTO app.limites_fcoj_micro (analise, parametro, nivel, valor, vigencia, criado_por)
               VALUES (%s, %s, %s, %s, %s, %s)""",
            (pedido.analise, pedido.parametro, nivel, Decimal(str(novos[nivel])).quantize(Decimal("0.01")), pedido.vigencia, pessoa.usuario_id),
        )
    return _montar(con)
