"""Corrigir registro (29/11): os campos que a pessoa digitou ao registrar, pela função app.corrigir_registro (migration 114).

A lista de campos de cada tipo mora no banco (app.lixeira_tipos.editaveis); a regra de cada tipo (caixa 121 a 153, datas, tamanhos)
também. Cada correção grava quem, quando e o valor antigo em historico_alteracoes. A resposta diz se a folha do laudo em que o
registro está já foi finalizada, para a tela avisar que é preciso reimprimir.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir

roteador = APIRouter(prefix="/corrigir", tags=["corrigir"])


class PedidoDeCorrecao(BaseModel):
    tipo: str = Field(min_length=1, max_length=40)
    id: int = Field(ge=1)
    campos: dict[str, str | None] = Field(min_length=1, max_length=10)


class Corrigido(BaseModel):
    rotulo: str
    folha_finalizada: bool


@roteador.post("", response_model=Corrigido)
def corrigir(
    pedido: PedidoDeCorrecao,
    pessoa: PessoaLogada = Depends(exigir("corrigir_registro")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Corrigido:
    try:
        with con.transaction():
            r = con.execute("SELECT app.corrigir_registro(%s, %s, %s, %s)", (pedido.tipo, pedido.id, Jsonb(pedido.campos), pessoa.usuario_id)).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        mensagem = erro.diag.message_primary or "O banco recusou o pedido."
        codigo = status.HTTP_404_NOT_FOUND if "não encontrado" in mensagem else status.HTTP_422_UNPROCESSABLE_ENTITY
        raise HTTPException(codigo, mensagem) from None
    return Corrigido(rotulo=r["rotulo"], folha_finalizada=r["folha_finalizada"])
