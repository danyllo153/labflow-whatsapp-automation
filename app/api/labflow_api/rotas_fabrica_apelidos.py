"""Apelidos de fábrica (migration 140): o nome que a planilha traz -> o código de fábrica do cadastro.

Aprendidos pela escolha da pessoa no quadro "Fábricas fora do padrão do sistema" ao confirmar uma importação; nas próximas
importações o nome já entra resolvido. Esta tela deixa ver, trocar a fábrica e remover. Nenhum apelido vem do código: só do banco.
qualquer pessoa logada (`ver_paginas`, app sem níveis) mexe; o apelido é sempre guardado normalizado (maiúsculas, sem acento).
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from labflow_api import importar_resultados as imp
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir

roteador = APIRouter(prefix="/admin/fabrica-apelidos", tags=["apelidos de fábrica"])

MAX_APELIDO = 40


def carregar(con: psycopg.Connection) -> dict[str, str]:
    """{apelido normalizado: nome da fábrica do cadastro}. Só lê."""
    return {a: f for a, f in con.execute("SELECT a.apelido, f.nome FROM app.fabrica_apelidos a JOIN fabricas f ON f.id = a.fabrica_id")}


def apelido_valido(apelido: str, cadastro_normalizado: set[str]) -> bool:
    """O apelido (já normalizado) só vale se tiver texto imprimível (um NUL ou caractere de controle da planilha daria erro no banco),
    couber no limite e não for o próprio nome de uma fábrica do cadastro."""
    return bool(apelido) and len(apelido) <= MAX_APELIDO and apelido.isprintable() and apelido not in cadastro_normalizado


def aprender(con: psycopg.Connection, ajustes: dict[str, str | None] | None, usuario_id: int | None) -> int:
    """Grava (ou atualiza) um apelido para cada escolha da pessoa que aponta para uma fábrica do cadastro.

    Ignora "sem fábrica" (None), texto vazio ou grande demais, e o que já é o próprio nome de uma fábrica. Devolve quantos gravou.
    Chamar dentro da transação da importação: se ela desfaz, os apelidos não ficam.
    """
    if not ajustes:
        return 0
    ids = {n: i for i, n in con.execute("SELECT id, nome FROM fabricas")}
    cadastro = {imp.normalizar(n) for n in ids}
    total = 0
    for veio, destino in ajustes.items():
        apelido = imp.normalizar(veio)
        if destino is None or destino not in ids or not apelido_valido(apelido, cadastro):
            continue
        con.execute(
            """INSERT INTO app.fabrica_apelidos (apelido, fabrica_id, criado_por) VALUES (%s, %s, %s)
               ON CONFLICT (apelido) DO UPDATE SET fabrica_id = EXCLUDED.fabrica_id, atualizado_por = EXCLUDED.criado_por,
                                                   atualizado_em = clock_timestamp()
               WHERE app.fabrica_apelidos.fabrica_id <> EXCLUDED.fabrica_id""",
            (apelido, ids[destino], usuario_id),
        )
        total += 1
    return total


class Apelido(BaseModel):
    id: int
    apelido: str
    fabrica: str
    criado_por: str | None
    criado_em: str


class ApelidosEFabricas(BaseModel):
    apelidos: list[Apelido]
    fabricas: list[str]


class TrocaDeFabrica(BaseModel):
    fabrica: str


def _tudo(con: psycopg.Connection) -> ApelidosEFabricas:
    linhas = con.execute(
        """SELECT a.id, a.apelido, f.nome, u.nome, to_char(a.criado_em AT TIME ZONE 'America/Sao_Paulo', 'DD/MM/YYYY HH24:MI')
           FROM app.fabrica_apelidos a JOIN fabricas f ON f.id = a.fabrica_id LEFT JOIN usuarios u ON u.id = a.criado_por
           ORDER BY a.apelido"""
    ).fetchall()
    return ApelidosEFabricas(
        apelidos=[Apelido(id=i, apelido=a, fabrica=f, criado_por=q, criado_em=em) for i, a, f, q, em in linhas],
        fabricas=[n for (n,) in con.execute("SELECT nome FROM fabricas ORDER BY nome").fetchall()],
    )


@roteador.get("", response_model=ApelidosEFabricas)
def listar(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)) -> ApelidosEFabricas:
    return _tudo(con)


@roteador.put("/{apelido_id}", response_model=ApelidosEFabricas)
def trocar_fabrica(
    apelido_id: int,
    corpo: TrocaDeFabrica,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ApelidosEFabricas:
    """Corrige para qual fábrica do cadastro o apelido aponta (o texto do apelido não muda)."""
    fabrica = con.execute("SELECT id FROM fabricas WHERE nome = %s", (corpo.fabrica,)).fetchone()
    if fabrica is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha uma fábrica do cadastro.")
    achou = con.execute(
        "UPDATE app.fabrica_apelidos SET fabrica_id = %s, atualizado_por = %s, atualizado_em = clock_timestamp() WHERE id = %s RETURNING id",
        (fabrica[0], pessoa.usuario_id, apelido_id),
    ).fetchone()
    if achou is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apelido não encontrado.")
    return _tudo(con)


@roteador.delete("/{apelido_id}", response_model=ApelidosEFabricas)
def remover(
    apelido_id: int, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> ApelidosEFabricas:
    """Tira o apelido: na próxima importação esse nome volta a ser perguntado. Os resultados já importados não mudam."""
    if con.execute("DELETE FROM app.fabrica_apelidos WHERE id = %s RETURNING id", (apelido_id,)).fetchone() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Apelido não encontrado.")
    return _tudo(con)
