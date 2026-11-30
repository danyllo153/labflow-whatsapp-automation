"""Leitura da planilha do arquivo de contra-amostras do embarque (a que o laboratório usa em papel e Excel).

Só o formato é conhecido aqui; nomes de navio, viagens e datas vêm do arquivo que o Admin envia, uma vez, e vão direto para o
banco (nunca para o Git). A aba é "EMBARQUE": dois blocos lado a lado, cada um com as colunas Caixa, Embarque (navio e
viagem), Amostras (Sim e Não) e Data de Descarte, e uma legenda (ex.: "01 até 20" ao lado do nome do navio) com a faixa de
caixas de cada navio.
"""

import io
import re
from datetime import date, datetime, timedelta
from typing import Any

FAIXA = re.compile(r"^\s*(\d{1,4})\s*(?:at\S{0,2}|a|-|–)\s*(\d{1,4})\s*$", re.IGNORECASE)
EMBARQUE = re.compile(r"^(.*?)[\s.]*(\d{1,4})\s*$")
FORMATOS_DE_DATA = ("%d/%m/%Y", "%d.%m.%Y", "%d-%m-%Y", "%Y-%m-%d", "%d/%m/%y", "%d.%m.%y")


LIMITE_LINHAS = 15_000  # por aba (o arquivo do laboratório tem menos de 200)
MENSAGEM_GRANDE = "A planilha é grande demais para o arquivo de embarque: confira se é a planilha certa."


class PlanilhaInvalida(ValueError):
    """O arquivo não é uma planilha do arquivo de embarque."""


def ler_grade(conteudo: bytes) -> list[list[Any]]:
    """As células da aba EMBARQUE (ou da primeira aba) como lista de linhas: texto, número ou data."""
    if conteudo[:4] == b"PK\x03\x04":  # .xlsx
        from openpyxl import load_workbook

        from labflow_api import importar_resultados as imp

        try:
            imp.conferir_arquivo(conteudo)  # tamanho, macros, vínculos e bomba de zip, antes de abrir
        except imp.ArquivoRecusado as erro:
            raise PlanilhaInvalida(str(erro)) from None

        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True)
        nome = next((n for n in livro.sheetnames if n.strip().lower() == "embarque"), livro.sheetnames[0])
        grade = []
        for n, linha in enumerate(livro[nome].iter_rows(values_only=True)):
            if n >= LIMITE_LINHAS:
                raise PlanilhaInvalida(MENSAGEM_GRANDE)
            grade.append([_limpar(c.date() if isinstance(c, datetime) else c) for c in linha])
        return grade
    if conteudo[:8] == b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1":  # .xls (formato antigo do Excel)
        import xlrd

        livro = xlrd.open_workbook(file_contents=conteudo)
        nome = next((n for n in livro.sheet_names() if n.strip().lower() == "embarque"), livro.sheet_names()[0])
        aba = livro.sheet_by_name(nome)
        if aba.nrows > LIMITE_LINHAS or aba.ncols > 200:
            raise PlanilhaInvalida(MENSAGEM_GRANDE)
        grade = []
        for i in range(aba.nrows):
            linha = []
            for j in range(aba.ncols):
                celula = aba.cell(i, j)
                if celula.ctype == xlrd.XL_CELL_DATE:
                    linha.append(xlrd.xldate_as_datetime(celula.value, livro.datemode).date())
                else:
                    linha.append(_limpar(celula.value))
            grade.append(linha)
        return grade
    raise PlanilhaInvalida("O arquivo não é uma planilha do Excel (.xls ou .xlsx).")


def _limpar(valor: Any) -> Any:
    if isinstance(valor, str):
        return valor.strip()
    if isinstance(valor, float) and valor.is_integer():
        return int(valor)
    return "" if valor is None else valor


def _data(valor: Any) -> date | None:
    if isinstance(valor, date):
        return valor
    if isinstance(valor, int) and 30000 < valor < 80000:  # número de série do Excel
        return (datetime(1899, 12, 30) + timedelta(days=valor)).date()
    if isinstance(valor, str):
        for formato in FORMATOS_DE_DATA:
            try:
                return datetime.strptime(valor, formato).date()
            except ValueError:
                continue
    return None


def _marcado(valor: Any) -> bool:
    return str(valor).strip().lower() in {"x", "sim", "s", "1", "ok"}


def interpretar(grade: list[list[Any]]) -> dict[str, Any]:
    """{"familias": [{nome, de, ate}], "caixas": [{caixa, navio, viagem, descarte}], "sem_amostra": n, "linhas": n}."""
    familias = []
    cabecalhos = []  # (linha, coluna da "Caixa")
    for i, linha in enumerate(grade):
        for j, celula in enumerate(linha):
            if isinstance(celula, str):
                faixa = FAIXA.match(celula)
                if faixa:
                    nome = next((c for c in linha[j + 1 : j + 3] if isinstance(c, str) and c), "")
                    if nome and not FAIXA.match(nome):
                        de, ate = int(faixa.group(1)), int(faixa.group(2))
                        if 0 < de <= ate:
                            familias.append({"nome": nome, "de": de, "ate": ate})
                if celula.lower() == "caixa" and j + 1 < len(linha) and str(linha[j + 1]).lower() == "embarque":
                    cabecalhos.append((i, j))
    if not cabecalhos:
        raise PlanilhaInvalida('Não achei as colunas "Caixa" e "Embarque": é a planilha do arquivo de embarque?')
    primeira = min(i for i, _ in cabecalhos) + 2  # abaixo do cabeçalho de duas linhas
    caixas = []
    sem_amostra = 0
    linhas = 0
    for linha in grade[primeira:]:
        for _, col in cabecalhos:
            if col + 5 > len(linha):
                continue
            numero = linha[col]
            if not isinstance(numero, int) or numero <= 0:
                continue
            linhas += 1
            texto = str(linha[col + 1]).strip()
            achado = EMBARQUE.match(texto) if texto else None
            if not achado or not achado.group(1).strip() or not _marcado(linha[col + 2]):
                sem_amostra += 1
                continue
            dia = _data(linha[col + 4])
            caixas.append({"caixa": numero, "navio": achado.group(1).strip(), "viagem": achado.group(2),
                           "descarte": dia.isoformat() if dia else None})
    if not familias:
        raise PlanilhaInvalida("Não achei a legenda das faixas (ex.: 01 até 20 ao lado do nome do navio).")
    return {"familias": familias, "caixas": caixas, "sem_amostra": sem_amostra, "linhas": linhas}
