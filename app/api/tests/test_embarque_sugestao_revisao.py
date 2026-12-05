"""Embarque FCOJ: TAB e Howard sugeridos pelos destinos da revisão atual (linha + fase). Só dados fictícios."""

import pytest

SENHA = "Senha-de-teste-1"
URL = "/analises/embarque/sugestao-analises"


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.teste", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "analista.teste", "senha": SENHA}).status_code == 200


def _destino(conexao, nome, grupo=None, tab=False):
    uid = conexao.execute("SELECT id FROM usuarios ORDER BY id LIMIT 1").fetchone()[0]
    return conexao.execute(
        "INSERT INTO app.navio_destinos (nome, cor, grupo, tab_individual, criado_por) VALUES (%s, '#2e9e5b', %s, %s, %s) RETURNING id",
        (nome, grupo, tab, uid),
    ).fetchone()[0]


def _tanque(conexao, vid, codigo, item, destino_id, fase, linha, toneladas=None):
    rev = conexao.execute("SELECT id FROM app.navio_revisoes WHERE viagem_id = %s AND atual", (vid,)).fetchone()[0]
    conexao.execute(
        "INSERT INTO app.navio_revisao_tanques (revisao_id, tq_navio, item, destino_id, fase, linha, toneladas) VALUES (%s, %s, %s, %s, %s, %s, %s)",
        (rev, codigo, item, destino_id, fase, linha, toneladas),
    )


@pytest.fixture
def viagem(conexao, com_revisao):
    vid = com_revisao("NAVIO TESTE A", "190")
    eu = _destino(conexao, "DESTINO EUROPA", tab=True)  # TAB individual
    eua = _destino(conexao, "DESTINO EUA", grupo="EUA")
    liso = _destino(conexao, "DESTINO LISO")
    _tanque(conexao, vid, "1C", "2548", eu, 2, "2")      # linha 2 fase 2: TAB
    _tanque(conexao, vid, "2C", "2549", eua, 2, "L2")    # linha 2 fase 2: Howard
    _tanque(conexao, vid, "3C", "2550", liso, 2, "2")    # sem regra
    _tanque(conexao, vid, "4C", "129", eu, 2, None)      # NFC: nada
    _tanque(conexao, vid, "5C", "2551", eua, 2, "3")     # outra linha
    _tanque(conexao, vid, "6C", "2552", eu, 3, "2")      # outra fase
    return vid


def test_sugere_tab_e_howard_dos_destinos_da_linha_e_fase(cliente, logado, viagem):
    r = cliente.get(URL, params={"navio": "NAVIO TESTE A 190", "linha": 2, "fase": 2}).json()
    assert r["encontrada"] and r["tab"] and r["howard"]
    assert r["tab_destinos"] == ["DESTINO EUROPA"] and r["howard_destinos"] == ["DESTINO EUA"]
    assert r["texto"] == "Sugerido pela revisão: TAB (DESTINO EUROPA), Howard (DESTINO EUA)."


def test_so_a_linha_e_a_fase_certas_e_nfc_nao_sugere(cliente, logado, viagem):
    r = cliente.get(URL, params={"navio": "NAVIO TESTE A 190", "linha": 3, "fase": 2}).json()
    assert (r["tab"], r["howard"], r["tab_destinos"], r["howard_destinos"]) == (False, True, [], ["DESTINO EUA"])
    r = cliente.get(URL, params={"navio": "NAVIO TESTE A 190", "linha": 2, "fase": 3}).json()
    assert (r["tab"], r["howard"]) == (True, False)
    assert r["texto"] == "Sugerido pela revisão: TAB (DESTINO EUROPA)."


def test_destino_sem_regra_encontra_mas_nao_sugere(cliente, logado, conexao, com_revisao):
    vid = com_revisao("NAVIO TESTE B", "7")
    _tanque(conexao, vid, "1C", "2548", _destino(conexao, "DESTINO LISO"), 1, "1")
    r = cliente.get(URL, params={"navio": "NAVIO TESTE B 007", "linha": 1, "fase": 1}).json()  # zeros à esquerda não contam
    assert r["encontrada"] is True and (r["tab"], r["howard"], r["texto"]) == (False, False, "")


def test_sem_viagem_sem_revisao_ou_sem_tanque_nao_sugere_nada(cliente, logado, viagem):
    for navio, linha, fase in (("NAVIO QUE NAO EXISTE 1", 2, 2), ("NAVIO", 2, 2), ("NAVIO TESTE A 190", 9, 9)):
        r = cliente.get(URL, params={"navio": navio, "linha": linha, "fase": fase}).json()
        assert r["encontrada"] is False and not r["tab"] and not r["howard"]


def test_exige_login(cliente):
    assert cliente.get(URL, params={"navio": "NAVIO TESTE A 190", "linha": 2, "fase": 2}).status_code == 401


def test_viagem_do_texto_devolve_navio_e_viagem_do_cadastro(cliente, logado, viagem, conexao):
    r = cliente.get("/analises/embarque/viagem-do-texto", params={"navio": "NAVIO TESTE A 190"}).json()
    assert r["viagem_id"] == viagem
    assert r["navio_id"] == conexao.execute("SELECT navio_id FROM app.navio_viagens WHERE id = %s", (viagem,)).fetchone()[0]
    assert cliente.get("/analises/embarque/viagem-do-texto", params={"navio": "NAVIO DESCONHECIDO 1"}).json() == {"navio_id": None, "viagem_id": None}


def test_conta_as_amostras_previstas_e_as_registradas_da_linha_e_fase(cliente, logado, conexao, com_revisao):
    """Revisão: 2 tanques FCOJ na linha 1 fase 1 (500 t = 3 amostras; 1200 t = 5, o máximo), NFC fora: 8 previstas."""
    vid = com_revisao("NAVIO TESTE C", "50")
    liso = _destino(conexao, "DESTINO LISO")
    _tanque(conexao, vid, "1C", "2548", liso, 1, "1", 500)
    _tanque(conexao, vid, "2C", "2549", liso, 1, "1", 1200)
    _tanque(conexao, vid, "3C", "129", liso, 1, None, 900)
    nav = "NAVIO TESTE C 50"
    r = cliente.get(URL, params={"navio": nav, "linha": 1, "fase": 1}).json()
    assert (r["encontrada"], r["esperadas"], r["registradas"]) == (True, 8, 0)
    hoje = conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]
    pedido = {"navio": nav, "linha": 1, "fase": 1, "load": "98771", "item": "99911", "amostras": "1-5", "data": str(hoje), "previa": False}
    assert cliente.post("/analises/embarque/registrar", json=pedido).status_code == 200
    r = cliente.get(URL, params={"navio": nav, "linha": 1, "fase": 1}).json()
    assert (r["esperadas"], r["registradas"]) == (8, 5)
    pedido2 = {**pedido, "load": "98772", "amostras": "6-8"}
    assert cliente.post("/analises/embarque/registrar", json=pedido2).status_code == 200
    assert cliente.get(URL, params={"navio": nav, "linha": 1, "fase": 1}).json()["registradas"] == 8
    # linha/fase fora da revisão: sem previsão (comportamento de hoje)
    fora = cliente.get(URL, params={"navio": nav, "linha": 2, "fase": 1}).json()
    assert (fora["encontrada"], fora["esperadas"]) == (False, None)
