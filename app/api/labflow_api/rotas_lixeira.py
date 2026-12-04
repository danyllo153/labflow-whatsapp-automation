"""Lixeira: excluir qualquer registro pelo app e restaurar (pedido do Danyllo, 29/11/2026; migration 112).

Excluir não pede motivo: a pessoa confirma na tela e o registro (com tudo que depende dele) vai para a Lixeira, de onde qualquer
pessoa pode restaurá-lo por 30 dias; depois disso some de vez. Quem excluiu e quando ficam guardados.

A regra mora no banco (funções app.lixeira_excluir / lixeira_restaurar / lixeira_limpar, SECURITY DEFINER): o app não grava
nas tabelas do bot e não consegue escrever na foto da Lixeira. Aqui ficam só a porta de entrada (login, tipo conhecido), a
conferência das folhas de laudo na restauração (as regras de cada laudo moram em laudos.py) e a tela de listagem.
"""

import logging

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg import sql
from pydantic import BaseModel, Field
from psycopg.types.json import Jsonb

from labflow_api import banco, laudo_asseptico, laudo_esterilizacao, laudos, rotas_material_asseptico
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_turno import FUSO

registro = logging.getLogger("labflow.lixeira")

DIAS_NA_LIXEIRA = 30  # a mesma conta de app.lixeira_limpar() (migration 112)

roteador = APIRouter(prefix="/lixeira", tags=["lixeira"])


class PedidoDeExclusao(BaseModel):
    tipo: str = Field(min_length=1, max_length=40)
    id: int = Field(ge=1)


class Excluido(BaseModel):
    lixeira_id: int
    rotulo: str
    itens: int


class ItemDaLixeira(BaseModel):
    id: int
    tipo: str
    tela: str
    rotulo: str
    itens: int  # quantos registros vão junto (o registro e o que dependia dele)
    excluido_por: str | None
    excluido_em: str
    dias_restantes: int


class Lixeira(BaseModel):
    dias: int = DIAS_NA_LIXEIRA
    itens: list[ItemDaLixeira]


class Restaurado(BaseModel):
    rotulo: str
    tela: str


def _recusa(erro: psycopg.errors.RaiseException) -> HTTPException:
    mensagem = erro.diag.message_primary or "O banco recusou o pedido."
    if "não encontrad" in mensagem.lower() or "não está mais" in mensagem.lower():
        return HTTPException(status.HTTP_404_NOT_FOUND, mensagem)
    if mensagem.startswith("Não dá para restaurar"):
        return HTTPException(status.HTTP_409_CONFLICT, mensagem)
    return HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, mensagem)


def limpar(con: psycopg.Connection) -> int:
    """Tira da Lixeira o que passou de 30 dias (a foto some de vez). Devolve quantos itens saíram."""
    return con.execute("SELECT app.lixeira_limpar()").fetchone()[0]


def ao_iniciar() -> None:
    """Na abertura do app: limpeza dos itens de mais de 30 dias. Nunca impede o app de abrir."""
    try:
        with banco.conectar() as con:
            n = limpar(con)
        if n:
            registro.info("Lixeira: %s item(ns) com mais de %s dias saíram de vez.", n, DIAS_NA_LIXEIRA)
    except Exception as e:
        registro.warning("Lixeira não limpou na abertura: %s", e)


def _capacidades() -> dict[str, int]:
    return {nome: laudo.capacidade for nome, laudo in laudos.LAUDOS.items()}


@roteador.get("", response_model=Lixeira)
def listar(pessoa: PessoaLogada = Depends(exigir("usar_lixeira")), con: psycopg.Connection = Depends(obter_conexao)) -> Lixeira:
    limpar(con)
    itens = []
    agora = con.execute("SELECT clock_timestamp()").fetchone()[0]
    for id_, tipo, tela, rotulo, qtd, por, em in con.execute(
        """
        SELECT x.id, x.tipo, x.tela, x.rotulo, x.itens, coalesce(nullif(trim(u.nome), ''), c.usuario), x.excluido_em
        FROM app.lixeira x LEFT JOIN usuarios u ON u.id = x.excluido_por LEFT JOIN app.credenciais c ON c.usuario_id = x.excluido_por
        ORDER BY x.excluido_em DESC, x.id DESC
        """
    ).fetchall():
        restam = DIAS_NA_LIXEIRA - (agora - em).days
        itens.append(
            ItemDaLixeira(
                id=id_, tipo=tipo, tela=tela, rotulo=rotulo, itens=qtd, excluido_por=por,
                excluido_em=em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M"), dias_restantes=max(restam, 0),
            )
        )
    return Lixeira(itens=itens)


