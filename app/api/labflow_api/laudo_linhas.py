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
from typing import Annotated, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from labflow_api import laudos
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir


class LinhaDoLaudo(BaseModel):
    id: int  # id do registro (o mesmo que a Lixeira e a correção de data usam)
    data: date | None
    textos: list[str]  # na ordem de EditorDeLinhas.colunas
    rotulo: str  # "load 90001 · lote 3": vai na pergunta de excluir
    # linha de OUTRO tipo no mesmo laudo (a Repetição FQ, 160): o `id` é o dela e a Lixeira/data/campos usam este tipo, não o do editor
    tipo: str | None = None
    # só estes campos (chaves de `EditorDeLinhas.campos`) abrem no "Editar" desta linha; None = todos
    campos: list[str] | None = None


class CampoEditavel(BaseModel):
    """Um campo da linha que o "Editar" abre: `coluna` é o índice dele em `textos`/`colunas` (de onde vem o valor atual)."""

    chave: str  # o que o banco entende (ex.: "numero", "CT")
    rotulo: str
    coluna: int
    tipo: Literal["texto", "resultado"]


@dataclass(frozen=True)
class EditorDeLinhas:
    tipo: str  # o tipo da Lixeira / de app.laudo_mudar_data (ex.: "recebimento_nfc")
    colunas: tuple[str, ...]  # os títulos da lista
    listar: Callable[[psycopg.Connection, int], list[LinhaDoLaudo]]  # as linhas da folha, NA ORDEM DO PDF
    # o que o Excluir faz, em uma frase para a pessoa (a pergunta completa vem da prévia da Lixeira)
    exclusao: str = "tira a linha do laudo e manda o registro dela para a Lixeira (volta em 30 dias)"
    # "Editar campos" (opcional, 14/12): os campos que o botão Editar abre e como cada texto vira o que o banco guarda
    # (app.laudo_editar_linha, 158). Vazio = o laudo não tem esse botão. `converter(campo, texto)` devolve o valor do jsonb
    # (None = limpar o campo) ou levanta HTTPException 422 com a mensagem para a pessoa.
    campos: tuple[CampoEditavel, ...] = ()
    converter: Callable[[CampoEditavel, str], object] | None = None
    vazio: str = "Esta folha não tem linhas."  # o que a tela diz quando a lista vem vazia


class ListaDeLinhas(BaseModel):
    editavel: bool
    motivo: str | None
    tipo: str
    colunas: list[str]
    exclusao: str
    campos: list[CampoEditavel] = []
    vazio: str = "Esta folha não tem linhas."
    linhas: list[LinhaDoLaudo]


class NovaData(BaseModel):
    data: date


class NovosCampos(BaseModel):
    # chave -> texto digitado (só as chaves do editor); 20 cabe com folga: load 6, item 6, fábrica 3, lote 4, resultado 12
    campos: dict[str, Annotated[str, Field(max_length=20)]] = Field(min_length=1, max_length=12)
    motivo: str | None = Field(default=None, max_length=300)


roteador = APIRouter(prefix="/laudos", tags=["laudos"])

# Tipos de linha que não passam por app.laudo_mudar_data / app.laudo_editar_linha (essas são do lote): (mudar data, editar campos)
FUNCOES_POR_TIPO = {
    "repeticoes_fcoj": ("SELECT app.repeticao_fcoj_mudar_data(%s, %s, %s)", "SELECT app.repeticao_fcoj_editar(%s, %s, %s, %s)"),
}


