"""Limite vigente de um dia, para a tela avisar antes de salvar resultado fora do limite (CT-C6, S5).

Só leitura. Quem lança (registrar_analise) lê; o Coletor não. Devolve o mesmo limite que o servidor usa para pintar a
situação (o que valia no dia da coleta). Sem limite cadastrado o campo vem null e a tela não pergunta nada.
O app nunca bloqueia por causa disto: a pergunta é só um aviso ("Salvar mesmo assim?").
"""

from datetime import date

import psycopg
from fastapi import APIRouter, Depends
from pydantic import BaseModel

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_aguas import _hoje
from labflow_api.rotas_fcoj_micro import limite_em, limites_da_analise
from labflow_api.rotas_paginas import _barrar_coletor

roteador = APIRouter(prefix="/fcoj-micro", tags=["FCOJ: limites vigentes"])


class Nivel(BaseModel):
    alerta: float | None = None
    acao: float | None = None  # no Swab SRK é o "limite"


class DaAnalise(BaseModel):
    ct: Nivel
    bl: Nivel


class Vigentes(BaseModel):
    dia: date
    tanquinho: DaAnalise
    swab_srk: DaAnalise


def _da_analise(con: psycopg.Connection, analise: str, dia: date) -> DaAnalise:
    h = limites_da_analise(con, analise)

    def nivel(parametro: str) -> Nivel:
        a, c = limite_em(h, parametro, "alerta", dia), limite_em(h, parametro, "acao", dia)
        return Nivel(alerta=None if a is None else float(a), acao=None if c is None else float(c))

    return DaAnalise(ct=nivel("ct"), bl=nivel("bl"))


@roteador.get("/limites-vigentes", response_model=Vigentes)
def ver(
    dia: date | None = None,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Vigentes:
    _barrar_coletor(pessoa)
    d = dia or _hoje(con)
    return Vigentes(dia=d, tanquinho=_da_analise(con, "tanquinho", d), swab_srk=_da_analise(con, "swab_srk", d))
