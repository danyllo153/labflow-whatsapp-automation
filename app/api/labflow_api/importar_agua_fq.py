"""Importar a físico-química (pH e CRL) da água de consumo semanal por planilha (P25, migration 128).

A planilha do laboratório tem uma aba "Coleta Semanal" com blocos que se repetem, um por unidade e dia:

    UNIDADE TMG - 23/09/2026            <- título do bloco (unidade e data da coleta)
    Pt. | Ponto de Amostragem | pH | CRL (mg/L)     <- cabeçalho (pode faltar em alguns blocos)
    1   | <nome do ponto>     | 7,4 | 1               <- uma linha por ponto

Este módulo só LÊ o arquivo e devolve blocos e erros; casar os pontos com o cadastro do app e gravar é com rotas_importar_agua_fq.py.
Mesma segurança das outras importações (importar_resultados.conferir_arquivo: só .xlsx de verdade, sem macro, sem vínculo externo, com
limite de tamanho) e o app lê o VALOR guardado de cada célula (data_only): nunca executa nem recalcula fórmula.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date
from decimal import ROUND_HALF_UP, Decimal, InvalidOperation
from typing import Any

from openpyxl import load_workbook

from labflow_api.importar_resultados import ArquivoRecusado, _texto, conferir_arquivo, normalizar

ABA = "COLETA SEMANAL"
MAX_COLUNAS = 8  # a planilha usa A a D; o resto é ignorado (um xlsx forjado com dimensão enorme não estoura a memória)
LIMITE_LINHAS_LIDAS = 20_000
LIMITE_BLOCOS = 3000
UNIDADES = {"TMG": "TMG", "SANTOS": "Santos"}
TITULO = re.compile(r"^UNIDADE (\S+?)\s*-?\s*(\d{1,2})[/.\-](\d{1,2})[/.\-](\d{4})$")
DOIS_DECIMAIS = Decimal("0.01")


@dataclass
class LinhaFq:
    numero: int  # linha na planilha
    pt: int | None  # o "Pt." da planilha
    nome: str  # "Ponto de Amostragem", como veio
    ph: Decimal | None
    cloro: Decimal | None
    arredondada: bool = False  # pH ou CRL com mais de 2 casas: gravado com 2
    avisos: list[str] = field(default_factory=list)  # ex.: "valor '<0,1' entra como 0,1"


@dataclass
class BlocoFq:
    unidade: str  # "TMG" ou "Santos"
    dia: date
    linha: int  # linha do título
    linhas: list[LinhaFq] = field(default_factory=list)


@dataclass
class LidoFq:
    blocos: list[BlocoFq] = field(default_factory=list)
    erros: list[tuple[int, str]] = field(default_factory=list)  # (linha, motivo)
    lidas: int = 0  # linhas de ponto vistas (com ou sem erro)
    blocos_com_erro: int = 0  # títulos recusados (unidade ou data inválida): as linhas deles não entram


def _decimal(valor: Any, nome: str, maximo: int) -> tuple[Decimal | None, bool]:
    """(valor com 2 casas ou None, foi arredondado). Vazio -> (None, False); inválido -> ValueError com o motivo."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None, False
    if isinstance(valor, bool):
        raise ValueError(f"{nome} inválido")
    try:
        if isinstance(valor, (int, float)):
            n = Decimal(str(valor))
        else:
            n = Decimal(str(valor).strip().replace(",", ".").lstrip("<>").strip())
    except InvalidOperation:
        raise ValueError(f"{nome} inválido") from None
    if not n.is_finite() or n < 0 or n > maximo:
        raise ValueError(f"{nome} fora de 0 a {maximo}")
    arredondado = n.quantize(DOIS_DECIMAIS, rounding=ROUND_HALF_UP)
    return arredondado, arredondado != n


def _numero_do_ponto(valor: Any) -> int | None:
    if isinstance(valor, bool):
        return None
    if isinstance(valor, (int, float)) and float(valor).is_integer():
        return int(valor)
    if isinstance(valor, str) and re.fullmatch(r"\d{1,3}", valor.strip()):
        return int(valor.strip())
    return None