def _linha_do_pedido(con: psycopg.Connection, editor: EditorDeLinhas, pagina_id: int, linha_id: int, tipo: str | None) -> tuple[str, LinhaDoLaudo]:
    """A linha pedida TEM de estar nesta folha: o par (tipo, id) vem da lista que o próprio servidor monta, nunca é confiado."""
    tipo_pedido = tipo or editor.tipo
    for l in editor.listar(con, pagina_id):
        if l.id == linha_id and (l.tipo or editor.tipo) == tipo_pedido:
            return tipo_pedido, l
    raise HTTPException(status.HTTP_404_NOT_FOUND, "Essa linha não está mais nesta folha.")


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
        tipo=editor.tipo, colunas=list(editor.colunas), exclusao=editor.exclusao, campos=list(editor.campos), vazio=editor.vazio,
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
    tipo: str | None = Query(default=None, max_length=40),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ListaDeLinhas:
    """Muda a data da análise no REGISTRO (a fonte do app e do laudo) e põe as linhas na ordem nova."""
    laudo, editor = _editor(nome)
    laudos._da_pagina(con, laudo, pagina_id)
    if not laudos.folha_aberta(con, pagina_id):
        raise HTTPException(status.HTTP_409_CONFLICT, 'A folha está finalizada. Use "Editar" para reabri-la antes.')
    tipo_linha, _ = _linha_do_pedido(con, editor, pagina_id, linha_id, tipo)
    try:
        with con.transaction():
            if tipo_linha in FUNCOES_POR_TIPO:
                con.execute(FUNCOES_POR_TIPO[tipo_linha][0], (pessoa.usuario_id, linha_id, pedido.data))
            else:
                con.execute("SELECT app.laudo_mudar_data(%s, %s, %s, %s)", (pessoa.usuario_id, editor.tipo, linha_id, pedido.data))
            if laudo.preparar:
                laudo.preparar(con)  # a ordem mudou: as folhas em preenchimento se refazem (só elas)
    except psycopg.errors.RaiseException as erro:
        mensagem = erro.diag.message_primary or "O banco recusou o pedido."
        codigo = status.HTTP_404_NOT_FOUND if "não encontrada" in mensagem else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(codigo, mensagem) from None
    return _lista(con, editor, pagina_id)


@roteador.put("/{nome}/{pagina_id}/linhas/{linha_id}", response_model=ListaDeLinhas)
def editar_campos(
    nome: str,
    pagina_id: int,
    linha_id: int,
    pedido: NovosCampos,
    tipo: str | None = Query(default=None, max_length=40),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ListaDeLinhas:
    """Corrige os campos da linha NO REGISTRO (a fonte do app e do laudo); o laudo sai igual. Só folha em preenchimento."""
    laudo, editor = _editor(nome)
    if not editor.campos or editor.converter is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Este laudo não tem edição dos campos da linha.")
    laudos._da_pagina(con, laudo, pagina_id)
    if not laudos.folha_aberta(con, pagina_id):
        raise HTTPException(status.HTTP_409_CONFLICT, 'A folha está finalizada. Use "Editar" para reabri-la antes.')
    tipo_linha, linha = _linha_do_pedido(con, editor, pagina_id, linha_id, tipo)
    por_chave = {c.chave: c for c in editor.campos}
    permitidos = por_chave if linha.campos is None else {k: c for k, c in por_chave.items() if k in linha.campos}
    desconhecidos = [k for k in pedido.campos if k not in permitidos]
    if desconhecidos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Campo não editável: {desconhecidos[0]}.")
    valores = {k: editor.converter(por_chave[k], t) for k, t in pedido.campos.items()}
    motivo = (pedido.motivo or "").strip() or None
    try:
        with con.transaction():
            if tipo_linha in FUNCOES_POR_TIPO:
                con.execute(FUNCOES_POR_TIPO[tipo_linha][1], (pessoa.usuario_id, linha_id, Jsonb(valores), motivo))
            else:
                con.execute("SELECT app.laudo_editar_linha(%s, %s, %s, %s, %s)", (pessoa.usuario_id, editor.tipo, linha_id, Jsonb(valores), motivo))
            if laudo.preparar:
                laudo.preparar(con)  # a ordem/lote pode ter mudado: as folhas em preenchimento se refazem
    except psycopg.errors.RaiseException as erro:
        mensagem = erro.diag.message_primary or "O banco recusou o pedido."
        codigo = status.HTTP_404_NOT_FOUND if "não encontrada" in mensagem else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(codigo, mensagem) from None
    except (psycopg.errors.DeadlockDetected, psycopg.errors.LockNotAvailable):
        raise HTTPException(status.HTTP_409_CONFLICT, "Outra pessoa está editando agora. Tente de novo.") from None
    return _lista(con, editor, pagina_id)
