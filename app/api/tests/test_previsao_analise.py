"""Previsão de análise da viagem (aba do navio): função pura e rota GET. Só dados fictícios (NAVIO EXEMPLO, DESTINO A/B)."""

from pathlib import Path

import pytest

from labflow_api.previsao_analise import calcular_previsao

SENHA = "Senha-de-teste-1"
FIXTURE = Path(__file__).parent / "fixtures" / "revisao_navio_exemplo.txt"


def tq(codigo, item="2001", ton=200, grupo=None, tab=False, destino=True, vazio=False):
    return {"codigo": codigo, "item": item, "toneladas": ton, "vazio": vazio, "tem_destino": destino, "grupo": grupo, "tab_individual": tab}


def _valores(linhas):
    return {x["chave"]: x["valor"] for x in linhas}


# ---------------------------------------------------------------------------------------------- função pura
def test_sem_revisao():
    assert calcular_previsao(None) == {"tem_revisao": False}


def test_so_fcoj():
    r = calcular_previsao([tq("8C", ton=1000)])  # 1000 / 200 = 5 amostras
    assert r["n_fcoj"] == 5 and r["t_nfc"] == 0
    assert r["marcas"] == {"FCOJ": True, "NFC": False, "Coliforme": True, "Howard": False, "TAB": False}
    v = _valores(r["fcoj"])
    assert (v["osa"], v["pda"], v["pca"], v["agua"], v["upeb"], v["chr_es"]) == (25, 25, 5, 5, 1, 1)
    assert v["caldo_bat"] == 0 and v["meio_bat"] == 0  # sem TAB individual
    assert r["nfc"] == []
    tot = _valores(r["total"])
    assert (tot["osa"], tot["pda"], tot["pca"], tot["wort"], tot["wort_sp"], tot["yegca"]) == (25, 25, 5, 0, 0, 0)
    assert r["tanques_por_analise"] == {"Coliforme": ["8C"], "Howard": [], "TAB": []}


def test_so_nfc():
    r = calcular_previsao([tq("4P", item="129"), tq("4S", item="129")])
    assert r["n_fcoj"] == 0 and r["t_nfc"] == 2
    assert r["marcas"] == {"FCOJ": False, "NFC": True, "Coliforme": False, "Howard": False, "TAB": False}
    assert r["fcoj"] == []  # PCA fixo só com n > 0
    v = _valores(r["nfc"])
    assert (v["osa"], v["pda"], v["wort"], v["wort_sp"], v["yegca"]) == (400, 400, 400, 12, 6)
    tot = _valores(r["total"])
    assert (tot["osa"], tot["pda"], tot["pca"], tot["wort"], tot["wort_sp"], tot["yegca"], tot["agua"]) == (400, 400, 0, 400, 12, 6, 0)
    assert r["tanques_por_analise"]["Coliforme"] == []


def test_misto_soma_osa_e_pda_das_duas_familias():
    r = calcular_previsao([tq("8C", ton=400), tq("4P", item="129")])  # n = 2, t = 1
    tot = _valores(r["total"])
    assert tot["osa"] == 10 + 200 and tot["pda"] == 10 + 200 and tot["pca"] == 5
    assert tot["wort"] == 200 and tot["wort_sp"] == 6 and tot["yegca"] == 3
    assert tot["agua"] == 2 and tot["upeb"] == 1 and tot["chr_es"] == 1
    assert tot["caldo_bat"] == 0 and tot["meio_bat"] == 0


def test_eua_e_tab_individual():
    r = calcular_previsao(
        [
            tq("4P", grupo="EUA"),
            tq("4S", grupo="eua", tab=True),
            tq("5P", tab=True),
            tq("5S", destino=False),
            tq("6P", item="129", grupo="EUA", tab=True),  # NFC: nenhuma análise extra
        ]
    )
    assert r["tanques_por_analise"] == {"Coliforme": ["4P", "4S", "5P", "5S"], "Howard": ["4P", "4S"], "TAB": ["4S", "5P"]}
    assert r["marcas"] == {"FCOJ": True, "NFC": True, "Coliforme": True, "Howard": True, "TAB": True}


