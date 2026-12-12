"""Concluir em lote (CT-C1, S4): marcar vários drops ou leituras e dar um "Ok" só, com prévia antes do Confirmar.

Rota nova, sem migration: confere TODOS os itens e só então chama as mesmas funções do banco das telas (concluir_drops e
concluir_leitura), dentro de uma transação. Se um item não confere (não existe, já foi concluído ou ainda não venceu), nada é
gravado. Máximo de itens por vez: 50 (decisão do Danyllo). Permissão `registrar_analise` no servidor; a recusa não conta o
que há no banco, só diz para atualizar a tela.
"""

from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_admin import _recusa_do_banco
from labflow_api.rotas_analise_recebimento import _hoje
from labflow_api.rotas_apps_analise import Gravacao, ItemLeitura, exigir_resultado_na_final

MAXIMO_POR_VEZ = 50
ROTULO_DA_ETAPA = {"pre": "Pré-leitura", "final": "Leitura final"}
RECUSA = "Algum item da lista não está mais pendente. Nada foi gravado: atualize a tela e marque de novo."

roteador = APIRouter(prefix="/analises", tags=["concluir em lote"])


class ConcluirEmLote(BaseModel):
    tipo: Literal["drops", "leituras"]
    ids: list[int] = Field(default_factory=list, max_length=1000)  # drops
    itens: list[ItemLeitura] = Field(default_factory=list, max_length=1000)  # leituras
    previa: bool = True


def _nome_do_navio(navio: str | None) -> str:
    return f"{navio} " if navio else ""


@roteador.post("/concluir-lote", response_model=Gravacao)
def concluir_em_lote(
    pedido: ConcluirEmLote,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    if pedido.tipo == "drops":
        chaves = sorted(set(pedido.ids))
        enviados = len(pedido.ids)
    else:
        chaves = sorted({(i.analise_id, i.etapa) for i in pedido.itens})
        enviados = len(pedido.itens)
    if not chaves:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Marque pelo menos um item.")
    if enviados > MAXIMO_POR_VEZ:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Marque no máximo {MAXIMO_POR_VEZ} itens por vez.")
    hoje = _hoje(con)
    try:
        with con.transaction():  # um item recusado desfaz tudo
            if pedido.tipo == "drops":
                linhas = con.execute(
                    """
                    SELECT drop_id, drop, tanque, navio FROM bi.drops
                    WHERE drop_id = ANY(%s) AND NOT concluido AND prevista <= %s ORDER BY prevista, navio NULLS FIRST, tanque, drop
                    """,
                    (chaves, hoje),
                ).fetchall()
                if len(linhas) != len(chaves):
                    raise HTTPException(status.HTTP_409_CONFLICT, RECUSA)
                nomes = [f"{_nome_do_navio(n)}tanque {t} {d}" for _, d, t, n in linhas]
                dados: dict = {"concluidos": len(linhas)}
                if not pedido.previa:
                    r = con.execute(
                        "SELECT concluir_drops(%s, %s, NULL, NULL, NULL, false)", (pessoa.usuario_id, [i for i, *_ in linhas])
                    ).fetchone()[0]
                    if r.get("concluidos") != len(chaves):
                        raise HTTPException(status.HTTP_409_CONFLICT, RECUSA)
                    dados = r
            else:
                linhas = []
                for analise_id, etapa in chaves:
                    achada = con.execute(
                        """
                        SELECT tanque, navio, frasco, linha_relatorio FROM bi.leituras_nfc
                        WHERE analise_id = %s AND etapa = %s AND NOT lida AND prevista <= %s
                        """,
                        (analise_id, ROTULO_DA_ETAPA[etapa], hoje),
                    ).fetchone()
                    if achada is None:
                        raise HTTPException(status.HTTP_409_CONFLICT, RECUSA)
                    linhas.append(achada)
                exigir_resultado_na_final(con, [{"analise_id": a, "etapa": e} for a, e in chaves])  # B.L/Psicro final pede o resultado
                nomes = [f"{_nome_do_navio(n)}tanque {t} {f} ({lr})" for t, n, f, lr in linhas]
                dados = {"concluidas": len(linhas)}
                if not pedido.previa:
                    r = con.execute(
                        "SELECT concluir_leitura(%s, %s)",
                        (pessoa.usuario_id, Jsonb([{"analise_id": a, "etapa": e} for a, e in chaves])),
                    ).fetchone()[0]
                    if r.get("concluidas") != len(chaves):
                        raise HTTPException(status.HTTP_409_CONFLICT, RECUSA)
                    dados = r
    except psycopg.errors.RaiseException as erro:
        raise _recusa_do_banco(erro) from None
    n = len(nomes)
    texto = f"{n} {'item' if n == 1 else 'itens'}: " + "; ".join(nomes) + "."
    return Gravacao(ok=True, previa=pedido.previa, texto=texto, dados=dados)
