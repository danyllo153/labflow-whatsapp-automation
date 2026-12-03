"""Anexos da viagem do navio (N14, migration 132): desvios, laudos e PDFs ligados a uma viagem.

Pedido do Danyllo (02/12/2026). Tudo liberado para todos: ler = `ver_paginas`, escrever (ligar, enviar PDF, desligar) = `registrar_coleta`.

- A lista junta o que aparece SOZINHO (calculado na hora, nao gravado): os desvios de tanque das analises das coletas da viagem e
  as folhas de laudo (NFC dos tanques, TAB, Coliformes, Howard) que tem linha dessas coletas; e o que foi ligado a mao ou enviado.
- Ligar a mao: um desvio (id de bi.desvios) ou uma folha de laudo existente. Desligar so tira da viagem: nunca apaga o desvio, o
  laudo nem o PDF (a linha ganha desligado_em).
- PDF enviado: ate 10 MB, o tipo vem da assinatura `%PDF-` (nunca do nome nem do Content-Type), sem macro (nada de JavaScript, abrir
  ao iniciar, executar programa, arquivo embutido ou criptografia), nome sem pasta (sem barra, contrabarra, ".." nem < >). Fica no
  banco, como os modelos de laudo (app.modelos_documento) e o PDF da caixa; nunca em pasta do app nem no Git. O corpo e o PDF cru,
  lido em pedacos (o Content-Length e conferido antes de ler).
- Anexo de outra viagem, desligado ou inexistente = 404 (a viagem da URL tem de ser a do anexo).
"""

import io
import re
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, Response, status
from psycopg import errors
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator
from pypdf import PdfReader
from pypdf.errors import PyPdfError

from labflow_api import laudos
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.nome_exportacao import disposicao
from labflow_api.permissoes import exigir

roteador = APIRouter(prefix="/navios/viagens/{viagem_id}/anexos", tags=["navios-anexos"])

LIMITE_PDF = 10 * 1024 * 1024
MAX_NOME = 120
LAUDOS_DAS_COLETAS = ("nfc-tanques",)  # linha = id da coleta
LAUDOS_DOS_TESTES = ("tab", "coliformes", "howard")  # linha = id do teste (que tem coleta_id)
MAX_CANDIDATOS = 100
_PROIBIDO_NO_NOME = re.compile(r"[\x00-\x1f\x7f<>/\\]")
# nomes de PDF que abrem script, programa ou arquivo embutido (conferidos depois de desfazer os escapes #xx dos nomes)
_PERIGOSOS = (b"/JavaScript", b"/JS", b"/Launch", b"/EmbeddedFile", b"/OpenAction", b"/AA", b"/RichMedia", b"/XFA", b"/SubmitForm", b"/ImportData")


# ------------------------------------------------------------------------------------------------ entradas
class Ligar(BaseModel):
    tipo: str
    ref_id: int

    @field_validator("tipo")
    @classmethod
    def _tipo(cls, v: str) -> str:
        if v not in ("desvio", "laudo"):
            raise ValueError("Tipo deve ser desvio ou laudo.")
        return v

    @field_validator("ref_id")
    @classmethod
    def _ref(cls, v: int) -> int:
        if v < 1 or v > 2**53:
            raise ValueError("Referência inválida.")
        return v


def nome_seguro(bruto: str) -> str:
    """Nome do arquivo sem pasta: recusa barra, contrabarra, '..', < >, controle, vazio ou maior que 120 letras."""
    nome = (bruto or "").strip()
    if not nome or len(nome) > MAX_NOME or _PROIBIDO_NO_NOME.search(nome) or ".." in nome or nome.startswith("."):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Nome do arquivo inválido: de 1 a {MAX_NOME} letras, sem pasta.")
    return nome


def _sem_escape(pdf: bytes) -> bytes:
    """/J#61vaScript vale /JavaScript no PDF: desfaz os escapes #xx antes de procurar."""
    return re.sub(rb"#([0-9A-Fa-f]{2})", lambda m: bytes([int(m.group(1), 16)]), pdf)


