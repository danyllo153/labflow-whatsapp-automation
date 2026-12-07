"""Importar o histórico das bombas para os Tanquinhos de FCOJ: prévia, gravação e lista das importações (migration 127, tarefa C34).

Mesma ideia do "Importar resultados": a prévia nunca grava; a gravação lê o mesmo arquivo de novo, valida tudo outra vez e grava
numa transação só (ou nada). Quem importa: Admin e Analista (registrar_analise). Sem duplicar: a chave de cada bomba é
"bombas|data|número" (UNIQUE), e uma bomba que o app já tem naquela data (registrada pela tela) também não entra. Desfazer o lote
inteiro: Lixeira (tipo importacoes_resultados; o fecho leva as coletas e as bombas importadas, a restauração devolve).
O arquivo vem como corpo cru do pedido (sem multipart), com o limite de tamanho conferido antes de ler.
"""

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from datetime import date

from labflow_api import banco
from labflow_api import exportar_bombas
from labflow_api import importar_bombas as bombas
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.excel import resposta_xlsx
from labflow_api.importar_resultados import ArquivoRecusado
from labflow_api.permissoes import exigir
from labflow_api.rotas_fcoj_micro import classificar, limite_em, limites_da_analise
from labflow_api.rotas_importar_resultados import _corpo, _hoje
from labflow_api.rotas_paginas import _barrar_coletor
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/fcoj-micro/importar-bombas", tags=["FCOJ: importar bombas"])

TESTE = "Bombas"
EXEMPLOS = 8


class ErroDeLinha(BaseModel):
    aba: str
    linha: int
    motivo: str


class Exemplo(BaseModel):
    aba: str
    linha: int
    data_coleta: str  # aaaa-mm-dd
    nome: str  # "Bomba 3"
    swab: bool
    resultado: str  # "C.T 48h <10 · B.L 72h 40"


class Previa(BaseModel):
    lidas: int  # linhas de bomba encontradas na planilha
    novas: int  # entram
    ja_existem: int  # ignoradas (soma das duas abaixo)
    ja_importadas: int
    ja_no_app: int  # o app já tem aquela bomba naquele dia
    sem_resultado: int  # "-" ou vazio, sem Swab: não entram e não são erro
    com_erro: int
    erros: list[ErroDeLinha]
    mais_erros: int
    periodo_de: str | None
    periodo_ate: str | None
    coletas_novas: int  # dias diferentes
    com_swab: int
    exemplos: list[Exemplo]
    abas_lidas: int
    abas_puladas: int


class Gravado(BaseModel):
    importacao_id: int | None
    importadas: int
    ja_existem: int
    com_erro: int
    texto: str


class Importacao(BaseModel):
    id: int
    arquivo: str | None
    linhas: int
    importado_por: str | None
    importado_em: str


def _analisar(con: psycopg.Connection, conteudo: bytes):
    """(lido, novas, ja_importadas, ja_no_app). Só lê o banco."""
    try:
        lido = bombas.ler_bombas(conteudo, _hoje())
    except ArquivoRecusado as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
    if not lido.validas:
        return lido, [], 0, 0
    importadas = {c for (c,) in con.execute("SELECT chave FROM app.tanquinhos_bombas WHERE chave IS NOT NULL").fetchall()}
    de, ate = min(l.data for l in lido.validas), max(l.data for l in lido.validas)
    no_app = {
        (dia, bomba)
        for dia, bomba in con.execute(
            """
            SELECT t.coletado_em, b.bomba FROM app.tanquinhos_bombas b JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
            WHERE t.importacao_id IS NULL AND t.coletado_em BETWEEN %s AND %s
            """,
            (de, ate),
        ).fetchall()
    }
    novas, ja_i, ja_a = [], 0, 0
    for l in lido.validas:
        if l.chave in importadas:
            ja_i += 1
        elif (l.data, l.bomba) in no_app:
            ja_a += 1
        else:
            novas.append(l)
    return lido, novas, ja_i, ja_a


