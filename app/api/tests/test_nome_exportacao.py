"""Nome dos arquivos exportados na Lite (prefixo da empresa, fictício). A Completa (sem LABFLOW_LITE) não muda."""

from urllib.parse import unquote

import pytest

from labflow_api import excel, nome_exportacao as ne


@pytest.fixture
def marca(tmp_path, monkeypatch):
    monkeypatch.setenv("LABFLOW_MARCA_DIR", str(tmp_path))
    monkeypatch.setenv("LABFLOW_LITE", "1")
    return tmp_path


def test_sem_arquivo_fica_como_sempre(marca):
    assert ne.disposicao("labflow-leituras-2026-01-02", "leituras", "xlsx") == 'attachment; filename="labflow-leituras-2026-01-02.xlsx"'
    assert ne.disposicao("laudo-caixa-7", "laudo caixa 7", "pdf", "inline") == 'inline; filename="laudo-caixa-7.pdf"'


def test_com_arquivo_vira_prefixo_e_assunto(marca):
    (marca / ne.ARQUIVO).write_text("Empresa X\n", encoding="utf-8")
    d = ne.disposicao("labflow-tanques-terra-2026-01-02", "tanques-terra", "xlsx")
    assert d.startswith('attachment; filename="Empresa X - Tanques terra.xlsx"')
    assert ne.disposicao("x", "laudo caixa 7", "pdf", "inline").startswith('inline; filename="Empresa X - Laudo caixa 7.pdf"')


def test_acentos_vao_em_filename_estrela_e_o_cabecalho_cabe_em_latin1(marca):
    (marca / ne.ARQUIVO).write_bytes("﻿Ação Ñandú\r\nsegunda".encode("utf-8"))
    d = ne.disposicao("x", "leituras", "xlsx")
    d.encode("latin-1")
    assert 'filename="Acao Nandu - Leituras.xlsx"' in d
    assert unquote(d.split("filename*=UTF-8''")[1]) == "Ação Ñandú - Leituras.xlsx"


@pytest.mark.parametrize("texto", ["", "   ", "a/b", "a\\b", "a:b", "a*b", "a?b", 'a"b', "a<b", "a>b", "a|b", "..", "a..b", "x" * 61, "CON", "nome.", "a‮b", "a​b", "a b", "ab"])
def test_nome_invalido_nao_vale(marca, texto):
    (marca / ne.ARQUIVO).write_text(texto, encoding="utf-8")
    assert ne.prefixo_exportacao() is None
    assert ne.disposicao("labflow-a", "a", "xlsx") == 'attachment; filename="labflow-a.xlsx"'


def test_arquivo_que_nao_e_utf8_nao_vale(marca):
    (marca / ne.ARQUIVO).write_bytes(b"\xff\xfe\xfa")
    assert ne.prefixo_exportacao() is None


def test_completa_nao_muda_mesmo_com_o_arquivo(marca, monkeypatch):
    (marca / ne.ARQUIVO).write_text("Empresa X", encoding="utf-8")
    monkeypatch.delenv("LABFLOW_LITE")
    assert ne.prefixo_exportacao() is None
    monkeypatch.setenv("LABFLOW_LITE", "0")
    assert ne.prefixo_exportacao() is None
    assert excel.resposta_xlsx(b"x", "coletas").headers["content-disposition"].startswith('attachment; filename="labflow-coletas-')


def test_resposta_xlsx_usa_o_prefixo(marca):
    (marca / ne.ARQUIVO).write_text("Empresa X", encoding="utf-8")
    assert excel.resposta_xlsx(b"x", "tanques-terra").headers["content-disposition"].startswith('attachment; filename="Empresa X - Tanques terra.xlsx"')


def test_nome_da_janela_so_na_lite_e_com_validacao(marca, monkeypatch):
    assert ne.nome_da_janela() is None
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab\n", encoding="utf-8")
    assert ne.nome_da_janela() == "Empresa X Lab"
    (marca / ne.ARQUIVO_JANELA).write_text("a/b", encoding="utf-8")
    assert ne.nome_da_janela() is None
    (marca / ne.ARQUIVO_JANELA).write_text("a" + "\u202e" + "b", encoding="utf-8")
    assert ne.nome_da_janela() is None
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab" + " " * 5000, encoding="utf-8")  # acima de 4 KB
    assert ne.nome_da_janela() is None
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab", encoding="utf-8")
    monkeypatch.setenv("LABFLOW_LITE", "0")  # Completa: não muda
    assert ne.nome_da_janela() is None


