"""Lotes do Recebimento (FCOJ e NFC) que ficaram sem folha por serem anteriores ao corte de data do laudo (15/12).

A folha só recebe sozinha os lotes a partir do corte (a menor data já no laudo, ou 7 dias atrás na primeira vez). Lote
registrado com data mais antiga ficava de fora. Aqui o app conta esses lotes e, com a confirmação de quem pode finalizar
laudo, distribui todos em folhas abertas ou novas, do mais antigo para o mais novo. Folha finalizada nunca é tocada.
O corte automático continua igual; o FCOJ continua sem o item 129 (que tem folha própria, a do NFC).
"""

from datetime import date, timedelta

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_analise_recebimento import DIAS_PARA_TRAS, _hoje, distribuir_lotes, distribuir_lotes_nfc

roteador = APIRouter(prefix="/laudos", tags=["laudos"])

_FCOJ = (
    "SELECT count(*) FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id "
    "WHERE i.codigo <> '129' AND NOT EXISTS (SELECT 1 FROM app.recebimento_laudo x WHERE x.recebimento_lote_id = r.id)"
)
_NFC = "SELECT count(*) FROM recebimento_nfc r WHERE NOT EXISTS (SELECT 1 FROM app.recebimento_nfc_laudo x WHERE x.recebimento_nfc_id = r.id)"
# nome do laudo -> (conta os sem folha, distribui, o corte atual do laudo)
_LAUDOS = {
    "recebimento-fcoj": (
        _FCOJ, distribuir_lotes,
        "SELECT min(r.data_recebimento) FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id",
    ),
    "recebimento-nfc": (
        _NFC, distribuir_lotes_nfc,
        "SELECT min(r.data_recebimento) FROM app.recebimento_nfc_laudo x JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id",
    ),
}


class SemFolha(BaseModel):
    quantidade: int


class Distribuidos(BaseModel):
    distribuidos: int


def _do_laudo(nome: str):
    if nome not in _LAUDOS:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este laudo não tem essa opção.")
    return _LAUDOS[nome]


def _contar(con: psycopg.Connection, nome: str) -> int:
    """Os lotes sem folha que o laudo NÃO distribui sozinho: os anteriores ao corte de data."""
    contar, _, corte = _do_laudo(nome)
    inicio = con.execute(corte).fetchone()[0] or _hoje(con) - timedelta(days=DIAS_PARA_TRAS)
    sql = contar + (" AND r.data_recebimento < %s")
    return con.execute(sql, (inicio,)).fetchone()[0]


@roteador.get("/{nome}/sem-folha", response_model=SemFolha)
def sem_folha(
    nome: str, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> SemFolha:
    return SemFolha(quantidade=_contar(con, nome))


@roteador.post("/{nome}/distribuir-sem-folha", response_model=Distribuidos)
def distribuir_sem_folha(
    nome: str, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Distribuidos:
    _, distribuir, _ = _do_laudo(nome)
    con.execute("SELECT pg_advisory_xact_lock(60, hashtext(%s))", (nome,))  # a mesma trava da distribuição: o "antes" é lido já com ela
    antes = con.execute(_LAUDOS[nome][0]).fetchone()[0]
    distribuir(con, date(2000, 1, 1))
    depois = con.execute(_LAUDOS[nome][0]).fetchone()[0]
    return Distribuidos(distribuidos=antes - depois)
