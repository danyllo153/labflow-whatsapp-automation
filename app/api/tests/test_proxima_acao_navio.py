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

