"""N05: montagem das amostras do navio (funcao pura, dados ficticios)."""

from labflow_api.montagem_navio import (
    ColetaTT,
    TanqueRevisao as T,
    comparar_revisoes,
    ligar_tt,
    montar_amostras,
    sugerir_compostas,
)


def _por_tanque(amostras):
    res = {}
    for a in amostras:
        res.setdefault(a.tanque, []).append(a)
    return res


def _tqs(n):
    return [T(f"T{i}", 100, 130) for i in range(1, n + 1)]


def test_nfc_129_normal_e_stress_por_tanque():
    am = montar_amostras([T("1C", 129, 129), T("2P", 500, "129")])
    assert [(a.tanque, a.analise) for a in am] == [
        ("1C", "Normal"), ("1C", "Stress"), ("2P", "Normal"), ("2P", "Stress")]


def test_nao_nfc_faixas_por_tanque():
    casos = {150: 1, 200: 1, 201: 2, 900: 5, 1000: 5, 2000: 5}
    for ton, esperado in casos.items():
        am = montar_amostras([T("3P", ton, 130)])
        assert len(am) == esperado, ton
        assert all(a.analise == "Normal" and a.total == esperado for a in am)
        assert [a.numero for a in am] == list(range(1, esperado + 1))


def test_dois_tanques_de_900_na_mesma_linha_sao_10():
    am = montar_amostras([T("3P", 900, 130, linha="L07"), T("3S", 900, 130, linha="L07")])
    assert len(am) == 10
    assert {k: len(v) for k, v in _por_tanque(am).items()} == {"3P": 5, "3S": 5}


def test_toneladas_invalidas_nao_geram_amostra():
    assert montar_amostras([T("4P", None, 130), T("4S", 0, 130), T("5P", "abc", 130)]) == []
    assert len(montar_amostras([T("5S", "450,5", 130)])) == 3


def test_tt_liga_dois_tanques_sem_criar_amostra_de_tt():
    tanques = [T("2P", 129, 129, tt=36), T("2S", 129, 129, tt="36")]
    am = montar_amostras(tanques)
    assert {a.tanque for a in am} == {"2P", "2S"}
    lig = ligar_tt(tanques, [ColetaTT(36, "definitivo", id=7)])
    assert lig.ligacoes == [{"tt": "36", "tanques": ["2P", "2S"]}]
    assert lig.coletados == [{"tt": "36", "tipo": "definitivo", "id": 7, "tanques": ["2P", "2S"]}]
    assert lig.faltando == []


def test_tt_sem_coleta_em_faltando_e_previa_definitivo_aparecem():
    tanques = [T("1P", 100, 130, tt=10), T("1S", 100, 130, tt=10), T("2P", 100, 130, tt=11)]
    lig = ligar_tt(tanques, [ColetaTT(10, "previa"), ColetaTT("10", "definitivo"), ColetaTT(99, "previa")])
    assert [(c["tt"], c["tipo"]) for c in lig.coletados] == [("10", "previa"), ("10", "definitivo")]
    assert lig.faltando == [{"tt": "11", "tanques": ["2P"]}]
    assert [x["tt"] for x in lig.ligacoes] == ["10"]


def test_compostas_em_grupos_de_5():
    assert [len(g) for g in sugerir_compostas(_tqs(10))] == [5, 5]
    assert [len(g) for g in sugerir_compostas(_tqs(12))] == [5, 5, 2]
    assert sugerir_compostas(_tqs(4)) == [["T1", "T2", "T3", "T4"]]
    assert sugerir_compostas([]) == []


def test_comparar_revisoes_entra_sai_muda():
    antes = [T("1P", 500, 130, tt=1), T("2P", 300, 130), T("3P", 100, 130)]
    depois = [T("1P", "500.0", 130, tt=1), T("2P", 450, 130), T("4P", 100, 130)]
    r = comparar_revisoes(antes, depois)
    assert r.entram == ["4P"]
    assert r.saem == ["3P"]
    assert r.mudam == [{"tanque": "2P", "campos": {"toneladas": (300, 450)}}]


def test_toneladas_nan_infinito_e_absurdas_viram_zero_sem_excecao():
    for ruim in ("NaN", "Infinity", "1e999999", "-Infinity", 2_000_000):
        assert montar_amostras([T("6P", ruim, 130)]) == [], ruim
