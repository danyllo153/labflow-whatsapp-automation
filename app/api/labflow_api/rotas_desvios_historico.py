"""Aba Desvios: histórico importado da planilha do laboratório e o laudo "Desvio em análise" (migration 126, pedidos P21 e P22).

  * GET  /paginas/desvios-historico                      o histórico importado (filtro de texto)
  * POST /paginas/desvios-historico/previa               lê a planilha e diz o que aconteceria (nunca grava)
  * POST /paginas/desvios-historico/gravar               grava as linhas novas e válidas numa transação só
  * GET  /paginas/desvios-historico/importacoes          as importações que estão valendo (desfazer = Lixeira, tipo importacoes_desvios)
  * GET  /paginas/desvios-historico/laudo/{tipo}/{id}    o PDF do laudo de um desvio de tanque ou do histórico, sobre o modelo da empresa
  * GET/PUT /paginas/desvios-historico/laudo/modelo      se o modelo já foi enviado; o Admin envia o PDF oficial

Permissões: ler = ver_paginas; importar e gerar laudo = registrar_analise (Admin e Analista); enviar o modelo = configurar_turnos.
O arquivo vem como corpo cru do pedido (sem multipart), com limite de tamanho conferido antes de ler. Papel e pessoa vêm da sessão.
"""

import json
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from labflow_api import banco
from labflow_api import importar_desvios as imp
from labflow_api import importar_resultados as base
from labflow_api import desvios_do_app, laudo_desvio, laudo_esterilizacao
from labflow_api import rotas_fabrica_apelidos as apelidos
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.nome_exportacao import disposicao, metadados_pdf
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/paginas/desvios-historico", tags=["desvios (histórico e laudo)"])

MAX_AJUSTES = 200


class ErroDeLinha(BaseModel):
    aba: str
    linha: int
    motivo: str


class MotivoContado(BaseModel):
    motivo: str
    quantidade: int


class Exemplo(BaseModel):
    aba: str
    linha: int
    data_ocorrencia: date
    local: str | None
    produto: str | None
    fabrica: str | None
    ocorrencia: str


class FabricaAConferir(BaseModel):
    como_veio: str
    chave: str  # o texto normalizado: é por ele que o ajuste volta no pedido
    linhas: int
    sugestao: str | None  # a fábrica do cadastro mais parecida (None: a pessoa escolhe)


class Previa(BaseModel):
    lidas: int
    novas: int
    ja_existem: int
    ja_importadas: int
    repetidas_no_arquivo: int
    com_erro: int
    erros: list[ErroDeLinha]
    mais_erros: int
    motivos: list[MotivoContado]
    abas_lidas: list[str]
    abas_ignoradas: list[str]
    periodo_de: date | None
    periodo_ate: date | None
    exemplos: list[Exemplo]
    fabricas_a_conferir: list[FabricaAConferir]
    fabricas_cadastro: list[str]
    sem_fabrica: int  # linhas novas que entram sem fábrica (sem Origem, ou fora do cadastro sem escolha)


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


class DesvioHistorico(BaseModel):
    id: int
    fonte: str
    data_ocorrencia: date
    navio: str | None
    viagem: str | None
    load: str | None
    tanque_terra: str | None
    produto: str | None
    fabrica: str | None
    tanque_navio: str | None
    tanque_armazenado: str | None
    destino: str | None
    item: str | None
    informado: bool | None
    ocorrencia: str
    acao_corretiva: str | None
    situacao: str | None
    origem_tipo: str | None = None  # "drop" ou "tanque": o desvio concluído no app que gerou esta linha (153); nulo = importada
    origem_id: int | None = None


class Historico(BaseModel):
    total: int
    mostrando: int
    itens: list[DesvioHistorico]


def _hoje() -> date:
    return datetime.now(FUSO).date()


def _cadastro(con: psycopg.Connection) -> dict[str, str]:
    return {base.normalizar(n): n for (n,) in con.execute("SELECT nome FROM fabricas ORDER BY nome").fetchall()}


async def _corpo(pedido: Request) -> bytes:
    """O arquivo, lendo aos pedaços e parando no limite (não confia no Content-Length)."""
    limite = base.LIMITE_BYTES
    msg = f"O arquivo passa de {limite // (1024 * 1024)} MB. Divida a planilha em partes menores."
    declarado = pedido.headers.get("content-length")
    if declarado and declarado.isdigit() and int(declarado) > limite:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)
    partes, total = [], 0
    async for pedaco in pedido.stream():
        total += len(pedaco)
        if total > limite:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, msg)
        partes.append(pedaco)
    return b"".join(partes)