_CHAVES_PERIGOSAS = frozenset({"/JS", "/JavaScript", "/Launch", "/EmbeddedFile", "/EmbeddedFiles", "/OpenAction", "/AA", "/RichMedia", "/XFA"})
MAX_PAGINAS = 500
MAX_OBJETOS = 20000


def _tem_ativo(raiz: object) -> bool:
    """Percorre os objetos já descompactados (inclusive os de /ObjStm) a partir do /Root: catálogo, páginas, /Annots, /AA e ações.
    Acha chave ou ação de script/programa/arquivo embutido. Passou do limite de objetos = recusa (não fica lento)."""
    pilha, vistos = [raiz], set()
    while pilha:
        atual = pilha.pop()
        ref = getattr(atual, "idnum", None)
        if ref is not None:
            if ref in vistos:
                continue
            vistos.add(ref)
        if len(vistos) > MAX_OBJETOS:
            raise ValueError("PDF complexo demais")
        obj = atual.get_object() if hasattr(atual, "get_object") else atual
        if isinstance(obj, dict):
            if _CHAVES_PERIGOSAS & set(obj.keys()):
                return True
            if str(obj.get("/S")) in ("/JavaScript", "/Launch", "/SubmitForm", "/ImportData"):
                return True
            pilha.extend(v for k, v in obj.items() if k != "/Parent")
        elif isinstance(obj, (list, tuple)):
            pilha.extend(obj)
    return False


def conferir_pdf(dados: bytes) -> None:
    """422 se não é PDF de verdade (assinatura), se não abre, é criptografado ou traz script/programa/arquivo embutido."""
    if len(dados) < 5 or dados[:5] != b"%PDF-":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Só PDF: o arquivo não começa como um PDF.")
    plano = _sem_escape(dados)
    for marca in _PERIGOSOS:
        if re.search(re.escape(marca) + rb"(?![A-Za-z0-9])", plano):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "PDF com script, programa ou arquivo embutido não é aceito.")
    try:
        leitor = PdfReader(io.BytesIO(dados))
        if leitor.is_encrypted:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "PDF protegido por senha não é aceito.")
        if len(leitor.pages) < 1:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "PDF sem páginas.")
        if len(leitor.pages) > MAX_PAGINAS:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"PDF com mais de {MAX_PAGINAS} páginas não é aceito.")
        if _tem_ativo(leitor.trailer["/Root"]):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "PDF com script, programa ou arquivo embutido não é aceito.")
    except HTTPException:
        raise
    except (PyPdfError, ValueError, KeyError, TypeError, AttributeError, RecursionError):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Não foi possível ler o PDF.") from None


async def _corpo_limitado(pedido: Request) -> bytes:
    grande = HTTPException(status.HTTP_413_REQUEST_ENTITY_TOO_LARGE, "Arquivo grande demais (máximo 10 MB).")
    declarado = pedido.headers.get("content-length", "")
    if declarado.isdigit() and int(declarado) > LIMITE_PDF:
        raise grande  # recusa antes de ler o corpo
    pedacos: list[bytes] = []
    lidos = 0
    async for pedaco in pedido.stream():  # sem Content-Length confiável: para ao passar do limite
        lidos += len(pedaco)
        if lidos > LIMITE_PDF:
            raise grande
        pedacos.append(pedaco)
    return b"".join(pedacos)


# ------------------------------------------------------------------------------------------------ leitura
def _viagem_ou_404(con: psycopg.Connection, viagem_id: int) -> None:
    if con.execute("SELECT 1 FROM app.navio_viagens WHERE id = %s", (viagem_id,)).fetchone() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Viagem não encontrada.")


_COLETAS = """(SELECT id FROM public.coletas WHERE navio_viagem_id = %(v)s
               UNION SELECT coleta_id FROM app.navio_amostras WHERE viagem_id = %(v)s AND coleta_id IS NOT NULL)"""


def _dia(d: date | datetime | None) -> str | None:
    return d.strftime("%d/%m/%Y") if d else None


