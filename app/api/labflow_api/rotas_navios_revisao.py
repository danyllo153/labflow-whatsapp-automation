"""Navios (N06, N07 e N15; migration 134): viagens, revisoes, montagem das amostras, pagina do navio e planta.

Pedido do Danyllo (02/12/2026). Tabelas das migrations 130, 131, 133 e 134. Tudo liberado para todos: ler = `ver_paginas`,
escrever = `registrar_coleta` (na Lite todos valem como Admin).

- Ler a revisao (PDF/.docx/texto) e montar as amostras NAO grava nada ("previa"). Criar o navio e nova revisao gravam tudo numa
  transacao so (falha no meio = nada gravado).
- Nao ha codigo de amostra em sequencia: a amostra e identificada por navio + viagem + tanque + analise (+ numero).
- As analises extras por destino (Coliformes, Howard, TAB individual) sao calculadas da regra do destino (`destinos_analises`), nao
  gravadas: `navio_amostras` guarda so Normal/Stress (a tabela nao tem coluna de analise).
- Migration 134: o tanque guarda tudo que o leitor le: nomes combinados com "/" ("2PF/2PA", ate 20 caracteres), `vazio` ("Empty":
  sem produto e sem toneladas), `posicao` do PDF (a planta repete a folha), ate 3 loads e listas `itens` (com sufixo), `tts` e
  `origens`. As colunas simples item, tt e origem continuam com o 1o valor.
- Nada do arquivo vai para disco; so o nome do arquivo (sem pasta) fica na revisao.
"""

import logging
import re
from collections import Counter
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from psycopg import errors
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, field_validator

from labflow_api import planta_navio
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.destinos_analises import RegraDestino, analises_extras
from labflow_api.embarque_do_navio import ajustar_contagens, situacao_do_tanque, tanques_analisados
from labflow_api.proxima_acao_navio import pendencias_por_viagem, proxima_acao
from labflow_api.montagem_navio import (
    ColetaTT,
    TanqueRevisao,
    comparar_revisoes,
    eh_nfc,
    ligar_tt,
    montar_amostras,
    sugerir_compostas,
)
from labflow_api.permissoes import exigir
from labflow_api.revisao_navio import LIMITE_ARQUIVO, LIMITE_TEXTO, RevisaoInvalida, ler_arquivo, ler_texto
from labflow_api.rotas_destinos import DadosDestino
from labflow_api.rotas_navios import MSG_NOME_COM_VIAGEM, _nome_em_uso, _normalizar, nome_leva_viagem

roteador = APIRouter(prefix="/navios", tags=["navios-viagens"])

_PROIBIDO = re.compile(r"[\x00-\x1f\x7f<>]")
_VIAGEM = re.compile(r"[0-9A-Za-z]{1,12}")
_CODIGO = re.compile(r"[0-9A-Za-z]{1,6}(?:/[0-9A-Za-z]{1,6}){0,5}")
# tons claros e diferentes da paleta de destinos (que são cores cheias e viram o CONTORNO da caixa): o preenchimento do lote nunca se confunde com o destino
PALETA_LOTES = ["#b6c9e2", "#e8cdb0", "#c4dbb0", "#d3bfdc", "#ecc3c3", "#b0d6d4", "#eadf9c", "#c9b8a6"]
_FUSO = "America/Sao_Paulo"


# ------------------------------------------------------------------------------------------------ entradas
def _limpo(v: object, maximo: int, rotulo: str) -> str | None:
    if v is None:
        return None
    if not isinstance(v, str):
        raise ValueError(f"{rotulo} inválido.")
    v = v.strip()
    if not v:
        return None
    if len(v) > maximo or _PROIBIDO.search(v):
        raise ValueError(f"{rotulo}: até {maximo} caracteres, sem os sinais < e > nem quebra de linha.")
    return v


class TanqueEntrada(BaseModel):
    tq_navio: str
    ton: int | None = Field(default=None, ge=0, le=1_000_000)
    loads: list[str] = Field(default_factory=list, max_length=3)
    item: str | None = None
    itens: list[str] = Field(default_factory=list, max_length=6)
    tts: list[str] = Field(default_factory=list, max_length=6)
    destino: str | None = None
    destino_id: int | None = None
    fase: int | None = Field(default=None, ge=1, le=99)
    linha: str | None = None
    origens: list[str] = Field(default_factory=list, max_length=6)
    vazio: bool = False
    posicao: dict | None = None

    @field_validator("tq_navio", mode="before")
    @classmethod
    def _tq(cls, v: object) -> str:
        t = _limpo(v, 40, "Tanque")
        if not t:
            raise ValueError("Informe o nome do tanque.")
        return t

    @field_validator("item", "linha", "destino", mode="before")
    @classmethod
    def _curtos(cls, v: object, info) -> str | None:
        return _limpo(v, 60 if info.field_name == "destino" else 20, info.field_name.capitalize())

    @field_validator("loads", "itens", "tts", "origens", mode="before")
    @classmethod
    def _listas(cls, v: object) -> list[str]:
        if v is None:
            return []
        if not isinstance(v, list):
            raise ValueError("Lista inválida.")
        return [x for x in (_limpo(i, 20, "Valor") for i in v) if x]

    @field_validator("posicao", mode="before")
    @classmethod
    def _posicao(cls, v: object) -> dict | None:
        if not isinstance(v, dict):
            return None
        limpo = {}
        for k in ("pagina", "x", "y", "largura", "altura"):
            n = v.get(k)
            if not isinstance(n, (int, float)) or isinstance(n, bool) or abs(n) > 100_000:
                return None
            limpo[k] = n
        return limpo


class CorpoLer(BaseModel):
    texto: str = Field(max_length=LIMITE_TEXTO * 2)


class CorpoMontar(BaseModel):
    tanques: list[TanqueEntrada] = Field(max_length=200)
    viagem_id: int | None = None
    novos_destinos: list[DadosDestino] = Field(default_factory=list, max_length=20)


def _nome_arquivo(v: object) -> str | None:
    """Só o nome do arquivo: sem barra nem barra invertida (caminho) e sem caractere de controle. O banco confere de novo (migration 138)."""
    t = _limpo(v, 255, "Arquivo")
    if t and (re.search(r"[\\/]", t) or any(ord(c) < 32 or ord(c) == 127 for c in t)):
        raise ValueError("Arquivo: informe só o nome, sem / nem \\ nem caracteres de controle.")
    return t


class CorpoCriar(CorpoMontar):
    navio_id: int | None = None
    navio_nome: str | None = None
    viagem: str
    destino: str | None = None
    numero: int = Field(default=1, ge=1, le=99)
    data: date
    nome_arquivo: str | None = None

    @field_validator("viagem", mode="before")
    @classmethod
    def _viagem(cls, v: object) -> str:
        t = _limpo(v, 12, "Viagem")
        if not t or not _VIAGEM.fullmatch(t):
            raise ValueError("Viagem: de 1 a 12 letras ou números, sem espaço.")
        return t

    @field_validator("destino", mode="before")
    @classmethod
    def _destino(cls, v: object) -> str | None:
        return _limpo(v, 60, "Destino")

    @field_validator("nome_arquivo", mode="before")
    @classmethod
    def _arquivo(cls, v: object) -> str | None:
        return _nome_arquivo(v)


class CorpoNovaRevisao(CorpoMontar):
    numero: int = Field(ge=1, le=99)
    data: date
    nome_arquivo: str | None = None
    sobrescrever: bool = False  # True = a pessoa confirmou trocar a revisão de mesmo número (sem isso, número repetido é 409)

    @field_validator("nome_arquivo", mode="before")
    @classmethod
    def _arquivo(cls, v: object) -> str | None:
        return _nome_arquivo(v)


class CorpoSituacao(BaseModel):
    situacao: str

    @field_validator("situacao")
    @classmethod
    def _s(cls, v: str) -> str:
        if v not in ("em andamento", "encerrada"):
            raise ValueError("Situação: 'em andamento' ou 'encerrada'.")
        return v


# ------------------------------------------------------------------------------------------------ auxiliares
def _chave_nome(texto: str | None) -> str:
    return re.sub(r"[-_\s]+", " ", (texto or "").strip()).casefold()


def _viagem_norm(v: str) -> str:
    return re.sub(r"^0+(?=.)", "", v.strip())


