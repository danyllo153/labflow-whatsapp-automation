"""Editar as linhas de uma folha de laudo em preenchimento (pedido do Danyllo, 11/12/2026): lista as linhas da folha na
ordem do PDF, muda a DATA DA ANÁLISE na fonte (o registro; migration 155) e deixa o excluir para a Lixeira (a mesma de toda
tela). Rota única para todos os laudos que registram um editor: `Laudo.editor`.

Folha finalizada não se edita aqui: primeiro "Editar" (reabrir), como já era. A ordem das linhas na folha em preenchimento é
pela data da análise (empate: a ordem em que foram registradas); folha finalizada mantém a ordem de antes, para o PDF
reimpresso sair igual ao que foi finalizado.
"""

from collections.abc import Callable
from dataclasses import dataclass
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel

from labflow_api import laudos
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir


class LinhaDoLaudo(BaseModel):
    id: int  # id do registro (o mesmo que a Lixeira e a correção de data usam)
    data: date | None
    textos: list[str]  # na ordem de EditorDeLinhas.colunas
    rotulo: str  # "load 90001 · lote 3": vai na pergunta de excluir


@dataclass(frozen=True)
class EditorDeLinhas:
    tipo: str  # o tipo da Lixeira / de app.laudo_mudar_data (ex.: "recebimento_nfc")
    colunas: tuple[str, ...]  # os títulos da lista
    listar: Callable[[psycopg.Connection, int], list[LinhaDoLaudo]]  # as linhas da folha, NA ORDEM DO PDF
    # o que o Excluir faz, em uma frase para a pessoa (a pergunta completa vem da prévia da Lixeira)
    exclusao: str = "tira a linha do laudo e manda o registro dela para a Lixeira (volta em 30 dias)"


class ListaDeLinhas(BaseModel):
    editavel: bool
    motivo: str | None
    tipo: str
    colunas: list[str]
    exclusao: str
    linhas: list[LinhaDoLaudo]


class NovaData(BaseModel):
    data: date


roteador = APIRouter(prefix="/laudos", tags=["laudos"])


def _editor(nome: str) -> tuple[laudos.Laudo, EditorDeLinhas]:
    laudo = laudos._laudo(nome)
    if laudo.editor is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este laudo não tem edição de linhas.")
    return laudo, laudo.editor


def _lista(con: psycopg.Connection, editor: EditorDeLinhas, pagina_id: int) -> ListaDeLinhas:
    aberta = laudos.folha_aberta(con, pagina_id)
    return ListaDeLinhas(
        editavel=aberta,
        motivo=None if aberta else 'A folha está finalizada. Use "Editar" na lista de finalizadas para reabri-la.',
        tipo=editor.tipo, colunas=list(editor.colunas), exclusao=editor.exclusao,
        linhas=editor.listar(con, pagina_id) if aberta else [],
    )


@roteador.get("/{nome}/{pagina_id}/linhas", response_model=ListaDeLinhas)
def listar_linhas(
    nome: str,
    pagina_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ListaDeLinhas:
    laudo, editor = _editor(nome)
    laudos._da_pagina(con, laudo, pagina_id)
    if laudo.preparar:
        laudo.preparar(con)  # a folha pode ter mudado de lugar (ordem por data)
    return _lista(con, editor, pagina_id)


@roteador.put("/{nome}/{pagina_id}/linhas/{linha_id}/data", response_model=ListaDeLinhas)
def mudar_data(
    nome: str,
    pagina_id: int,
    linha_id: int,
    pedido: NovaData,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ListaDeLinhas:
    """Muda a data da análise no REGISTRO (a fonte do app e do laudo) e põe as linhas na ordem nova."""
    laudo, editor = _editor(nome)
    laudos._da_pagina(con, laudo, pagina_id)
    if not laudos.folha_aberta(con, pagina_id):
        raise HTTPException(status.HTTP_409_CONFLICT, 'A folha está finalizada. Use "Editar" para reabri-la antes.')
    if linha_id not in {l.id for l in editor.listar(con, pagina_id)}:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Essa linha não está mais nesta folha.")
    try:
        with con.transaction():
            con.execute("SELECT app.laudo_mudar_data(%s, %s, %s, %s)", (pessoa.usuario_id, editor.tipo, linha_id, pedido.data))
            if laudo.preparar:
                laudo.preparar(con)  # a ordem mudou: as folhas em preenchimento se refazem (só elas)
    except psycopg.errors.RaiseException as erro:
        mensagem = erro.diag.message_primary or "O banco recusou o pedido."
        codigo = status.HTTP_404_NOT_FOUND if "não encontrada" in mensagem else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(codigo, mensagem) from None
    return _lista(con, editor, pagina_id)
