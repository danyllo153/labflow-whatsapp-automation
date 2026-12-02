"""Geometria dos laudos (auditoria dos PDFs, 29/11): modelo FICTÍCIO que reproduz as medidas, sem PDF real."""

import io

from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from labflow_api import laudo_asseptico, laudo_esterilizacao, laudos, rotas_agua_consumo, rotas_aguas, rotas_meios


def _modelo_com_linhas(ys: list[float], x0=41.0, x1=573.0) -> bytes:
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    for y in ys:
        c.line(x0, A4[1] - y, x1, A4[1] - y)
    c.save()
    return saida.getvalue()


def test_encaixa_nas_divisas_reais_quando_o_passo_muda_no_meio_da_folha():
    """Meios de cultura: passo 14,2 nas 19 primeiras linhas e 13,4 nas 14 últimas (modelo real); o app usa as divisas do modelo."""
    ys = [192.6 + 14.2 * i for i in range(20)]
    ys += [ys[-1] + 13.4 * i for i in range(1, 15)]
    assert len(ys) == 34
    tabela = laudos.encaixar(rotas_meios.TABELA, _modelo_com_linhas(ys))
    assert tabela.divisas is not None and len(tabela.divisas) == 34
    for n in (0, 11, 18, 19, 25, 32):
        cel = tabela.celula("x", n, 0)
        assert abs(cel.topo - ys[n]) < 0.6 and abs(cel.base - ys[n + 1]) < 0.6  # cada linha no lugar da linha do modelo
    assert abs(tabela.traco_das_vazias(10)[3] - ys[10]) < 0.6


def test_modelo_de_passo_uniforme_continua_como_antes():
    ys = [192.55 + 13.87 * i for i in range(34)]
    tabela = laudos.encaixar(rotas_meios.TABELA, _modelo_com_linhas(ys))
    assert tabela.divisas is None and abs(tabela.altura - 13.87) < 0.1


def test_texto_longo_nunca_vaza_da_celula_nem_passa_de_6_5_pt():
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    texto, tamanho = laudo_esterilizacao.caber_ou_cortar(c, "observação muito longa " * 12, 100.0, 9.0)
    assert tamanho >= laudo_esterilizacao.MINIMO_DA_LETRA and texto.endswith("…")
    assert c.stringWidth(texto, "Helvetica", tamanho) <= 100.0
    palavra = "X" * 60  # nome sem espaço
    texto, tamanho = laudo_esterilizacao.caber_ou_cortar(c, palavra, 50.0, 9.0)
    assert c.stringWidth(texto, "Helvetica", tamanho) <= 50.0 and texto.endswith("…")
    assert laudo_esterilizacao.caber_ou_cortar(c, "curto", 100.0, 9.0) == ("curto", 9.0)


def test_medidas_conferidas_com_os_modelos_reais():
    assert (laudo_asseptico.TOPO_DOS_DIAS, laudo_asseptico.BASE_DOS_DIAS) == (152.1, 675.9)
    assert laudo_asseptico.COLUNAS_X[0] == 32.7 and laudo_asseptico.COLUNAS_X[-1] == 557.6
    assert rotas_aguas.CAPACIDADE_AGUA == 21  # as linhas 22 e 23 caíam sobre a "Nota"
    assert rotas_agua_consumo.MAX_PONTOS[("TMG", "semanal")] == 8
    assert rotas_agua_consumo.SEMANAL[("micro", "TMG")]["colunas"][0] == 37.4  # a borda esquerda da tabela


def test_agua_do_processo_encerrada_leva_o_traco_nas_linhas_vazias(conexao):
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('agua-processo') RETURNING id").fetchone()[0]
    (x0, y0, x1, y1), = rotas_aguas._riscos_agua(conexao, pagina, None)
    e = rotas_aguas.ESCALA_AGUA
    assert abs(x0 - rotas_aguas.LINHAS_AGUA[21] * e) < 1e-6 and abs(x1 - rotas_aguas.LINHAS_AGUA[0] * e) < 1e-6  # bloco vazio inteiro
    assert y0 > y1  # de baixo para cima na folha


def test_tabelas_do_meios_e_da_contra_amostra_medidas_nos_modelos_atuais():
    """P29 e contra-amostra: a 1ª linha de dados é a que vem logo abaixo do cabeçalho do modelo (sem pular), com as divisas
    de coluna medidas nele (o texto fica centralizado em cada célula)."""
    from labflow_api import laudos_analises

    assert (rotas_meios.TABELA.topo, rotas_meios.TABELA.base, rotas_meios.TABELA.linhas) == (164.5, 644.5, 33)
    assert rotas_meios.TABELA.colunas == (35.9, 113.9, 184.7, 269.8, 361.9, 425.8, 567.6)
    assert (laudos_analises.CA_EMB.topo, laudos_analises.CA_EMB.base, laudos_analises.CA_EMB.linhas) == (197.0, 604.0, 28)
    assert laudos_analises.CA_EMB.colunas == (43.0, 113.4, 390.4, 475.8, 560.9)
    assert (laudos_analises.CA_REC.topo, laudos_analises.CA_REC.base, laudos_analises.CA_REC.linhas) == (176.5, 677.0, 35)
    assert laudos_analises.CA_REC.colunas == (37.2, 170.0, 302.9, 435.7, 568.6)
    celula = rotas_meios.TABELA.celula("x", 0, 0)  # a 1ª linha, sem pular
    assert celula.topo == 164.5 and celula.centro