def _produto(item: str | None, vazio: bool) -> str | None:
    if vazio or not item:
        return None
    return "NFC" if eh_nfc(item) else "FCOJ"


def _codigo(t: TanqueEntrada) -> str:
    nomes = [x for x in (re.sub(r"\s+", "", n).upper() for n in t.tq_navio.split("/")) if x]
    codigo = "/".join(nomes)
    if not _CODIGO.fullmatch(codigo) or len(codigo) > 20:
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            f"Tanque {t.tq_navio}: use nomes de 1 a 6 letras ou números, separados por /, até 20 caracteres no total.",
        )
    return codigo


def _numero_item(itens: list[str]) -> str | None:
    """O item simples é o número do 1º item ('2548 SCL' -> '2548')."""
    if not itens:
        return None
    m = re.match(r"\d+", itens[0])
    return m.group(0) if m else itens[0][:20]


def _codigos_unicos(tanques: list[TanqueEntrada]) -> list[str]:
    codigos = [_codigo(t) for t in tanques]
    repetidos = [c for c, n in Counter(codigos).items() if n > 1]
    if repetidos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Tanque repetido na revisão: {', '.join(repetidos)}.")
    return codigos


def _destinos_cadastro(con: psycopg.Connection) -> list[dict]:
    return con.cursor(row_factory=dict_row).execute(
        "SELECT id, nome, cor, grupo, tab_individual, ativo FROM app.navio_destinos ORDER BY ativo DESC, lower(nome), id"
    ).fetchall()


def _casar_destino(cadastro: list[dict], nome: str | None, destino_id: int | None, novos: dict[str, dict]) -> dict | None:
    """Destino do cadastro (ou um novo que vai ser cadastrado junto): pelo id escolhido, senão pelo nome (sem ligar a - _ e espaço)."""
    if destino_id is not None:
        for d in cadastro:
            if d["id"] == destino_id:
                return d
        return None
    chave = _chave_nome(nome)
    if not chave:
        return None
    for d in cadastro:
        if _chave_nome(d["nome"]) == chave:
            return d
    return novos.get(chave)


def _novos_por_nome(novos: list[DadosDestino]) -> dict[str, dict]:
    return {
        _chave_nome(n.nome): {"id": None, "nome": n.nome, "cor": n.cor, "grupo": n.grupo, "tab_individual": n.tab_individual, "ativo": True}
        for n in novos
    }


def _coletas_tt(con: psycopg.Connection, viagem_id: int | None) -> list[dict]:
    """Coletas de tanque terra que contam para a viagem: prévias (de qualquer data) e definitivas ligadas a ela."""
    linhas = con.cursor(row_factory=dict_row).execute(
        """SELECT id, tanque, tipo_tt, data_coleta, navio_viagem_id FROM public.coletas
           WHERE origem = 'terra' AND (tipo_tt = 'previa' OR (tipo_tt = 'definitivo' AND navio_viagem_id = %s))
           ORDER BY data_coleta DESC, id DESC""",
        (viagem_id,),
    ).fetchall()
    for c in linhas:
        c["tt"] = re.sub(r"^TT\s*", "", c["tanque"].strip().upper()).strip()
    return linhas


def _pares_tt(tanques: list[dict]) -> list[TanqueRevisao]:
    """Um item por (tanque, TT): um tanque pode ter 2 TT ('15 e 16'). Tanque vazio não entra."""
    return [TanqueRevisao(tanque=t["codigo"], tt=tt) for t in tanques if not t["vazio"] for tt in t["tts"]]


def _quadro_tt(tanques: list[dict], coletas: list[dict]) -> dict:
    res = ligar_tt(_pares_tt(tanques), [ColetaTT(tt=c["tt"], tipo=c["tipo_tt"], id=c["id"]) for c in coletas])
    datas = {c["id"]: c["data_coleta"] for c in coletas}
    return {
        "coletados": [{**x, "data": datas.get(x["id"])} for x in res.coletados],
        "faltando": res.faltando,
    }


def _normalizar_entrada(con: psycopg.Connection, tanques: list[TanqueEntrada], novos: list[DadosDestino]) -> list[dict]:
    codigos = _codigos_unicos(tanques)
    cadastro = _destinos_cadastro(con)
    por_nome_novo = _novos_por_nome(novos)
    saida = []
    for t, codigo in zip(tanques, codigos):
        d = _casar_destino(cadastro, t.destino, t.destino_id, por_nome_novo)
        itens = [] if t.vazio else (t.itens or ([t.item] if t.item else []))
        item = _numero_item(itens)
        saida.append(
            {
                "codigo": codigo,
                "vazio": t.vazio,
                "ton": None if t.vazio else t.ton,
                "item": item,
                "itens": itens,
                "loads": t.loads,
                "tts": [] if t.vazio else t.tts,
                "destino": t.destino,
                "destino_dado": d,
                "destino_pedido": t.destino_id is not None or bool(t.destino),
                "fase": t.fase,
                "linha": t.linha,
                "origens": t.origens,
                "produto": _produto(item, t.vazio),
                "posicao": t.posicao,
            }
        )
    return saida


def _montar(con: psycopg.Connection, tanques: list[dict], viagem_id: int | None) -> dict:
    """Montagem (previa): amostras e analises por tanque, quadro TT e compostas sugeridas. Não grava nada."""
    revisao = [
        TanqueRevisao(tanque=t["codigo"], toneladas=t["ton"], item=t["item"], tt=(t["tts"] or [None])[0], destino=t["destino"] or "")
        for t in tanques
        if not t["vazio"]
    ]
    por_tanque: dict[str, list] = {}
    for a in montar_amostras(revisao):
        por_tanque.setdefault(a.tanque, []).append(a)
    saida, desconhecidos, avisos = [], [], []
    for t in tanques:
        d = t["destino_dado"]
        regra = RegraDestino(grupo=d["grupo"], tab_individual=d["tab_individual"]) if d else None
        extras = [] if t["vazio"] else analises_extras(regra, t["item"])
        am = por_tanque.get(t["codigo"], [])
        if t["destino_pedido"] and d is None and t["destino"] and t["destino"] not in desconhecidos:
            desconhecidos.append(t["destino"])
        if not t["vazio"] and not am:
            avisos.append(f"Tanque {t['codigo']}: sem amostras (confira as toneladas).")
        saida.append(
            {
                "codigo": t["codigo"],
                "vazio": t["vazio"],
                "produto": t["produto"],
                "ton": t["ton"],
                "item": t["item"],
                "tts": t["tts"],
                "destino": d["nome"] if d else t["destino"],
                "destino_id": d["id"] if d else None,
                "destino_cor": d["cor"] if d else None,
                "extras": extras,
                "amostras": [{"analise": a.analise, "numero": a.numero, "total": a.total} for a in am],
            }
        )
    dtab = {t["codigo"]: (t["destino_dado"] or {}).get("tab_individual", False) for t in tanques}
    compostas = sugerir_compostas([r for r in revisao if not dtab.get(r.tanque)])
    return {
        "tanques": saida,
        "total_amostras": sum(len(t["amostras"]) for t in saida),
        "tt": _quadro_tt(tanques, _coletas_tt(con, viagem_id)),
        "compostas_sugeridas": compostas,
        "destinos_desconhecidos": desconhecidos,
        "avisos": avisos,
    }


def _linhas_para_comparar(tanques: list[dict]) -> list[TanqueRevisao]:
    return [
        TanqueRevisao(
            tanque=t["codigo"],
            toneladas=t["ton"],
            item="/".join(t["itens"]) or None,
            tt="/".join(t["tts"]) or None,
            produto=t["produto"] or "",
            load="/".join(t["loads"]),
            destino=(t["destino_dado"] or {}).get("nome") or t["destino"] or "",
            fase=str(t["fase"] or ""),
            linha=t["linha"] or "",
            origem="/".join(t["origens"]),
        )
        for t in tanques
    ]


