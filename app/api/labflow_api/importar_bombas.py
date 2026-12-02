"""Importar o histórico das bombas (Tanquinhos de FCOJ) da planilha mensal do laboratório (migration 127, tarefa C34).

O formato que o laboratório usa: uma aba por mês, com um ou mais blocos. Cada bloco tem o título "BOMBAS - <mês>", o cabeçalho
("Lote | Data Coleta | C.T 48h | B.L 72h e 120h", em duas linhas) e uma linha por bomba ("BOMBA 0" a "BOMBA 5"; "TANQUE BOMBA 3"
também vale). Uma coluna depois dos resultados pode ter a marca SWAB. O app procura os blocos pelo CONTEÚDO (não pelo nome da
aba nem por posição fixa), então abas com o nome estragado ou blocos repetidos na mesma aba funcionam.

Valores: número, "<N" (menor que N), ">N", ou "-" / vazio (não lido: fica em branco). O valor entra igual ao da planilha, sem
diluição. Mesma segurança do "Importar resultados" (conferir_arquivo: só .xlsx de verdade, sem macro, sem vínculo externo, com
limite de tamanho); o app lê o valor guardado de cada célula (data_only) e nunca recalcula fórmula.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook

from labflow_api.importar_resultados import ArquivoRecusado, conferir_arquivo, normalizar

LIMITE_ABAS = 60
LIMITE_LINHAS_LIDAS = 20_000
MAX_COLUNAS = 20
MAX_VALOR = Decimal("9999999999")
ERROS_MOSTRADOS = 100
LIMITE_LINHAS = 15_000  # bombas aceitas de uma vez (abaixo dos 20 mil do fecho da Lixeira)

_BOMBA = re.compile(r"^(?:TANQUE\s+)?BOMBA\s*([0-5])$")
_VALOR = re.compile(r"^([<>]?)\s*(\d+(?:[.,]\d+)?)$")
_DATA_CURTA = re.compile(r"^(\d{1,2})[/.-](\d{1,2})[/.-](\d{2})$")
_NAO_LIDO = ("", "-", "–", "—")


@dataclass
class LinhaBomba:
    numero: int  # linha na aba
    aba: str
    data: date
    bomba: int
    swab: bool
    ct48: Decimal | None
    ct48_sinal: str | None
    bl72: Decimal | None
    bl72_sinal: str | None
    bl120: Decimal | None
    bl120_sinal: str | None
    chave: str = ""

    @property
    def resultado(self) -> str:
        itens = (("C.T 48h", self.ct48_sinal, self.ct48), ("B.L 72h", self.bl72_sinal, self.bl72), ("B.L 120h", self.bl120_sinal, self.bl120))
        partes = [f"{nome} {texto_do_valor(s, v)}" for nome, s, v in itens if v is not None]
        return " · ".join(partes) if partes else "só o Swab"


def texto_do_valor(sinal: str | None, valor: Decimal) -> str:
    n = str(int(valor)) if valor == valor.to_integral_value() else str(valor.normalize()).replace(".", ",")
    return n if sinal in (None, "=") else f"{sinal}{n}"


@dataclass
class LidoBombas:
    validas: list[LinhaBomba] = field(default_factory=list)
    erros: list[tuple[int, str, str]] = field(default_factory=list)  # (linha, motivo, aba)
    lidas: int = 0  # linhas de bomba encontradas
    sem_resultado: int = 0  # bomba sem nada lido ("-" ou vazio) e sem Swab: não entra, não é erro
    abas_lidas: int = 0  # abas com pelo menos uma bomba
    abas_puladas: list[str] = field(default_factory=list)


def _celula(valores: tuple, i: int) -> Any:
    return valores[i] if 0 <= i < len(valores) else None


def _data_curta(texto: str) -> date | None:
    m = _DATA_CURTA.match(texto)
    if not m:
        return None
    try:
        return date(int(m[3]) + 2000, int(m[2]), int(m[1]))
    except ValueError:
        return None


def _data_da_celula(valor: Any, hoje: date) -> date:
    """Data de verdade do Excel ou texto dd/mm/aa, dd/mm/aaaa, aaaa-mm-dd. Vazia, futura ou antes de 2000: ValueError com o motivo."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        raise ValueError("sem data da coleta")
    d: date | None = None
    if isinstance(valor, datetime):
        d = valor.date()
    elif isinstance(valor, date):
        d = valor
    elif isinstance(valor, str):
        t = valor.strip()
        d = _data_curta(t)
        if d is None:
            for formato in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d"):
                try:
                    d = datetime.strptime(t, formato).date()
                    break
                except ValueError:
                    continue
    if d is None:
        raise ValueError("data da coleta inválida")
    if d < date(2000, 1, 1):
        raise ValueError("data da coleta antes de 2000: confira o ano")
    if d > hoje:
        raise ValueError("data da coleta no futuro")
    return d


def _resultado(valor: Any) -> tuple[str | None, Decimal | None]:
    """(sinal, número). Vazio e "-" = não lido (None, None). Outra coisa que não é número: ValueError."""
    if valor is None:
        return None, None
    if isinstance(valor, bool):
        raise ValueError("resultado inválido")
    if isinstance(valor, (int, float, Decimal)):
        try:
            n = Decimal(str(valor))
        except InvalidOperation:
            raise ValueError("resultado inválido") from None
        sinal = "="
    else:
        t = re.sub(r"\s+", " ", str(valor)).strip()
        if t in _NAO_LIDO:
            return None, None
        m = _VALOR.match(t)
        if not m:
            raise ValueError("resultado inválido (use número, <N ou -)")
        sinal, n = m[1] or "=", Decimal(m[2].replace(",", "."))
    if not n.is_finite() or n < 0:
        raise ValueError("resultado negativo ou inválido")
    if n > MAX_VALOR:
        raise ValueError("resultado grande demais")
    return sinal, n.quantize(Decimal("0.01"), rounding=ROUND_HALF_UP)