def _montar_previa(lido, novas: list, ja_i: int, ja_a: int) -> Previa:
    return Previa(
        lidas=lido.lidas,
        novas=len(novas),
        ja_existem=ja_i + ja_a,
        ja_importadas=ja_i,
        ja_no_app=ja_a,
        sem_resultado=lido.sem_resultado,
        com_erro=len(lido.erros),
        erros=[ErroDeLinha(aba=a, linha=n, motivo=m) for n, m, a in lido.erros[: bombas.ERROS_MOSTRADOS]],
        mais_erros=max(0, len(lido.erros) - bombas.ERROS_MOSTRADOS),
        periodo_de=min(l.data for l in novas).isoformat() if novas else None,
        periodo_ate=max(l.data for l in novas).isoformat() if novas else None,
        coletas_novas=len({l.data for l in novas}),
        com_swab=sum(1 for l in novas if l.swab),
        exemplos=[
            Exemplo(aba=l.aba, linha=l.numero, data_coleta=l.data.isoformat(), nome=f"Bomba {l.bomba}", swab=l.swab, resultado=l.resultado)
            for l in novas[:EXEMPLOS]
        ],
        abas_lidas=lido.abas_lidas,
        abas_puladas=len(lido.abas_puladas),
    )


@roteador.post("/previa", response_model=Previa)
async def previa(
    pedido: Request,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Previa:
    """Lê a planilha e diz o que aconteceria. Não grava nada."""
    _barrar_coletor(pessoa)
    conteudo = await _corpo(pedido)

    def trabalhar() -> Previa:
        lido, novas, ja_i, ja_a = _analisar(con, conteudo)
        return _montar_previa(lido, novas, ja_i, ja_a)

    return await run_in_threadpool(trabalhar)


class _NadaNovo(Exception):
    pass


@roteador.post("/gravar", response_model=Gravado, status_code=status.HTTP_201_CREATED)
async def gravar(
    pedido: Request,
    arquivo: str = Query(default="", max_length=200),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """Grava as bombas novas e válidas, tudo numa transação (ou nada). Quem importou e quando ficam no lote."""
    _barrar_coletor(pessoa)
    conteudo = await _corpo(pedido)
    nome_do_arquivo = "".join(c for c in arquivo if c.isprintable() and c not in "\\/")[:120].strip() or None

    def trabalhar() -> Gravado:
        lido, novas, ja_i, ja_a = _analisar(con, conteudo)
        ja_existem = ja_i + ja_a
        if not novas:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem, com_erro=len(lido.erros), texto="Nada novo para importar.")
        try:
            return _gravar(con, nome_do_arquivo, pessoa, novas, ja_existem, len(lido.erros))
        except _NadaNovo:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem + len(novas), com_erro=len(lido.erros), texto="Nada novo para importar.")

    return await run_in_threadpool(trabalhar)


