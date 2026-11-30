"""Importar resultados antigos de TAB e Coliformes por planilha: modelo, prévia, gravação e lista das importações (migration 116).

Permissão: a mesma de registrar resultado (registrar_analise: Admin e Analista). A prévia nunca grava; a gravação lê o mesmo arquivo
de novo, valida tudo outra vez e grava numa transação só. Desfazer o lote inteiro: Lixeira (tipo importacoes_resultados).
O arquivo vem como corpo cru do pedido (sem multipart), com limite de tamanho conferido antes de ler.
"""

from datetime import date, datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from labflow_api import importar_resultados as imp
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.excel import resposta_xlsx
from labflow_api.permissoes import exigir
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/importar-resultados", tags=["importar resultados"])

Teste = Literal["tab", "coliformes"]


class ErroDeLinha(BaseModel):
    linha: int
    motivo: str


class Exemplo(BaseModel):
    linha: int
    data_coleta: date
    origem: str
    referencia: str
    alvo: str
    fabrica: str | None
    resultado: str


class Previa(BaseModel):
    teste: str
    lidas: int  # linhas com conteúdo
    novas: int  # entram
    ja_existem: int  # ignoradas (soma das três abaixo)
    ja_importadas: int  # já entraram numa importação anterior
    ja_no_app: int  # o app já tem o teste daquele load ou tanque naquele dia
    repetidas_no_arquivo: int
    com_erro: int
    erros: list[ErroDeLinha]  # os primeiros (ERROS_MOSTRADOS)
    mais_erros: int  # quantos erros além dos mostrados
    positivas_novas: int
    periodo_de: date | None
    periodo_ate: date | None
    exemplos: list[Exemplo]


class Gravado(BaseModel):
    importacao_id: int | None  # None: nada novo para gravar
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


def _teste(nome: str) -> str:
    return imp.TESTES[nome]


def _hoje() -> date:
    return datetime.now(FUSO).date()


def _fabricas(con: psycopg.Connection) -> list[str]:
    return [n for (n,) in con.execute("SELECT nome FROM fabricas ORDER BY nome").fetchall()]


async def _corpo(pedido: Request) -> bytes:
    """O arquivo, lendo aos pedaços e parando no limite (não confia no Content-Length)."""
    declarado = pedido.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > imp.LIMITE_BYTES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"O arquivo passa de {imp.LIMITE_BYTES // (1024 * 1024)} MB. Divida a planilha em partes menores.")
    partes, total = [], 0
    async for pedaco in pedido.stream():
        total += len(pedaco)
        if total > imp.LIMITE_BYTES:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"O arquivo passa de {imp.LIMITE_BYTES // (1024 * 1024)} MB. Divida a planilha em partes menores.")
        partes.append(pedaco)
    return b"".join(partes)


def _analisar(con: psycopg.Connection, teste: str, conteudo: bytes) -> tuple[imp.Lido, list[imp.Linha], int, int, int]:
    """Lê o arquivo e separa: (lido, novas, ja_importadas, ja_no_app, repetidas_no_arquivo). Só lê o banco."""
    try:
        lido = imp.ler(conteudo, teste, set(_fabricas(con)), _hoje())
    except imp.ArquivoRecusado as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
    if not lido.validas:
        return lido, [], 0, 0, 0
    importadas = {c for (c,) in con.execute("SELECT chave FROM app.resultados_importados WHERE teste = %s", (teste,)).fetchall()}
    de = min(l.data_coleta for l in lido.validas)
    ate = max(l.data_coleta for l in lido.validas)
    no_app = {
        (origem, imp.normalizar(ref), dia)
        for origem, ref, dia in con.execute(
            "SELECT origem, load_ou_tanque, data_feito FROM bi.testes WHERE teste = %s AND fonte = 'App' AND data_feito BETWEEN %s AND %s",
            (teste, de, ate),
        ).fetchall()
        if ref
    }
    novas, vistos, ja_importadas, ja_no_app, repetidas_n = [], set(), 0, 0, 0
    for l in lido.validas:
        if l.chave in vistos:
            repetidas_n += 1
            continue
        vistos.add(l.chave)
        if l.chave in importadas:
            ja_importadas += 1
        elif (l.origem, imp.normalizar(l.referencia), l.data_coleta) in no_app:
            ja_no_app += 1
        else:
            novas.append(l)
    return lido, novas, ja_importadas, ja_no_app, repetidas_n


def _montar_previa(teste: str, lido: imp.Lido, novas: list[imp.Linha], ja_importadas: int, ja_no_app: int, repetidas: int) -> Previa:
    erros = sorted(lido.erros)
    return Previa(
        teste=teste,
        lidas=lido.lidas,
        novas=len(novas),
        ja_existem=ja_importadas + ja_no_app + repetidas,
        ja_importadas=ja_importadas,
        ja_no_app=ja_no_app,
        repetidas_no_arquivo=repetidas,
        com_erro=len(erros),
        erros=[ErroDeLinha(linha=n, motivo=m) for n, m in erros[: imp.ERROS_MOSTRADOS]],
        mais_erros=max(0, len(erros) - imp.ERROS_MOSTRADOS),
        positivas_novas=sum(1 for l in novas if l.resultado == "Positivo"),
        periodo_de=min((l.data_coleta for l in novas), default=None),
        periodo_ate=max((l.data_coleta for l in novas), default=None),
        exemplos=[
            Exemplo(linha=l.numero, data_coleta=l.data_coleta, origem=l.origem, referencia=l.navio_fase or l.referencia, alvo=l.alvo,
                    fabrica=l.fabrica, resultado=l.resultado)
            for l in novas[:5]
        ],
    )


