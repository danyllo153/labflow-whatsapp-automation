"""Leitor da revisão do navio (N04): só a peça de ler, sem rota nem tela.

Aceita PDF, .docx ou texto colado e devolve navio, viagem, data, nº da revisão e os tanques.
O que não der para ler volta como aviso por linha (nunca descarta calado).
Nada é gravado em disco; o tipo do arquivo vem da assinatura, não da extensão.
"""
from __future__ import annotations

import bisect
import io
import math
import re
import zipfile
from dataclasses import dataclass, field
from datetime import date
from xml.etree import ElementTree as ET

LIMITE_ARQUIVO = 5 * 1024 * 1024
LIMITE_TEXTO = 100 * 1024
LIMITE_DESCOMPACTADO = 20 * 1024 * 1024
LIMITE_PAGINAS = 20
LIMITE_TANQUES = 200
ITEM_NFC = "129"


class RevisaoInvalida(ValueError):
    """Arquivo ou texto recusado (tamanho, tipo, estrutura)."""


@dataclass
class Tanque:
    tq_navio: str
    ton: int | None = None
    loads: list[str] = field(default_factory=list)
    item: str | None = None  # primeiro item (só o número)
    tt: str | None = None  # primeiro TT
    destino: str | None = None
    fase: int | None = None
    linha: str | None = None
    origem: str | None = None  # primeira origem
    itens: list[str] = field(default_factory=list)
    sufixos: list[str | None] = field(default_factory=list)  # sufixo de cada item ("SCL"), alinhado a itens
    tts: list[str] = field(default_factory=list)
    origens: list[str] = field(default_factory=list)
    nomes: list[str] = field(default_factory=list)  # compartimento com vários nomes ("2PF", "2PA")
    vazio: bool = False  # tanque "Empty": sem amostra
    posicao: dict | None = None  # só de PDF: pagina, x, y, largura, altura (pontos)

    @property
    def nfc(self) -> bool:
        return self.item == ITEM_NFC


@dataclass
class Revisao:
    navio: str | None = None
    viagem: str | None = None
    data: str | None = None  # AAAA-MM-DD
    numero: int | None = None
    tanques: list[Tanque] = field(default_factory=list)
    avisos: list[str] = field(default_factory=list)
    paginas: list[tuple[float, float]] = field(default_factory=list)  # largura, altura de cada página (só PDF)


# Um compartimento pode ter vários nomes ("OC / OP / OS:", "2PF / 2PA:") e vir "Empty" no lugar das toneladas.
# Repetições limitadas e sem opcionais encadeados: o custo segue linear (teste de 100 KB).
_NOME = r"(?:\d{1,2}[ \t]?)?[A-Za-z]{1,2}"
_TANQUE = re.compile(
    r"(?<![\w.])(" + _NOME + r"(?:[ \t]*/[ \t]*" + _NOME + r"){0,5})[ \t]?:?[ \t]+"
    r"(?:(\d[\d.,]*)[\s-]{0,3}ton\b|(Empty)\b)", re.I)
LETRAS_CONHECIDAS = "CPSFA"  # C/F/A = centrais; P/S = par; outra letra vira aviso
_LOAD = re.compile(r"Load\s*:\s*(\d[\d.]*(?:\s*/{1,2}\s*\d[\d.]*){0,5})", re.I)
_ITEM = re.compile(r"item\s*:\s*(\d+(?:[ \t]*[A-Za-z]{2,5}(?![\w:]))?(?:\s*/{1,2}\s*\d+(?:[ \t]*[A-Za-z]{2,5}(?![\w:]))?){0,3})", re.I)
_TT = re.compile(r"\bTT\s*:\s*(\d+(?:\s*(?:e|/|,)\s*\d+){0,3})", re.I)
_DESTINO = re.compile(r"Destino\s*:\s*([A-Za-z0-9][\w-]*)(?:\s+FASE\s*(\d+))?", re.I)
_ORIGEM = re.compile(r"Origem\s*:\s*([A-Za-z0-9][\w-]*(?:\s*/\s*[A-Za-z0-9][\w-]*){0,5})", re.I)
_LINHA = re.compile(r"(?<![\w.])L[ \t]?(\d{1,2})(?![\w.])")
_DATA = re.compile(r"DATA\s*:\s*(\d{1,2})[/.](\d{1,2})[/.](\d{4})", re.I)
_REVISAO = re.compile(r"REVIS\S{0,3}\s*:?\s*(\d+)", re.I)
_VIAGEM = re.compile(r"VIAGEM\s*:?\s*(\w+)", re.I)


