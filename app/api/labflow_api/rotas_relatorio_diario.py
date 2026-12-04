"""Relatório diário de leituras em Excel (29/11/2026): o do dia e o de um período (uma aba por dia, a mais nova primeiro).

O molde da empresa vem do pacote (dados/modelos/relatorio-diario.xlsx, fora do Git); sem ele o layout é montado por código.
Nome do arquivo: "Relatório diário - <marca> <ano>.xlsx" (sem marca: "Relatório diário <ano>.xlsx").
"""

import unicodedata
from datetime import date, timedelta
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from psycopg.rows import dict_row

from labflow_api import excel, pendencias_turno, relatorio_diario
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.nome_exportacao import nome_da_janela, prefixo_exportacao
from labflow_api.permissoes import exigir
from labflow_api.rotas_analise_recebimento import _hoje
from labflow_api.rotas_relatorio_dia import CONCENTRADO_SQL, FINALIZADA_SQL, NFC_SQL

roteador = APIRouter(prefix="/relatorio-diario", tags=["relatório diário"])

MAXIMO_DE_DIAS = 366


def dados_do_dia(con: psycopg.Connection, dia: date):
    """(dia, conc, nfc, fin, pendências): as mesmas consultas do relatório do dia; o que conta é o que teve a leitura lançada.
    As pendências para o próximo turno (passadas ou resolvidas no dia, com quem e quando) vão num bloco no fim da aba."""
    p = {"dia": dia}
    cur = con.cursor(row_factory=dict_row)
    nfc = [r for r in cur.execute(NFC_SQL, p).fetchall() if r["linha"]]
    conc = [r for r in cur.execute(CONCENTRADO_SQL, p).fetchall() if r["linha"]]
    por, as_, desvios, desvios_tanque = con.execute(FINALIZADA_SQL, p).fetchone()
    fin = {"finalizado_por": por, "finalizado_as": as_, "desvios": desvios, "desvios_tanque": desvios_tanque}
    return dia, conc, nfc, fin, pendencias_turno.do_dia_para_excel(con, dia)


def nome_do_arquivo(ano: int) -> str:
    marca = prefixo_exportacao()
    return f"Relatório diário - {marca} {ano}.xlsx" if marca else f"Relatório diário {ano}.xlsx"


def cabecalho(nome: str) -> str:
    simples = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii").replace('"', "")
    return f"attachment; filename=\"{simples}\"; filename*=UTF-8''{quote(nome)}"


@roteador.get("/excel")
def relatorio_diario_excel(
    dia: date | None = Query(default=None),
    de: date | None = Query(default=None),
    ate: date | None = Query(default=None),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    """Com `dia`: uma aba. Com `de` e `ate`: uma aba por dia, a mais nova primeiro, como na planilha do laboratório."""
    if de is not None or ate is not None:
        if de is None or ate is None:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe a data inicial e a final.")
        if ate < de:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data final não pode ser antes da inicial.")
        if (ate - de).days + 1 > MAXIMO_DE_DIAS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"O período pode ter até {MAXIMO_DE_DIAS} dias.")
        dias = [ate - timedelta(days=i) for i in range((ate - de).days + 1)]
    else:
        dias = [dia or _hoje(con)]
    conteudo = relatorio_diario.montar_livro([dados_do_dia(con, d) for d in dias], relatorio_diario.caminho_do_molde(), nome_da_janela())
    return Response(content=conteudo, media_type=excel.MIME_XLSX, headers={"Content-Disposition": cabecalho(nome_do_arquivo(dias[0].year))})
