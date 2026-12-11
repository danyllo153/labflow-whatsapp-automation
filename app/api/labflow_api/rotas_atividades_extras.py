"""Atividade extra: tarefa avulsa, com prazo, que o Admin dá a uma pessoa (migration 154).

- O Admin cria, edita e exclui em Pessoas (permissão "gerenciar_pessoas"); uma pessoa pode ter várias.
- No Turno e no Início aparece o aviso vermelho "Atividades extras" com as abertas de quem está no turno (e da pessoa
  logada), a partir da data de início. A própria pessoa, o Analista ou o Admin dão como feita (com a data em que foi sanada)
  e podem desfazer; a feita some do aviso no fim do dia.
- A regra e o "quem e quando" moram no banco (funções app.atividade_extra_*, SECURITY DEFINER, que conferem o cargo); o app só lê
  a tabela. Aqui ficam a porta de entrada (login, permissão) e a leitura.
"""

from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_atividades import _turno_da_pessoa

roteador = APIRouter(prefix="/atividades-extras", tags=["atividades-extras"])

DIAS_FEITAS_EM_PESSOAS = 30  # em Pessoas as feitas ficam visíveis (para reabrir) por 30 dias


class AtividadeExtra(BaseModel):
    id: int
    usuario_id: int
    nome: str
    sou_eu: bool
    texto: str
    inicio: date
    prazo: date
    dias_restantes: int  # negativo: vencida há N dias
    vencida: bool
    estado: str  # "aberta" ou "feita"
    sanada_em: date | None
    feita_por: str | None
    pode_concluir: bool  # a própria pessoa, o Analista ou o Admin


class ListaDoTurno(BaseModel):
    turno: str
    hoje: date
    itens: list[AtividadeExtra]


class ListaEmPessoas(BaseModel):
    hoje: date
    itens: list[AtividadeExtra]


class Nova(BaseModel):
    usuario_id: int = Field(ge=1)
    texto: str = Field(min_length=1, max_length=300)
    inicio: date | None = None  # vazio: hoje
    prazo: date


class Edicao(BaseModel):
    texto: str = Field(min_length=1, max_length=300)
    inicio: date
    prazo: date


class Conclusao(BaseModel):
    sanada_em: date | None = None  # vazio: hoje


COLUNAS = """
SELECT a.id, a.usuario_id, coalesce(nullif(btrim(u.nome), ''), c.usuario, 'Pessoa ' || u.id), a.texto, a.inicio, a.prazo,
       a.sanada_em, coalesce(nullif(btrim(f.nome), ''), cf.usuario)
FROM app.atividades_extras a
JOIN usuarios u ON u.id = a.usuario_id AND u.excluido_em IS NULL
LEFT JOIN app.credenciais c ON c.usuario_id = u.id
LEFT JOIN usuarios f ON f.id = a.concluida_por
LEFT JOIN app.credenciais cf ON cf.usuario_id = a.concluida_por
WHERE a.excluida_em IS NULL
"""

HOJE_SQL = "SELECT app.atividade_extra_hoje()"


def _hoje(con: psycopg.Connection) -> date:
    return con.execute(HOJE_SQL).fetchone()[0]


def _itens(con: psycopg.Connection, pessoa: PessoaLogada, hoje: date, filtro: str, valores: tuple) -> list[AtividadeExtra]:
    pode_geral = pessoa.cargo in ("Admin", "Analista")
    itens = []
    for id_, uid, nome, texto, inicio, prazo, sanada, feita_por in con.execute(
        COLUNAS + filtro + " ORDER BY (a.sanada_em IS NOT NULL), a.prazo, a.id", valores
    ).fetchall():
        dias = (prazo - hoje).days
        itens.append(
            AtividadeExtra(
                id=id_, usuario_id=uid, nome=nome, sou_eu=uid == pessoa.usuario_id, texto=texto, inicio=inicio, prazo=prazo,
                dias_restantes=dias, vencida=sanada is None and dias < 0, estado="feita" if sanada else "aberta",
                sanada_em=sanada, feita_por=feita_por if sanada else None, pode_concluir=pode_geral or uid == pessoa.usuario_id,
            )
        )
    return itens