def _ton(txt: str) -> int | None:
    t = txt.replace(".", "").replace(",", ".")
    try:
        v = float(t)
        if not math.isfinite(v) or v > 10_000_000:
            return None
        return int(round(v))
    except (ValueError, OverflowError):
        return None


def _cabecalho(texto: str, rev: Revisao) -> None:
    m = _DATA.search(texto)
    if m:
        try:
            rev.data = date(int(m.group(3)), int(m.group(2)), int(m.group(1))).isoformat()
        except ValueError:
            rev.avisos.append("Cabeçalho: data inválida.")
    else:
        rev.avisos.append("Cabeçalho: data não encontrada.")
    m = _REVISAO.search(texto)
    if m:
        rev.numero = int(m.group(1))
    else:
        rev.avisos.append("Cabeçalho: número da revisão não encontrado.")
    # nome do navio: primeira linha de texto antes de DATA/REVISÃO/tanques
    for linha in texto.splitlines():
        s = linha.strip()[:200]
        if not s:
            continue
        if _DATA.search(s) or _REVISAO.search(s) or _TANQUE.search(s):
            break
        if re.fullmatch(r"\d{1,3}", s):
            continue  # número solto no topo do papel
        mv = _VIAGEM.search(s)
        if mv:
            rev.viagem = mv.group(1)
            s = (s[: mv.start()] + s[mv.end():]).strip(" -:")
        else:
            partes = s.rsplit(None, 1)
            if len(partes) == 2 and partes[1].isdigit() and len(partes[1]) <= 5 and not partes[0][-1:].isdigit():
                s, rev.viagem = partes[0].strip(), partes[1]
        rev.navio = s or None
        break
    if not rev.navio:
        rev.avisos.append("Cabeçalho: navio não encontrado.")
    if not rev.viagem:
        rev.avisos.append("Cabeçalho: viagem não encontrada.")


def _distribuir(valores: list, n: int, rotulo: str, tanques: list[Tanque], campo: str, avisos: list[str]) -> None:
    """Reparte os valores de um grupo entre os tanques (ordem de leitura; 1 valor vale para todos)."""
    if not valores:
        return
    if len(valores) == n:
        for t, v in zip(tanques, valores):
            setattr(t, campo, v)
    elif len(valores) == 1:
        for t in tanques:
            setattr(t, campo, valores[0])
    else:
        nomes = ", ".join(t.tq_navio for t in tanques)
        avisos.append(f"Tanques {nomes}: {len(valores)} valores de {rotulo} para {n} tanques; não consegui ligar.")


def _nomes(codigo: str) -> list[str]:
    return ["".join(x.split()).upper() for x in codigo.split("/")]


def _grupo(eventos: list[tuple[str, re.Match]], rev: Revisao) -> None:
    tanques = []
    for k, m in eventos:
        if k != "T":
            continue
        nomes = _nomes(m.group(1))
        tanques.append(Tanque(tq_navio="/".join(nomes), nomes=nomes, ton=_ton(m.group(2))))
        for nome in nomes:
            if re.fullmatch(r"\d{1,2}[A-Z]", nome) and nome[-1] not in LETRAS_CONHECIDAS:
                rev.avisos.append(f"Tanque {nome}: letra desconhecida (tratado como central).")
    n = len(tanques)
    if not n:
        return
    cada = {k: [m for kk, m in eventos if kk == k] for k in ("LOAD", "ITEM", "TT", "DEST", "ORI", "LIN")}
    loads = [re.findall(r"\d[\d.]*", m.group(1)) for m in cada["LOAD"]]
    _distribuir(loads, n, "Load", tanques, "loads", rev.avisos)
    itens = [re.findall(r"(\d+)(?:[ \t]*([A-Za-z]+))?", m.group(1)) for m in cada["ITEM"]]
    _distribuir([[i for i, _ in x] for x in itens], n, "item", tanques, "itens", rev.avisos)
    _distribuir([[(sf or None) for _, sf in x] for x in itens], n, "item", tanques, "sufixos", [])
    _distribuir([re.findall(r"\d+", m.group(1)) for m in cada["TT"]], n, "TT", tanques, "tts", rev.avisos)
    _distribuir([[o.strip().upper() for o in m.group(1).split("/")] for m in cada["ORI"]], n, "origem", tanques, "origens", rev.avisos)
    _distribuir([f"L{int(m.group(1)):02d}" for m in cada["LIN"]], n, "linha", tanques, "linha", rev.avisos)
    for t in tanques:
        t.item = t.itens[0] if t.itens else None
        t.tt = t.tts[0] if t.tts else None
        t.origem = t.origens[0] if t.origens else None
    destinos = cada["DEST"]
    _distribuir([m.group(1).upper() for m in destinos], n, "destino", tanques, "destino", rev.avisos)
    _distribuir([int(m.group(2)) if m.group(2) else None for m in destinos], n, "fase", tanques, "fase", rev.avisos)
    for t in tanques:
        faltam = []
        if not t.loads:
            faltam.append("Load")
        if not t.item:
            faltam.append("item")
        if not t.tt:
            faltam.append("TT")
        if not t.destino:
            faltam.append("destino")
        if t.destino and t.fase is None:
            faltam.append("fase")
        if t.item and not t.nfc:
            if not t.linha:
                faltam.append("linha")
            if not t.origem:
                faltam.append("origem")
        if t.ton is None:
            faltam.append("toneladas")
        if faltam:
            rev.avisos.append(f"Tanque {t.tq_navio}: faltou {', '.join(faltam)}.")
    rev.tanques.extend(tanques)