def _titulo_laudo(nome: str) -> str:
    item = laudos.LAUDOS.get(nome)
    return item.titulo if item else nome


def _desvio_item(r: dict, origem: str, anexo_id: int | None) -> dict:
    partes = [p for p in (r["analise"], f"tanque {r['tanque']}" if r["tanque"] else None, r["navio"], r["resultado"]) if p]
    return {
        "chave": f"desvio-{r['desvio_id']}", "origem": origem, "tipo": "desvio", "titulo": f"Desvio {r['desvio_id'] % 1000000}",
        "detalhe": " · ".join(partes), "data": _dia(r["data_abertura"]), "situacao": r["status"], "anexo_id": anexo_id, "baixavel": False,
        # só o desvio de tanque (id + 1.000.000) tem laudo em PDF; a rota confere a permissão no servidor
        "link": f"/paginas/desvios-historico/laudo/tanque/{r['desvio_id'] - 1000000}" if r["desvio_id"] >= 1000000 else None,
    }


def _laudo_item(r: dict, origem: str, anexo_id: int | None) -> dict:
    de, ate = r.get("de"), r.get("ate")
    periodo = _dia(de) if de == ate else f"{_dia(de)} a {_dia(ate)}" if de and ate else None
    return {
        "chave": f"laudo-{r['id']}", "origem": origem, "tipo": "laudo", "titulo": f"Laudo {_titulo_laudo(r['laudo'])} · folha {r['id']}",
        "detalhe": periodo or "", "data": _dia(r["criado_em"]), "situacao": "Finalizado" if r["impresso_em"] else "Aberto",
        "anexo_id": anexo_id, "baixavel": False, "link": f"/laudos/{r['laudo']}/{r['id']}/pdf",  # a rota confere a permissão
    }


_SQL_DESVIOS = """
SELECT b.desvio_id, b.analise, b.tanque, b.navio, b.resultado, b.status, b.data_abertura
FROM bi.desvios b WHERE b.desvio_id = ANY(%(ids)s)"""
_SQL_PAGINAS = """
SELECT p.id, p.laudo, p.criado_em, p.impresso_em, min(l.dia) AS de, max(l.dia) AS ate
FROM app.paginas_laudo p LEFT JOIN app.laudo_linhas l ON l.pagina_id = p.id
WHERE p.id = ANY(%(ids)s) GROUP BY p.id"""


def _desvios_automaticos(con: psycopg.Connection, viagem_id: int) -> list[int]:
    return [
        i + 1000000
        for (i,) in con.execute(
            f"""SELECT d.id FROM desvios_tanque d JOIN analises a ON a.id = d.analise_id
                WHERE a.coleta_id IN {_COLETAS} ORDER BY d.id""",  # noqa: S608
            {"v": viagem_id},
        ).fetchall()
    ]


def _paginas_automaticas(con: psycopg.Connection, viagem_id: int) -> list[int]:
    return [
        p
        for (p,) in con.execute(
            f"""SELECT DISTINCT l.pagina_id FROM app.laudo_linhas l
                WHERE (l.laudo = ANY(%(nc)s) AND l.ref IN (SELECT id::text FROM {_COLETAS} c))
                   OR (l.laudo = ANY(%(nt)s) AND l.ref IN (SELECT t.id::text FROM public.testes t WHERE t.coleta_id IN {_COLETAS}))
                ORDER BY 1""",  # noqa: S608
            {"v": viagem_id, "nc": list(LAUDOS_DAS_COLETAS), "nt": list(LAUDOS_DOS_TESTES)},
        ).fetchall()
    ]