# como cada tabela aparece na frase "e 10 lotes" da confirmação: (singular, plural)
NOMES = {
    "public.recebimento_lotes": ("lote", "lotes"), "public.compostas": ("composta", "compostas"), "public.testes": ("teste", "testes"),
    "public.contagens": ("leitura", "leituras"), "public.recebimento_nfc": ("lote NFC", "lotes NFC"),
    "public.arquivo_recebimento": ("item no arquivo", "itens no arquivo"), "public.arquivo_amostras": ("item no arquivo", "itens no arquivo"),
    "public.composta_lotes": ("vínculo de composta", "vínculos de composta"), "public.drops": ("drop", "drops"),
    "public.analises": ("análise", "análises"), "public.leituras_placas": ("leitura de placas", "leituras de placas"),
    "public.desvios_drop": ("desvio de drop", "desvios de drop"), "public.desvios_tanque": ("desvio de tanque", "desvios de tanque"),
    "public.embarque_amostras": ("amostra de embarque", "amostras de embarque"), "public.embarque_loads": ("load de embarque", "loads de embarque"),
    "public.contagens_nfc": ("leitura NFC", "leituras NFC"), "app.leituras_drop": ("leitura de drop", "leituras de drop"),
    "app.resultados_agua_consumo": ("ponto de água", "pontos de água"), "app.recebimento_laudo": ("linha de laudo", "linhas de laudo"),
    "app.recebimento_nfc_laudo": ("linha de laudo", "linhas de laudo"), "app.compostas_testes": ("marca de teste", "marcas de teste"),
    "app.pulos_dispensados": ("aviso dispensado", "avisos dispensados"),
    "app.tanquinhos_fcoj": ("coleta de bombas", "coletas de bombas"), "app.tanquinhos_bombas": ("bomba", "bombas"),
}


NOMES.update({
    "app.lotes_meio": ("lote de meio", "lotes de meio"), "app.coletas_agua_processo": ("coleta de água", "coletas de água"),
    "app.coletas_superficie": ("coleta de superfície", "coletas de superfície"), "app.material_asseptico": ("dia de material", "dias de material"),
    "app.fluxo_laminar": ("dia de branco", "dias de branco"), "app.esterilizacoes": ("esterilização", "esterilizações"),
    "app.coletas_agua_consumo": ("coleta de água", "coletas de água"), "public.coletas": ("coleta", "coletas"),
    "public.loads": ("load", "loads"), "public.embarques": ("embarque", "embarques"),
})


class JuntoNaExclusao(BaseModel):
    o_que: str
    quantidade: int


class PreviaDaExclusao(BaseModel):
    rotulo: str
    junto: list[JuntoNaExclusao]  # o que vai junto com o registro (vazio = só ele)


def juntos(tabelas: list[dict] | None) -> list[JuntoNaExclusao]:
    """[{tabela, n}] do banco -> "10 lotes", "2 compostas"..."""
    junto = []
    for t in tabelas or []:
        if t["n"] > 0:
            nome = t["tabela"].replace('"', "")
            um, varios = NOMES.get(nome, (nome.split(".")[-1].replace("_", " "),) * 2)
            junto.append(JuntoNaExclusao(o_que=um if t["n"] == 1 else varios, quantidade=t["n"]))
    return junto


