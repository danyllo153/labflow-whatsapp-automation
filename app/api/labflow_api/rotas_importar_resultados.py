"""Importar resultados antigos de TAB, Coliformes e NFC recebimento por planilha: modelo, prévia, gravação e lista das importações
(migrations 116 e 118). O app reconhece sozinho se o arquivo é o nosso modelo ou a planilha que o laboratório já usa
(importar_planilhas_lab.py); na planilha do laboratório, só entra o que for de "importar a partir de" em diante (padrão: 1 ano atrás).

Permissão: a mesma de registrar resultado (registrar_analise: Admin e Analista). A prévia nunca grava; a gravação lê o mesmo arquivo
de novo, valida tudo outra vez e grava numa transação só. Desfazer o lote inteiro: Lixeira (tipo importacoes_resultados).
O arquivo vem como corpo cru do pedido (sem multipart), com limite de tamanho conferido antes de ler.
"""

import json
import re
from datetime import date, datetime
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from labflow_api import banco
from labflow_api import importar_planilhas_lab as lab
from labflow_api import importar_resultados as imp
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.excel import resposta_xlsx
from labflow_api import rotas_fabrica_apelidos as apelidos
from labflow_api.permissoes import exigir
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/importar-resultados", tags=["importar resultados"])

Teste = Literal["tab", "coliformes", "nfc"]


class ErroDeLinha(BaseModel):
    linha: int
    motivo: str
    aba: str | None = None  # planilha do laboratório (TAB): a aba "Load NNNNN" da linha


class Exemplo(BaseModel):
    linha: int
    data_coleta: date
    origem: str
    referencia: str
    alvo: str
    fabrica: str | None
    resultado: str
    aba: str | None = None


class FabricaAConferir(BaseModel):
    como_veio: str  # o texto que não está no cadastro de fábricas
    linhas: int
    sugestao: str | None  # a fábrica do cadastro mais parecida (None: a pessoa escolhe)


class FabricaAjustada(BaseModel):
    como_veio: str
    para: str
    linhas: int


class MotivoContado(BaseModel):
    motivo: str
    quantidade: int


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
    formato: str = "Modelo do app"  # o que o app reconheceu: o modelo ou a planilha do laboratório
    a_partir_de: date | None = None  # só na planilha do laboratório
    fora_do_periodo: int = 0  # linhas antes de "importar a partir de" (não entram, não são erro)
    motivos: list[MotivoContado] = []  # as linhas com erro, agrupadas por motivo
    abas_lidas: int = 0
    abas_puladas: int = 0  # abas que não seguem o formato (resumos, safra...)
    nomes_abas_puladas: list[str] = []  # as primeiras
    fabricas_a_conferir: list[FabricaAConferir] = []  # fora do cadastro: a pessoa confirma a sugestão ou escolhe, antes de importar
    fabricas_ajustadas: list[FabricaAjustada] = []  # ajuste certo e automático (ex.: "Com" vira CON)
    fabricas_cadastro: list[str] = []  # as fábricas do sistema (as únicas que valem)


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