def _ajustes(texto: str, cadastro: dict[str, str]) -> dict[str, str | None]:
    """O `ajustes_fabricas` do pedido: JSON {"texto como veio": "fábrica do cadastro" ou null}. Limitado e conferido."""
    if not texto:
        return {}
    try:
        bruto = json.loads(texto)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajustes de fábrica inválidos.") from None
    if not isinstance(bruto, dict) or len(bruto) > MAX_AJUSTES:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajustes de fábrica inválidos.")
    nomes = set(cadastro.values())
    saida: dict[str, str | None] = {}
    for veio, destino in bruto.items():
        if not isinstance(veio, str) or len(veio) > 80 or not (destino is None or (isinstance(destino, str) and destino in nomes)):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de fábrica fora do cadastro.")
        saida[base.normalizar(veio)] = destino
    return saida


def _analisar(con: psycopg.Connection, conteudo: bytes, ajustes_texto: str):
    """Lê o arquivo e separa: (lido, novas, ja_importadas, repetidas_no_arquivo, cadastro). Só lê o banco."""
    cadastro = _cadastro(con)
    ajustes = _ajustes(ajustes_texto, cadastro)
    try:
        lido = imp.ler(conteudo, cadastro, _hoje(), ajustes, apelidos.carregar(con))
    except base.ArquivoRecusado as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
    importadas = {c for (c,) in con.execute("SELECT chave FROM app.desvios_importados").fetchall()} if lido.validas else set()
    novas, vistos, ja_importadas, repetidas = [], set(), 0, 0
    for l in lido.validas:
        if l.chave in vistos:
            repetidas += 1
            continue
        vistos.add(l.chave)
        if l.chave in importadas:
            ja_importadas += 1
        else:
            novas.append(l)
    return lido, novas, ja_importadas, repetidas, cadastro


def _local(l: imp.LinhaDesvio) -> str | None:
    return " ".join(x for x in (l.navio, l.viagem) if x) or None


def _montar_previa(lido, novas, ja_importadas: int, repetidas: int, cadastro: dict[str, str]) -> Previa:
    contados: dict[str, int] = {}
    exemplo_de: dict[str, str] = {}
    for _, _, motivo in lido.erros:
        chave = "".join("N" if c.isdigit() else c for c in motivo)
        contados[chave] = contados.get(chave, 0) + 1
        exemplo_de.setdefault(chave, motivo)
    a_conferir: dict[str, FabricaAConferir] = {}
    for l in novas:
        if l.fabrica_veio:
            k = base.normalizar(l.fabrica_veio)
            if k not in a_conferir:
                a_conferir[k] = FabricaAConferir(como_veio=l.fabrica_veio, chave=k, linhas=0, sugestao=imp.sugerir_fabrica(l.fabrica_veio, cadastro))
            a_conferir[k].linhas += 1
    return Previa(
        lidas=lido.lidas,
        novas=len(novas),
        ja_existem=ja_importadas + repetidas,
        ja_importadas=ja_importadas,
        repetidas_no_arquivo=repetidas,
        com_erro=len(lido.erros),
        erros=[ErroDeLinha(aba=a, linha=n, motivo=m) for a, n, m in lido.erros[: base.ERROS_MOSTRADOS]],
        mais_erros=max(0, len(lido.erros) - base.ERROS_MOSTRADOS),
        motivos=[MotivoContado(motivo=exemplo_de[k], quantidade=n) for k, n in sorted(contados.items(), key=lambda kv: -kv[1])[:20]],
        abas_lidas=lido.abas_lidas,
        abas_ignoradas=lido.abas_ignoradas[:10],
        periodo_de=min((l.data_ocorrencia for l in novas), default=None),
        periodo_ate=max((l.data_ocorrencia for l in novas), default=None),
        exemplos=[
            Exemplo(aba=l.aba, linha=l.numero, data_ocorrencia=l.data_ocorrencia, local=_local(l), produto=l.produto, fabrica=l.fabrica,
                    ocorrencia=l.ocorrencia)
            for l in novas[:5]
        ],
        fabricas_a_conferir=sorted(a_conferir.values(), key=lambda f: (-f.linhas, f.como_veio)),
        fabricas_cadastro=sorted(cadastro.values()),
        sem_fabrica=sum(1 for l in novas if l.fabrica is None),
    )


