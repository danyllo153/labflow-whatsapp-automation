"""Aba Desvios > "Desvio em análise": o analista digita o desvio (antes escrito à mão numa folha) - migration 139.

  * GET  /paginas/desvios-analise              os desvios em análise (rascunhos) e os finalizados (os do laudo)
  * POST /paginas/desvios-analise              guarda um rascunho
  * PUT  /paginas/desvios-analise/{id}         edita um rascunho (depois de finalizado não muda mais)
  * POST /paginas/desvios-analise/{id}/finalizar   confere Conclusão e Fim, vira laudo e entra no Histórico de desvios (126)
  * GET  /paginas/desvios-analise/{id}/pdf     o laudo no layout da folha, sobre o modelo PDF enviado pelo laboratório

Permissões: tudo vale para qualquer pessoa logada (ver_paginas: Admin, Analista, Consultor e Coletor; decisão do Danyllo). Quem criou e quem
finalizou vêm da sessão; o Analista (nome que sai no laudo) é uma pessoa ativa do app, já escolhida como quem está logado. Tamanhos
validados aqui (Pydantic) e de novo no banco (CHECK); todo SQL vai por parâmetro.
"""

import hashlib
import re
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel, Field, field_validator

from labflow_api import importar_resultados as base
from labflow_api import desvios_do_app, laudo_desvio
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.nome_exportacao import disposicao, metadados_pdf
from labflow_api.permissoes import exigir
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/paginas/desvios-analise", tags=["desvios (em análise)"])

FONTE_DO_HISTORICO = "Desvio em análise"
SITUACAO_NO_HISTORICO = "Concluído"
ARQUIVO_DO_LOTE = "Desvio em análise (digitado no app)"
DATA_MINIMA = date(2000, 1, 1)
DATA_MAXIMA = date(2100, 12, 31)


class DesvioIn(BaseModel):
    """Os campos da folha, na ordem dela. Tudo opcional no rascunho; Conclusão e Fim só são exigidos ao finalizar."""

    local_ocorrencia: str = Field(default="", max_length=60)
    load_batch: str = Field(default="", max_length=30)
    lote: str = Field(default="", max_length=20)
    fabrica: str = Field(default="", max_length=40)
    tq_tmg: str = Field(default="", max_length=40)
    tq_navio: str = Field(default="", max_length=60)
    analista_id: int | None = None  # None: quem está logado
    analises: str = Field(default="", max_length=200)
    inicio: date | None = None
    fim: date | None = None
    ocorrencia: str = Field(default="", max_length=4000)
    planejamento: str = Field(default="", max_length=4000)
    conclusao: str = Field(default="", max_length=4000)

    @field_validator("*", mode="before")
    @classmethod
    def _limpar(cls, v):
        """Texto sem espaço nas pontas e sem caractere de controle (quebra de linha vale nas três caixas grandes)."""
        if isinstance(v, str):
            v = v.replace("\r\n", "\n").replace("\r", "\n").strip()
            if any(ord(c) < 32 and c != "\n" for c in v):
                raise ValueError("Caractere inválido no texto.")
        return v

    @field_validator("inicio", "fim")
    @classmethod
    def _data_possivel(cls, d: date | None) -> date | None:
        if d is not None and not (DATA_MINIMA <= d <= DATA_MAXIMA):
            raise ValueError("Data fora do intervalo possível.")
        return d


class Desvio(BaseModel):
    id: int
    local_ocorrencia: str
    load_batch: str
    lote: str
    fabrica: str
    tq_tmg: str
    tq_navio: str
    analista_id: int
    analista: str
    analises: str
    inicio: date | None
    fim: date | None
    ocorrencia: str
    planejamento: str
    conclusao: str
    situacao: str
    criado_em: str
    atualizado_em: str
    finalizado_em: str | None


class Lista(BaseModel):
    em_analise: list[Desvio]
    finalizados: list[Desvio]
    total_finalizados: int