def _ajustes(texto: str) -> dict[str, str | None]:
    """O `ajustes_fabricas` do pedido: JSON {"como veio": "fábrica do cadastro" ou null (sem fábrica)}. Limitado e conferido."""
    if not texto:
        return {}
    try:
        dado = json.loads(texto)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de fábricas inválido.") from None
    if not isinstance(dado, dict) or len(dado) > 200 or not all(
        isinstance(k, str) and len(k) <= 40 and (v is None or (isinstance(v, str) and len(v) <= 40)) for k, v in dado.items()
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de fábricas inválido.")
    return dado


def _conferir_ajustes(ajustes: dict[str, str | None], cadastro: list[str]) -> None:
    """Nenhuma fábrica nova nasce aqui: o destino tem de ser uma do cadastro (ou None = sem fábrica)."""
    if any(v is not None and v not in cadastro for v in ajustes.values()):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha só fábricas do cadastro (ou deixe sem fábrica).")


def _analisar(con: psycopg.Connection, teste: str, conteudo: bytes, a_partir_de: date | None = None, ajustes: dict | None = None):
    """Lê o arquivo e separa: (lido, novas, ja_importadas, ja_no_app, repetidas_no_arquivo). Só lê o banco."""
    cadastro = _fabricas(con)
    _conferir_ajustes(ajustes or {}, cadastro)
    try:
        lido = lab.ler_qualquer(conteudo, teste, set(cadastro), _hoje(), a_partir_de, ajustes, apelidos.carregar(con))
    except imp.ArquivoRecusado as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
    if not lido.validas:
        return lido, [], 0, 0, 0
    if teste == lab.NFC:
        importadas = {c for (c,) in con.execute("SELECT chave FROM app.resultados_nfc_importados").fetchall()}
    else:
        importadas = {c for (c,) in con.execute("SELECT chave FROM app.resultados_importados WHERE teste = %s", (teste,)).fetchall()}
    de = min(l.data_coleta for l in lido.validas)
    ate = max(l.data_coleta for l in lido.validas)
    if teste == lab.NFC:
        no_app = {
            (load, lote, amostra)
            for load, lote, amostra in con.execute(
                """SELECT l.numero::text, r.lote, CASE r.amostra WHEN 'past' THEN 'Pasteurizado' ELSE 'Fresh' END
                   FROM recebimento_nfc r JOIN loads l ON l.id = r.load_id WHERE r.data_recebimento BETWEEN %s AND %s""",
                (de, ate),
            ).fetchall()
        }
        ja_no_app_de = lambda l: (l.load, l.lote, l.amostra) in no_app  # noqa: E731
    else:
        no_app = {
            (origem, imp.normalizar(ref), dia)
            for origem, ref, dia in con.execute(
                "SELECT origem, load_ou_tanque, data_feito FROM bi.testes WHERE teste = %s AND fonte = 'App' AND data_feito BETWEEN %s AND %s",
                (teste, de, ate),
            ).fetchall()
            if ref
        }
        ja_no_app_de = lambda l: (l.origem, imp.normalizar(l.referencia), l.data_coleta) in no_app  # noqa: E731
    novas, vistos, ja_importadas, ja_no_app_n, repetidas_n = [], set(), 0, 0, 0
    for l in lido.validas:
        if l.chave in vistos:
            repetidas_n += 1
            continue
        vistos.add(l.chave)
        if l.chave in importadas:
            ja_importadas += 1
        elif ja_no_app_de(l):
            ja_no_app_n += 1
        else:
            novas.append(l)
    return lido, novas, ja_importadas, ja_no_app_n, repetidas_n


def _a_conferir(novas: list, cadastro: list[str]) -> list[FabricaAConferir]:
    contados: dict[str, int] = {}
    for l in novas:
        veio = getattr(l, "fabrica_veio", None)
        if veio:
            contados[veio] = contados.get(veio, 0) + 1
    mapa = {imp.normalizar(f): f for f in cadastro}
    return [FabricaAConferir(como_veio=v, linhas=n, sugestao=lab.sugerir_fabrica(v, mapa)) for v, n in sorted(contados.items(), key=lambda kv: -kv[1])]  # os apelidos já resolveram o que sabiam


def _montar_previa(teste: str, lido, novas: list, ja_importadas: int, ja_no_app: int, repetidas: int, cadastro: list[str] | None = None) -> Previa:
    erros = lido.erros
    por_aba = getattr(lido, "erros_aba", {})
    contados: dict[str, int] = {}
    for _, motivo in erros:
        chave = re.sub(r"\d+", "N", motivo)
        contados[chave] = contados.get(chave, 0) + 1
    motivos = {}
    for _, motivo in erros:
        motivos.setdefault(re.sub(r"\d+", "N", motivo), motivo)
    puladas = getattr(lido, "abas_puladas", [])
    return Previa(
        teste=teste,
        lidas=lido.lidas,
        novas=len(novas),
        ja_existem=ja_importadas + ja_no_app + repetidas,
        ja_importadas=ja_importadas,
        ja_no_app=ja_no_app,
        repetidas_no_arquivo=repetidas,
        com_erro=len(erros),
        erros=[ErroDeLinha(linha=n, motivo=m, aba=por_aba.get(i)) for i, (n, m) in enumerate(erros[: imp.ERROS_MOSTRADOS])],
        mais_erros=max(0, len(erros) - imp.ERROS_MOSTRADOS),
        positivas_novas=sum(1 for l in novas if getattr(l, "resultado", "") == "Positivo"),
        periodo_de=min((l.data_coleta for l in novas), default=None),
        periodo_ate=max((l.data_coleta for l in novas), default=None),
        exemplos=[
            Exemplo(linha=l.numero, data_coleta=l.data_coleta, origem=l.origem, referencia=l.navio_fase or l.referencia, alvo=l.alvo,
                    fabrica=l.fabrica, resultado=l.resultado, aba=l.aba or None)
            for l in novas[:5]
        ],
        formato=lido.formato,
        a_partir_de=lido.a_partir_de,
        fora_do_periodo=lido.fora_do_periodo,
        motivos=[MotivoContado(motivo=motivos[k], quantidade=n) for k, n in sorted(contados.items(), key=lambda kv: -kv[1])[:20]],
        abas_lidas=lido.abas_lidas,
        abas_puladas=len(puladas),
        nomes_abas_puladas=puladas[:10],
        fabricas_a_conferir=_a_conferir(novas, cadastro or []),
        fabricas_ajustadas=[FabricaAjustada(como_veio=k, para=p, linhas=n) for k, (p, n) in getattr(lido, "ajustadas", {}).items()],
        fabricas_cadastro=cadastro or [],
    )


@roteador.get("/{teste}/modelo")
def baixar_modelo(
    teste: Teste, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
):
    """O modelo em branco (gerado na hora; as fábricas da lista vêm do cadastro)."""
    nome = _teste(teste)
    if nome == lab.NFC:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "O NFC recebimento não tem modelo: importe direto a planilha de Controle de Log NFC do laboratório.")
    return resposta_xlsx(imp.gerar_modelo(nome, _fabricas(con)), f"modelo-resultados-{teste}")