def _tanques_da_revisao(con: psycopg.Connection, revisao_id: int) -> list[dict]:
    linhas = con.cursor(row_factory=dict_row).execute(
        """SELECT t.id, t.tq_navio, t.produto, t.toneladas, t.loads, t.item, t.tt, t.destino, t.destino_id, t.fase, t.linha, t.origem,
                  t.vazio, t.posicao, t.itens, t.tts AS tts_lista, t.origens AS origens_lista,
                  d.nome AS destino_nome, d.cor AS destino_cor, d.grupo AS destino_grupo, d.tab_individual AS destino_tab
           FROM app.navio_revisao_tanques t LEFT JOIN app.navio_destinos d ON d.id = t.destino_id
           WHERE t.revisao_id = %s ORDER BY t.id""",
        (revisao_id,),
    ).fetchall()
    for r in linhas:
        r["tts"] = list(r["tts_lista"]) or [x for x in (r["tt"] or "").split("/") if x]
        r["origens"] = list(r["origens_lista"]) or ([r["origem"]] if r["origem"] else [])
        r["itens"] = list(r["itens"]) or ([r["item"]] if r["item"] else [])
        r["ton"] = int(r["toneladas"]) if r["toneladas"] is not None else None
        r["nome_destino"] = r["destino_nome"] or r["destino"]
    return linhas


def _como_entrada(db: list[dict]) -> list[dict]:
    """Tanques do banco no mesmo formato dos da entrada (para comparar e quadro TT)."""
    return [
        {
            "codigo": r["tq_navio"],
            "vazio": r["vazio"],
            "ton": r["ton"],
            "item": r["item"],
            "itens": r["itens"],
            "loads": r["loads"],
            "tts": r["tts"],
            "destino": r["destino"],
            "destino_dado": {"nome": r["destino_nome"]} if r["destino_nome"] else None,
            "fase": r["fase"],
            "linha": r["linha"],
            "origens": r["origens"],
            "produto": r["produto"],
            "posicao": r["posicao"],
        }
        for r in db
    ]


def _viagem(con: psycopg.Connection, viagem_id: int) -> dict:
    v = con.cursor(row_factory=dict_row).execute(
        """SELECT v.id, v.navio_id, n.nome AS navio, v.viagem, v.destino, v.sigla, v.situacao, v.criado_em
           FROM app.navio_viagens v JOIN app.navios_nossos n ON n.id = v.navio_id WHERE v.id = %s""",
        (viagem_id,),
    ).fetchone()
    if v is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Viagem não encontrada.")
    return v


def _revisao_atual(con: psycopg.Connection, viagem_id: int) -> dict | None:
    return con.cursor(row_factory=dict_row).execute(
        """SELECT r.id, r.numero, r.data_revisao, r.cadastrada_em, r.nome_arquivo, u.nome AS cadastrada_por
           FROM app.navio_revisoes r LEFT JOIN usuarios u ON u.id = r.cadastrada_por
           WHERE r.viagem_id = %s AND r.atual""",
        (viagem_id,),
    ).fetchone()


# ------------------------------------------------------------------------------------------------ ler e montar (sem gravar)
def _resultado_leitura(con: psycopg.Connection, rev) -> dict:
    navios = con.execute("SELECT id, nome, ativo FROM app.navios_nossos ORDER BY nome").fetchall()
    apelidos = {a: n for a, n in con.execute("SELECT apelido, nome FROM public.navio_apelidos")}
    antigos = {n: i for i, n in con.execute("SELECT navio_id, nome FROM app.navio_nomes WHERE voltou_em IS NULL")}
    navio_id = None
    nome_lido = (rev.navio or "").strip().upper()
    if nome_lido:
        nome_lido = apelidos.get(nome_lido, nome_lido)
        for i, nome, _ in navios:
            if nome == nome_lido:
                navio_id = i
        navio_id = navio_id or antigos.get(nome_lido)
    viagem = None
    if navio_id and rev.viagem:
        achada = con.execute(
            "SELECT id, situacao FROM app.navio_viagens WHERE navio_id = %s AND regexp_replace(viagem, '^0+(?=.)', '') = %s",
            (navio_id, _viagem_norm(rev.viagem)),
        ).fetchone()
        viagem = {"id": achada[0], "situacao": achada[1]} if achada else None
    tanques = [
        {
            "tq_navio": t.tq_navio,
            "ton": t.ton,
            "loads": t.loads,
            "item": t.item,
            "itens": [f"{i} {sf}" if sf else i for i, sf in zip(t.itens, list(t.sufixos) + [None] * len(t.itens))] or ([t.item] if t.item else []),
            "tts": t.tts or ([t.tt] if t.tt else []),
            "destino": t.destino,
            "destino_id": None,
            "fase": t.fase,
            "linha": t.linha,
            "origens": t.origens or ([t.origem] if t.origem else []),
            "vazio": t.vazio,
            "posicao": t.posicao,
        }
        for t in rev.tanques
    ]
    return {
        "navio_lido": rev.navio,
        "navio_id": navio_id,
        "viagem": rev.viagem,
        "viagem_existente": viagem,
        "data": rev.data,
        "numero": rev.numero,
        "tanques": tanques,
        "avisos": rev.avisos,
    }


@roteador.post("/revisao/ler")
def ler_texto_colado(
    corpo: CorpoLer,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Lê o texto colado e devolve a prévia editável. Não grava nada."""
    try:
        return _resultado_leitura(con, ler_texto(corpo.texto))
    except RevisaoInvalida as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None


@roteador.post("/revisao/ler-arquivo")
async def ler_arquivo_enviado(
    pedido: Request,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """O PDF ou .docx vai como corpo do pedido (a assinatura decide o tipo; nada fica em disco). Prévia, sem gravar."""
    grande = HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo grande demais (máximo 5 MB).")
    declarado = pedido.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > LIMITE_ARQUIVO:
        raise grande  # recusa antes de ler o corpo
    pedacos: list[bytes] = []
    lidos = 0
    async for pedaco in pedido.stream():  # sem Content-Length confiável: para ao passar do limite, sem ler o resto
        lidos += len(pedaco)
        if lidos > LIMITE_ARQUIVO:
            raise grande
        pedacos.append(pedaco)
    dados = b"".join(pedacos)
    try:
        return await run_in_threadpool(lambda: _resultado_leitura(con, ler_arquivo(dados)))  # PDF/docx + consultas: fora do laço de eventos
    except RevisaoInvalida as e:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None


@roteador.post("/revisao/montar")
def montar(
    corpo: CorpoMontar,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Recalcula a montagem a partir do que foi editado na prévia. Com `viagem_id`, compara com a revisão atual dela."""
    tanques = _normalizar_entrada(con, corpo.tanques, corpo.novos_destinos)
    res = _montar(con, tanques, corpo.viagem_id)
    if corpo.viagem_id is not None:
        res["comparacao"] = _comparacao(con, corpo.viagem_id, tanques)
    return res


def _comparacao(con: psycopg.Connection, viagem_id: int, tanques: list[dict]) -> dict:
    _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    if atual is None:
        return {"entram": [t["codigo"] for t in tanques], "saem": [], "mudam": [], "saem_com_coleta": []}
    antes = _como_entrada(_tanques_da_revisao(con, atual["id"]))
    comp = comparar_revisoes(_linhas_para_comparar(antes), _linhas_para_comparar(tanques))
    coletados = {
        r[0]
        for r in con.execute(
            "SELECT tq_navio FROM app.navio_amostras WHERE viagem_id = %s AND coleta_id IS NOT NULL AND NOT fora_da_revisao_atual",
            (viagem_id,),
        )
    }
    return {
        "numero_atual": atual["numero"],
        "entram": comp.entram,
        "saem": comp.saem,
        "mudam": [{"tanque": m["tanque"], "campos": {k: list(v) for k, v in m["campos"].items()}} for m in comp.mudam],
        "saem_com_coleta": [c for c in comp.saem if c in coletados],
    }


# ------------------------------------------------------------------------------------------------ gravar
def _gravar_destinos_novos(con: psycopg.Connection, novos: list[DadosDestino], pessoa: PessoaLogada) -> None:
    for n in novos:
        try:
            with con.transaction():
                con.execute(
                    "INSERT INTO app.navio_destinos (nome, cor, grupo, tab_individual, criado_por) VALUES (%s, %s, %s, %s, %s)",
                    (n.nome, n.cor, n.grupo, n.tab_individual, pessoa.usuario_id),
                )
        except errors.UniqueViolation:
            raise HTTPException(status.HTTP_409_CONFLICT, f"O destino {n.nome} já existe no cadastro.") from None


def _conferir_destinos(tanques: list[dict], novos: list[DadosDestino]) -> None:
    """Destino que não está no cadastro não grava sem escolher outro ou cadastrar junto."""
    faltam = sorted({t["destino"] for t in tanques if t["destino_pedido"] and t["destino_dado"] is None and t["destino"]})
    if faltam or any(t["destino_pedido"] and t["destino_dado"] is None for t in tanques):
        raise HTTPException(
            status.HTTP_422_UNPROCESSABLE_ENTITY,
            "Destino fora do cadastro: escolha um destino da lista ou cadastre " + (", ".join(faltam) or "o destino") + ".",
        )


def _revisao_existe(con: psycopg.Connection, viagem_id: int, numero: int) -> bool:
    return con.execute("SELECT 1 FROM app.navio_revisoes WHERE viagem_id = %s AND numero = %s", (viagem_id, numero)).fetchone() is not None


def _gravar_revisao(
    con: psycopg.Connection,
    pessoa: PessoaLogada,
    viagem_id: int,
    numero: int,
    data: date,
    nome_arquivo: str | None,
    tanques: list[dict],
) -> int:
    """Grava a revisão; duas gravações ao mesmo tempo (ou repetidas) viram 409 "já existe", nunca 500."""
    try:
        return _gravar_revisao_dentro(con, pessoa, viagem_id, numero, data, nome_arquivo, tanques)
    except errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, f"A revisão {numero} já existe nesta viagem (ou outra pessoa acabou de gravar).") from None