COLUNAS = (
    "d.id, d.local_ocorrencia, d.load_batch, d.lote, d.fabrica, d.tq_tmg, d.tq_navio, d.analista_id, "
    "coalesce(nullif(trim(u.nome), ''), c.usuario, ''), d.analises, d.inicio, d.fim, d.ocorrencia, d.planejamento, d.conclusao, "
    "d.situacao, d.criado_em, d.atualizado_em, d.finalizado_em"
)
DE = "FROM app.desvios_em_analise d JOIN usuarios u ON u.id = d.analista_id LEFT JOIN app.credenciais c ON c.usuario_id = d.analista_id"


def _hora(t: datetime | None) -> str | None:
    return t.astimezone(FUSO).strftime("%d/%m/%Y %H:%M") if t else None


def _desvio(r: tuple) -> Desvio:
    (id_, local, load, lote, fab, tmg, navio, aid, analista, analises, ini, fim, ocor, plano, concl, sit, criado, atual, final) = r
    return Desvio(
        id=id_, local_ocorrencia=local, load_batch=load, lote=lote, fabrica=fab, tq_tmg=tmg, tq_navio=navio, analista_id=aid,
        analista=analista, analises=analises, inicio=ini, fim=fim, ocorrencia=ocor, planejamento=plano, conclusao=concl, situacao=sit,
        criado_em=_hora(criado) or "", atualizado_em=_hora(atual) or "", finalizado_em=_hora(final),
    )


def _um(con: psycopg.Connection, id_: int) -> tuple:
    r = con.execute(f"SELECT {COLUNAS} {DE} WHERE d.id = %s", (id_,)).fetchone()  # noqa: S608
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desvio não encontrado.")
    return r


def _analista(con: psycopg.Connection, pessoa: PessoaLogada, pedido: int | None) -> int:
    """Quem está logado, ou outra pessoa ATIVA do app escolhida na lista (422 se não for)."""
    if pedido is None or pedido == pessoa.usuario_id:
        return pessoa.usuario_id
    if con.execute("SELECT 1 FROM app.credenciais WHERE usuario_id = %s AND acesso_ativo", (pedido,)).fetchone() is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o analista entre as pessoas da lista.")
    return pedido


def _datas_em_ordem(d: DesvioIn) -> None:
    if d.inicio and d.fim and d.fim < d.inicio:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O Fim não pode ser antes do Início.")


def _parecido(texto: str) -> str:
    """O que a pessoa digitou vira "contém" (ILIKE); % e _ valem como letra."""
    return "%" + texto.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_") + "%"