@roteador.post("/previa", response_model=Previa)
async def previa(
    pedido: Request,
    ajustes_fabricas: str = Query(default="", max_length=8000),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Previa:
    """Lê a planilha e diz o que aconteceria. Não grava nada."""
    conteudo = await _corpo(pedido)

    def trabalhar() -> Previa:
        lido, novas, ja_i, rep, cadastro = _analisar(con, conteudo, ajustes_fabricas)
        return _montar_previa(lido, novas, ja_i, rep, cadastro)

    return await run_in_threadpool(trabalhar)


class _NadaNovo(Exception):
    pass


@roteador.post("/gravar", response_model=Gravado, status_code=status.HTTP_201_CREATED)
async def gravar(
    pedido: Request,
    arquivo: str = Query(default="", max_length=200),
    ajustes_fabricas: str = Query(default="", max_length=8000),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """Grava as linhas novas e válidas, tudo numa transação (ou nada). Quem importou e quando ficam no lote."""
    conteudo = await _corpo(pedido)
    nome = "".join(c for c in arquivo if c.isprintable() and c not in "\\/")[:120].strip() or None

    def trabalhar() -> Gravado:
        lido, novas, ja_i, rep, cadastro = _analisar(con, conteudo, ajustes_fabricas)
        ja_existem = ja_i + rep
        nada = Gravado(importacao_id=None, importadas=0, ja_existem=ja_existem, com_erro=len(lido.erros), texto="Nada novo para importar.")
        if not novas:
            return nada
        try:
            return _gravar(con, nome, pessoa, novas, ja_existem, len(lido.erros), _ajustes(ajustes_fabricas, cadastro))
        except _NadaNovo:
            return nada.model_copy(update={"ja_existem": ja_existem + len(novas)})

    return await run_in_threadpool(trabalhar)


def _gravar(
    con: psycopg.Connection, nome: str | None, pessoa: PessoaLogada, novas: list, ja_existem: int, com_erro: int, ajustes: dict | None = None
) -> Gravado:
    with con.transaction():
        apelidos.aprender(con, ajustes, pessoa.usuario_id)  # a escolha do quadro de fábricas vira apelido
        lote = con.execute(
            "INSERT INTO app.importacoes_desvios (arquivo, linhas, importado_por) VALUES (%s, 0, %s) RETURNING id", (nome, pessoa.usuario_id)
        ).fetchone()[0]
        with con.cursor() as cur:
            cur.executemany(
                """
                INSERT INTO app.desvios_importados
                  (importacao_id, chave, fonte, linha, data_ocorrencia, navio, viagem, load, tanque_terra, produto, fabrica, tanque_navio,
                   tanque_armazenado, destino, item, informado, ocorrencia, acao_corretiva, situacao)
                VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
                ON CONFLICT (chave) DO NOTHING
                """,
                [
                    (lote, l.chave, l.fonte, l.numero, l.data_ocorrencia, l.navio, l.viagem, l.load, l.tanque_terra, l.produto, l.fabrica,
                     l.tanque_navio, l.tanque_armazenado, l.destino, l.item, l.informado, l.ocorrencia, l.acao_corretiva, l.situacao)
                    for l in novas
                ],
            )
        entraram = con.execute("SELECT count(*) FROM app.desvios_importados WHERE importacao_id = %s", (lote,)).fetchone()[0]
        if entraram == 0:  # outra pessoa importou as mesmas linhas no meio tempo: desfaz o lote vazio
            raise _NadaNovo()
        con.execute("UPDATE app.importacoes_desvios SET linhas = %s WHERE id = %s", (entraram, lote))
    return Gravado(
        importacao_id=lote, importadas=entraram, ja_existem=ja_existem + (len(novas) - entraram), com_erro=com_erro,
        texto=f"{entraram} desvio(s) importado(s).",
    )


@roteador.get("/importacoes", response_model=list[Importacao])
def importacoes(
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[Importacao]:
    """As importações que estão valendo (as excluídas estão na Lixeira), da mais nova para a mais antiga."""
    linhas = con.execute(
        """
        SELECT i.id, i.arquivo, i.linhas, coalesce(nullif(trim(u.nome), ''), c.usuario), i.importado_em
        FROM app.importacoes_desvios i LEFT JOIN usuarios u ON u.id = i.importado_por
        LEFT JOIN app.credenciais c ON c.usuario_id = i.importado_por
        ORDER BY i.importado_em DESC, i.id DESC LIMIT 50
        """
    ).fetchall()
    return [
        Importacao(id=i, arquivo=a, linhas=n, importado_por=q, importado_em=em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M"))
        for i, a, n, q, em in linhas
    ]


COLUNAS = ("id, fonte, data_ocorrencia, navio, viagem, load, tanque_terra, produto, fabrica, tanque_navio, tanque_armazenado, destino, item, "
           "informado, ocorrencia, acao_corretiva, situacao, origem_tipo, origem_id")


@roteador.get("", response_model=Historico)
def historico(
    busca: str = Query(default="", max_length=40),
    navio: str = Query(default="", max_length=60),
    de: date | None = None,
    ate: date | None = None,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Historico:
    """O histórico importado, do mais novo para o mais antigo (até 300 linhas; o filtro procura no texto)."""
    desvios_do_app.sincronizar(con)  # o desvio concluído no app entra aqui sozinho (153)
    termo = busca.strip()
    escapado = termo.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")  # % e _ do que a pessoa digitou valem como letra
    filtro: dict = {"termo": termo, "parecido": f"%{escapado}%"}
    onde = f"""{desvios_do_app.ORIGEM_VIVA} AND (%(termo)s = '' OR ocorrencia ILIKE %(parecido)s OR coalesce(navio, '') ILIKE %(parecido)s OR coalesce(produto, '') ILIKE %(parecido)s
              OR coalesce(load, '') ILIKE %(parecido)s OR coalesce(tanque_terra, '') ILIKE %(parecido)s OR coalesce(tanque_navio, '') ILIKE %(parecido)s
              OR coalesce(fabrica, '') ILIKE %(parecido)s OR coalesce(acao_corretiva, '') ILIKE %(parecido)s)"""
    if navio.strip():  # filtro do navio: coluna navio ou tanque do navio
        esc_navio = navio.strip().replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")
        onde += " AND (coalesce(navio, '') ILIKE %(navio)s OR coalesce(tanque_navio, '') ILIKE %(navio)s)"
        filtro["navio"] = f"%{esc_navio}%"
    if de is not None:
        onde += " AND data_ocorrencia >= %(de)s"
        filtro["de"] = de
    if ate is not None:
        onde += " AND data_ocorrencia <= %(ate)s"
        filtro["ate"] = ate
    total = con.execute(f"SELECT count(*) FROM app.desvios_importados WHERE {onde}", filtro).fetchone()[0]  # noqa: S608
    linhas = con.execute(
        f"SELECT {COLUNAS} FROM app.desvios_importados WHERE {onde} ORDER BY data_ocorrencia DESC, id DESC LIMIT 300", filtro  # noqa: S608
    ).fetchall()
    itens = [DesvioHistorico(**dict(zip(COLUNAS.replace(" ", "").split(","), r, strict=True))) for r in linhas]
    return Historico(total=total, mostrando=len(itens), itens=itens)


# ---------------------------------------------------------------- o laudo "Desvio em análise" (P21)
class ModeloDoLaudo(BaseModel):
    modelo_enviado: bool
    modelo_enviado_em: str | None
    pode_enviar_modelo: bool


def _modelo(con: psycopg.Connection):
    return con.execute("SELECT pdf, enviado_em FROM app.modelos_documento WHERE nome = %s", (laudo_desvio.NOME_DO_MODELO,)).fetchone()


def _estado_do_modelo(con: psycopg.Connection, pessoa: PessoaLogada) -> ModeloDoLaudo:
    m = _modelo(con)
    return ModeloDoLaudo(
        modelo_enviado=m is not None,
        modelo_enviado_em=m[1].astimezone(FUSO).strftime("%d/%m/%Y %H:%M") if m else None,
        pode_enviar_modelo=pode(pessoa.cargo, "configurar_turnos"),
    )


@roteador.get("/laudo/modelo", response_model=ModeloDoLaudo)
def estado_do_modelo(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> ModeloDoLaudo:
    return _estado_do_modelo(con, pessoa)


@roteador.put("/laudo/modelo", response_model=ModeloDoLaudo)
async def enviar_modelo(
    pedido: Request,
    pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ModeloDoLaudo:
    """O Admin envia o PDF oficial (o Word do laboratório salvo como PDF): o corpo da chamada é o próprio PDF."""
    pdf = await pedido.body()
    if len(pdf) > 4_000_000:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O PDF é grande demais (máximo de 4 MB).")
    try:
        pdf = laudo_esterilizacao.so_a_primeira_folha(pdf)
        laudo_desvio.modelo_valido(pdf)
    except ValueError as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from e
    con.execute(
        """
        INSERT INTO app.modelos_documento (nome, pdf, enviado_por, enviado_em) VALUES (%s, %s, %s, clock_timestamp())
        ON CONFLICT (nome) DO UPDATE SET pdf = EXCLUDED.pdf, enviado_por = EXCLUDED.enviado_por, enviado_em = EXCLUDED.enviado_em
        """,
        (laudo_desvio.NOME_DO_MODELO, pdf, pessoa.usuario_id),
    )
    return _estado_do_modelo(con, pessoa)


def _dia(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _primeiro_nome(nome: str | None) -> str:
    partes = (nome or "").split()
    return partes[0] if partes else ""


def _campos_do_tanque(con: psycopg.Connection, desvio_id: int) -> laudo_desvio.CamposDoDesvio:
    linha = con.execute(
        """
        SELECT b.origem, b.tanque, b.navio, b.analise, b.frasco, b.data_abertura, b.prazo, b.status, b.resultado, b.aberto_por,
               b.data_resultado, b.contagem
        FROM bi.desvios b JOIN desvios_tanque d ON d.id = b.desvio_id - 1000000  -- a view soma 1.000.000 no id do tanque
        WHERE b.tipo = 'Tanque' AND d.id = %s
        """,
        (desvio_id,),
    ).fetchone()
    if linha is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desvio não encontrado.")
    origem, tanque, navio, analise, frasco, aberto, prazo, situacao, resultado, aberto_por, fechado, placas = linha
    terra = origem == "Terra"
    analises = " ".join(x for x in (analise, f"(frasco {frasco})" if frasco else None) if x)
    ocorrencia = f"Leitura não ok em {analise or 'análise de tanque'}" + (f", placas {placas}" if placas else "") + "."
    plano = "Repetir a análise com o frasco de arquivo" + (f", com prazo até {_dia(prazo)}." if prazo else ".")
    conclusao = f"{resultado} em {_dia(fechado)}." if situacao == "Concluído" and resultado else ""
    return laudo_desvio.CamposDoDesvio(
        local="Tank farm (terra)" if terra else f"Navio {navio}" if navio else "Navio",
        tq_tmg=tanque if terra else "", tq_navio="" if terra else tanque, analista=_primeiro_nome(aberto_por), analises=analises,
        inicio=_dia(aberto), fim=_dia(prazo), ocorrencia=ocorrencia, planejamento=plano, conclusao=conclusao,
    )


def _campos_do_historico(con: psycopg.Connection, id_: int) -> laudo_desvio.CamposDoDesvio:
    r = con.execute(
        "SELECT data_ocorrencia, navio, viagem, load, tanque_terra, produto, fabrica, tanque_navio, ocorrencia, acao_corretiva, situacao, informado "
        "FROM app.desvios_importados WHERE id = %s",
        (id_,),
    ).fetchone()
    if r is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desvio não encontrado.")
    dia, navio, viagem, load, tq_terra, produto, fabrica, tq_navio, ocorrencia, acao, situacao, informado = r
    partes = [f"Produto {produto}." if produto else "", ocorrencia]
    conclusao = " ".join(x for x in (f"Situação: {situacao}." if situacao else "", "Informado ao cliente." if informado else "") if x)
    return laudo_desvio.CamposDoDesvio(
        local=" ".join(x for x in (navio, viagem) if x), load=load or "", fabrica=fabrica or "", tq_tmg=tq_terra or "", tq_navio=tq_navio or "",
        inicio=_dia(dia), ocorrencia=" ".join(x for x in partes if x), planejamento=acao or "", conclusao=conclusao,
    )


@roteador.get("/laudo/{tipo}/{id_}")
def laudo_pdf(
    tipo: str,
    id_: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    """O PDF do desvio: os campos escritos sobre o modelo da empresa (ou o de demonstração, se o modelo ainda não foi enviado)."""
    if tipo == "tanque":
        campos = _campos_do_tanque(con, id_)
    elif tipo == "historico":
        campos = _campos_do_historico(con, id_)
    else:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Tipo de desvio desconhecido.")
    modelo = _modelo(con)
    pdf = laudo_desvio.gerar_pdf(campos, bytes(modelo[0]) if modelo else None)
    return Response(
        metadados_pdf(pdf), media_type="application/pdf",
        headers={"Content-Disposition": disposicao(f"laudo-desvio-{tipo}-{id_}", f"laudo desvio {tipo} {id_}", "pdf", "inline")},
    )