def _gravar_revisao_dentro(
    con: psycopg.Connection,
    pessoa: PessoaLogada,
    viagem_id: int,
    numero: int,
    data: date,
    nome_arquivo: str | None,
    tanques: list[dict],
) -> int:
    """Grava a revisão como a atual (a anterior vira antiga), os tanques e sincroniza as amostras e as ligações TT."""
    if _revisao_existe(con, viagem_id, numero):
        raise HTTPException(status.HTTP_409_CONFLICT, f"A revisão {numero} já existe nesta viagem.")
    con.execute("UPDATE app.navio_revisoes SET atual = false WHERE viagem_id = %s AND atual", (viagem_id,))
    revisao_id = con.execute(
        """INSERT INTO app.navio_revisoes (viagem_id, numero, data_revisao, atual, cadastrada_por, nome_arquivo)
           VALUES (%s, %s, %s, true, %s, %s) RETURNING id""",
        (viagem_id, numero, data, pessoa.usuario_id, nome_arquivo),
    ).fetchone()[0]
    _inserir_tanques(con, revisao_id, tanques)
    _sincronizar_amostras(con, viagem_id, revisao_id, tanques)
    _ligar_tt(con, viagem_id, revisao_id, pessoa)
    _gerar_contra_amostra(con, viagem_id, pessoa, tolerante=True)
    return revisao_id


def _inserir_tanques(con: psycopg.Connection, revisao_id: int, tanques: list[dict]) -> None:
    for t in tanques:
        d = t["destino_dado"]
        con.execute(
            """INSERT INTO app.navio_revisao_tanques
                 (revisao_id, tq_navio, produto, toneladas, loads, item, tt, destino, destino_id, fase, linha, origem,
                  vazio, posicao, itens, tts, origens)
               VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)""",
            (
                revisao_id,
                t["codigo"],
                t["produto"],
                t["ton"],
                t["loads"],
                t["item"],
                (t["tts"] or [None])[0],
                d["nome"] if d else None,
                d["id"] if d else None,
                t["fase"],
                t["linha"],
                (t["origens"] or [None])[0],
                t["vazio"],
                Jsonb(t["posicao"]) if t["posicao"] else None,
                t["itens"],
                t["tts"],
                t["origens"],
            ),
        )


def _gerar_contra_amostra(con: psycopg.Connection, viagem_id: int, pessoa: PessoaLogada, tolerante: bool = False) -> dict:
    """P36: cria/ajusta as linhas da contra amostra do navio (caixa, loads, quantidade e liberação) pela revisão atual.

    Repetir não duplica; o que já foi arquivado ou descartado não muda (função app.navio_contra_amostra_gerar, migration 136).
    Ao subir a revisão (`tolerante`), um erro aqui não derruba a revisão: a falha vai para o log e o passo "Gerar contra amostra"
    da página do navio repete (a revisão em si já está gravada, na mesma transação, num ponto de salvamento)."""
    try:
        with con.transaction():  # ponto de salvamento: a falha desfaz só este passo
            return con.execute("SELECT app.navio_contra_amostra_gerar(%s, %s)", (viagem_id, pessoa.usuario_id)).fetchone()[0]
    except psycopg.Error:
        if not tolerante:
            raise
        logging.getLogger(__name__).exception("Contra amostra da viagem %s não foi gerada pela revisão", viagem_id)
        return {"ok": False, "motivo": "erro"}


def _sincronizar_amostras(con: psycopg.Connection, viagem_id: int, revisao_id: int, tanques: list[dict]) -> int:
    """Amostras que a revisão atual espera: as novas entram; as que sobram ficam 'fora da revisão atual' (nunca apagadas)."""
    revisao = [
        TanqueRevisao(tanque=t["codigo"], toneladas=t["ton"], item=t["item"], tt=None) for t in tanques if not t["vazio"]
    ]
    esperadas = {(a.tanque, a.analise, a.numero) for a in montar_amostras(revisao)}
    dados = {t["codigo"]: t for t in tanques}
    existentes = {
        (r[0], r[1], r[2]): r[3]
        for r in con.execute("SELECT tq_navio, tipo, numero, id FROM app.navio_amostras WHERE viagem_id = %s", (viagem_id,))
    }
    for chave in sorted(esperadas):
        t = dados[chave[0]]
        if chave not in existentes:
            con.execute(
                """INSERT INTO app.navio_amostras (viagem_id, tq_navio, tipo, numero, tt, item, linha, revisao_id)
                   VALUES (%s, %s, %s, %s, %s, %s, %s, %s)""",
                (viagem_id, chave[0], chave[1], chave[2], (("/".join(t["tts"]) or None) if len("/".join(t["tts"])) <= 20 else t["tts"][0]), t["item"], t["linha"], revisao_id),
            )
    dentro = [existentes[k] for k in existentes if k in esperadas]
    fora = [existentes[k] for k in existentes if k not in esperadas]
    if dentro:
        con.execute("UPDATE app.navio_amostras SET fora_da_revisao_atual = false WHERE id = ANY(%s)", (dentro,))
    if fora:
        con.execute("UPDATE app.navio_amostras SET fora_da_revisao_atual = true WHERE id = ANY(%s)", (fora,))
    return len(esperadas)


def _ligar_tt(con: psycopg.Connection, viagem_id: int, revisao_id: int, pessoa: PessoaLogada) -> int:
    """Grava as ligações TT -> tanques da revisão para as coletas de TT que já existem (prévias e definitivas da viagem)."""
    tanques = _tanques_da_revisao(con, revisao_id)
    ids = {r["tq_navio"]: r["id"] for r in tanques}
    coletas = _coletas_tt(con, viagem_id)
    res = ligar_tt(_pares_tt(_como_entrada(tanques)), [ColetaTT(tt=c["tt"], tipo=c["tipo_tt"], id=c["id"]) for c in coletas])
    n = 0
    for lig in res.coletados:
        for tq in lig["tanques"]:
            n += con.execute(
                """INSERT INTO app.navio_tt_ligacoes (revisao_tanque_id, coleta_id, ligado_por) VALUES (%s, %s, %s)
                   ON CONFLICT (revisao_tanque_id, coleta_id) DO NOTHING""",
                (ids[tq], lig["id"], pessoa.usuario_id),
            ).rowcount
    return n


def _adotar_coletas_sem_revisao(con: psycopg.Connection, navio_id: int, viagem_id: int, viagem: str) -> int:
    """Coletas de tanque terra feitas para "este navio + esta viagem" quando ainda não havia revisão: passam a apontar para a viagem
    criada agora (letras sem diferenciar maiúscula; zeros à esquerda não contam, como no resto do app). Devolve quantas."""
    return con.execute(
        """UPDATE public.coletas SET navio_viagem_id = %s, destino_navio_id = NULL, destino_viagem_texto = NULL
           WHERE tipo_tt = 'definitivo' AND navio_viagem_id IS NULL AND destino_navio_id = %s
             AND upper(regexp_replace(destino_viagem_texto, '^0+(?=.)', '')) = upper(regexp_replace(%s, '^0+(?=.)', ''))""",
        (viagem_id, navio_id, viagem),
    ).rowcount