@roteador.post("/{teste}/previa", response_model=Previa)
async def previa(
    teste: Teste,
    pedido: Request,
    a_partir_de: date | None = Query(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1)),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Previa:
    """Lê a planilha e diz o que aconteceria. Não grava nada."""
    conteudo = await _corpo(pedido)
    nome = _teste(teste)

    def trabalhar() -> Previa:
        lido, novas, ja_i, ja_a, rep = _analisar(con, nome, conteudo, a_partir_de)
        return _montar_previa(nome, lido, novas, ja_i, ja_a, rep, _fabricas(con))

    return await run_in_threadpool(trabalhar)


@roteador.post("/{teste}/gravar", response_model=Gravado, status_code=status.HTTP_201_CREATED)
async def gravar(
    teste: Teste,
    pedido: Request,
    arquivo: str = Query(default="", max_length=200),
    a_partir_de: date | None = Query(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1)),
    ajustes_fabricas: str = Query(default="", max_length=8000),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """Grava as linhas novas e válidas, tudo numa transação (ou nada). Quem importou e quando ficam no lote."""
    conteudo = await _corpo(pedido)
    nome = _teste(teste)
    nome_do_arquivo = "".join(c for c in arquivo if c.isprintable() and c not in "\\/")[:120].strip() or None
    ajustes = _ajustes(ajustes_fabricas)

    def trabalhar() -> Gravado:
        lido, novas, ja_i, ja_a, rep = _analisar(con, nome, conteudo, a_partir_de, ajustes)
        ja_existem = ja_i + ja_a + rep
        if not novas:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem, com_erro=len(lido.erros), texto="Nada novo para importar.")
        try:
            return _gravar(con, nome, nome_do_arquivo, pessoa, novas, ja_existem, len(lido.erros), ajustes)
        except _NadaNovo:
            return Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem + len(novas), com_erro=len(lido.erros), texto="Nada novo para importar.")

    return await run_in_threadpool(trabalhar)


class _NadaNovo(Exception):
    pass


