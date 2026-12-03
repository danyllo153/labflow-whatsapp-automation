"""Destinos dos navios (N16, migration 133): nome, cor, grupo/pais, regra "TAB individual" e ativo.

Tela propria (fora de Administracao), aberta pelo botao "Destinos" da aba Navios.
- Ler: qualquer cargo com `ver_paginas`. Escrever (incluir, editar, desativar): `registrar_coleta` (a mesma permissao das coletas).
- Nada e apagado: desativar e trocar `ativo`; revisoes antigas guardam o destino em texto da epoca.
- Mudar a regra de um destino nao altera amostras ja montadas: a regra so e lida na hora de montar (destinos_analises).
- Seguranca: a cor so aceita #RRGGBB (nunca CSS livre); nome e grupo sem "<", ">" nem caracteres de controle; o banco repete as regras.
"""

import re
from datetime import datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg import errors
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.destinos_analises import grupo_exige_howard
from labflow_api.permissoes import exigir

roteador = APIRouter(prefix="/navios/destinos", tags=["destinos"])

MAX_NOME = 60
MAX_GRUPO = 40
_COR = re.compile(r"#[0-9A-Fa-f]{6}")
_PROIBIDO = re.compile(r"[\x00-\x1f\x7f<>]")


def _texto(valor: str, maximo: int, rotulo: str) -> str:
    v = valor.strip()
    if not v or len(v) > maximo or _PROIBIDO.search(v):
        raise ValueError(f"{rotulo}: de 1 a {maximo} letras, sem os sinais < e > nem quebra de linha.")
    return v


class DadosDestino(BaseModel):
    nome: str
    cor: str
    grupo: str | None = None
    tab_individual: bool = False

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str) -> str:
        return _texto(v, MAX_NOME, "Nome")

    @field_validator("cor")
    @classmethod
    def _cor(cls, v: str) -> str:
        if not _COR.fullmatch(v):
            raise ValueError("Cor inválida: use o formato #RRGGBB.")
        return v.lower()

    @field_validator("grupo")
    @classmethod
    def _grupo(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        return _texto(v, MAX_GRUPO, "Grupo/país")


class MudarAtivo(BaseModel):
    ativo: bool


class Destino(BaseModel):
    id: int
    nome: str
    cor: str
    grupo: str | None
    tab_individual: bool
    ativo: bool
    exige_howard: bool
    criado_por: str | None
    criado_em: datetime


def _listar(con: psycopg.Connection) -> list[Destino]:
    linhas = (
        con.cursor(row_factory=dict_row)
        .execute(
            """SELECT d.id, d.nome, d.cor, d.grupo, d.tab_individual, d.ativo, u.nome AS criado_por, d.criado_em
               FROM app.navio_destinos d LEFT JOIN usuarios u ON u.id = d.criado_por
               ORDER BY d.ativo DESC, lower(d.nome), d.id"""
        )
        .fetchall()
    )
    return [Destino(**r, exige_howard=grupo_exige_howard(r["grupo"])) for r in linhas]


@roteador.get("", response_model=list[Destino])
def listar(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)):
    return _listar(con)


@roteador.post("", response_model=list[Destino], status_code=status.HTTP_201_CREATED)
def incluir(
    pedido: DadosDestino,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    try:
        with con.transaction():
            con.execute(
                "INSERT INTO app.navio_destinos (nome, cor, grupo, tab_individual, criado_por) VALUES (%s, %s, %s, %s, %s)",
                (pedido.nome, pedido.cor, pedido.grupo, pedido.tab_individual, pessoa.usuario_id),
            )
    except errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um destino com esse nome.") from None
    return _listar(con)


@roteador.put("/{destino_id}", response_model=list[Destino])
def editar(
    destino_id: int,
    pedido: DadosDestino,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    try:
        with con.transaction():
            achou = con.execute(
                "UPDATE app.navio_destinos SET nome = %s, cor = %s, grupo = %s, tab_individual = %s WHERE id = %s RETURNING id",
                (pedido.nome, pedido.cor, pedido.grupo, pedido.tab_individual, destino_id),
            ).fetchone()
    except errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um destino com esse nome.") from None
    if achou is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Destino não encontrado.")
    return _listar(con)


@roteador.put("/{destino_id}/ativo", response_model=list[Destino])
def ativar_ou_desativar(
    destino_id: int,
    pedido: MudarAtivo,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    achou = con.execute(
        "UPDATE app.navio_destinos SET ativo = %s WHERE id = %s RETURNING id", (pedido.ativo, destino_id)
    ).fetchone()
    if achou is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Destino não encontrado.")
    return _listar(con)
