"""CT-C1 (S4): concluir drops e leituras em lote: uma transação, no máximo 50, permissão e conferência de cada item. Fictício."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"
URL = "/analises/concluir-lote"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.lote"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _drops(cliente, hoje, tanque="9911"):
    r = cliente.post(
        "/analises/tanques/coleta",
        json={"origem": "terra", "tipo_tt": "previa", "tanques": tanque, "data": str(hoje - timedelta(days=16)), "previa": False},
    )
    assert r.status_code == 200, r.text
    lista = cliente.get("/analises/drops", params={"busca": tanque}).json()["pendentes"]
    return [d["drop_id"] for d in lista if d["tanque"] == tanque]


def _estado(conexao, ids):
    return [r[0] for r in conexao.execute("SELECT status FROM drops WHERE id = ANY(%s) ORDER BY id", (ids,))]


def test_lote_de_drops_previa_nao_grava_e_confirmar_grava_todos(cliente, conexao, logado, hoje):
    logado()
    ids = _drops(cliente, hoje)
    assert len(ids) == 3
    previa = cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": True})
    assert previa.status_code == 200 and previa.json()["previa"] and "9911" in previa.json()["texto"]
    assert set(_estado(conexao, ids)) == {"Pendente"}
    feito = cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": False})
    assert feito.status_code == 200, feito.text
    assert feito.json()["dados"]["concluidos"] == 3
    assert set(_estado(conexao, ids)) == {"Concluído"}
    quem = conexao.execute("SELECT count(*) FROM drops WHERE id = ANY(%s) AND concluido_por IS NOT NULL AND concluido_em IS NOT NULL", (ids,)).fetchone()[0]
    assert quem == 3  # com quem e quando


def test_um_item_invalido_nao_grava_nenhum(cliente, conexao, logado, hoje):
    logado()
    ids = _drops(cliente, hoje)
    for ruim in (999999999, -1):  # inexistente
        r = cliente.post(URL, json={"tipo": "drops", "ids": [*ids, ruim], "previa": False})
        assert r.status_code == 409 and "Nada foi gravado" in r.json()["detail"]
        assert set(_estado(conexao, ids)) == {"Pendente"}
    # já concluído: o mesmo lote de novo recusa e não mexe em nada
    assert cliente.post(URL, json={"tipo": "drops", "ids": ids[:1], "previa": False}).status_code == 200
    r = cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": False})
    assert r.status_code == 409
    assert _estado(conexao, ids).count("Concluído") == 1
    # a prévia também confere cada item
    assert cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": True}).status_code == 409


def test_drop_que_ainda_nao_venceu_e_recusado(cliente, conexao, logado, hoje):
    logado()
    futuro = conexao.execute(
        "SELECT d.id FROM drops d WHERE d.status = 'Pendente' AND d.data_prevista > CURRENT_DATE LIMIT 1"
    ).fetchone()
    if futuro is None:
        pytest.skip("sem drop futuro nos dados de teste")
    r = cliente.post(URL, json={"tipo": "drops", "ids": [futuro[0]], "previa": False})
    assert r.status_code == 409
    assert conexao.execute("SELECT status FROM drops WHERE id = %s", (futuro[0],)).fetchone()[0] == "Pendente"


def test_maximo_de_50_por_vez_e_lista_vazia(cliente, logado):
    logado()
    r = cliente.post(URL, json={"tipo": "drops", "ids": list(range(1, 52)), "previa": True})
    assert r.status_code == 400 and "50" in r.json()["detail"]
    r = cliente.post(URL, json={"tipo": "drops", "ids": list(range(1, 51)), "previa": True})
    assert r.status_code == 409  # 50 passa do máximo? não: chega à conferência dos itens, que não existem
    assert cliente.post(URL, json={"tipo": "drops", "ids": [], "previa": True}).status_code == 422
    r = cliente.post(URL, json={"tipo": "leituras", "itens": [{"analise_id": i, "etapa": "pre"} for i in range(1, 52)]})
    assert r.status_code == 400


def test_permissao_no_servidor(cliente, logado, hoje):
    logado()
    ids = _drops(cliente, hoje, "9912")
    for cargo in ("Coletor", "Consultor"):
        logado(cargo)
        for previa in (True, False):
            assert cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": previa}).status_code == 403
        assert cliente.post(URL, json={"tipo": "leituras", "itens": [{"analise_id": 1, "etapa": "pre"}], "previa": False}).status_code == 403
    cliente.cookies.clear()
    assert cliente.post(URL, json={"tipo": "drops", "ids": ids, "previa": False}).status_code in (401, 403)
    assert cliente.post("/login", json={"usuario": "analista.lote", "senha": SENHA}).status_code == 200  # nada foi gravado
    assert len(cliente.get("/analises/drops", params={"busca": "9912"}).json()["pendentes"]) == 3


def test_lote_de_leituras_transacao_e_conferencia(cliente, conexao, logado, hoje):
    logado()
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": "9913", "data": str(hoje - timedelta(days=11))}
    assert cliente.post("/analises/tanques/coleta", json={**coleta, "previa": False}).status_code == 200
    assert cliente.post("/analises/tanques/analise", json={**coleta, "frasco": "Normal", "previa": False}).status_code == 200
    leituras = [l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9913"}).json() if l["tanque"] == "9913"]
    assert len(leituras) >= 2
    itens = [{"analise_id": l["analise_id"], "etapa": l["etapa"]} for l in leituras if l["etapa"] == "pre"]
    assert itens
    finais = [{"analise_id": l["analise_id"], "etapa": l["etapa"]} for l in leituras if l["etapa"] == "final"]
    # um item de outro registro (inexistente) junto: nada é gravado
    r = cliente.post(URL, json={"tipo": "leituras", "itens": [*itens, {"analise_id": 999999999, "etapa": "final"}], "previa": False})
    assert r.status_code == 409 and "Nada foi gravado" in r.json()["detail"]
    assert len([l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9913"}).json() if l["tanque"] == "9913"]) == len(leituras)
    if finais:  # leitura final antes da pré: fora de ordem, o lote inteiro é recusado
        fora = cliente.post(URL, json={"tipo": "leituras", "itens": [*itens, *finais], "previa": False})
        assert fora.status_code in (409, 422)  # 422: a final de B.L/Psicrotróficos sem resultado (156); 409: fora de ordem. Nada é gravado
    assert cliente.post(URL, json={"tipo": "leituras", "itens": itens, "previa": True}).json()["previa"] is True
    feito = cliente.post(URL, json={"tipo": "leituras", "itens": itens, "previa": False})
    assert feito.status_code == 200, feito.text
    assert feito.json()["dados"]["concluidas"] == len(itens)
    restantes = [l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9913"}).json() if l["tanque"] == "9913" and l["etapa"] == "pre"]
    assert restantes == []
