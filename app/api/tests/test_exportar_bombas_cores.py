"""Cores da planilha exportada das bombas (sem banco): amarelo na atenção, vermelho acima do limite, sem cor no normal. Dados fictícios."""

import io
from datetime import date
from decimal import Decimal

from openpyxl import load_workbook

from labflow_api import exportar_bombas
from labflow_api.rotas_fcoj_micro import classificar

DIA = date(2026, 11, 10)
D = Decimal


def _classificador(swab, parametro, dia, valor, sinal):
    return classificar(valor, D("50"), D("100"), sinal)  # atenção acima de 50, limite acima de 100 (fictícios)


def _planilha(linhas, classificador=_classificador):
    return load_workbook(io.BytesIO(exportar_bombas.gerar({DIA: linhas}, classificador))).worksheets[0]


def _cor(c):
    return c.fill.fgColor.rgb[-6:] if c.fill.fill_type == "solid" else None


def test_celulas_amarela_vermelha_e_sem_cor():
    ws = _planilha([
        (0, False, D("10"), None, D("60"), None, D("150"), None),
        (1, False, D("10"), "<", D("100"), None, None, None),
    ])
    assert [_cor(ws.cell(6, c)) for c in (4, 5, 6)] == ["FFFFFF", "FFEB9C", "FFC7CE"]  # normal: branco (sem cor), atenção, limite
    assert [_cor(ws.cell(7, c)) for c in (4, 5, 6)] == ["FFFFFF", "FFEB9C", "FFFFFF"]  # "<10" abaixo; 100 só chega na atenção; "-" sem cor


def test_sem_classificador_ou_sem_limite_nao_pinta():
    linhas = [(0, False, D("900"), None, D("900"), None, D("900"), None)]
    for ws in (_planilha(linhas, None), _planilha(linhas, lambda *a: classificar(a[3], None, None, a[4]))):
        assert {_cor(ws.cell(6, c)) for c in (4, 5, 6)} == {"FFFFFF"}


def test_sem_coluna_vazia_com_borda_depois_de_120h():
    ws = _planilha([(0, False, D("1"), None, D("1"), None, D("1"), None), (1, True, D("1"), None, D("1"), None, D("1"), None)])
    assert ws["F6"].border.right.style == "thin"  # a tabela termina em 120h
    assert ws["G6"].border.left.style is None and ws["G6"].border.right.style is None and ws["G6"].value is None
    assert ws["G7"].value == "SWAB" and ws["G7"].border.right.style is None  # a marca continua lá (a importação lê), sem contorno