def _montar(con: psycopg.Connection, viagem_id: int) -> list[dict]:
    manuais = (
        con.cursor(row_factory=dict_row)
        .execute(
            """SELECT a.id, a.tipo, a.desvio_id, a.pagina_id, a.nome_arquivo, octet_length(a.pdf) AS tamanho, a.criado_em, u.nome AS criado_por
               FROM app.navio_anexos a LEFT JOIN usuarios u ON u.id = a.criado_por
               WHERE a.viagem_id = %s AND a.desligado_em IS NULL ORDER BY a.id""",
            (viagem_id,),
        )
        .fetchall()
    )
    auto_desvios = _desvios_automaticos(con, viagem_id)
    auto_paginas = _paginas_automaticas(con, viagem_id)
    ids_desvio = sorted(set(auto_desvios) | {m["desvio_id"] for m in manuais if m["tipo"] == "desvio"})
    ids_pagina = sorted(set(auto_paginas) | {m["pagina_id"] for m in manuais if m["tipo"] == "laudo"})
    cur = con.cursor(row_factory=dict_row)
    desvios = {r["desvio_id"]: r for r in cur.execute(_SQL_DESVIOS, {"ids": ids_desvio}).fetchall()} if ids_desvio else {}
    paginas = {r["id"]: r for r in cur.execute(_SQL_PAGINAS, {"ids": ids_pagina}).fetchall()} if ids_pagina else {}
    itens: list[dict] = []
    manual_desvio = {m["desvio_id"]: m["id"] for m in manuais if m["tipo"] == "desvio"}
    manual_pagina = {m["pagina_id"]: m["id"] for m in manuais if m["tipo"] == "laudo"}
    for i in auto_desvios:
        if i in desvios:
            itens.append(_desvio_item(desvios[i], "automatico", None))
    for p in auto_paginas:
        if p in paginas:
            itens.append(_laudo_item(paginas[p], "automatico", None))
    for i, anexo in manual_desvio.items():
        if i not in auto_desvios and i in desvios:
            itens.append(_desvio_item(desvios[i], "manual", anexo))
    for p, anexo in manual_pagina.items():
        if p not in auto_paginas and p in paginas:
            itens.append(_laudo_item(paginas[p], "manual", anexo))
    for m in manuais:
        if m["tipo"] == "arquivo":
            itens.append({
                "chave": f"arquivo-{m['id']}", "origem": "enviado", "tipo": "arquivo", "titulo": m["nome_arquivo"],
                "detalhe": f"{max(1, round(m['tamanho'] / 1024))} KB" + (f" · enviado por {m['criado_por']}" if m["criado_por"] else ""),
                "data": _dia(m["criado_em"]), "situacao": "", "anexo_id": m["id"], "baixavel": True, "link": None,
            })
    return itens


