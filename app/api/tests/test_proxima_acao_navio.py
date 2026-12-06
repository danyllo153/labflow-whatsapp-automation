"""S10: próxima ação do cartão do navio (função pura) e o campo novo na rota de viagens. Só NAVIO EXEMPLO."""

import pytest

from labflow_api.proxima_acao_navio import proxima_acao


@pytest.mark.parametrize(
    ("situacao", "revisao", "amostras", "coletadas", "analisadas", "esperado"),
    [
        ("em andamento", False, 0, 0, 0, "Falta subir a revisão do navio"),
        ("em andamento", True, 0, 0, 0, "A revisão não tem amostras: confira os tanques"),
        ("em andamento", True, 10, 7, 2, "faltam 3 coletas"),
        ("em andamento", True, 10, 9, 9, "falta 1 coleta"),
        ("em andamento", True, 10, 10, 4, "faltam 6 análises"),
        ("em andamento", True, 10, 10, 9, "falta 1 análise"),
        ("em andamento", True, 10, 10, 10, "Concluída"),
        ("encerrada", True, 10, 3, 1, "Viagem encerrada"),
    ],
)
def test_funcao_pura(situacao, revisao, amostras, coletadas, analisadas, esperado):
    assert proxima_acao(situacao, revisao, amostras, coletadas, analisadas) == esperado



def _em_dia(pendentes):
    return proxima_acao("em andamento", True, 10, 10, 10, pendentes)


@pytest.mark.parametrize(
    ("pendentes", "esperado"),
    [
        ([], "Concluída"),
        ([("TAB", 2)], "Falta TAB da composta #2"),
        ([("HOWARD", 1)], "Falta Howard da composta #1"),
        ([("COLIFORMES", 3)], "Falta Coliformes da composta #3"),
        # o mais urgente primeiro: TAB, depois Coliformes, depois Howard; empate pelo número da composta
        ([("HOWARD", 1), ("COLIFORMES", 3), ("TAB", 9), ("TAB", 7)], "Falta TAB da composta #7 (+3)"),
        ([("HOWARD", 1), ("COLIFORMES", 3)], "Falta Coliformes da composta #3 (+1)"),
        ([("TAB", 4), ("TAB", 4)], "Falta TAB da composta #4"),  # repetido não conta duas vezes
    ],
)
def test_detalhe_por_composta_com_tudo_em_dia(pendentes, esperado):
    texto = _em_dia(pendentes)
    assert texto == esperado and len(texto) <= 60


def test_composta_so_aparece_depois_de_coletas_e_analises_e_so_em_andamento():
    p = [("TAB", 2)]
    assert proxima_acao("em andamento", True, 10, 7, 2, p) == "faltam 3 coletas"
    assert proxima_acao("em andamento", True, 10, 10, 4, p) == "faltam 6 análises"
    assert proxima_acao("em andamento", False, 0, 0, 0, p) == "Falta subir a revisão do navio"
    assert proxima_acao("encerrada", True, 10, 10, 10, p) == "Viagem encerrada"