def _gravar(con, nome, nome_do_arquivo, pessoa, novas, ja_existem, com_erro, ajustes=None) -> Gravado:
    nfc = nome == lab.NFC
    with con.transaction():
        apelidos.aprender(con, ajustes, pessoa.usuario_id)  # cada escolha do quadro de fábricas vira apelido para as próximas importações
        lote = con.execute(
            "INSERT INTO app.importacoes_resultados (teste, arquivo, linhas, importado_por) VALUES (%s, %s, 0, %s) RETURNING id",
            (nome, nome_do_arquivo, pessoa.usuario_id),
        ).fetchone()[0]
        with con.cursor() as cur:
            if nfc:
                cur.executemany(
                    """
                    INSERT INTO app.resultados_nfc_importados
                      (importacao_id, chave, linha, data_coleta, load, fabrica, lote, amostra, ct_sinal, ct, bl_sinal, bl)
                    VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                    ON CONFLICT (chave) DO NOTHING
                    """,
                    [(lote, l.chave, l.numero, l.data_coleta, l.load, l.fabrica, l.lote, l.amostra, l.ct_sinal, l.ct, l.bl_sinal, l.bl) for l in novas],
                )
            else:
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
        tabela = "app.resultados_nfc_importados" if nfc else "app.resultados_importados"
        entraram = con.execute(f"SELECT count(*) FROM {tabela} WHERE importacao_id = %s", (lote,)).fetchone()[0]
        if entraram == 0:  # outra pessoa importou as mesmas linhas no meio tempo: desfaz o lote vazio
            raise _NadaNovo()
        con.execute("UPDATE app.importacoes_resultados SET linhas = %s WHERE id = %s", (entraram, lote))
        banco.analisar_apos_importacao(con, entraram, tabela, "app.importacoes_resultados")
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


# ---------------------------------------------------------------- ajustar a fábrica dos já importados (P20)
class AjusteDeImportados(BaseModel):
    ajustes: dict[str, str | None]  # fábrica como veio -> fábrica do cadastro, ou None (sem fábrica)


class FabricasImportadas(BaseModel):
    a_conferir: list[FabricaAConferir]
    fabricas_cadastro: list[str]


def _tabela_importados(nome: str) -> tuple[str, str, tuple]:
    """(tabela, filtro extra, parâmetros) dos resultados já importados do teste."""
    if nome == lab.NFC:
        return "app.resultados_nfc_importados", "TRUE", ()
    return "app.resultados_importados", "teste = %s", (nome,)


@roteador.get("/{teste}/fabricas-importadas", response_model=FabricasImportadas)
def fabricas_importadas(
    teste: Teste, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> FabricasImportadas:
    """Prévia do ajuste: as fábricas dos já importados que não estão no cadastro (ex.: "COM"), com a sugestão. Não grava."""
    cadastro = _fabricas(con)
    tabela, filtro, params = _tabela_importados(_teste(teste))
    linhas = con.execute(
        f"SELECT fabrica, count(*) FROM {tabela} WHERE {filtro} AND fabrica IS NOT NULL AND NOT (fabrica = ANY(%s)) GROUP BY fabrica ORDER BY 2 DESC, 1",  # noqa: S608
        (*params, cadastro),
    ).fetchall()
    mapa = {imp.normalizar(f): f for f in cadastro}
    aprendidos = apelidos.carregar(con)
    itens = []
    for veio, n in linhas:
        sugestao = lab.sugerir_fabrica(veio, mapa, aprendidos)
        itens.append(FabricaAConferir(como_veio=veio, linhas=n, sugestao=sugestao))
    return FabricasImportadas(a_conferir=itens, fabricas_cadastro=cadastro)


@roteador.post("/{teste}/fabricas-importadas", response_model=Gravado)
def ajustar_fabricas_importadas(
    teste: Teste,
    corpo: AjusteDeImportados,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """O Confirmar do ajuste: troca a fábrica dos importados pela escolhida (só do cadastro; nenhuma fábrica nova). Uma transação."""
    cadastro = _fabricas(con)
    ajustes = corpo.ajustes
    if len(ajustes) > 200 or any(len(k) > 40 for k in ajustes):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de fábricas inválido.")
    _conferir_ajustes(ajustes, cadastro)
    tabela, filtro, params = _tabela_importados(_teste(teste))
    total = 0
    with con.transaction():
        apelidos.aprender(con, ajustes, pessoa.usuario_id)
        for veio, destino in ajustes.items():
            if veio in cadastro:
                continue  # uma fábrica do cadastro nunca é trocada por aqui
            cur = con.execute(f"UPDATE {tabela} SET fabrica = %s WHERE {filtro} AND fabrica = %s", (destino, *params, veio))  # noqa: S608
            total += cur.rowcount
    return Gravado(importacao_id=None, importadas=total, ja_existem=0, com_erro=0, texto=f"{total} resultado(s) ajustado(s).")
