"""T-editar-composta (152): corrigir os lotes de uma composta do recebimento na aba "Iniciar análise". Dados fictícios."""

import pytest

SENHA = "Senha-de-teste-1"
URL = "/analises/recebimento-fcoj"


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


@pytest.fixture
def compostas(cliente, logado, hoje):
    """Load fictício com 12 lotes e três compostas: A (1-3), B (4-6), C (7-9). Devolve os ids."""
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98710", "item": "99902", "fabrica": "UCH", "lotes": "1-12", "data": str(hoje), "previa": False, "compostas": ""})
    r = cliente.post(f"{URL}/compostas", json={"load": "98710", "item": "99902", "grupos": "(1-3)(4-6)(7-9)", "previa": False})
    assert r.status_code == 200, r.text
    lista = cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json()
    achadas = sorted((c for c in lista if "98710" in c["alvo"]), key=lambda c: c["composta_id"])
    assert [c["lotes"] for c in achadas] == ["1-3", "4-6", "7-9"] and all(c["editavel"] for c in achadas)
    return [c["composta_id"] for c in achadas]


def _lotes_no_banco(conexao, cid):
    return conexao.execute("SELECT lotes FROM vw_compostas WHERE id = %s", (cid,)).fetchone()[0]


def test_edita_sem_conflito_e_registra_quem_e_quando(cliente, conexao, compostas):
    a, _, _ = compostas
    r = cliente.post(f"{URL}/compostas/{a}/lotes", json={"lotes": "10-12", "motivo": "digitei errado"})
    assert r.status_code == 200, r.text
    assert (r.json()["gravado"], r.json()["antes"], r.json()["depois"], r.json()["conflitos"]) == (True, "1-3", "10-12", [])
    assert _lotes_no_banco(conexao, a) == [10, 11, 12]  # vw_compostas é o que o laudo e as listas leem: já sai com os lotes novos
    lista = cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json()
    assert next(c for c in lista if c["composta_id"] == a)["lotes"] == "10-12"
    assert "(10-12)" in next(c for c in lista if c["composta_id"] == a)["alvo"]
    h = conexao.execute(
        "SELECT tipo, antes, depois, motivo, quem_nome FROM vw_historico_alteracoes WHERE tabela = 'compostas' AND registro_id = %s", (a,)
    ).fetchall()
    assert len(h) == 1 and h[0][0] == "corrigido" and h[0][1] == {"lotes": [1, 2, 3]} and h[0][2] == {"lotes": [10, 11, 12]}
    assert h[0][3] == "digitei errado" and h[0][4]  # quem fez


def test_lote_em_outra_composta_avisa_e_so_grava_confirmando(cliente, conexao, compostas):
    a, b, c = compostas
    r = cliente.post(f"{URL}/compostas/{a}/lotes", json={"lotes": "3-5"})
    assert r.status_code == 200, r.text
    j = r.json()
    assert j["gravado"] is False and len(j["conflitos"]) == 1  # avisa e não grava
    assert j["conflitos"][0]["composta_id"] == b and j["conflitos"][0]["aviso"] == f"Os lotes 4-5 já estão na composta #{b} (4-6)."
    assert j["conflitos"][0]["lotes_restantes"] == "6"
    assert _lotes_no_banco(conexao, a) == [1, 2, 3] and _lotes_no_banco(conexao, b) == [4, 5, 6]

    r = cliente.post(f"{URL}/compostas/{a}/lotes", json={"lotes": "3-5", "confirmar": True})
    j = r.json()
    assert r.status_code == 200 and j["gravado"] is True and j["conflitos"][0]["composta_id"] == b  # a tela manda editar a #b
    assert _lotes_no_banco(conexao, a) == [3, 4, 5] and _lotes_no_banco(conexao, b) == [6] and _lotes_no_banco(conexao, c) == [7, 8, 9]
    quem = conexao.execute("SELECT count(*) FROM historico_alteracoes WHERE tabela = 'compostas' AND registro_id = %s", (b,)).fetchone()[0]
    assert quem == 1  # a composta que perdeu os lotes também ficou registrada


def test_recusa_deixar_outra_composta_sem_lote(cliente, conexao, compostas):
    a, b, _ = compostas
    r = cliente.post(f"{URL}/compostas/{a}/lotes", json={"lotes": "4-6", "confirmar": True})
    assert r.status_code == 422 and f"#{b}" in r.json()["detail"]
    assert _lotes_no_banco(conexao, a) == [1, 2, 3]


@pytest.mark.parametrize(("lotes", "mensagem"), [("40", "não foi recebido"), ("x", "não entendido")])
def test_recusa_lote_invalido(cliente, compostas, lotes, mensagem):
    r = cliente.post(f"{URL}/compostas/{compostas[0]}/lotes", json={"lotes": lotes})
    assert r.status_code == 422 and mensagem in r.json()["detail"]


def test_composta_inexistente(cliente, logado):
    logado()
    assert cliente.post(f"{URL}/compostas/999999999/lotes", json={"lotes": "1"}).status_code == 404


def test_coletor_nao_edita_composta(cliente, compostas, logado):
    logado("Coletor")
    assert cliente.post(f"{URL}/compostas/{compostas[0]}/lotes", json={"lotes": "10"}).status_code == 403