@roteador.get("")
def listar(
    viagem_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    _viagem_ou_404(con, viagem_id)
    return {"itens": _montar(con, viagem_id), "limite_mb": LIMITE_PDF // (1024 * 1024)}


@roteador.get("/candidatos")
def candidatos(
    viagem_id: int,
    tipo: str = Query(pattern="^(desvio|laudo)$"),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[dict]:
    """Os mais recentes que ainda não estão na viagem, para ligar à mão."""
    _viagem_ou_404(con, viagem_id)
    ja = {i["chave"] for i in _montar(con, viagem_id)}
    cur = con.cursor(row_factory=dict_row)
    if tipo == "desvio":
        linhas = cur.execute(
            """SELECT b.desvio_id, b.analise, b.tanque, b.navio, b.resultado, b.status, b.data_abertura
               FROM bi.desvios b ORDER BY b.data_abertura DESC NULLS LAST, b.desvio_id DESC LIMIT %s""",
            (MAX_CANDIDATOS + 200,),
        ).fetchall()
        itens = [_desvio_item(r, "manual", None) | {"ref_id": r["desvio_id"]} for r in linhas]
    else:
        linhas = cur.execute(
            """SELECT p.id, p.laudo, p.criado_em, p.impresso_em, min(l.dia) AS de, max(l.dia) AS ate
               FROM app.paginas_laudo p LEFT JOIN app.laudo_linhas l ON l.pagina_id = p.id
               GROUP BY p.id ORDER BY p.id DESC LIMIT %s""",
            (MAX_CANDIDATOS + 200,),
        ).fetchall()
        itens = [_laudo_item(r, "manual", None) | {"ref_id": r["id"]} for r in linhas]
    return [i for i in itens if i["chave"] not in ja][:MAX_CANDIDATOS]


# ------------------------------------------------------------------------------------------------ escrita
@roteador.post("/ligar", status_code=status.HTTP_201_CREATED)
def ligar(
    viagem_id: int,
    corpo: Ligar,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Liga um desvio ou uma folha de laudo que já existe. O que já aparece sozinho ou já está ligado dá 409."""
    _viagem_ou_404(con, viagem_id)
    if corpo.tipo == "desvio":
        existe = con.execute("SELECT 1 FROM bi.desvios WHERE desvio_id = %s", (corpo.ref_id,)).fetchone()
        chave = f"desvio-{corpo.ref_id}"
    else:
        existe = con.execute("SELECT 1 FROM app.paginas_laudo WHERE id = %s", (corpo.ref_id,)).fetchone()
        chave = f"laudo-{corpo.ref_id}"
    if existe is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Desvio ou laudo não encontrado.")
    if chave in {i["chave"] for i in _montar(con, viagem_id)}:
        raise HTTPException(status.HTTP_409_CONFLICT, "Isso já está nos anexos desta viagem.")
    try:
        with con.transaction():
            novo = con.execute(
                "INSERT INTO app.navio_anexos (viagem_id, tipo, desvio_id, pagina_id, criado_por) VALUES (%s, %s, %s, %s, %s) RETURNING id",
                (viagem_id, corpo.tipo, corpo.ref_id if corpo.tipo == "desvio" else None,
                 corpo.ref_id if corpo.tipo == "laudo" else None, pessoa.usuario_id),
            ).fetchone()[0]
    except errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, "Isso já está nos anexos desta viagem.") from None
    return {"id": novo}


@roteador.post("/arquivo", status_code=status.HTTP_201_CREATED)
async def enviar(
    viagem_id: int,
    pedido: Request,
    nome: str = Query(max_length=400),
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """O PDF vai como corpo do pedido. O limite é conferido antes de ler; o tipo, pela assinatura."""
    _viagem_ou_404(con, viagem_id)
    nome = nome_seguro(nome)
    dados = await _corpo_limitado(pedido)
    conferir_pdf(dados)
    novo = con.execute(
        "INSERT INTO app.navio_anexos (viagem_id, tipo, nome_arquivo, pdf, criado_por) VALUES (%s, 'arquivo', %s, %s, %s) RETURNING id",
        (viagem_id, nome, dados, pessoa.usuario_id),
    ).fetchone()[0]
    return {"id": novo}


@roteador.get("/{anexo_id}/arquivo")
def baixar(
    viagem_id: int,
    anexo_id: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    linha = con.execute(
        "SELECT nome_arquivo, pdf FROM app.navio_anexos WHERE id = %s AND viagem_id = %s AND tipo = 'arquivo' AND desligado_em IS NULL",
        (anexo_id, viagem_id),
    ).fetchone()
    if linha is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Anexo não encontrado.")
    return Response(
        bytes(linha[1]), media_type="application/pdf",
        headers={
            "Content-Disposition": disposicao(f"anexo-{anexo_id}", re.sub(r"\.pdf$", "", linha[0], flags=re.IGNORECASE), "pdf", "attachment"),
            "X-Content-Type-Options": "nosniff", "Content-Security-Policy": "sandbox",
        },
    )


@roteador.delete("/{anexo_id}", status_code=status.HTTP_204_NO_CONTENT)
def desligar(
    viagem_id: int,
    anexo_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    """Tira da viagem. O desvio, o laudo e o PDF continuam existindo (a linha só ganha desligado_em)."""
    feito = con.execute(
        """UPDATE app.navio_anexos SET desligado_em = clock_timestamp(), desligado_por = %s
           WHERE id = %s AND viagem_id = %s AND desligado_em IS NULL RETURNING id""",
        (pessoa.usuario_id, anexo_id, viagem_id),
    ).fetchone()
    if feito is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Anexo não encontrado.")
    return Response(status_code=status.HTTP_204_NO_CONTENT)