def ler_texto(texto: str) -> Revisao:
    """Lê o texto da revisão (colado ou extraído de PDF/.docx)."""
    if not isinstance(texto, str):
        raise RevisaoInvalida("Texto inválido.")
    if len(texto.encode("utf-8", "ignore")) > LIMITE_TEXTO:
        raise RevisaoInvalida("Texto grande demais (máximo 100 KB).")
    texto = texto.replace("\x00", " ")
    rev = Revisao()
    _cabecalho(texto, rev)
    padroes = (("T", _TANQUE), ("LOAD", _LOAD), ("ITEM", _ITEM), ("TT", _TT),
               ("DEST", _DESTINO), ("ORI", _ORIGEM), ("LIN", _LINHA))
    eventos = sorted(((m.start(), k, m) for k, p in padroes for m in p.finditer(texto)), key=lambda e: e[0])
    grupo: list[tuple[str, re.Match]] = []
    viu_campo = False
    for _, k, m in eventos:
        if k == "T" and m.group(3):  # "Empty": tanque vazio, sem amostra e sem aviso
            _grupo(grupo, rev)
            grupo, viu_campo = [], False
            nomes = _nomes(m.group(1))
            rev.tanques.append(Tanque(tq_navio="/".join(nomes), nomes=nomes, vazio=True))
            continue
        if k == "T" and viu_campo:
            _grupo(grupo, rev)
            grupo, viu_campo = [], False
        grupo.append((k, m))
        if k not in ("T", "LIN"):
            viu_campo = True
    _grupo(grupo, rev)
    if len(rev.tanques) > LIMITE_TANQUES:
        raise RevisaoInvalida("Tanques demais na revisão.")
    if not rev.tanques:
        rev.avisos.append("Nenhum tanque encontrado no texto.")
    vistos: set[str] = set()
    for t in rev.tanques:
        if t.tq_navio in vistos:
            rev.avisos.append(f"Tanque {t.tq_navio} aparece mais de uma vez.")
        vistos.add(t.tq_navio)
    return rev


def _texto_pdf(dados: bytes) -> tuple[str, list[tuple[int, str, float, float, float]], list[tuple[float, float]]]:
    """Texto do PDF, trechos com posição (página, texto, x, y, tamanho) e tamanho de cada página."""
    from pypdf import PdfReader

    try:
        r = PdfReader(io.BytesIO(dados))
        if r.is_encrypted:
            raise RevisaoInvalida("PDF protegido por senha.")
        if len(r.pages) > LIMITE_PAGINAS:
            raise RevisaoInvalida("PDF com páginas demais.")
        trechos: list[tuple[int, str, float, float, float]] = []
        textos, dims = [], []
        for n, p in enumerate(r.pages):
            def visita(texto, cm, tm, fonte, tamanho, _n=n):
                if texto and texto.strip() and len(trechos) < 50_000:
                    x = tm[4] * cm[0] + tm[5] * cm[2] + cm[4]
                    y = tm[4] * cm[1] + tm[5] * cm[3] + cm[5]
                    trechos.append((_n, texto[:300], float(x), float(y), abs(float(tamanho or 0)) or 10.0))
            textos.append(p.extract_text(visitor_text=visita) or "")
            dims.append((float(p.mediabox.width), float(p.mediabox.height)))
        return "\n".join(textos), trechos, dims
    except RevisaoInvalida:
        raise
    except Exception:
        raise RevisaoInvalida("Não consegui abrir o PDF.") from None


