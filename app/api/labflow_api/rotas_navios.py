"""Nossos navios: o cadastro (P08), dentro da área de Navios (menu, embaixo de Coletas), não em Administração.

Pedido do Danyllo (02/12/2026, tarefa N03; tabelas da migration 130). Cada navio tem um nome atual; ao renomear, o nome velho vai
para "nomes antigos" (com a data até quando valeu) e as coletas antigas continuam ligadas. Desativar tira o navio das listas
de escolha, mas o histórico fica (viagens e coletas dele continuam abrindo). O app nunca apaga navio (sem DELETE no banco).

Permissão: a mesma do resto das coletas (ver `ver_paginas` para ler, `registrar_coleta` para cadastrar, renomear e desativar),
não a de configurar turnos: na Lite todos são Admin e a tela não fica escondida em Administração.
"""

import re
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_aguas import _hoje

roteador = APIRouter(prefix="/navios", tags=["navios"])

# letras sem acento, números, espaço, ponto e hífen (o nome vai para etiquetas e laudos); começa por letra ou número
NOME = re.compile(r"^[A-Z0-9][A-Z0-9 .\-]{0,39}$")


def _normalizar(nome: str) -> str:
    texto = re.sub(r"\s+", " ", nome.strip()).upper()
    if not NOME.fullmatch(texto):
        raise ValueError("Nome inválido: use até 40 letras (sem acento), números, espaço, ponto ou hífen.")
    return texto


class NomeAntigo(BaseModel):
    nome: str
    ate: date


class Navio(BaseModel):
    id: int
    nome: str
    ativo: bool
    nomes_antigos: list[NomeAntigo]
    apelidos: list[str]
    viagens: int


class NovoNavio(BaseModel):
    nome: str

    @field_validator("nome", mode="before")
    @classmethod
    def _nome(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("Nome inválido.")
        return _normalizar(v)


class Mudanca(BaseModel):
    nome: str | None = None
    ativo: bool | None = None

    @field_validator("nome", mode="before")
    @classmethod
    def _nome(cls, v: object) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Nome inválido.")
        return _normalizar(v)


def _lista(con: psycopg.Connection, so_ativos: bool, navio_id: int | None = None) -> list[Navio]:
    navios = con.execute(
        """SELECT n.id, n.nome, n.ativo, (SELECT count(*) FROM app.navio_viagens v WHERE v.navio_id = n.id)
           FROM app.navios_nossos n
           WHERE (NOT %s OR n.ativo) AND (%s::bigint IS NULL OR n.id = %s) ORDER BY n.nome""",
        (so_ativos, navio_id, navio_id),
    ).fetchall()
    antigos: dict[int, list[NomeAntigo]] = {}
    for nid, nome, ate in con.execute("SELECT navio_id, nome, ate FROM app.navio_nomes WHERE voltou_em IS NULL ORDER BY ate DESC, nome"):
        antigos.setdefault(nid, []).append(NomeAntigo(nome=nome, ate=ate))
    apelidos: dict[str, list[str]] = {}
    for apelido, nome in con.execute("SELECT apelido, nome FROM public.navio_apelidos ORDER BY apelido"):
        apelidos.setdefault(nome, []).append(apelido)
    saida = []
    for nid, nome, ativo, viagens in navios:
        nomes = [nome] + [a.nome for a in antigos.get(nid, [])]
        aps = sorted({ap for n in nomes for ap in apelidos.get(n, [])})
        saida.append(Navio(id=nid, nome=nome, ativo=ativo, nomes_antigos=antigos.get(nid, []), apelidos=aps, viagens=viagens))
    return saida


def _nome_em_uso(con: psycopg.Connection, nome: str, exceto: int | None = None) -> bool:
    """O nome já é de outro navio (atual ou antigo) ou é apelido de outro nome?"""
    return con.execute(
        """SELECT 1 FROM app.navios_nossos WHERE nome = %(n)s AND id IS DISTINCT FROM %(x)s
           UNION ALL SELECT 1 FROM app.navio_nomes WHERE nome = %(n)s AND navio_id IS DISTINCT FROM %(x)s
           UNION ALL SELECT 1 FROM public.navio_apelidos WHERE apelido = %(n)s LIMIT 1""",
        {"n": nome, "x": exceto},
    ).fetchone() is not None


@roteador.get("", response_model=list[Navio])
def listar(
    so_ativos: bool = False,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[Navio]:
    """`so_ativos=true` é o que os seletores usam: navio desativado some das listas."""
    return _lista(con, so_ativos)


@roteador.post("", response_model=Navio, status_code=status.HTTP_201_CREATED)
def criar(
    pedido: NovoNavio,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Navio:
    if _nome_em_uso(con, pedido.nome):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um navio (ou nome antigo, ou apelido) com esse nome.")
    nid = con.execute(
        "INSERT INTO app.navios_nossos (nome, criado_por) VALUES (%s, %s) RETURNING id", (pedido.nome, pessoa.usuario_id)
    ).fetchone()[0]
    return _lista(con, False, nid)[0]


@roteador.patch("/{navio_id}", response_model=Navio)
def mudar(
    navio_id: int,
    pedido: Mudanca,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Navio:
    if pedido.nome is None and pedido.ativo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o novo nome ou se o navio está ativo.")
    atual = con.execute("SELECT nome FROM app.navios_nossos WHERE id = %s FOR UPDATE", (navio_id,)).fetchone()
    if atual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
    if pedido.nome is not None and pedido.nome != atual[0]:
        if _nome_em_uso(con, pedido.nome, exceto=navio_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um navio (ou nome antigo, ou apelido) com esse nome.")
        hoje = _hoje(con)
        # o nome que ele volta a ter deixa de ser "antigo" (o período fica guardado, com a data da volta)
        con.execute("UPDATE app.navio_nomes SET voltou_em = %s WHERE navio_id = %s AND nome = %s", (hoje, navio_id, pedido.nome))
        # o nome que ele deixa vira antigo: se já foi dele antes, só atualiza o período
        if not con.execute(
            "UPDATE app.navio_nomes SET ate = %s, voltou_em = NULL WHERE navio_id = %s AND nome = %s RETURNING 1",
            (hoje, navio_id, atual[0]),
        ).fetchone():
            con.execute(
                "INSERT INTO app.navio_nomes (navio_id, nome, ate, criado_por) VALUES (%s, %s, %s, %s)",
                (navio_id, atual[0], hoje, pessoa.usuario_id),
            )
        con.execute("UPDATE app.navios_nossos SET nome = %s WHERE id = %s", (pedido.nome, navio_id))
    if pedido.ativo is not None:
        con.execute("UPDATE app.navios_nossos SET ativo = %s WHERE id = %s", (pedido.ativo, navio_id))
    return _lista(con, False, navio_id)[0]