def ler(conteudo: bytes, hoje: date) -> LidoFq:
    """Lê a aba "Coleta Semanal". Recusa o arquivo (ArquivoRecusado) se não for um .xlsx seguro ou não tiver a aba."""
    conferir_arquivo(conteudo)
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha. Use a planilha de monitoramento da água de consumo (.xlsx).") from None
    try:
        nome = next((n for n in livro.sheetnames if normalizar(n) == ABA), None)
        if nome is None:
            raise ArquivoRecusado('Não achei a aba "Coleta Semanal". Importe a planilha de monitoramento da água de consumo.')
        grade = [(i, linha) for i, linha in enumerate(livro[nome].iter_rows(max_col=MAX_COLUNAS, values_only=True), start=1)]
    finally:
        livro.close()
    if len(grade) > LIMITE_LINHAS_LIDAS:
        raise ArquivoRecusado("A aba tem linhas demais. Divida a planilha em partes menores.")

    lido = LidoFq()
    bloco: BlocoFq | None = None
    pular = False  # título recusado: as linhas dele não entram
    for numero, linha in grade:
        a, b, c, d = (list(linha) + [None] * 4)[:4]
        texto_a = _texto(a)
        if not texto_a and not _texto(b) and c is None and d is None:
            continue
        norma = normalizar(texto_a)
        if norma.startswith("UNIDADE"):
            bloco, pular = None, False
            m = TITULO.match(norma)
            if not m:
                lido.erros.append((numero, "Título do bloco não reconhecido (esperado: UNIDADE TMG - dd/mm/aaaa)"))
                lido.blocos_com_erro += 1
                pular = True
                continue
            unidade = UNIDADES.get(m.group(1))
            if unidade is None:
                lido.erros.append((numero, "Unidade do bloco não reconhecida (só TMG e Santos)"))
                lido.blocos_com_erro += 1
                pular = True
                continue
            try:
                dia = date(int(m.group(4)), int(m.group(3)), int(m.group(2)))
            except ValueError:
                lido.erros.append((numero, "Data do bloco inválida"))
                lido.blocos_com_erro += 1
                pular = True
                continue
            if dia < date(2000, 1, 1) or dia > hoje:
                lido.erros.append((numero, "Data do bloco no futuro ou antes de 2000"))
                lido.blocos_com_erro += 1
                pular = True
                continue
            if len(lido.blocos) >= LIMITE_BLOCOS:
                raise ArquivoRecusado("A planilha tem blocos demais. Divida em partes menores.")
            bloco = BlocoFq(unidade=unidade, dia=dia, linha=numero)
            lido.blocos.append(bloco)
            continue
        if re.fullmatch(r"PT\.?", norma):
            continue  # cabeçalho "Pt. | Ponto de Amostragem | pH | CRL"
        pt = _numero_do_ponto(a)
        if pt is None:
            if bloco is not None or pular:
                lido.erros.append((numero, "Linha não reconhecida (esperado: número do ponto, nome, pH e CRL)"))
            continue  # texto solto antes do primeiro bloco (título da planilha)
        lido.lidas += 1
        if pular:
            continue
        if bloco is None:
            lido.erros.append((numero, "Ponto fora de um bloco UNIDADE ... - data"))
            continue
        nome_ponto = _texto(b)
        if not nome_ponto or len(nome_ponto) > 50:
            lido.erros.append((numero, "Nome do ponto vazio ou com mais de 50 caracteres"))
            continue
        try:
            ph, a1 = _decimal(c, "pH", 14)
            cloro, a2 = _decimal(d, "CRL", 100)
        except ValueError as e:
            lido.erros.append((numero, str(e)))
            continue
        avisos = [f"{nome} '{_texto(v)}' entra como {_texto(v).lstrip('<>').strip()}" for nome, v in (("pH", c), ("CRL", d)) if isinstance(v, str) and v.strip()[:1] in "<>" and v.strip()]
        if ph is None and cloro is None:
            lido.erros.append((numero, "Ponto sem pH e sem CRL"))
            continue
        if any(l.pt == pt for l in bloco.linhas):
            lido.erros.append((numero, "Ponto repetido no mesmo bloco"))
            continue
        bloco.linhas.append(LinhaFq(numero=numero, pt=pt, nome=nome_ponto, ph=ph, cloro=cloro, arredondada=a1 or a2, avisos=avisos))
    return lido


def chave_do_ponto(unidade: str, pt: int | None, nome: str) -> str:
    """Identifica um ponto da planilha que não casou: serve para a pessoa escolher o do app uma vez só."""
    return f"{unidade}|{pt if pt is not None else ''}|{normalizar(nome)}"[:120]