@roteador.get("/previa", response_model=PreviaDaExclusao)
def previa(
    tipo: str = Query(min_length=1, max_length=40),
    id: int = Query(ge=1),
    pessoa: PessoaLogada = Depends(exigir("usar_lixeira")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> PreviaDaExclusao:
    """O que iria junto, sem excluir nada (o banco roda o fecho e desfaz). A recusa (ex.: load que está num embarque) vem igual
    à da exclusão, então a tela avisa antes do clique."""
    try:
        with con.transaction():
            dados = con.execute("SELECT app.lixeira_previa(%s, %s, %s)", (tipo, id, pessoa.usuario_id)).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        raise _recusa(erro) from None
    return PreviaDaExclusao(rotulo=dados["rotulo"], junto=juntos(dados["tabelas"]))


@roteador.post("/excluir", response_model=Excluido, status_code=status.HTTP_201_CREATED)
def excluir(
    pedido: PedidoDeExclusao,
    pessoa: PessoaLogada = Depends(exigir("usar_lixeira")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Excluido:
    """Manda o registro (e o que depende dele) para a Lixeira. O tipo vem de uma lista fechada no banco (app.lixeira_tipos)."""
    try:
        with con.transaction():
            novo = con.execute("SELECT app.lixeira_excluir(%s, %s, %s)", (pedido.tipo, pedido.id, pessoa.usuario_id)).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        raise _recusa(erro) from None
    rotulo, itens = con.execute("SELECT rotulo, itens FROM app.lixeira WHERE id = %s", (novo,)).fetchone()
    return Excluido(lixeira_id=novo, rotulo=rotulo, itens=itens)


# Tabelas (do catálogo da migration 112) cujas linhas podem precisar de folha nova na restauração
def _tabelas_conhecidas(con: psycopg.Connection) -> set[str]:
    return {t for (t,) in con.execute("SELECT tabela FROM app.lixeira_tipos")} | {
        "app.coletas_agua_processo", "app.coletas_superficie", "app.fluxo_laminar", "app.lotes_meio", "app.material_asseptico",
        "app.esterilizacoes",
    }


def _identificador(nome: str) -> sql.Identifier:
    esquema, _, tabela = nome.replace('"', "").partition(".")
    return sql.Identifier(esquema, tabela)


def _acertar_folhas(con: psycopg.Connection, sem_folha: list[dict]) -> None:
    """A linha cuja folha já foi finalizada (ou sumiu, ou encheu) volta numa folha aberta, pela regra de cada laudo."""
    permitidas = _tabelas_conhecidas(con)
    for item in sem_folha:
        tabela = item["tabela"].replace('"', "")
        if tabela not in permitidas or not item.get("pk"):
            continue
        onde = sql.SQL(" AND ").join(sql.SQL("{} = {}").format(sql.Identifier(c), sql.Literal(v)) for c, v in item["pk"].items())
        if tabela == "app.esterilizacoes":
            linha = con.execute(sql.SQL("SELECT dia, ciclo FROM app.esterilizacoes WHERE {}").format(onde)).fetchone()
            nova = laudo_esterilizacao.atribuir_pagina(con, linha[0], linha[1]) if linha else None
        elif item.get("laudo") == laudo_asseptico.NOME_DO_MODELO:  # este laudo escolhe a folha pela regra própria (dias por folha)
            nova = rotas_material_asseptico._pagina_com_vaga(con)
        elif item.get("laudo") in laudos.LAUDOS:
            nova = laudos.pagina_com_vaga(con, item["laudo"])
        else:
            nova = None
        if nova is not None:
            con.execute(sql.SQL("UPDATE {} SET {} = %s WHERE {}").format(_identificador(tabela), sql.Identifier(item["coluna"]), onde), (nova,))


@roteador.post("/{lixeira_id}/restaurar", response_model=Restaurado)
def restaurar(
    lixeira_id: int,
    pessoa: PessoaLogada = Depends(exigir("usar_lixeira")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Restaurado:
    """Devolve o registro exatamente como era, com os mesmos números e vínculos. Se algo não encaixa (ex.: já existe outro
    load com o mesmo número), nada muda e a mensagem diz o motivo."""
    try:
        with con.transaction():
            resposta = con.execute(
                "SELECT app.lixeira_restaurar(%s, %s, %s)", (lixeira_id, pessoa.usuario_id, Jsonb(_capacidades()))
            ).fetchone()[0]
            con.execute("DELETE FROM public.compostas_ocultas WHERE lixeira_id = %s", (lixeira_id,))  # as compostas voltam com o teste (146)
            _acertar_folhas(con, resposta.get("sem_folha") or [])
            for nome in resposta.get("laudos") or []:  # a linha que não coube na folha de antes volta na primeira aberta
                laudo = laudos.LAUDOS.get(nome)
                if laudo is not None and laudo.preparar is not None:
                    laudo.preparar(con)
    except psycopg.errors.RaiseException as erro:
        raise _recusa(erro) from None
    return Restaurado(rotulo=resposta["rotulo"], tela=resposta["tela"])