_TOKEN_NOME = re.compile(r"(?<![A-Z0-9])(\d{0,2}[A-Z]{1,2})(?![A-Z0-9])")


def _posicionar(rev: Revisao, trechos: list[tuple[int, str, float, float, float]]) -> None:
    """Liga cada tanque ao trecho do PDF onde o código aparece (posição aproximada, em pontos).

    Monta um índice nome -> trechos uma única vez; cada tanque consulta o índice (custo linear).
    """
    indice: dict[str, list[int]] = {}
    normal = ["".join(t[1].split()).upper() for t in trechos]
    for j, n in enumerate(normal):
        for nome in set(_TOKEN_NOME.findall(n)):
            indice.setdefault(nome, []).append(j)
    pares: dict[str, list[int]] | None = None  # código partido em dois trechos ("1" e "C"): índice só se precisar
    cursor = 0
    for tq in rev.tanques:
        if not tq.nomes:
            continue
        achados = indice.get(tq.nomes[0])
        if not achados:
            if pares is None:
                pares = {}
                for j in range(len(normal) - 1):
                    if len(normal[j]) <= 3 and len(normal[j + 1]) <= 3:
                        for nome in set(_TOKEN_NOME.findall(normal[j] + normal[j + 1])):
                            pares.setdefault(nome, []).append(j)
            achados = pares.get(tq.nomes[0])
        if not achados:
            continue
        k = bisect.bisect_left(achados, cursor)
        j = achados[k] if k < len(achados) else achados[0]  # fora de ordem: usa a primeira ocorrência
        pg, texto, x, y, tam = trechos[j]
        tq.posicao = {"pagina": pg, "x": round(x, 1), "y": round(y, 1),
                      "largura": round(len(texto.strip()) * tam * 0.5, 1), "altura": round(tam, 1)}
        cursor = max(cursor, j)


_W = "{http://schemas.openxmlformats.org/wordprocessingml/2006/main}"


def _texto_docx(dados: bytes) -> str:
    try:
        z = zipfile.ZipFile(io.BytesIO(dados))
        infos = z.infolist()
        if sum(i.file_size for i in infos) > LIMITE_DESCOMPACTADO or len(infos) > 2000:
            raise RevisaoInvalida("Arquivo descompactado grande demais.")
        nomes = {i.filename.lower() for i in infos}
        if "word/document.xml" not in nomes:
            raise RevisaoInvalida("Não é um documento Word (.docx).")
        if any("vbaproject" in n for n in nomes):
            raise RevisaoInvalida("Documento com macro não é aceito.")
        with z.open("word/document.xml") as f:
            xml = f.read(LIMITE_DESCOMPACTADO + 1)  # no máximo o teto, sem confiar no tamanho declarado
        if len(xml) > LIMITE_DESCOMPACTADO:
            raise RevisaoInvalida("Arquivo descompactado grande demais.")
        if b"<!DOCTYPE" in xml.upper() or b"<!ENTITY" in xml.upper():
            raise RevisaoInvalida("Documento com declaração não aceita.")
        raiz = ET.fromstring(xml)
    except RevisaoInvalida:
        raise
    except Exception:
        raise RevisaoInvalida("Não consegui abrir o documento Word.") from None
    linhas = []
    for p in raiz.iter(_W + "p"):
        partes = []
        for e in p.iter():
            if e.tag == _W + "t" and e.text:
                partes.append(e.text)
            elif e.tag in (_W + "tab", _W + "br"):
                partes.append(" ")
        linhas.append("".join(partes))
    return "\n".join(linhas)


def ler_arquivo(dados: bytes) -> Revisao:
    """Lê PDF ou .docx pela assinatura dos primeiros bytes (a extensão não conta)."""
    if not isinstance(dados, (bytes, bytearray)) or not dados:
        raise RevisaoInvalida("Arquivo vazio.")
    if len(dados) > LIMITE_ARQUIVO:
        raise RevisaoInvalida("Arquivo grande demais (máximo 5 MB).")
    dados = bytes(dados)
    if dados[:5] == b"%PDF-":
        texto, trechos, dims = _texto_pdf(dados)
        rev = ler_texto(texto)
        rev.paginas = dims
        _posicionar(rev, trechos)
        return rev
    if dados[:4] == b"PK\x03\x04":
        return ler_texto(_texto_docx(dados))
    if dados[:4] == b"\xd0\xcf\x11\xe0":
        raise RevisaoInvalida("Word antigo (.doc): salve como .docx ou PDF.")
    raise RevisaoInvalida("Tipo de arquivo não aceito (só PDF ou .docx).")