def test_rota_marca_expoe_o_nome_da_janela(marca):
    from labflow_api.marca import ver_marca
    from fastapi import Response

    assert ver_marca(Response()).nome_janela is None
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab", encoding="utf-8")
    assert ver_marca(Response()).nome_janela == "Empresa X Lab"


def test_nome_vem_do_atalho_ou_do_produto_da_montagem(marca, monkeypatch):
    (marca / ne.ARQUIVO_ATALHO).write_text("Empresa X", encoding="utf-8")
    assert ne.nome_da_janela() == "Empresa X"
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab", encoding="utf-8")
    assert ne.nome_da_janela() == "Empresa X Lab"  # a janela vale mais que o atalho
    (marca / ne.ARQUIVO_ATALHO).unlink()
    (marca / ne.ARQUIVO_JANELA).unlink()
    assert ne.nome_da_janela() is None
    monkeypatch.setenv("LABFLOW_NOME_PRODUTO", "Produto Y")
    assert ne.nome_da_janela() == "Produto Y"
    assert ne.disposicao("labflow-a", "a", "xlsx").startswith('attachment; filename="Produto Y - A.xlsx"')  # sem nome-exportacao: vale o nome
    monkeypatch.setenv("LABFLOW_NOME_PRODUTO", "LabFlow")
    assert ne.nome_da_janela() is None
    monkeypatch.setenv("LABFLOW_NOME_PRODUTO", "Produto Y")
    monkeypatch.setenv("LABFLOW_LITE", "0")  # Completa: nada muda
    assert ne.nome_da_janela() is None and ne.com_marca("Fale com quem cuida do LabFlow.") == "Fale com quem cuida do LabFlow."


def test_com_marca_troca_o_nome_nos_textos(marca):
    assert ne.com_marca("Feche e abra o LabFlow") == "Feche e abra o LabFlow"
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab", encoding="utf-8")
    assert ne.com_marca("Feche e abra o LabFlow") == "Feche e abra o Empresa X Lab"


def test_excel_e_pdf_saem_sem_o_nome_da_biblioteca_com_marca(marca):
    from io import BytesIO

    from openpyxl import load_workbook
    from pypdf import PdfReader
    from reportlab.pdfgen import canvas

    saida = BytesIO()
    c = canvas.Canvas(saida)
    c.drawString(50, 750, "x")
    c.save()
    pdf = saida.getvalue()
    assert ne.metadados_pdf(pdf) == pdf  # sem marca: igual
    xlsx = excel.planilha("Aba", [("a", "A")], [{"a": 1}], [])
    assert load_workbook(BytesIO(xlsx)).properties.creator == "openpyxl"
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa X Lab", encoding="utf-8")
    meta = PdfReader(BytesIO(ne.metadados_pdf(pdf))).metadata
    assert meta.producer == "Empresa X Lab" and meta.creator == "Empresa X Lab"
    assert load_workbook(BytesIO(excel.planilha("Aba", [("a", "A")], [{"a": 1}], []))).properties.creator == "Empresa X Lab"
    folha = load_workbook(BytesIO(excel.livro_de_abas("T", [], [("LabFlow", 1)]))) if False else None  # (aba "Filtros" usa com_marca)


def test_index_da_lite_leva_o_nome_no_titulo(marca, tmp_path, monkeypatch):
    from labflow_api import telas

    (tmp_path / "index.html").write_text('<head>\n<title>LabFlow</title>\n<meta name="description" content="LabFlow: laboratório de microbiologia" />\n</head>', encoding="utf-8")
    assert b"<title>LabFlow</title>" in telas._indice_da_lite(tmp_path / "index.html").body
    (marca / ne.ARQUIVO_JANELA).write_text("Empresa & Lab", encoding="utf-8")
    corpo = telas._indice_da_lite(tmp_path / "index.html").body.decode()
    assert "<title>Empresa &amp; Lab</title>" in corpo and "LabFlow" not in corpo and "microbiologia" not in corpo
