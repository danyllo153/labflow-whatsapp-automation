"""Exportar os Tanquinhos de FCOJ no MESMO padrão da planilha mensal das bombas do laboratório (tarefa C34, pedido de 02/12).

Uma aba por mês (a mais nova primeiro), título "BOMBAS - <MÊS>", cabeçalho em duas linhas (Lote | Data Coleta | C.T 48h | B.L 72h e
120h), uma linha por bomba ("BOMBA 0" a "BOMBA 5", em negrito), SWAB na coluna depois dos resultados, bordas finas, células
centralizadas, "<10" escrito com o sinal e "-" onde não houve leitura. Cada coleta (dia) é um bloco; blocos do mesmo mês ficam na mesma
aba, com uma linha em branco entre eles. O arquivo sai pronto para o "Importar planilha" ler de volta sem duplicar nem perder nada.
O padrão é gerado aqui (nenhum arquivo do laboratório faz parte do repositório).
"""

from collections.abc import Callable
from datetime import date
from decimal import Decimal
from io import BytesIO

from openpyxl import Workbook
from openpyxl.styles import Alignment, Border, Font, PatternFill, Side

from labflow_api.excel import _autor, proteger_textos

MESES = ("JANEIRO", "FEVEREIRO", "MARÇO", "ABRIL", "MAIO", "JUNHO", "JULHO", "AGOSTO", "SETEMBRO", "OUTUBRO", "NOVEMBRO", "DEZEMBRO")
_FINA = Side(style="thin")
_BORDA = Border(left=_FINA, right=_FINA, top=_FINA, bottom=_FINA)
_BRANCO = PatternFill("solid", fgColor="FFFFFF")
_TITULO = PatternFill("solid", fgColor="548235")  # o verde do título da planilha do laboratório
_AMARELO = PatternFill("solid", fgColor="FFEB9C")  # atenção (alerta): chegou na faixa de atenção
_VERMELHO = PatternFill("solid", fgColor="FFC7CE")  # passou do limite (ação)
_COR = {"alerta": _AMARELO, "acao": _VERMELHO}  # "ok", "sem_limite" e "pendente" ficam sem cor
_CENTRO = Alignment(horizontal="center", vertical="center")
_CENTRO_QUEBRA = Alignment(horizontal="center", vertical="center", wrap_text=True)
LARGURAS = {"A": 8.43, "B": 17.57, "C": 10.71, "D": 17.43, "E": 13, "F": 13, "G": 13}

# (bomba, swab, ct48, ct48_sinal, bl72, bl72_sinal, bl120, bl120_sinal)
Linha = tuple[int, bool, Decimal | None, str | None, Decimal | None, str | None, Decimal | None, str | None]


def _valor(n: Decimal | None, sinal: str | None):
    """Número (inteiro quando é inteiro), "<N" / ">N" com o sinal, ou "-" onde não houve leitura."""
    if n is None:
        return "-"
    base = int(n) if n == n.to_integral_value() else float(n)
    return base if sinal in (None, "=") else f"{sinal}{str(base).replace('.', ',')}"


def _celula(ws, linha: int, coluna: int, valor=None, negrito=False, alinhamento=_CENTRO, preenchimento=None, formato=None):
    c = ws.cell(linha, coluna, valor)
    c.font = Font(name="Calibri", size=11, bold=negrito, color="FFFFFF" if preenchimento is _TITULO else None)
    c.alignment = alinhamento
    c.border = _BORDA
    if preenchimento is not None:
        c.fill = preenchimento
    if formato:
        c.number_format = formato
    return c


# (swab, parametro "ct"/"bl", dia, valor, sinal) -> "ok" | "alerta" | "acao" | "sem_limite"...; None = sem cores
Classificador = Callable[[bool, str, date, Decimal | None, str | None], str]


def _bloco(ws, mes: str, dia: date, linhas: list[Linha], topo: int, classificar: Classificador | None = None) -> int:
    """Escreve um bloco a partir da linha `topo` e devolve a próxima linha livre (já com a linha em branco de separação)."""
    ws.merge_cells(start_row=topo, start_column=2, end_row=topo + 1, end_column=6)
    for r in (topo, topo + 1):
        for c in range(2, 7):
            _celula(ws, r, c, preenchimento=_TITULO)
    ws.cell(topo, 2).value = f"BOMBAS - {mes}"
    ws.cell(topo, 2).font = Font(name="Calibri", size=11, bold=True, color="FFFFFF")
    h1, h2 = topo + 2, topo + 3
    for coluna, texto in ((2, "Lote"), (3, "Data\nColeta"), (4, "C.T (UFC/mL)\n48h "), (5, "B.L (UFC/mL)")):
        for r in (h1, h2):
            _celula(ws, r, coluna, negrito=True, alinhamento=_CENTRO_QUEBRA)
        ws.cell(h1, coluna).value = texto
    _celula(ws, h1, 6, negrito=True)
    _celula(ws, h2, 5, "72h", negrito=True)
    _celula(ws, h2, 6, "120h", negrito=True)
    for coluna in (2, 3, 4):
        ws.merge_cells(start_row=h1, start_column=coluna, end_row=h2, end_column=coluna)
    ws.merge_cells(start_row=h1, start_column=5, end_row=h1, end_column=6)
    ws.row_dimensions[h1].height = 30
    r = topo + 4
    for bomba, swab, ct, s_ct, b72, s_72, b120, s_120 in sorted(linhas, key=lambda x: x[0]):
        _celula(ws, r, 2, f"BOMBA {bomba}", negrito=True)
        _celula(ws, r, 3, dia, formato="dd/mm/yy")
        for coluna, (n, s, parametro) in enumerate(((ct, s_ct, "ct"), (b72, s_72, "bl"), (b120, s_120, "bl")), start=4):
            situacao = classificar(swab, parametro, dia, n, s) if classificar and n is not None else "ok"
            _celula(ws, r, coluna, _valor(n, s), preenchimento=_COR.get(situacao, _BRANCO))
        if swab:  # a marca SWAB fica fora da tabela: sem borda, para não aparecer uma coluna vazia com contorno
            ws.cell(r, 7, "SWAB").alignment = _CENTRO
        r += 1
    return r + 1


def gerar(coletas: dict[date, list[Linha]], classificar: Classificador | None = None) -> bytes:
    """`coletas`: dia -> bombas desse dia. Uma aba por mês, a mais nova primeiro; com mais de um ano, a aba leva o ano no nome."""
    livro = Workbook()
    livro.remove(livro.active)
    por_mes: dict[tuple[int, int], dict[date, list[Linha]]] = {}
    for dia, linhas in coletas.items():
        por_mes.setdefault((dia.year, dia.month), {})[dia] = linhas
    varios_anos = len({a for a, _ in por_mes}) > 1
    for ano, mes in sorted(por_mes, reverse=True):
        nome = MESES[mes - 1]
        ws = livro.create_sheet(f"{nome} {ano}" if varios_anos else nome)
        ws.sheet_view.showGridLines = False
        for letra, largura in LARGURAS.items():
            ws.column_dimensions[letra].width = largura
        topo = 2
        for dia in sorted(por_mes[(ano, mes)]):
            topo = _bloco(ws, nome, dia, por_mes[(ano, mes)][dia], topo, classificar)
    if not livro.sheetnames:
        livro.create_sheet("BOMBAS")
    _autor(livro)
    proteger_textos(livro)
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