def _gravar(con: psycopg.Connection, nome_do_arquivo: str | None, pessoa: PessoaLogada, novas: list, ja_existem: int, com_erro: int) -> Gravado:
    with con.transaction():
        # uma importação de bombas por vez: a conferência de "já existe" abaixo vale até o fim da transação
        con.execute("SELECT pg_advisory_xact_lock(61, 1)")
        importadas = {c for (c,) in con.execute("SELECT chave FROM app.tanquinhos_bombas WHERE chave IS NOT NULL").fetchall()}
        de, ate = min(l.data for l in novas), max(l.data for l in novas)
        no_app = set(
            con.execute(
                """
                SELECT t.coletado_em, b.bomba FROM app.tanquinhos_bombas b JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
                WHERE t.importacao_id IS NULL AND t.coletado_em BETWEEN %s AND %s
                """,
                (de, ate),
            ).fetchall()
        )
        validas = [l for l in novas if l.chave not in importadas and (l.data, l.bomba) not in no_app]
        if not validas:
            raise _NadaNovo()
        lote = con.execute(
            "INSERT INTO app.importacoes_resultados (teste, arquivo, linhas, importado_por) VALUES (%s, %s, 0, %s) RETURNING id",
            (TESTE, nome_do_arquivo, pessoa.usuario_id),
        ).fetchone()[0]
        por_dia: dict = {}
        for l in validas:
            por_dia.setdefault(l.data, []).append(l)
        for dia, linhas in sorted(por_dia.items()):
            tid = con.execute(
                "INSERT INTO app.tanquinhos_fcoj (coletado_em, registrado_por, importacao_id) VALUES (%s, %s, %s) RETURNING id",
                (dia, pessoa.usuario_id, lote),
            ).fetchone()[0]
            for l in sorted(linhas, key=lambda x: x.bomba):
                con.execute(
                    """
                    INSERT INTO app.tanquinhos_bombas
                      (tanquinho_id, bomba, swab, ct48, ct48_sinal, bl72, bl72_sinal, bl120, bl120_sinal, chave)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    """,
                    (tid, l.bomba, l.swab, l.ct48, l.ct48_sinal, l.bl72, l.bl72_sinal, l.bl120, l.bl120_sinal, l.chave),
                )
        con.execute("UPDATE app.importacoes_resultados SET linhas = %s WHERE id = %s", (len(validas), lote))
        banco.analisar_apos_importacao(con, len(validas), "app.tanquinhos_fcoj", "app.tanquinhos_bombas")
    return Gravado(
        importacao_id=lote, importadas=len(validas), ja_existem=ja_existem + (len(novas) - len(validas)), com_erro=com_erro,
        texto=f"{len(validas)} bomba(s) importada(s).",
    )


@roteador.get("", response_model=list[Importacao])
def importacoes(pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)) -> list[Importacao]:
    """As importações que estão valendo (as excluídas estão na Lixeira), da mais nova para a mais antiga."""
    _barrar_coletor(pessoa)
    linhas = con.execute(
        """
        SELECT i.id, i.arquivo, i.linhas, coalesce(nullif(trim(u.nome), ''), c.usuario), i.importado_em
        FROM app.importacoes_resultados i LEFT JOIN usuarios u ON u.id = i.importado_por
        LEFT JOIN app.credenciais c ON c.usuario_id = i.importado_por
        WHERE i.teste = %s ORDER BY i.importado_em DESC, i.id DESC LIMIT 50
        """,
        (TESTE,),
    ).fetchall()
    return [
        Importacao(id=i, arquivo=a, linhas=n, importado_por=q, importado_em=em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M"))
        for i, a, n, q, em in linhas
    ]


@roteador.get("/exportar")
def exportar(
    de: date | None = Query(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1)),
    ate: date | None = Query(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1)),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    """Excel das bombas (importadas e registradas) no padrão da planilha do laboratório, no período escolhido (as duas pontas valem)."""
    _barrar_coletor(pessoa)
    if de and ate and ate < de:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data final não pode ser antes da inicial.")
    coletas: dict = {}
    for dia, bomba, swab, c, sc, b72, s72, b120, s120 in con.execute(
        """
        SELECT t.coletado_em, b.bomba, b.swab, b.ct48, b.ct48_sinal, b.bl72, b.bl72_sinal, b.bl120, b.bl120_sinal
        FROM app.tanquinhos_bombas b JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
        WHERE (%s::date IS NULL OR t.coletado_em >= %s) AND (%s::date IS NULL OR t.coletado_em <= %s)
        ORDER BY t.coletado_em, b.bomba
        """,
        (de, de, ate, ate),
    ).fetchall():
        coletas.setdefault(dia, []).append((bomba, swab, c, sc, b72, s72, b120, s120))
    h_t, h_s = limites_da_analise(con, "tanquinho"), limites_da_analise(con, "swab_srk")

    def situacao(swab: bool, parametro: str, dia, valor, sinal) -> str:  # os limites que valiam no dia da coleta (Swab: os do Swab SRK)
        hist = h_s if swab else h_t
        return classificar(valor, limite_em(hist, parametro, "alerta", dia), limite_em(hist, parametro, "acao", dia), sinal)

    return resposta_xlsx(exportar_bombas.gerar(coletas, situacao), "bombas")