def _colunas_do_cabecalho(linha1: tuple, linha2: tuple) -> dict[str, int] | None:
    """Acha as colunas Lote, Data, C.T 48h, B.L 72h e B.L 120h nas duas linhas do cabeçalho (a segunda tem 72h e 120h)."""
    achadas: dict[str, int] = {}
    for linha in (linha1, linha2):
        for i, c in enumerate(linha):
            t = normalizar(c).replace(" ", "")
            if t == "LOTE":
                achadas.setdefault("lote", i)
            elif t.startswith("DATA"):
                achadas.setdefault("data", i)
            elif t.startswith("C.T") or t.startswith("CT"):
                achadas.setdefault("ct", i)
            elif t == "72H":
                achadas["bl72"] = i
            elif t == "120H":
                achadas["bl120"] = i
    return achadas if {"lote", "data", "ct", "bl72", "bl120"} <= achadas.keys() else None


def _e_titulo(linha: tuple) -> bool:
    return any(isinstance(c, str) and re.match(r"^BOMBAS\s*-", normalizar(c)) for c in linha)


def _ler_aba(linhas: list[tuple], aba: str, hoje: date, lido: LidoBombas, vistos: set[str]) -> bool:
    """Lê os blocos de uma aba. Devolve True se achou alguma linha de bomba."""
    colunas: dict[str, int] | None = None
    achou = False
    i = 0
    while i < len(linhas):
        v = linhas[i]
        if _e_titulo(v):
            colunas = None  # um bloco novo: o cabeçalho vem logo abaixo
            i += 1
            continue
        if colunas is None:
            colunas = _colunas_do_cabecalho(v, linhas[i + 1]) if i + 1 < len(linhas) else None
            i += 2 if colunas else 1
            continue
        texto = normalizar(_celula(v, colunas["lote"]))
        i += 1
        numero = i  # a linha da planilha (começa em 1)
        m = _BOMBA.match(texto)
        if not m:
            if texto.startswith(("BOMBA", "TANQUE")):
                lido.lidas += 1
                lido.erros.append((numero, "bomba não reconhecida (use BOMBA 0 a BOMBA 5)", aba))
            continue
        achou = True
        lido.lidas += 1
        try:
            dia = _data_da_celula(_celula(v, colunas["data"]), hoje)
            ct = _resultado(_celula(v, colunas["ct"]))
            b72 = _resultado(_celula(v, colunas["bl72"]))
            b120 = _resultado(_celula(v, colunas["bl120"]))
        except ValueError as e:
            lido.erros.append((numero, str(e), aba))
            continue
        depois = max(colunas["bl120"], colunas["bl72"], colunas["ct"]) + 1
        swab = any(isinstance(c, str) and normalizar(c) == "SWAB" for c in v[depois:])
        if ct[1] is None and b72[1] is None and b120[1] is None and not swab:
            lido.sem_resultado += 1
            continue
        chave = f"bombas|{dia.isoformat()}|{m[1]}"
        if chave in vistos:
            lido.erros.append((numero, "bomba repetida no arquivo nesse dia", aba))
            continue
        vistos.add(chave)
        lido.validas.append(LinhaBomba(
            numero=numero, aba=aba, data=dia, bomba=int(m[1]), swab=swab,
            ct48=ct[1], ct48_sinal=ct[0], bl72=b72[1], bl72_sinal=b72[0], bl120=b120[1], bl120_sinal=b120[0], chave=chave,
        ))
    return achou


def ler_bombas(conteudo: bytes, hoje: date) -> LidoBombas:
    """Lê a planilha. Só lê (o banco é conferido depois, na prévia). Recusa o que não é uma planilha de bombas."""
    conferir_arquivo(conteudo)
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha das bombas. Salve como .xlsx comum.") from None
    lido = LidoBombas()
    try:
        if len(livro.sheetnames) > LIMITE_ABAS:
            raise ArquivoRecusado("A planilha tem abas demais para ser a das bombas.")
        total = 0
        vistos: set[str] = set()
        for nome in livro.sheetnames:
            aba = "".join(c for c in str(nome) if c.isprintable())[:40]
            linhas = [tuple(v[:MAX_COLUNAS]) for v in livro[nome].iter_rows(values_only=True, max_col=MAX_COLUNAS)]
            total += len(linhas)
            if total > LIMITE_LINHAS_LIDAS:
                raise ArquivoRecusado("A planilha tem linhas demais. Divida em partes menores.")
            if _ler_aba(linhas, aba, hoje, lido, vistos):
                lido.abas_lidas += 1
            elif any(any(c is not None for c in v) for v in linhas):
                lido.abas_puladas.append(aba)
    finally:
        livro.close()
    if lido.lidas == 0:
        raise ArquivoRecusado('Não achei bombas nessa planilha. Ela precisa ter blocos "BOMBAS - mês" com as linhas BOMBA 0 a BOMBA 5.')
    if len(lido.validas) > LIMITE_LINHAS:
        raise ArquivoRecusado("Bombas demais de uma vez. Divida a planilha em partes menores.")
    return lido