@roteador.get("", response_model=Lista)
def listar(
    navio: str = Query(default="", max_length=60),
    analise: str = Query(default="", max_length=60),
    recebimento: str = Query(default="", max_length=60),
    de: date | None = None,
    ate: date | None = None,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Lista:
    """Os rascunhos (o mais mexido primeiro) e os 200 últimos finalizados.

    Filtros (só dos finalizados, para a aba Laudo; tudo por parâmetro, juntos valem "e"):
    navio = TQ Navio ou Local da ocorrência; analise = campo Análises; recebimento = Local da ocorrência (a folha não tem campo
    próprio de recebimento x embarque: o tipo vem escrito no Local); de/ate = Início da análise (sem Início, o dia em que finalizou)."""
    desvios_do_app.sincronizar(con)  # laudo do desvio concluído no app (drop, tanque), gerado sozinho (153)
    filtro: dict = {}
    onde = ["d.situacao = 'finalizado'", desvios_do_app.ORIGEM_VIVA]
    if navio.strip():
        onde.append("(d.tq_navio ILIKE %(navio)s OR d.local_ocorrencia ILIKE %(navio)s)")
        filtro["navio"] = _parecido(navio)
    if analise.strip():
        onde.append("d.analises ILIKE %(analise)s")
        filtro["analise"] = _parecido(analise)
    if recebimento.strip():
        onde.append("d.local_ocorrencia ILIKE %(recebimento)s")
        filtro["recebimento"] = _parecido(recebimento)
    dia = "coalesce(d.inicio, (d.finalizado_em AT TIME ZONE 'America/Sao_Paulo')::date)"
    if de is not None:
        onde.append(f"{dia} >= %(de)s")
        filtro["de"] = de
    if ate is not None:
        onde.append(f"{dia} <= %(ate)s")
        filtro["ate"] = ate
    abertos = con.execute(f"SELECT {COLUNAS} {DE} WHERE d.situacao = 'em_analise' ORDER BY d.atualizado_em DESC, d.id DESC LIMIT 200").fetchall()  # noqa: S608
    prontos = con.execute(  # noqa: S608
        f"SELECT {COLUNAS} {DE} WHERE {' AND '.join(onde)} ORDER BY d.finalizado_em DESC, d.id DESC LIMIT 200", filtro
    ).fetchall()
    total = con.execute(f"SELECT count(*) FROM app.desvios_em_analise WHERE situacao = 'finalizado' AND {desvios_do_app.ORIGEM_VIVA}").fetchone()[0]
    return Lista(em_analise=[_desvio(r) for r in abertos], finalizados=[_desvio(r) for r in prontos], total_finalizados=total)


@roteador.post("", response_model=Desvio, status_code=status.HTTP_201_CREATED)
def criar(
    dados: DesvioIn, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Desvio:
    """Guarda um rascunho: o desvio fica "em análise" até alguém finalizar."""
    _datas_em_ordem(dados)
    id_ = con.execute(
        """
        INSERT INTO app.desvios_em_analise
          (local_ocorrencia, load_batch, lote, fabrica, tq_tmg, tq_navio, analista_id, analises, inicio, fim, ocorrencia, planejamento, conclusao,
           criado_por)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """,
        (dados.local_ocorrencia, dados.load_batch, dados.lote, dados.fabrica, dados.tq_tmg, dados.tq_navio,
         _analista(con, pessoa, dados.analista_id), dados.analises, dados.inicio, dados.fim, dados.ocorrencia, dados.planejamento,
         dados.conclusao, pessoa.usuario_id),
    ).fetchone()[0]
    return _desvio(_um(con, id_))


def _gravar_campos(con: psycopg.Connection, id_: int, d: DesvioIn, analista: int) -> bool:
    """Atualiza os campos de um desvio AINDA em análise. False: não existe ou já foi finalizado (a trava vem do próprio UPDATE)."""
    return (
        con.execute(
            """
            UPDATE app.desvios_em_analise SET local_ocorrencia = %s, load_batch = %s, lote = %s, fabrica = %s, tq_tmg = %s, tq_navio = %s,
              analista_id = %s, analises = %s, inicio = %s, fim = %s, ocorrencia = %s, planejamento = %s, conclusao = %s,
              atualizado_em = clock_timestamp()
            WHERE id = %s AND situacao = 'em_analise' RETURNING id
            """,
            (d.local_ocorrencia, d.load_batch, d.lote, d.fabrica, d.tq_tmg, d.tq_navio, analista, d.analises, d.inicio, d.fim, d.ocorrencia,
             d.planejamento, d.conclusao, id_),
        ).fetchone()
        is not None
    )


def _nao_editavel(con: psycopg.Connection, id_: int) -> HTTPException:
    _um(con, id_)  # 404 se não existe
    return HTTPException(status.HTTP_409_CONFLICT, "Esse desvio já foi finalizado e não pode mais ser editado.")


@roteador.put("/{id_}", response_model=Desvio)
def editar(
    id_: int, dados: DesvioIn, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Desvio:
    _datas_em_ordem(dados)
    if not _gravar_campos(con, id_, dados, _analista(con, pessoa, dados.analista_id)):
        raise _nao_editavel(con, id_)
    return _desvio(_um(con, id_))


def _uma_linha(texto: str, limite: int) -> str:
    t = re.sub(r"\s+", " ", texto).strip()
    return t if len(t) <= limite else t[: limite - 1].rstrip() + "…"


def _para_o_historico(con: psycopg.Connection, pessoa: PessoaLogada, id_: int, d: DesvioIn, hoje: date) -> str:
    """Cria a linha do Histórico de desvios (126) com o que a folha tem. Devolve a chave. Mapeamento:
    Local da ocorrência -> navio/local; Load/Batch (+ Lote) -> load; TQ TMG -> tanque terra; TQ Navio -> tanque navio; Fábrica -> só se for
    do cadastro (mesma regra da planilha); Início -> data da ocorrência; Ocorrência -> ocorrência; Planejamento + Conclusão -> ação corretiva;
    situação "Concluído". O que não tem coluna lá (Analista, Análises, Fim) fica no laudo, que é gerado a partir deste cadastro."""
    chave = hashlib.sha256(f"desvio-em-analise|{id_}".encode()).hexdigest()
    cadastro = {base.normalizar(n): n for (n,) in con.execute("SELECT nome FROM fabricas").fetchall()}
    fabrica = cadastro.get(base.normalizar(d.fabrica)) if d.fabrica else None
    fabrica = fabrica.upper() if fabrica else None
    load = _uma_linha(" · ".join(x for x in (d.load_batch, f"Lote {d.lote}" if d.lote else "") if x), 60) or None
    acao = " ".join(x for x in (d.planejamento, f"Conclusão: {d.conclusao}" if d.conclusao else "") if x)
    lote = con.execute(
        "INSERT INTO app.importacoes_desvios (arquivo, linhas, importado_por) VALUES (%s, 1, %s) RETURNING id", (ARQUIVO_DO_LOTE, pessoa.usuario_id)
    ).fetchone()[0]
    con.execute(
        """
        INSERT INTO app.desvios_importados
          (importacao_id, chave, fonte, linha, data_ocorrencia, navio, load, tanque_terra, fabrica, tanque_navio, ocorrencia, acao_corretiva, situacao)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (lote, chave, FONTE_DO_HISTORICO, id_, d.inicio or hoje, _uma_linha(d.local_ocorrencia, 60) or None, load, _uma_linha(d.tq_tmg, 40) or None,
         fabrica, _uma_linha(d.tq_navio, 60) or None, _uma_linha(d.ocorrencia, 500) or "Desvio em análise (sem resumo da ocorrência).",
         _uma_linha(acao, 1000) or None, SITUACAO_NO_HISTORICO),
    )
    return chave


@roteador.post("/{id_}/finalizar", response_model=Desvio)
def finalizar(
    id_: int, dados: DesvioIn, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Desvio:
    """Guarda os campos que vieram, exige Conclusão e Fim e, numa transação só, fecha o desvio e o põe no Histórico."""
    _datas_em_ordem(dados)
    if not dados.conclusao:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escreva a Conclusão para finalizar.")
    if dados.fim is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o Fim (prazo final da análise) para finalizar.")
    analista = _analista(con, pessoa, dados.analista_id)
    with con.transaction():
        if not _gravar_campos(con, id_, dados, analista):
            raise _nao_editavel(con, id_)
        chave = _para_o_historico(con, pessoa, id_, dados, datetime.now(FUSO).date())
        con.execute(
            "UPDATE app.desvios_em_analise SET situacao = 'finalizado', historico_chave = %s, finalizado_por = %s, "
            "finalizado_em = clock_timestamp(), atualizado_em = clock_timestamp() WHERE id = %s",
            (chave, pessoa.usuario_id, id_),
        )
    return _desvio(_um(con, id_))


def _dia(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


@roteador.get("/{id_}/pdf")
def laudo(
    id_: int, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Response:
    """O PDF do desvio (rascunho ou finalizado), escrito sobre o modelo enviado em Desvios > Histórico (ou o de demonstração)."""
    d = _desvio(_um(con, id_))
    campos = laudo_desvio.CamposDoDesvio(
        local=d.local_ocorrencia, load=d.load_batch, lote=d.lote, fabrica=d.fabrica, tq_tmg=d.tq_tmg, tq_navio=d.tq_navio, analista=d.analista,
        analises=d.analises, inicio=_dia(d.inicio), fim=_dia(d.fim), ocorrencia=d.ocorrencia, planejamento=d.planejamento, conclusao=d.conclusao,
    )
    modelo = con.execute("SELECT pdf FROM app.modelos_documento WHERE nome = %s", (laudo_desvio.NOME_DO_MODELO,)).fetchone()
    pdf = laudo_desvio.gerar_pdf(campos, bytes(modelo[0]) if modelo else None)
    return Response(
        metadados_pdf(pdf), media_type="application/pdf",
        headers={"Content-Disposition": disposicao(f"desvio-em-analise-{id_}", f"desvio em analise {id_}", "pdf", "inline")},
    )
