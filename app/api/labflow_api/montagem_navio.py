"""N05: montagem das amostras de um navio a partir da revisao lida (funcao pura).

Sem rota, sem tela, sem banco. Entrada e saida sao dataclasses simples.

ENTRADA (combinada com a N04, leitor da revisao):
  TanqueRevisao: tanque ("2P"), toneladas (int/float/Decimal/str), item (129 = NFC),
                 tt (numero do tanque terra que encheu, ou None), e os campos
                 informativos produto, load, destino, fase, linha, origem.
  A revisao e uma lista de TanqueRevisao NA ORDEM DA REVISAO.
  ColetaTT: tt, tipo ("previa" ou "definitivo"), id (opcional): coletas de tanque terra.

SAIDA:
  montar_amostras(tanques) -> list[AmostraNavio]
  ligar_tt(tanques, coletas) -> LigacaoTT (ligacoes, coletados, faltando)
  sugerir_compostas(tanques, tamanho=5) -> list[list[str]]
  comparar_revisoes(antes, depois) -> ComparacaoRevisao (entram, saem, mudam)

Regras: cada tanque do navio e uma coleta propria. Item 129 (NFC) -> Normal + Stress.
Nao-NFC -> toneladas / 200 arredondando para cima, maximo 5, POR TANQUE. O TT que
encheu o tanque NAO vira amostra. Sem codigo de amostra em sequencia: a amostra e
identificada por navio + viagem (fora deste modulo) + tanque + analise (+ numero).
"""

from dataclasses import dataclass, field
from decimal import Decimal, InvalidOperation
from math import ceil
from typing import Any, Optional

ITEM_NFC = "129"
TON_POR_AMOSTRA = Decimal(200)
MAX_AMOSTRAS = 5
TON_MAXIMA = Decimal(1_000_000)
TIPOS_TT = ("previa", "definitivo")


@dataclass(frozen=True)
class TanqueRevisao:
    tanque: str
    toneladas: Any = None
    item: Any = None
    tt: Any = None
    produto: str = ""
    load: Any = None
    destino: str = ""
    fase: str = ""
    linha: str = ""
    origem: str = ""


@dataclass(frozen=True)
class ColetaTT:
    tt: Any
    tipo: str  # "previa" ou "definitivo"
    id: Any = None


@dataclass(frozen=True)
class AmostraNavio:
    tanque: str
    analise: str  # "Normal" ou "Stress"
    numero: int = 1  # 1..n entre as amostras Normal do mesmo tanque (nao-NFC)
    total: int = 1  # quantas amostras o tanque tem nessa analise


@dataclass
class LigacaoTT:
    ligacoes: list = field(default_factory=list)  # [{"tt", "tanques": [...]}] so TT com coleta
    coletados: list = field(default_factory=list)  # [{"tt", "tipo", "id", "tanques": [...]}]
    faltando: list = field(default_factory=list)  # [{"tt", "tanques": [...]}]


@dataclass
class ComparacaoRevisao:
    entram: list = field(default_factory=list)  # tanques novos
    saem: list = field(default_factory=list)  # tanques removidos
    mudam: list = field(default_factory=list)  # [{"tanque", "campos": {campo: (antes, depois)}}]


def _chave(valor: Any) -> str:
    """Normaliza codigo/numero vindo como int ou texto ('36', ' 36 ', 36.0)."""
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        valor = int(valor)
    return str(valor).strip().upper()


def eh_nfc(item: Any) -> bool:
    return _chave(item) == ITEM_NFC


def _decimal(valor: Any) -> Optional[Decimal]:
    if valor is None or valor == "":
        return None
    try:
        d = Decimal(str(valor).strip().replace(",", "."))
    except (InvalidOperation, ValueError):
        return None
    if not d.is_finite() or abs(d) > TON_MAXIMA:
        return None
    return d


def quantidade_nao_nfc(toneladas: Any) -> int:
    """toneladas / 200, para cima, maximo 5. Sem toneladas validas (ou <= 0): 0."""
    ton = _decimal(toneladas)
    if ton is None or ton <= 0:
        return 0
    return min(MAX_AMOSTRAS, ceil(ton / TON_POR_AMOSTRA))


def montar_amostras(tanques: list) -> list:
    """Lista de amostras, tanque a tanque, na ordem da revisao."""
    amostras = []
    for t in tanques:
        cod = _chave(t.tanque)
        if not cod:
            continue
        if eh_nfc(t.item):
            amostras.append(AmostraNavio(cod, "Normal"))
            amostras.append(AmostraNavio(cod, "Stress"))
            continue
        n = quantidade_nao_nfc(t.toneladas)
        for i in range(1, n + 1):
            amostras.append(AmostraNavio(cod, "Normal", i, n))
    return amostras


def ligar_tt(tanques: list, coletas: list) -> LigacaoTT:
    """Liga as coletas de TT aos tanques do navio que cada TT encheu.

    Nao cria amostra: so informa quem encheu quem e o que ja foi coletado.
    """
    por_tt: dict = {}
    for t in tanques:
        tt = _chave(t.tt)
        if tt:
            por_tt.setdefault(tt, []).append(_chave(t.tanque))
    coletas_por_tt: dict = {}
    for c in coletas:
        coletas_por_tt.setdefault(_chave(c.tt), []).append(c)

    res = LigacaoTT()
    for tt, tqs in por_tt.items():
        cs = coletas_por_tt.get(tt, [])
        if not cs:
            res.faltando.append({"tt": tt, "tanques": tqs})
            continue
        res.ligacoes.append({"tt": tt, "tanques": tqs})
        for c in cs:
            res.coletados.append({"tt": tt, "tipo": c.tipo, "id": c.id, "tanques": tqs})
    return res


def sugerir_compostas(tanques: list, tamanho: int = 5) -> list:
    """Grupos de `tamanho` na ordem dos tanques (10 -> 1-5 e 6-10; 12 -> 5, 5, 2)."""
    codigos = [_chave(t.tanque) for t in tanques if _chave(t.tanque)]
    return [codigos[i : i + tamanho] for i in range(0, len(codigos), tamanho)]


_CAMPOS = ("produto", "toneladas", "load", "item", "tt", "destino", "fase", "linha", "origem")


def _norm_campo(campo: str, valor: Any) -> str:
    if campo == "toneladas":
        d = _decimal(valor)
        return "" if d is None else str(d.normalize())
    return _chave(valor)


def comparar_revisoes(antes: list, depois: list) -> ComparacaoRevisao:
    a = {_chave(t.tanque): t for t in antes if _chave(t.tanque)}
    d = {_chave(t.tanque): t for t in depois if _chave(t.tanque)}
    res = ComparacaoRevisao()
    res.entram = [k for k in d if k not in a]
    res.saem = [k for k in a if k not in d]
    for k, novo in d.items():
        velho = a.get(k)
        if velho is None:
            continue
        campos = {}
        for c in _CAMPOS:
            v0, v1 = getattr(velho, c), getattr(novo, c)
            if _norm_campo(c, v0) != _norm_campo(c, v1):
                campos[c] = (v0, v1)
        if campos:
            res.mudam.append({"tanque": k, "campos": campos})
    return res
