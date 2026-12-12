"""Pré-leitura de B.L e de Psicrotróficos só com OK (sem número); a leitura final continua pedindo o resultado. Dados fictícios."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"
TANQUE = "9961"


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.preok", cargo="Analista")
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "analista.preok", "senha": SENHA}).status_code == 200


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


@pytest.fixture
def leituras(cliente, logado, hoje):
    """Um tanque fictício coletado há 11 dias, com análise Normal: pré de B.L e de Psicrotróficos e finais já vencidas."""
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": TANQUE, "data": str(hoje - timedelta(days=11)), "previa": False}
    assert cliente.post("/analises/tanques/coleta", json=coleta).status_code == 200
    assert cliente.post("/analises/tanques/analise", json={**coleta, "frasco": "Normal"}).status_code == 200
    return [l for l in cliente.get("/analises/tanques/leituras", params={"busca": TANQUE}).json() if l["tanque"] == TANQUE]


def _linha(conexao, analise_id, etapa):
    return conexao.execute(
        "SELECT lida, situacao, contagem, resultado, lida_por, lida_em, "
        "(lida_em AT TIME ZONE 'America/Sao_Paulo')::date = (now() AT TIME ZONE 'America/Sao_Paulo')::date "
        "FROM bi.leituras_nfc WHERE analise_id = %s AND etapa = %s",
        (analise_id, "Pré-leitura" if etapa == "pre" else "Leitura final"),
    ).fetchone()


def test_pre_de_bl_e_psicro_aceita_ok_sem_numero_e_conta_em_lidos_hoje(cliente, conexao, leituras):
    pres = [l for l in leituras if l["etapa"] == "pre"]
    assert {l["analise"] for l in pres} >= {"B.L 72h"} and any("Psicrotr" in l["analise"] for l in pres)
    assert all(l["situacao"] == "Atrasado" for l in pres)
    for p in pres:
        assert _linha(conexao, p["analise_id"], "pre")[1] == "Atrasado"
    r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": p["analise_id"], "etapa": "pre"} for p in pres]})
    assert r.status_code == 200, r.text
    assert r.json()["dados"]["concluidas"] == len(pres)
    for p in pres:
        lida, situacao, contagem, resultado, por, em, de_hoje = _linha(conexao, p["analise_id"], "pre")
        assert lida and situacao == "Lido"  # tirou o "Atrasado" da pré
        assert contagem == "OK" and resultado == "Ok"  # a tela e o Excel mostram OK
        assert por and de_hoje  # "Digitados hoje" (lida_em, dia de São Paulo)
    # a pré sai da lista de leituras para fazer; a leitura final continua lá
    restantes = [l for l in cliente.get("/analises/tanques/leituras", params={"busca": TANQUE}).json() if l["tanque"] == TANQUE]
    assert all(l["etapa"] == "final" for l in restantes)
    # "Digitados hoje" da página Tanques terra (Resultados) e da Tanques navio contam o OK
    hoje_terra = cliente.get("/paginas/tanques-terra", params={"digitados_hoje": True, "tanque": TANQUE}).json()
    assert hoje_terra["total"] == 1
    linhas = cliente.get("/paginas/tanques", params={"digitados_hoje": True, "tanque": TANQUE, "etapa": "Pré-leitura", "por_pagina": 50}).json()["linhas"]
    assert len(linhas) == len(pres) and {l["contagem"] for l in linhas} == {"OK"} and {l["resultado"] for l in linhas} == {"Ok"}
    assert cliente.get("/paginas/tanques/excel", params={"digitados_hoje": True, "tanque": TANQUE}).status_code == 200


def test_final_de_bl_e_psicro_sem_numero_e_recusada(cliente, conexao, leituras):
    finais = [l for l in leituras if l["etapa"] == "final" and not l["analise"].startswith("C.T")]
    assert finais
    for f in finais:
        r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": f["analise_id"], "etapa": "final"}]})
        assert r.status_code == 422 and "pede o resultado" in r.json()["detail"], f["analise"]
        assert _linha(conexao, f["analise_id"], "final")[0] is False  # nada foi gravado
    # o lote também recusa, e nada é gravado
    r = cliente.post("/analises/concluir-lote", json={"tipo": "leituras", "previa": False,
                                                       "itens": [{"analise_id": f["analise_id"], "etapa": "final"} for f in finais]})
    assert r.status_code == 422 and "pede o resultado" in r.json()["detail"]
    # com o resultado digitado, a final grava normalmente (regra atual: aceita <1)
    f = finais[0]
    r = cliente.post("/analises/tanques/placas", json={"itens": [{"analise_id": f["analise_id"], "etapa": "final", "placas": "<1, <1, 2"}], "previa": False})
    assert r.status_code == 200, r.text
    assert _linha(conexao, f["analise_id"], "final")[0] is True


def test_ct_nao_muda_e_final_com_numero_continua_valendo(cliente, conexao, leituras):
    ct = next(l for l in leituras if l["analise"] == "C.T 48h")
    r = cliente.post("/analises/tanques/placas", json={"itens": [{"analise_id": ct["analise_id"], "etapa": "final", "placas": "3, 4, 5"}], "previa": False})
    assert r.status_code == 200, r.text
    lida, _, contagem, resultado, *_ = _linha(conexao, ct["analise_id"], "final")
    assert lida and contagem == "3, 4, 5" and resultado == "Ok"  # C.T continua com número
    # o OK do C.T (única leitura dele) segue como era antes desta mudança
    outro = next(l for l in leituras if l["analise"].startswith("B.L") and l["etapa"] == "pre")
    assert cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": outro["analise_id"], "etapa": "pre"}]}).status_code == 200


def test_pre_antiga_com_numero_continua_igual(cliente, conexao, leituras):
    pre = next(l for l in leituras if l["etapa"] == "pre" and l["analise"].startswith("B.L"))
    r = cliente.post("/analises/tanques/placas", json={"itens": [{"analise_id": pre["analise_id"], "etapa": "pre", "placas": "<1, 2, 3"}], "previa": False})
    assert r.status_code == 200, r.text
    lida, situacao, contagem, resultado, *_ = _linha(conexao, pre["analise_id"], "pre")
    assert lida and situacao == "Lido" and contagem == "<1, 2, 3" and resultado in ("Ok", "Não ok")  # número intacto, nunca "OK"
    placas = conexao.execute(
        "SELECT placa, sinal, valor FROM leituras_placas WHERE analise_id = %s AND etapa = 'pre' ORDER BY placa", (pre["analise_id"],)
    ).fetchall()
    assert [(p, s, float(v)) for p, s, v in placas] == [(1, "<", 1.0), (2, "=", 2.0), (3, "=", 3.0)]
    # marcar OK depois não apaga nem troca o número (a leitura já está feita: o banco ignora)
    cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": pre["analise_id"], "etapa": "pre"}]})
    assert _linha(conexao, pre["analise_id"], "pre")[2] == "<1, 2, 3"


def test_nao_ok_na_pre_conta_como_lida_e_fica_distinguivel(cliente, conexao, leituras):
    pres = [l for l in leituras if l["etapa"] == "pre"]
    bl = next(l for l in pres if l["analise"].startswith("B.L"))
    outro = next(l for l in pres if l["analise"].startswith("Psicrotr"))
    r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": bl["analise_id"], "etapa": "pre", "nao_ok": True}]})
    assert r.status_code == 200, r.text
    r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": outro["analise_id"], "etapa": "pre"}]})
    assert r.status_code == 200, r.text
    lida, situacao, contagem, resultado, por, em, de_hoje = _linha(conexao, bl["analise_id"], "pre")
    assert lida and situacao == "Lido" and de_hoje  # saiu do atrasado e conta em Lidos/Digitados hoje
    assert contagem == "Não OK" and resultado == "Não ok"
    ok = _linha(conexao, outro["analise_id"], "pre")
    assert ok[2] == "OK" and ok[3] == "Ok"  # o OK continua distinguível do Não OK
    assert conexao.execute("SELECT count(*) FROM leituras_placas WHERE analise_id = %s", (bl["analise_id"],)).fetchone()[0] == 0
    hoje = cliente.get("/paginas/tanques", params={"digitados_hoje": True, "tanque": TANQUE, "etapa": "Pré-leitura", "por_pagina": 50}).json()["linhas"]
    assert {l["contagem"] for l in hoje} == {"Não OK", "OK"}


def test_nao_ok_sem_numero_so_na_pre(cliente, conexao, leituras):
    final = next(l for l in leituras if l["etapa"] == "final" and l["analise"].startswith("B.L"))
    r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": final["analise_id"], "etapa": "final", "nao_ok": True}]})
    assert r.status_code == 422 and "pede o resultado" in r.json()["detail"]
    assert _linha(conexao, final["analise_id"], "final")[0] is False
