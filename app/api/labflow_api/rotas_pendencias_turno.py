"""Pendências para o próximo turno: a caixa da tela Turno (passar várias de uma vez) e o Feito da herdada.

Spec do pedido do laboratório (03/12/2026); tabela da migration 143. A regra de herança e as consultas estão em
`pendencias_turno.py`; as herdadas chegam na tela pela rota de atividades (`/turno/atividades`, campo `pendencias`).
Quem passa e quem resolve é a pessoa logada (a mesma de "Quem fez o quê"): nada vem do navegador.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status

from labflow_api import pendencias_turno as pt
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_atividades import AtividadesDoTurno, _resposta, _turno_da_pessoa

roteador = APIRouter(prefix="/turno/pendencias", tags=["turno"])


def _caixa(con: psycopg.Connection, pessoa: PessoaLogada) -> pt.PendenciasDoTurno:
    turno, dia = _turno_da_pessoa(con, pessoa)
    return pt.PendenciasDoTurno(
        turno=turno.nome, dia=dia, pode_passar=pode(pessoa.cargo, "registrar_analise"),
        meios=pt.MEIOS_PARA_PREPARAR, itens_esterilizar=pt.ITENS_PARA_ESTERILIZAR, limite_texto=pt.LIMITE_TEXTO,
        passadas=pt.passadas(con, turno, dia),
    )


@roteador.get("", response_model=pt.PendenciasDoTurno)
def ver(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> pt.PendenciasDoTurno:
    return _caixa(con, pessoa)


@roteador.post("", response_model=pt.PendenciasDoTurno, status_code=status.HTTP_201_CREATED)
def passar(
    pedido: pt.PedidoPassar,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> pt.PendenciasDoTurno:
    """Grava todas as pendências do pedido no turno de quem está logado (tudo ou nada)."""
    turno, dia = _turno_da_pessoa(con, pessoa)
    pt.criar(con, turno, dia, pessoa.usuario_id, pedido.itens)
    return _caixa(con, pessoa)


@roteador.put("/{pendencia_id}/retirar", response_model=pt.PendenciasDoTurno)
def retirar(
    pendencia_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> pt.PendenciasDoTurno:
    """"Já resolvi": a pendência passada NESTE turno foi resolvida ainda dentro dele e não chega ao próximo. Nada se apaga:
    grava quem e quando (as colunas de resolução da 143; não precisa de migration nova)."""
    turno, dia = _turno_da_pessoa(con, pessoa)
    if not pt.retirar(con, pendencia_id, turno, dia, pessoa.usuario_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Essa pendência não foi passada neste turno (ou já foi resolvida).")
    return _caixa(con, pessoa)


@roteador.put("/{pendencia_id}/resolver", response_model=AtividadesDoTurno)
def resolver(
    pendencia_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> AtividadesDoTurno:
    """Marca uma pendência herdada como resolvida (grava quem e quando). Devolve o "Para fazer agora" atualizado."""
    turno, dia = _turno_da_pessoa(con, pessoa)
    if not pt.resolver(con, pendencia_id, turno, dia, pessoa.usuario_id):
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Essa pendência não está herdada no seu turno (ou já foi resolvida).")
    return _resposta(con, pessoa, turno, dia)