@roteador.get("/{teste}/modelo")
def baixar_modelo(
    teste: Teste, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
):
    """O modelo em branco (gerado na hora; as fábricas da lista vêm do cadastro)."""
    nome = _teste(teste)
    return resposta_xlsx(imp.gerar_modelo(nome, _fabricas(con)), f"modelo-resultados-{teste}")


@roteador.post("/{teste}/previa", response_model=Previa)
async def previa(
    teste: Teste,
    pedido: Request,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Previa:
    """Lê a planilha e diz o que aconteceria. Não grava nada."""
    conteudo = await _corpo(pedido)
    nome = _teste(teste)

    def trabalhar() -> Previa:
        lido, novas, ja_i, ja_a, rep = _analisar(con, nome, conteudo)
        return _montar_previa(nome, lido, novas, ja_i, ja_a, rep)

    return await run_in_threadpool(trabalhar)


@roteador.post("/{teste}/gravar", response_model=Gravado, status_code=status.HTTP_201_CREATED)
async def gravar(
    teste: Teste,
    pedido: Request,
    arquivo: str = Query(default="", max_length=200),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """Grava as linhas novas e válidas, tudo numa transação (ou nada). Quem importou e quando ficam no lote."""
    conteudo = await _corpo(pedido)
    nome = _teste(teste)
    nome_do_arquivo = "".join(c for c in arquivo if c.isprintable() and c not in "\\/")[:120].strip() or None

    def trabalhar() -> Gravado:
        lido, novas, ja_i, ja_a, rep = _analisar(con, nome, conteudo)
        ja_existem = ja_i + ja_a + rep
        if not novas:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem, com_erro=len(lido.erros), texto="Nada novo para importar.")
        try:
            return _gravar(con, nome, nome_do_arquivo, pessoa, novas, ja_existem, len(lido.erros))
        except _NadaNovo:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem + len(novas), com_erro=len(lido.erros), texto="Nada novo para importar.")

    return await run_in_threadpool(trabalhar)


class _NadaNovo(Exception):
    pass


def _gravar(con, nome, nome_do_arquivo, pessoa, novas, ja_existem, com_erro) -> Gravado:
    with con.transaction():
        lote = con.execute(
            "INSERT INTO app.importacoes_resultados (teste, arquivo, linhas, importado_por) VALUES (%s, %s, 0, %s) RETURNING id",
            (nome, nome_do_arquivo, pessoa.usuario_id),
        ).fetchone()[0]
        with con.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO app.resultados_importados
                  (importacao_id, teste, chave, linha, data_coleta, data_resultado, origem, referencia, navio_fase, fabrica, lote,
                   alvo, resultado, valor, feito_por, observacao)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (teste, chave) DO NOTHING
                """,
                [
                    (lote, nome, l.chave, l.numero, l.data_coleta, l.data_resultado, l.origem, l.referencia, l.navio_fase, l.fabrica,
                     l.lote, l.alvo, l.resultado, l.valor, l.feito_por, l.observacao)
                    for l in novas
                ],
            )
        entraram = con.execute("SELECT count(*) FROM app.resultados_importados WHERE importacao_id = %s", (lote,)).fetchone()[0]
        if entraram == 0:  # outra pessoa importou as mesmas linhas no meio tempo: desfaz o lote vazio
            raise _NadaNovo()
        con.execute("UPDATE app.importacoes_resultados SET linhas = %s WHERE id = %s", (entraram, lote))
    return Gravado(
        importacao_id=lote, importadas=entraram, ja_existem=ja_existem + (len(novas) - entraram), com_erro=com_erro,
        texto=f"{entraram} resultado(s) importado(s).",
    )


@roteador.get("/{teste}", response_model=list[Importacao])
def importacoes(
    teste: Teste, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[Importacao]:
    """As importações que estão valendo (as excluídas estão na Lixeira), da mais nova para a mais antiga."""
    linhas = con.execute(
        """
        SELECT i.id, i.arquivo, i.linhas, coalesce(nullif(trim(u.nome), ''), c.usuario), i.importado_em
        FROM app.importacoes_resultados i LEFT JOIN usuarios u ON u.id = i.importado_por
        LEFT JOIN app.credenciais c ON c.usuario_id = i.importado_por
        WHERE i.teste = %s ORDER BY i.importado_em DESC, i.id DESC LIMIT 50
        """,
        (_teste(teste),),
    ).fetchall()
    return [
        Importacao(id=i, arquivo=a, linhas=n, importado_por=q, importado_em=em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M"))
        for i, a, n, q, em in linhas
    ]
