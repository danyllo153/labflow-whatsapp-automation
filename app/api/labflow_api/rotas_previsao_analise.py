"""Navios: aba "Previsao de analise" da viagem (so leitura, nada e gravado)."""

import psycopg
from fastapi import APIRouter, Depends

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.previsao_analise import calcular_previsao
from labflow_api.rotas_navios_revisao import _revisao_atual, _tanques_da_revisao, _viagem

roteador = APIRouter(prefix="/navios", tags=["navios-previsao"])


@roteador.get("/viagens/{viagem_id}/previsao-analise")
def previsao_analise(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),  # a mesma permissão de ver a página do navio
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    _viagem(con, viagem_id)  # 404 se a viagem não existe
    atual = _revisao_atual(con, viagem_id)
    if atual is None:
        return calcular_previsao(None)
    tanques = [
        {
            "codigo": r["tq_navio"],
            "item": r["item"],
            "toneladas": r["toneladas"],
            "vazio": r["vazio"],
            "tem_destino": bool(r["nome_destino"]),
            "grupo": r["destino_grupo"],
            "tab_individual": bool(r["destino_tab"]),
        }
        for r in _tanques_da_revisao(con, atual["id"])
    ]
    return {**calcular_previsao(tanques), "revisao": atual["numero"]}