def _recusa(erro: psycopg.errors.RaiseException) -> HTTPException:
    mensagem = erro.diag.message_primary or "O banco recusou o pedido."
    baixa = mensagem.lower()
    if "não encontrad" in baixa:
        return HTTPException(status.HTTP_404_NOT_FOUND, mensagem)
    if "não pode fazer isso" in baixa or baixa.startswith("só a própria"):
        return HTTPException(status.HTTP_403_FORBIDDEN, mensagem)
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, mensagem)


def _chamar(con: psycopg.Connection, sql: str, valores: tuple) -> dict:
    try:
        with con.transaction():
            return con.execute(sql, valores).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        raise _recusa(erro) from None


# Quem está no turno de quem pede (ainda sem saída) e a própria pessoa; abertas já começadas e as feitas hoje.
DO_TURNO_FILTRO = """
  AND (a.usuario_id = %(eu)s OR a.usuario_id IN (
        SELECT e.usuario_id FROM app.entradas_turno e WHERE e.turno_id = %(turno)s AND e.dia = %(dia)s AND e.saida IS NULL))
  AND ((a.concluida_em IS NULL AND a.inicio <= %(hoje)s)
       OR (a.concluida_em IS NOT NULL AND (a.concluida_em AT TIME ZONE 'America/Sao_Paulo')::date = %(hoje)s))
"""


@roteador.get("/turno", response_model=ListaDoTurno)
def do_turno(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> ListaDoTurno:
    """O aviso vermelho do Turno e do Início: as atividades extras de quem está no turno (e de quem está logado)."""
    turno, dia = _turno_da_pessoa(con, pessoa)
    hoje = _hoje(con)
    valores = {"eu": pessoa.usuario_id, "turno": turno.id, "dia": dia, "hoje": hoje}
    return ListaDoTurno(turno=turno.nome, hoje=hoje, itens=_itens(con, pessoa, hoje, DO_TURNO_FILTRO, valores))


@roteador.get("", response_model=ListaEmPessoas)
def em_pessoas(
    pessoa: PessoaLogada = Depends(exigir("gerenciar_pessoas")), con: psycopg.Connection = Depends(obter_conexao)
) -> ListaEmPessoas:
    """Admin › Pessoas: as abertas de todos (mesmo as que ainda não começaram) e as feitas nos últimos 30 dias."""
    hoje = _hoje(con)
    filtro = " AND (a.concluida_em IS NULL OR a.concluida_em > now() - make_interval(days => %(dias)s))"
    return ListaEmPessoas(hoje=hoje, itens=_itens(con, pessoa, hoje, filtro, {"dias": DIAS_FEITAS_EM_PESSOAS}))


@roteador.post("", status_code=status.HTTP_201_CREATED)
def criar(
    pedido: Nova, pessoa: PessoaLogada = Depends(exigir("gerenciar_pessoas")), con: psycopg.Connection = Depends(obter_conexao)
) -> dict:
    return _chamar(
        con, "SELECT app.atividade_extra_criar(%s, %s, %s, %s, %s)",
        (pessoa.usuario_id, pedido.usuario_id, pedido.texto, pedido.inicio, pedido.prazo),
    )


@roteador.put("/{atividade_id}")
def editar(
    atividade_id: int, pedido: Edicao, pessoa: PessoaLogada = Depends(exigir("gerenciar_pessoas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    return _chamar(
        con, "SELECT app.atividade_extra_editar(%s, %s, %s, %s, %s)",
        (pessoa.usuario_id, atividade_id, pedido.texto, pedido.inicio, pedido.prazo),
    )


@roteador.delete("/{atividade_id}")
def excluir(
    atividade_id: int, pessoa: PessoaLogada = Depends(exigir("gerenciar_pessoas")), con: psycopg.Connection = Depends(obter_conexao)
) -> dict:
    return _chamar(con, "SELECT app.atividade_extra_excluir(%s, %s)", (pessoa.usuario_id, atividade_id))


@roteador.post("/{atividade_id}/concluir")
def concluir(
    atividade_id: int, pedido: Conclusao, pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    return _chamar(con, "SELECT app.atividade_extra_concluir(%s, %s, %s)", (pessoa.usuario_id, atividade_id, pedido.sanada_em))


@roteador.post("/{atividade_id}/desfazer")
def desfazer(
    atividade_id: int, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> dict:
    return _chamar(con, "SELECT app.atividade_extra_desfazer(%s, %s)", (pessoa.usuario_id, atividade_id))