@roteador.post("/viagens", status_code=status.HTTP_201_CREATED)
def criar_navio_e_montar(
    corpo: CorpoCriar,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """'Criar navio e montar amostras': navio (se novo), viagem, destinos novos, revisão, tanques, amostras e ligações TT, de uma vez."""
    if (corpo.navio_id is None) == (not corpo.navio_nome):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha um navio da lista ou informe o nome de um navio novo.")
    tanques = _normalizar_entrada(con, corpo.tanques, corpo.novos_destinos)
    if not tanques:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A revisão não tem tanques.")
    _conferir_destinos(tanques, [])  # os novos destinos já entraram no casamento; os que sobram são desconhecidos de verdade
    with con.transaction():
        if corpo.navio_id is not None:
            achado = con.execute("SELECT ativo FROM app.navios_nossos WHERE id = %s", (corpo.navio_id,)).fetchone()
            if achado is None:
                raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
            if not achado[0]:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Navio desativado: reative em Nossos navios.")
            navio_id = corpo.navio_id
        else:
            try:
                nome = _normalizar(corpo.navio_nome or "")
            except ValueError as e:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
            if nome_leva_viagem(nome):
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, MSG_NOME_COM_VIAGEM)
            if _nome_em_uso(con, nome):
                raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um navio (ou nome antigo, ou apelido) com esse nome.")
            navio_id = con.execute(
                "INSERT INTO app.navios_nossos (nome, criado_por) VALUES (%s, %s) RETURNING id", (nome, pessoa.usuario_id)
            ).fetchone()[0]
        if con.execute(
            "SELECT 1 FROM app.navio_viagens WHERE navio_id = %s AND regexp_replace(viagem, '^0+(?=.)', '') = %s",
            (navio_id, _viagem_norm(corpo.viagem)),
        ).fetchone():
            raise HTTPException(
                status.HTTP_409_CONFLICT, "Essa viagem já existe para o navio: suba como nova revisão na página do navio."
            )
        _gravar_destinos_novos(con, corpo.novos_destinos, pessoa)
        # com os destinos novos já gravados, o casamento passa a achar o id deles
        tanques = _normalizar_entrada(con, corpo.tanques, [])
        _conferir_destinos(tanques, [])
        viagem_id = con.execute(
            "INSERT INTO app.navio_viagens (navio_id, viagem, destino, criado_por) VALUES (%s, %s, %s, %s) RETURNING id",
            (navio_id, corpo.viagem, corpo.destino, pessoa.usuario_id),
        ).fetchone()[0]
        # migration 145: os tanques terra coletados antes, "para o navio + viagem sem revisão", passam a apontar para esta viagem;
        # a revisão logo abaixo liga os TT aos tanques sozinha (_ligar_tt lê as coletas da viagem)
        adotadas = _adotar_coletas_sem_revisao(con, navio_id, viagem_id, corpo.viagem)
        _gravar_revisao(con, pessoa, viagem_id, corpo.numero, corpo.data, corpo.nome_arquivo, tanques)
        n = con.execute("SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s", (viagem_id,)).fetchone()[0]
    return {"viagem_id": viagem_id, "navio_id": navio_id, "tanques": len(tanques), "amostras": n, "tt_adotados": adotadas}


# ------------------------------------------------------------------------------------------------ sobrescrever e excluir revisão
def _esperadas(tanques: list[dict]) -> set[tuple[str, str, int]]:
    revisao = [TanqueRevisao(tanque=t["codigo"], toneladas=t["ton"], item=t["item"], tt=None) for t in tanques if not t["vazio"]]
    return {(a.tanque, a.analise, a.numero) for a in montar_amostras(revisao)}


def _revisao_do_numero(con: psycopg.Connection, viagem_id: int, numero: int, travar: bool = False) -> dict | None:
    """A revisão da viagem com esse número (ou None). `travar` segura a linha até o fim da transação."""
    return con.cursor(row_factory=dict_row).execute(
        "SELECT id, numero, atual, data_revisao FROM app.navio_revisoes WHERE viagem_id = %s AND numero = %s" + (" FOR UPDATE" if travar else ""),
        (viagem_id, numero),
    ).fetchone()


def _amostras_coletadas(con: psycopg.Connection, viagem_id: int, rev: dict) -> list[tuple[str, str, int]]:
    """Amostras já coletadas que dependem da revisão: na atual, todas as da viagem; numa antiga, as que nasceram nela."""
    return [
        (r[0], r[1], r[2])
        for r in con.execute(
            "SELECT tq_navio, tipo, numero FROM app.navio_amostras WHERE viagem_id = %s AND coleta_id IS NOT NULL"
            + ("" if rev["atual"] else " AND revisao_id = %s")
            + " ORDER BY tq_navio, tipo, numero",
            (viagem_id,) if rev["atual"] else (viagem_id, rev["id"]),
        )
    ]


def _apagar_tanques_da_revisao(con: psycopg.Connection, revisao_id: int) -> None:
    """Tira os tanques da revisão e as ligações TT deles (só rastreio: a coleta do TT continua onde está)."""
    con.execute(
        "DELETE FROM app.navio_tt_ligacoes WHERE revisao_tanque_id IN (SELECT id FROM app.navio_revisao_tanques WHERE revisao_id = %s)",
        (revisao_id,),
    )
    con.execute("DELETE FROM app.navio_revisao_tanques WHERE revisao_id = %s", (revisao_id,))