@pytest.mark.parametrize("n,upeb", [(1, 1), (4, 1), (5, 1), (6, 2), (10, 2), (11, 3)])
def test_n_nao_multiplo_de_cinco_arredonda_para_cima(n, upeb):
    # cada tanque de 200 ton dá 1 amostra
    r = calcular_previsao([tq(f"{i}C", ton=200) for i in range(n)])
    assert r["n_fcoj"] == n
    v = _valores(r["fcoj"])
    assert v["upeb"] == upeb and v["chr_es"] == upeb and v["agua"] == n


def test_tanque_vazio_nao_conta():
    r = calcular_previsao([tq("8C", vazio=True), tq("4P", item="129", vazio=True)])
    assert r["n_fcoj"] == 0 and r["t_nfc"] == 0 and r["fcoj"] == [] and r["nfc"] == []


# ---------------------------------------------------------------------------------------------- rota
@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def viagem(cliente, logado):
    logado()
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"}).status_code == 201
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True}).status_code == 201
    nid = cliente.post("/navios", json={"nome": "NAVIO EXEMPLO"}).json()["id"]
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": nid, "viagem": "999", "destino": "DESTINO A", "numero": 2, "data": "2027-01-05", "tanques": lido["tanques"]},
    )
    assert r.status_code == 201, r.text
    return r.json()["viagem_id"]


def test_rota_com_revisao(cliente, viagem, conexao):
    r = cliente.get(f"/navios/viagens/{viagem}/previsao-analise")
    assert r.status_code == 200, r.text
    corpo = r.json()
    assert corpo["tem_revisao"] is True and corpo["revisao"] == 2
    # 9C (900 ton) e 8C (2.000 ton) dão 5 amostras cada (máximo 5)
    assert corpo["n_fcoj"] == 10
    assert corpo["t_nfc"] >= 4  # 2P, 2S, 3P, 3S (e 1C), todos item 129
    assert corpo["tanques_por_analise"]["Coliforme"] == ["9C", "8C"]
    assert corpo["tanques_por_analise"]["Howard"] == ["9C"]
    assert corpo["tanques_por_analise"]["TAB"] == ["8C"]
    assert corpo["marcas"] == {"FCOJ": True, "NFC": True, "Coliforme": True, "Howard": True, "TAB": True}
    # só leitura: nada foi gravado
    assert conexao.execute("SELECT count(*) FROM app.navio_revisoes").fetchone()[0] == 1


def test_rota_sem_revisao(cliente, logado, conexao):
    logado()
    nid = conexao.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO SEM REVISAO') RETURNING id").fetchone()[0]
    vid = conexao.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '7') RETURNING id", (nid,)).fetchone()[0]
    assert cliente.get(f"/navios/viagens/{vid}/previsao-analise").json() == {"tem_revisao": False}


def test_rota_viagem_inexistente_404(cliente, logado):
    logado()
    assert cliente.get("/navios/viagens/999999/previsao-analise").status_code == 404


def test_rota_exige_login(cliente, viagem):
    cliente.cookies.clear()
    assert cliente.get(f"/navios/viagens/{viagem}/previsao-analise").status_code == 401


def test_bat_de_cinco_amostras_tab():
    r = calcular_previsao([tq("5P", ton=1000, tab=True), tq("5S", ton=200)])  # 5 amostras TAB + 1 sem TAB
    assert r["n_fcoj"] == 6 and r["b_tab"] == 5
    por = {x["chave"]: x for x in r["total"]}
    assert (por["caldo_bat"]["valor"], por["caldo_bat"]["detalhe"]) == (5, "450 ml")
    assert (por["meio_bat"]["valor"], por["meio_bat"]["detalhe"]) == (5, "125 ml")


def test_agua_de_diluicao_em_frascos_de_90_ml():
    """Água de diluição: 1 frasco de 90 ml por amostra FCOJ, no FCOJ e no total."""
    r = calcular_previsao([tq("1C", ton=600), tq("5P", item="129")])  # 3 amostras FCOJ
    for bloco in (r["fcoj"], r["total"]):
        agua = next(x for x in bloco if x["chave"] == "agua")
        assert (agua["unidade"], agua["valor"], agua["detalhe"]) == ("frascos", 3, "270 ml")
