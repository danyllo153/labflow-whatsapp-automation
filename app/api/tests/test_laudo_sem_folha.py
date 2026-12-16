"""Distribuir lotes sem folha (15/12): lotes anteriores ao corte de data do laudo do Recebimento ficam de fora até alguém pedir.
Dados fictícios."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"
FCOJ = "/analises/recebimento-fcoj"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _registrar(cliente, load, hoje, lotes="1-3"):
    r = cliente.post(f"{FCOJ}/registrar", json={"load": load, "item": "99902", "fabrica": "TMG", "lotes": lotes, "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text


def _envelhecer(conexao, load, dias, hoje):
    conexao.execute(
        "UPDATE recebimento_lotes SET data_recebimento = %s WHERE load_id = (SELECT id FROM loads WHERE numero = %s)", (hoje - timedelta(days=dias), load)
    )


def test_conta_e_distribui_os_lotes_anteriores_ao_corte(cliente, logado, conexao, hoje):
    logado()
    _registrar(cliente, "98801", hoje)
    cliente.get("/laudos/recebimento-fcoj")  # o corte passa a ser hoje
    base = cliente.get("/laudos/recebimento-fcoj/sem-folha").json()["quantidade"]  # o que o banco de teste já tinha de antigo
    _registrar(cliente, "98802", hoje, "1-4")
    _envelhecer(conexao, "98802", 30, hoje)
    antes = cliente.get("/laudos/recebimento-fcoj").json()["paginas"]
    assert cliente.get("/laudos/recebimento-fcoj/sem-folha").json() == {"quantidade": base + 4}  # o corte automático não os pegou

    r = cliente.post("/laudos/recebimento-fcoj/distribuir-sem-folha")
    assert r.status_code == 200 and r.json() == {"distribuidos": base + 4}
    assert cliente.get("/laudos/recebimento-fcoj/sem-folha").json() == {"quantidade": 0}
    depois = cliente.get("/laudos/recebimento-fcoj").json()["paginas"]
    assert sum(p["linhas"] for p in depois) == sum(p["linhas"] for p in antes) + base + 4
    assert cliente.post("/laudos/recebimento-fcoj/distribuir-sem-folha").json() == {"distribuidos": 0}  # de novo: nada


def test_nao_toca_folha_finalizada_e_nao_mistura_datas(cliente, logado, conexao, hoje):
    logado()
    _registrar(cliente, "98803", hoje)
    pagina = cliente.get("/laudos/recebimento-fcoj").json()["paginas"][0]
    assert cliente.post(f"/laudos/recebimento-fcoj/{pagina['id']}/finalizar").status_code == 200
    _registrar(cliente, "98804", hoje, "1-2")
    _envelhecer(conexao, "98804", 20, hoje)
    cliente.post("/laudos/recebimento-fcoj/distribuir-sem-folha")
    paginas = cliente.get("/laudos/recebimento-fcoj").json()["paginas"]
    final = next(p for p in paginas if p["id"] == pagina["id"])
    assert final["impresso"] and final["linhas"] == pagina["linhas"]  # a finalizada ficou como estava
    nova = [p for p in paginas if not p["impresso"]]
    assert nova and all(p["de"] == p["ate"] for p in nova)  # uma data por folha


def test_so_quem_finaliza_laudo_e_laudo_inexistente(cliente, logado):
    logado("Consultor")
    assert cliente.get("/laudos/recebimento-fcoj/sem-folha").status_code == 403
    assert cliente.post("/laudos/recebimento-fcoj/distribuir-sem-folha").status_code == 403
    logado()
    assert cliente.get("/laudos/esterilizacao/sem-folha").status_code == 404


def test_nfc_tambem(cliente, logado, conexao, hoje):
    logado()
    def reg(load, data):
        r = cliente.post("/analises/recebimento-nfc/registrar", json={"load": load, "fabrica": "UCH", "data": str(data), "previa": False,
                                                                     "lotes": [{"lote": 1, "amostra": "fresh", "diluicao": 3}, {"lote": 1, "amostra": "past", "diluicao": 1}]})
        assert r.status_code == 200, r.text
    reg("98811", hoje)
    cliente.get("/laudos/recebimento-nfc")
    reg("98812", hoje)
    conexao.execute("UPDATE recebimento_nfc SET data_recebimento = %s WHERE load_id = (SELECT id FROM loads WHERE numero = '98812')", (hoje - timedelta(days=25),))
    assert cliente.get("/laudos/recebimento-nfc/sem-folha").json()["quantidade"] == 2
    assert cliente.post("/laudos/recebimento-nfc/distribuir-sem-folha").json() == {"distribuidos": 2}
    assert cliente.get("/laudos/recebimento-nfc/sem-folha").json()["quantidade"] == 0