@roteador.post("/viagens/{viagem_id}/revisoes/{numero}/sobrescrever-previa")
def previa_sobrescrever(
    viagem_id: int,
    numero: int,
    corpo: CorpoMontar,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Antes de gravar: o número já existe? Quantas coletas dependem dela e quais tanques delas não existem na revisão nova. Não grava."""
    _viagem(con, viagem_id)
    rev = _revisao_do_numero(con, viagem_id, numero)
    if rev is None:
        return {"existe": False, "numero": numero, "atual": False, "coletas": 0, "sem_tanque": []}
    tanques = _normalizar_entrada(con, corpo.tanques, corpo.novos_destinos)
    coletadas = _amostras_coletadas(con, viagem_id, rev)
    esperadas = _esperadas(tanques)
    sem = sorted({k[0] for k in coletadas if k not in esperadas})
    return {"existe": True, "numero": numero, "atual": rev["atual"], "coletas": len(coletadas), "sem_tanque": sem}


def _sobrescrever_revisao(
    con: psycopg.Connection,
    pessoa: PessoaLogada,
    viagem_id: int,
    rev: dict,
    data: date,
    nome_arquivo: str | None,
    tanques: list[dict],
) -> int:
    """Troca tanques, posições, data e arquivo da revisão `rev` (mesmo id, mesmo número). Amostras já coletadas nunca são apagadas:
    as que casam com tanque e análise da revisão nova seguem valendo; as que ficam sem tanque correspondente passam a 'fora da revisão
    atual' (ligadas à viagem, como numa nova revisão). Só sai a amostra que ninguém coletou e que a revisão nova não pede mais."""
    _apagar_tanques_da_revisao(con, rev["id"])
    con.execute("UPDATE app.navio_revisoes SET data_revisao = %s, nome_arquivo = %s WHERE id = %s", (data, nome_arquivo, rev["id"]))
    _inserir_tanques(con, rev["id"], tanques)
    if rev["atual"]:
        esperadas = _esperadas(tanques)
        sobras = [
            r[0]
            for r in con.execute(
                "SELECT id, tq_navio, tipo, numero FROM app.navio_amostras WHERE viagem_id = %s AND revisao_id = %s AND coleta_id IS NULL",
                (viagem_id, rev["id"]),
            )
            if (r[1], r[2], r[3]) not in esperadas
        ]
        if sobras:
            con.execute("DELETE FROM app.navio_amostras WHERE id = ANY(%s) AND coleta_id IS NULL", (sobras,))
        _sincronizar_amostras(con, viagem_id, rev["id"], tanques)
        _ligar_tt(con, viagem_id, rev["id"], pessoa)
        _gerar_contra_amostra(con, viagem_id, pessoa, tolerante=True)
    return rev["id"]


def _plural(n: int, um: str, varios: str) -> str:
    return f"{n} {um if n == 1 else varios}"


@roteador.delete("/viagens/{viagem_id}/revisoes/{numero}")
def excluir_revisao(
    viagem_id: int,
    numero: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Exclui uma revisão da viagem. A atual com coletas é recusada (o app não tem Lixeira para revisão: coleta nunca se apaga);
    uma revisão antiga sai sem afetar a atual (as amostras que nasceram nela passam a pertencer à atual)."""
    _viagem(con, viagem_id)
    with con.transaction():
        rev = _revisao_do_numero(con, viagem_id, numero, travar=True)
        if rev is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Revisão não encontrada.")
        outras = con.cursor(row_factory=dict_row).execute(
            "SELECT id, numero FROM app.navio_revisoes WHERE viagem_id = %s AND id <> %s ORDER BY numero DESC", (viagem_id, rev["id"])
        ).fetchall()
        if not outras:
            raise HTTPException(
                status.HTTP_409_CONFLICT,
                "Essa é a única revisão da viagem e não pode ser excluída. Para trocá-la, envie a revisão de novo e escolha sobrescrever.",
            )
        if rev["atual"]:
            n = len(_amostras_coletadas(con, viagem_id, rev))
            if n:
                raise HTTPException(
                    status.HTTP_409_CONFLICT,
                    f"Essa revisão já tem {_plural(n, 'amostra coletada', 'amostras coletadas')}: não pode ser excluída.",
                )
            nova_atual = outras[0]  # a de maior número entre as que sobram
            con.execute("UPDATE app.navio_revisoes SET atual = false WHERE id = %s", (rev["id"],))
            con.execute("UPDATE app.navio_revisoes SET atual = true WHERE id = %s", (nova_atual["id"],))
            # sem coleta nenhuma: as amostras desta revisão eram só previstas e saem; as de revisões antigas voltam a ser conferidas
            con.execute("DELETE FROM app.navio_amostras WHERE viagem_id = %s AND revisao_id = %s AND coleta_id IS NULL", (viagem_id, rev["id"]))
            destino_id = nova_atual["id"]
        else:
            atual = _revisao_atual(con, viagem_id)
            destino_id = atual["id"]
        # o que ainda aponta para a revisão que sai passa para a que fica (nada de coleta é apagado)
        con.execute("UPDATE app.navio_amostras SET revisao_id = %s WHERE viagem_id = %s AND revisao_id = %s", (destino_id, viagem_id, rev["id"]))
        con.execute("UPDATE app.navio_contra_amostras SET revisao_id = %s WHERE viagem_id = %s AND revisao_id = %s", (destino_id, viagem_id, rev["id"]))
        _apagar_tanques_da_revisao(con, rev["id"])
        con.execute("DELETE FROM app.navio_revisoes WHERE id = %s", (rev["id"],))
        if rev["atual"]:
            tanques = _como_entrada(_tanques_da_revisao(con, destino_id))
            _sincronizar_amostras(con, viagem_id, destino_id, tanques)
            _ligar_tt(con, viagem_id, destino_id, pessoa)
            _gerar_contra_amostra(con, viagem_id, pessoa, tolerante=True)
    return {"viagem_id": viagem_id, "numero": numero, "atual_agora": outras[0]["numero"] if rev["atual"] else None}


@roteador.post("/viagens/{viagem_id}/revisoes", status_code=status.HTTP_201_CREATED)
def nova_revisao(
    viagem_id: int,
    corpo: CorpoNovaRevisao,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    _viagem(con, viagem_id)
    tanques = _normalizar_entrada(con, corpo.tanques, corpo.novos_destinos)
    if not tanques:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A revisão não tem tanques.")
    with con.transaction():
        _gravar_destinos_novos(con, corpo.novos_destinos, pessoa)
        tanques = _normalizar_entrada(con, corpo.tanques, [])
        _conferir_destinos(tanques, [])
        existente = _revisao_do_numero(con, viagem_id, corpo.numero, travar=True) if corpo.sobrescrever else None
        if existente is not None:
            _sobrescrever_revisao(con, pessoa, viagem_id, existente, corpo.data, corpo.nome_arquivo, tanques)
        else:
            _gravar_revisao(con, pessoa, viagem_id, corpo.numero, corpo.data, corpo.nome_arquivo, tanques)
        fora = con.execute(
            "SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s AND fora_da_revisao_atual", (viagem_id,)
        ).fetchone()[0]
    return {"viagem_id": viagem_id, "numero": corpo.numero, "amostras_fora_da_revisao": fora, "sobrescrita": existente is not None}


@roteador.post("/viagens/{viagem_id}/ligar-tt")
def ligar_tt_da_viagem(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Liga à revisão atual os TT coletados depois dela (a ligação também é feita ao criar a revisão e na coleta do TT)."""
    _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    if atual is None:
        return {"ligadas": 0}
    with con.transaction():
        return {"ligadas": _ligar_tt(con, viagem_id, atual["id"], pessoa)}


@roteador.post("/viagens/{viagem_id}/contra-amostra")
def gerar_contra_amostra(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Passo "Gerar contra amostra": refaz pela revisão atual as linhas da caixa do navio (idempotente, nada é apagado)."""
    _viagem(con, viagem_id)
    with con.transaction():
        r = _gerar_contra_amostra(con, viagem_id, pessoa)
    if not r.get("ok"):
        motivo = {"sem_revisao": "A viagem ainda não tem revisão.", "caixa_descartada": "A caixa do navio já foi descartada."}
        raise HTTPException(status.HTTP_409_CONFLICT, motivo.get(r.get("motivo"), "Não foi possível gerar a contra amostra."))
    return {**r, "sem_caixa": r.get("caixa") is None}


@roteador.patch("/viagens/{viagem_id}")
def mudar_situacao(
    viagem_id: int,
    corpo: CorpoSituacao,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Encerrar ou reabrir a viagem. Reabrir também reativa o navio dela: o seletor "Navio" só lista navio ativo, e a viagem reaberta
    com o navio ainda desativado ficava fora de Embarque e Coletas (o cliente reativava a revisão e o navio não voltava)."""
    v = _viagem(con, viagem_id)
    con.execute("UPDATE app.navio_viagens SET situacao = %s WHERE id = %s", (corpo.situacao, viagem_id))
    if corpo.situacao == "em andamento":
        con.execute("UPDATE app.navios_nossos SET ativo = true WHERE id = %s AND NOT ativo", (v["navio_id"],))
    return {"id": viagem_id, "situacao": corpo.situacao}


# ------------------------------------------------------------------------------------------------ ler viagens
_SQL_CONTAGENS = """
  (SELECT count(*) FROM app.navio_amostras a WHERE a.viagem_id = v.id AND NOT a.fora_da_revisao_atual) AS amostras,
  (SELECT count(*) FROM app.navio_amostras a WHERE a.viagem_id = v.id AND NOT a.fora_da_revisao_atual AND a.coleta_id IS NOT NULL) AS coletadas,
  (SELECT count(*) FROM app.navio_amostras a WHERE a.viagem_id = v.id AND NOT a.fora_da_revisao_atual AND EXISTS
      (SELECT 1 FROM public.analises x WHERE x.coleta_id = a.coleta_id AND x.frasco = a.tipo)) AS analisadas
"""


@roteador.get("/viagens")
def listar_viagens(
    navio_id: int | None = None,
    so_andamento: bool = False,
    so_com_revisao: bool = False,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[dict]:
    """Cartões da aba Navios e seletor navio + viagem das outras telas (`so_andamento=true` = só as em andamento;
    `so_com_revisao=true` = só as que têm revisão atual: o tanque terra "Navio atracado")."""
    linhas = con.cursor(row_factory=dict_row).execute(
        f"""SELECT v.id, v.navio_id, n.nome AS navio, n.ativo AS navio_ativo, v.viagem, v.destino, v.situacao,
                   r.numero AS revisao, r.data_revisao, {_SQL_CONTAGENS}
            FROM app.navio_viagens v
            JOIN app.navios_nossos n ON n.id = v.navio_id
            LEFT JOIN app.navio_revisoes r ON r.viagem_id = v.id AND r.atual
            WHERE (%s::bigint IS NULL OR v.navio_id = %s) AND (NOT %s OR v.situacao = 'em andamento')
              AND (NOT %s OR r.id IS NOT NULL)
            ORDER BY (v.situacao = 'em andamento') DESC, v.criado_em DESC, v.id DESC""",
        (navio_id, navio_id, so_andamento, so_com_revisao),
    ).fetchall()
    # S10: a próxima ação do cartão, calculada aqui (nunca no navegador); o detalhe por composta só vale para viagem em andamento
    pendentes = pendencias_por_viagem(con, [v["id"] for v in linhas if v["situacao"] == "em andamento"])
    for v in linhas:
        if v["situacao"] == "em andamento" and v["revisao"] is not None:
            v.update(_contagens_do_embarque(con, v["id"], v))
        v["proxima_acao"] = proxima_acao(
            v["situacao"], v["revisao"] is not None, v["amostras"], v["coletadas"], v["analisadas"], pendentes.get(v["id"], ())
        )
    return linhas


@roteador.get("/viagens/{viagem_id}")
def cabecalho(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    v = _viagem(con, viagem_id)
    contagens = con.cursor(row_factory=dict_row).execute(
        f"SELECT {_SQL_CONTAGENS} FROM app.navio_viagens v WHERE v.id = %s", (viagem_id,)
    ).fetchone()
    atual = _revisao_atual(con, viagem_id)
    if atual:
        contagens = _contagens_do_embarque(con, viagem_id, contagens)
    return {**v, **contagens, "revisao_atual": atual}


def _contagens_do_embarque(con: psycopg.Connection, viagem_id: int, contagens: dict) -> dict:
    """Contagens do cartão e do cabeçalho com a regra do item: tanque que não é 129 não é coletado por nós (ver embarque_do_navio)."""
    atual = _revisao_atual(con, viagem_id)
    if atual is None:
        return {k: contagens[k] for k in ("amostras", "coletadas", "analisadas")}
    base = {k: contagens[k] for k in ("amostras", "coletadas", "analisadas")}
    return ajustar_contagens(con, viagem_id, _tanques_da_revisao(con, atual["id"]), base)


def _situacao_amostra(a: dict, analisado_no_embarque: bool = False) -> str:
    if a["fora_da_revisao_atual"]:
        return "Fora da revisão atual"
    return situacao_do_tanque(
        a["item"] or a["item_amostra"],
        analisada_na_coleta=a["analisada"],
        coletada=a["coleta_id"] is not None,
        analisado_no_embarque=analisado_no_embarque,
    )


@roteador.get("/viagens/{viagem_id}/amostras")
def amostras(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Amostras da viagem (navio + viagem + tanque + análise), 'enchido pelo TT' e o quadro TT coletados x faltando."""
    _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    linhas = con.cursor(row_factory=dict_row).execute(
        """SELECT a.id, a.tq_navio, a.tipo, a.numero, a.fora_da_revisao_atual, a.coleta_id, a.tt AS tt_amostra, a.item AS item_amostra,
                  c.data_coleta, c.registrado_em AS coletada_em,
                  EXISTS (SELECT 1 FROM public.analises x WHERE x.coleta_id = a.coleta_id AND x.frasco = a.tipo) AS analisada,
                  t.produto, t.toneladas, t.loads, t.item, t.tt, t.destino, t.fase, t.linha, t.origem, t.vazio, t.itens, t.tts,
                  d.nome AS destino_nome, d.cor AS destino_cor, d.grupo AS destino_grupo, d.tab_individual AS destino_tab
           FROM app.navio_amostras a
           LEFT JOIN public.coletas c ON c.id = a.coleta_id
           LEFT JOIN app.navio_revisao_tanques t ON t.tq_navio = a.tq_navio AND t.revisao_id =
                (CASE WHEN a.fora_da_revisao_atual THEN a.revisao_id ELSE %s END)
           LEFT JOIN app.navio_destinos d ON d.id = t.destino_id
           WHERE a.viagem_id = %s
           ORDER BY a.fora_da_revisao_atual, a.id""",
        (atual["id"] if atual else None, viagem_id),
    ).fetchall()
    # a ordem dos tanques é a da revisão (a 1ª de cada tanque), não a alfabética
    tanques_atuais = _tanques_da_revisao(con, atual["id"]) if atual else []
    ordem_tanque = {r["tq_navio"]: i for i, r in enumerate(tanques_atuais)}
    no_embarque = tanques_analisados(con, viagem_id, tanques_atuais) if atual else set()  # resultado lançado no Embarque FCOJ
    saida, total_por_tanque = [], Counter((a["tq_navio"], a["tipo"]) for a in linhas)
    for a in sorted(linhas, key=lambda x: (x["fora_da_revisao_atual"], ordem_tanque.get(x["tq_navio"], 999), x["tipo"], x["numero"])):
        regra = RegraDestino(grupo=a["destino_grupo"], tab_individual=bool(a["destino_tab"])) if a["destino_nome"] else None
        saida.append(
            {
                "id": a["id"],
                "tanque": a["tq_navio"],
                "analise": a["tipo"],
                "numero": a["numero"],
                "total": total_por_tanque[(a["tq_navio"], a["tipo"])],
                "produto": a["produto"],
                "ton": int(a["toneladas"]) if a["toneladas"] is not None else None,
                "item": "/".join(a["itens"] or []) or a["item"] or a["item_amostra"],
                "loads": a["loads"] or [],
                "tt": "/".join(a["tts"] or []) or a["tt"] or a["tt_amostra"],
                "destino": a["destino_nome"] or a["destino"],
                "destino_cor": a["destino_cor"],
                "coleta_id": a["coleta_id"],
                "data_coleta": a["data_coleta"],
                "situacao": _situacao_amostra(a, a["tq_navio"] in no_embarque),
                "fora_da_revisao_atual": a["fora_da_revisao_atual"],
                "extras": [] if a["fora_da_revisao_atual"] or a["vazio"] else analises_extras(regra, a["item"]),
            }
        )
    # as análises extras aparecem uma vez por tanque (na primeira amostra Normal dele)
    vistos: set[str] = set()
    for a in saida:
        if a["tanque"] in vistos or a["analise"] != "Normal":
            a["extras"] = []
        else:
            vistos.add(a["tanque"])
    tt = {"coletados": [], "faltando": []}
    if atual:
        tt = _quadro_tt(_como_entrada(_tanques_da_revisao(con, atual["id"])), _coletas_tt(con, viagem_id))
    return {"amostras": saida, "tt": tt}


def _tanque_revisao_json(r: dict) -> dict:
    return {
        "codigo": r["tq_navio"],
        "produto": r["produto"],
        "ton": r["ton"],
        "loads": r["loads"],
        "vazio": r["vazio"],
        "item": "/".join(r["itens"]) or r["item"],
        "tt": "/".join(r["tts"]) or r["tt"],
        "destino": r["nome_destino"],
        "destino_cor": r["destino_cor"],
        "fase": r["fase"],
        "linha": r["linha"],
        "origem": r["origem"],
    }


@roteador.get("/viagens/{viagem_id}/revisoes")
def revisoes(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[dict]:
    """Revisões da viagem: a atual no topo; as antigas continuam legíveis, com seus tanques."""
    _viagem(con, viagem_id)
    lista = con.cursor(row_factory=dict_row).execute(
        """SELECT r.id, r.numero, r.data_revisao, r.atual, r.cadastrada_em, r.nome_arquivo, u.nome AS cadastrada_por
           FROM app.navio_revisoes r LEFT JOIN usuarios u ON u.id = r.cadastrada_por
           WHERE r.viagem_id = %s ORDER BY r.atual DESC, r.numero DESC""",
        (viagem_id,),
    ).fetchall()
    for r in lista:
        r["tanques"] = [_tanque_revisao_json(t) for t in _tanques_da_revisao(con, r["id"])]
        r["coletas"] = len(_amostras_coletadas(con, viagem_id, r))
        r["pode_excluir"] = len(lista) > 1 and not (r["atual"] and r["coletas"] > 0)
    return lista


@roteador.get("/viagens/{viagem_id}/historico")
def historico(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[dict]:
    """Revisões, coletas e análises da viagem, com quem e quando (do mais novo para o mais antigo)."""
    v = _viagem(con, viagem_id)
    eventos: list[dict] = [{"quando": v["criado_em"], "tipo": "viagem", "texto": "Viagem cadastrada.", "quem": _quem(con, "navio_viagens", viagem_id)}]
    for r in con.execute(
        """SELECT r.cadastrada_em, r.numero, r.atual, u.nome FROM app.navio_revisoes r LEFT JOIN usuarios u ON u.id = r.cadastrada_por
           WHERE r.viagem_id = %s""",
        (viagem_id,),
    ):
        eventos.append({"quando": r[0], "tipo": "revisão", "texto": f"Revisão {r[1]} cadastrada.", "quem": r[3]})
    for r in con.execute(
        """SELECT c.registrado_em, c.tanque, c.data_coleta, u.nome FROM public.coletas c LEFT JOIN usuarios u ON u.id = c.registrado_por
           WHERE c.navio_viagem_id = %s AND c.origem = 'navio'""",
        (viagem_id,),
    ):
        eventos.append({"quando": r[0], "tipo": "coleta", "texto": f"Coleta do tanque {r[1]} ({r[2]:%d/%m/%Y}).", "quem": r[3]})
    for r in con.execute(
        """SELECT x.registrado_em, c.tanque, x.frasco, x.sub_analise, u.nome FROM public.analises x
           JOIN public.coletas c ON c.id = x.coleta_id LEFT JOIN usuarios u ON u.id = x.registrado_por
           WHERE c.navio_viagem_id = %s AND c.origem = 'navio'""",
        (viagem_id,),
    ):
        eventos.append({"quando": r[0], "tipo": "análise", "texto": f"Análise {r[2]} ({r[3]}) registrada no tanque {r[1]}.", "quem": r[4]})
    eventos.sort(key=lambda e: e["quando"], reverse=True)
    return eventos[:500]


def _quem(con: psycopg.Connection, tabela: str, id_: int) -> str | None:
    r = con.execute(
        f"SELECT u.nome FROM app.{tabela} t LEFT JOIN usuarios u ON u.id = t.criado_por WHERE t.id = %s", (id_,)  # tabela fixa, nunca do usuário
    ).fetchone()
    return r[0] if r else None


# ------------------------------------------------------------------------------------------------ planta (N15)
@roteador.get("/viagens/{viagem_id}/planta")
def planta(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Planta gerada da revisão atual. Cor = lote de coleta (data/hora), contorno = cor do destino; sem coleta = neutro."""
    _viagem(con, viagem_id)
    atual = _revisao_atual(con, viagem_id)
    if atual is None:
        return {"modo": "grade", "linhas": [], "pdf": [], "tanques": [], "lotes": [], "avisos": ["Esta viagem ainda não tem revisão."]}
    db = _tanques_da_revisao(con, atual["id"])
    # tanques que saíram mas têm amostra (fora da revisão atual): desenhados riscados, com os dados da revisão em que nasceram
    sairam = con.cursor(row_factory=dict_row).execute(
        """SELECT DISTINCT ON (a.tq_navio) a.tq_navio, a.revisao_id FROM app.navio_amostras a
           WHERE a.viagem_id = %s AND a.fora_da_revisao_atual AND NOT EXISTS
             (SELECT 1 FROM app.navio_revisao_tanques t WHERE t.revisao_id = %s AND t.tq_navio = a.tq_navio)
           ORDER BY a.tq_navio, a.id""",
        (viagem_id, atual["id"]),
    ).fetchall()
    fora = []
    for s in sairam:
        achado = [t for t in _tanques_da_revisao(con, s["revisao_id"]) if t["tq_navio"] == s["tq_navio"]]
        if achado:
            fora.append(achado[0])
    todos = [(r, False) for r in db] + [(r, True) for r in fora]

    coletas = {
        r["tanque"]: r
        for r in con.cursor(row_factory=dict_row).execute(
            f"""SELECT DISTINCT ON (c.tanque) c.id, c.tanque, c.data_coleta,
                       to_char(c.registrado_em AT TIME ZONE '{_FUSO}', 'HH24') AS hora
                FROM public.coletas c WHERE c.navio_viagem_id = %s AND c.origem = 'navio' ORDER BY c.tanque, c.data_coleta, c.id""",
            (viagem_id,),
        )
    }
    am = {}
    for r in con.cursor(row_factory=dict_row).execute(
        """SELECT a.tq_navio, a.tipo, a.numero, a.fora_da_revisao_atual, a.coleta_id,
                  EXISTS (SELECT 1 FROM public.analises x WHERE x.coleta_id = a.coleta_id AND x.frasco = a.tipo) AS analisada
           FROM app.navio_amostras a WHERE a.viagem_id = %s ORDER BY a.id""",
        (viagem_id,),
    ):
        am.setdefault(r["tq_navio"], []).append(r)
    quadro = _quadro_tt(_como_entrada(db), _coletas_tt(con, viagem_id))
    no_embarque = tanques_analisados(con, viagem_id, db)  # tanque que não é 129: resultado lançado no Embarque FCOJ
    datas_tt: dict[str, list] = {}
    for c in quadro["coletados"]:
        for tq in c["tanques"]:
            datas_tt.setdefault(tq, []).append({"tt": c["tt"], "tipo": c["tipo"], "data": c["data"]})

    lotes: dict[tuple, dict] = {}
    caixas, entrada = [], []
    for r, saiu in todos:
        codigo = r["tq_navio"]
        nomes = planta_navio.separar_nomes(codigo)
        col = coletas.get(codigo) or next((coletas[n] for n in nomes if n in coletas), None)
        lote_chave = None
        if col:
            lote_chave = (col["data_coleta"], col["hora"])
            lotes.setdefault(lote_chave, {"data": col["data_coleta"], "hora": col["hora"]})
        regra = RegraDestino(grupo=r["destino_grupo"], tab_individual=bool(r["destino_tab"])) if r["destino_nome"] else None
        analises = []
        if not saiu and not r["vazio"]:
            n_normal = sum(1 for a in am.get(codigo, []) if a["tipo"] == "Normal" and not a["fora_da_revisao_atual"])
            for a in am.get(codigo, []):
                if a["fora_da_revisao_atual"]:
                    continue
                analises.append(
                    {
                        "analise": a["tipo"] + (f" {a['numero']}" if a["tipo"] == "Normal" and n_normal > 1 else ""),
                        "situacao": situacao_do_tanque(
                            r["item"],
                            analisada_na_coleta=a["analisada"],
                            coletada=a["coleta_id"] is not None,
                            analisado_no_embarque=codigo in no_embarque,
                        ),
                    }
                )
            analises += [{"analise": e, "situacao": "Prevista"} for e in analises_extras(regra, r["item"])]
        elif saiu:
            analises = [
                {"analise": a["tipo"], "situacao": "Fora da revisão atual"} for a in am.get(codigo, []) if a["fora_da_revisao_atual"]
            ]
        caixas.append(
            {
                "codigo": codigo,
                "nomes": nomes,
                "vazio": r["vazio"],
                "fora_da_revisao_atual": saiu,
                "produto": r["produto"],
                "ton": r["ton"],
                "item": "/".join(r["itens"]) or r["item"],
                "loads": r["loads"],
                "tt": "/".join(r["tts"]) or r["tt"],
                "origem": "/".join(r["origens"]) or r["origem"],
                "fase": r["fase"],
                "linha": r["linha"],
                "tts_coletados": [
                    {"tt": d["tt"], "tipo": d["tipo"], "data": d["data"]} for d in datas_tt.get(codigo, [])
                ],
                "destino": r["nome_destino"],
                "destino_cor": r["destino_cor"],
                "lote": lote_chave,
                "analises": analises,
            }
        )
        entrada.append({"codigo": codigo, "vazio": r["vazio"], "posicao": None if saiu else r["posicao"]})
    ordenados = sorted(lotes)
    cores = {k: PALETA_LOTES[i % len(PALETA_LOTES)] for i, k in enumerate(ordenados)}
    for c in caixas:
        k = c.pop("lote")
        c["lote_cor"] = cores.get(k) if k else None
        c["lote_rotulo"] = _rotulo_lote(*k) if k else None
    arranjo = planta_navio.arranjar(entrada)
    return {
        "modo": arranjo.modo,
        "linhas": arranjo.linhas,
        "pdf": arranjo.pdf,
        "tanques": caixas,
        "lotes": [{"rotulo": _rotulo_lote(*k), "cor": cores[k]} for k in ordenados],
        "avisos": arranjo.avisos,
    }


def _rotulo_lote(data: date, hora: str) -> str:
    return f"Coleta {data:%d/%m} às {int(hora)}h"
