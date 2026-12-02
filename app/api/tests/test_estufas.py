"""APP-027: temperatura das estufas (07 v1.0, "7.1"; 08 A8)."""

from datetime import datetime
from decimal import Decimal

import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


def em(dia: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2026, 10, dia, hora, minuto, tzinfo=FUSO)


@pytest.fixture
def agora(monkeypatch):
    def _fixar(quando: datetime):
        monkeypatch.setattr(rotas_turno, "_agora", lambda con: quando)

    return _fixar


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Operador", usuario=None):
        usuario = usuario or f"{cargo.lower()}.teste"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture
def faixas(conexao):
    """Faixas fictícias só deste teste (o banco de teste pode ou não ter o seed)."""
    conexao.execute("DELETE FROM app.faixas_estufa")
    conexao.execute(
        "INSERT INTO app.faixas_estufa (estufa_id, minimo, maximo, vigente_desde) "
        "SELECT id, 35.0, 37.0, DATE '2026-01-01' FROM app.estufas WHERE NOT auxiliar"
    )
    conexao.execute("INSERT INTO app.faixas_estufa (estufa_id, minimo, maximo, vigente_desde) VALUES (1, 30.0, 32.0, DATE '2026-10-23')")


def _estufa(corpo, numero):
    return next(e for e in corpo["estufas"] if e["id"] == numero)


def test_onze_estufas_pendentes_no_comeco_do_turno_com_a_faixa_vigente(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    corpo = cliente.get("/estufas").json()
    assert [e["id"] for e in corpo["estufas"]] == [1, 2, 3, 4, 6, 7, 8, 9, 10, 11, 12]
    assert corpo["resumo"] == {"total": 11, "conferidas": 0, "nao_ok": 0, "pendentes": 11}
    assert all(e["status"] == "Pendente" for e in corpo["estufas"])
    assert _estufa(corpo, 6)["faixa"] is None and _estufa(corpo, 6)["auxiliar"] is True  # a 06 é auxiliar: sem faixa
    assert Decimal(_estufa(corpo, 3)["faixa"]["minimo"]) == Decimal("35.0")
    assert Decimal(_estufa(corpo, 1)["faixa"]["minimo"]) == Decimal("35.0")  # a faixa nova só vale a partir de 23/10
    agora(em(23, 9))
    assert Decimal(_estufa(cliente.get("/estufas").json(), 1)["faixa"]["minimo"]) == Decimal("30.0")


def _conferir(cliente, estufa, painel, field):
    return cliente.put(f"/estufas/{estufa}", json={"painel": painel, "field": field})


def test_painel_e_field_dentro_da_faixa_deixam_a_estufa_ok(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    r = _conferir(cliente, 3, 36.0, 36.5)  # faixa fictícia 35,0 a 37,0 (a MESMA para os dois valores)
    assert r.status_code == 200, r.text
    e = _estufa(r.json(), 3)
    assert e["status"] == "Ok" and e["supervisorio"]["ok"] is True and e["field_chart"]["ok"] is True
    assert Decimal(e["supervisorio"]["temperatura"]) == Decimal("36.0") and Decimal(e["field_chart"]["temperatura"]) == Decimal("36.5")
    assert Decimal(e["diferenca"]) == Decimal("-0.5") and e["chamar_tecnico"] is False  # Painel - Field
    assert e["supervisorio"]["quem"] and e["supervisorio"]["quando"]
    assert r.json()["resumo"] == {"total": 11, "conferidas": 1, "nao_ok": 0, "pendentes": 10}


def test_fora_da_faixa_fica_nao_ok_so_no_valor_que_saiu(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    e = _estufa(_conferir(cliente, 4, 36.0, 37.4).json(), 4)  # só o Field passou do máximo (37,0)
    assert e["status"] == "Não ok" and e["supervisorio"]["ok"] is True and e["field_chart"]["ok"] is False
    e = _estufa(_conferir(cliente, 4, 34.9, 36.0).json(), 4)  # só o Painel ficou abaixo do mínimo (35,0)
    assert e["supervisorio"]["ok"] is False and e["field_chart"]["ok"] is True
    e = _estufa(_conferir(cliente, 4, 35.0, 35.5).json(), 4)  # o limite da faixa conta como dentro
    assert e["status"] == "Ok"


def test_os_dois_valores_sao_obrigatorios_e_precisam_ser_numeros(cliente, logado, agora, faixas, conexao):
    agora(em(22, 9))
    logado()
    assert cliente.put("/estufas/3", json={"painel": 36.0}).status_code == 422
    assert cliente.put("/estufas/3", json={"field": 36.0}).status_code == 422
    assert cliente.put("/estufas/3", json={}).status_code == 422
    assert _conferir(cliente, 3, "quente", 36.0).status_code == 422  # texto no lugar do número
    assert _conferir(cliente, 3, 36.0, "").status_code == 422
    assert _conferir(cliente, 3, 36.0, None).status_code == 422
    assert _conferir(cliente, 3, 36.0, 999).status_code == 422  # fora do que um termômetro marca
    assert _conferir(cliente, 3, "NaN", 36.0).status_code == 422
    assert conexao.execute("SELECT count(*) FROM app.leituras_estufa").fetchone()[0] == 0  # nada ficou pela metade


def test_diferenca_um_grau_sem_alerta_e_acima_de_um_chama_o_tecnico(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    e = _estufa(_conferir(cliente, 7, 36.0, 35.0).json(), 7)
    assert Decimal(e["diferenca"]) == Decimal("1.0") and e["chamar_tecnico"] is False and e["status"] == "Ok"  # exatamente 1,0: sem alerta
    e = _estufa(_conferir(cliente, 7, 36.1, 35.0).json(), 7)
    assert Decimal(e["diferenca"]) == Decimal("1.1") and e["chamar_tecnico"] is True
    assert e["supervisorio"]["ok"] and e["field_chart"]["ok"] and e["status"] == "Não ok"  # os dois na faixa, mas marcada no turno
    e = _estufa(_conferir(cliente, 7, 35.0, 36.1).json(), 7)  # no outro sentido também (módulo)
    assert Decimal(e["diferenca"]) == Decimal("-1.1") and e["chamar_tecnico"] is True


def test_estufa_auxiliar_sem_faixa_aceita_os_valores_sem_ficar_vermelha(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    e = _estufa(_conferir(cliente, 6, 60.0, 20.0).json(), 6)
    assert e["faixa"] is None and e["status"] == "Não ok" and e["chamar_tecnico"] is True  # só a diferença o marca


def test_conferir_de_novo_atualiza_as_duas_leituras(cliente, logado, agora, faixas, conexao):
    agora(em(22, 9))
    logado()
    _conferir(cliente, 2, 40.0, 40.0)
    r = _conferir(cliente, 2, 36.0, 36.0)
    assert _estufa(r.json(), 2)["supervisorio"]["ok"] is True
    assert conexao.execute("SELECT count(*) FROM app.leituras_estufa WHERE estufa_id = 2").fetchone()[0] == 2
    linha = conexao.execute("SELECT temp_painel, temp_field FROM app.leituras_estufa WHERE estufa_id = 2").fetchone()
    assert linha == (Decimal("36.0"), Decimal("36.0"))


def test_leitura_antiga_ok_e_nao_ok_continua_aparecendo(cliente, logado, agora, faixas, conexao):
    """As leituras de antes da 123 (OK sem número e Não ok com número, sem temp_painel/temp_field) abrem sem erro."""
    uid = logado()
    agora(em(22, 9))
    _leitura(conexao, uid, 3, "Supervisório", True, em(22, 9, 5), 1, "2026-10-22")
    _leitura(conexao, uid, 3, "Field chart", False, em(22, 9, 6), 1, "2026-10-22", 43.8)
    e = _estufa(cliente.get("/estufas").json(), 3)
    assert e["supervisorio"]["ok"] is True and e["supervisorio"]["temperatura"] is None
    assert e["field_chart"]["ok"] is False and Decimal(e["field_chart"]["temperatura"]) == Decimal("43.8")
    assert e["status"] == "Não ok" and e["diferenca"] is None and e["chamar_tecnico"] is False


def test_cada_turno_tem_a_sua_conferencia(cliente, logado, agora, faixas):
    logado()
    agora(em(22, 9))
    _conferir(cliente, 3, 36.0, 36.0)
    agora(em(22, 17))  # Tarde: tudo pendente de novo
    corpo = cliente.get("/estufas").json()
    assert corpo["turno"] == "Tarde" and corpo["resumo"]["conferidas"] == 0
    assert _estufa(corpo, 3)["supervisorio"] is None


def test_estufa_que_nao_existe_e_valor_invalido(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    assert _conferir(cliente, 5, 36.0, 36.0).status_code == 404  # não existe a 05
    assert _conferir(cliente, 3, 36.0, 999).status_code == 422


def test_nao_ok_e_chamar_tecnico_entram_nas_ocorrencias_do_relatorio_do_turno(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    _conferir(cliente, 4, 36.0, 38.2)  # Field fora da faixa e diferença de 2,2
    _conferir(cliente, 7, 36.0, 36.0)
    rel = cliente.get("/turno/relatorio", params={"turno_id": 1, "dia": "2026-10-22"}).json()
    assert len(rel["estufas_nao_ok"]) == 2
    assert rel["estufas_nao_ok"][0].startswith("Estufa 04: field Não ok, 38,2 °C · ")
    assert rel["estufas_nao_ok"][1] == "Estufa 04: Painel e Field diferem em -2,2 °C, chamar o técnico"


def test_consultor_ve_e_nao_confere(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado("Consultor")
    assert cliente.get("/estufas").json()["pode_registrar"] is False
    assert _conferir(cliente, 3, 36.0, 36.0).status_code == 403


@pytest.mark.checkin
def test_sem_check_in_nao_ve_nem_confere(cliente, logado):
    logado()
    assert cliente.get("/estufas").status_code == 403
    assert _conferir(cliente, 3, 36.0, 36.0).status_code == 403


def _leitura(conexao, uid, estufa, leitura, ok, quando, turno_id, dia, temperatura=None):
    conexao.execute(
        "INSERT INTO app.leituras_estufa (estufa_id, leitura, ok, temperatura, turno_id, dia, feita_por, feita_em) "
        "VALUES (%s, %s, %s, %s, %s, %s, %s, %s)",
        (estufa, leitura, ok, temperatura, turno_id, dia, uid, quando),
    )


def test_nao_ok_do_turno_anterior_vira_alerta_ate_alguem_conferir_ok(cliente, logado, agora, faixas, conexao):
    """24/10: o Não ok passa para o próximo turno como alerta, com o horário desde quando está fora da faixa."""
    uid = logado()
    _leitura(conexao, uid, 3, "Field chart", False, em(22, 17, 10), 2, "2026-10-22", 43.8)
    _leitura(conexao, uid, 3, "Field chart", False, em(23, 1, 28), 3, "2026-10-23", 44.1)  # a Madrugada também achou fora: o "desde" é o primeiro
    _leitura(conexao, uid, 4, "Supervisório", True, em(22, 21, 28), 2, "2026-10-22")
    agora(em(23, 9))  # Manhã do dia seguinte (passou a Madrugada)
    alertas = cliente.get("/estufas").json()["alertas"]
    assert [(a["estufa"], a["leitura"], a["desde"], Decimal(a["temperatura"])) for a in alertas] == [
        (3, "Field chart", "22/10 17:10", Decimal("44.1"))
    ]
    # conferiu Ok neste turno: o alerta some
    _leitura(conexao, uid, 3, "Field chart", True, em(23, 9, 5), 1, "2026-10-23")
    agora(em(23, 9, 10))
    assert cliente.get("/estufas").json()["alertas"] == []


def test_nao_ok_que_comecou_neste_turno_nao_e_alerta(cliente, logado, agora, faixas, conexao):
    uid = logado()
    _leitura(conexao, uid, 2, "Supervisório", False, em(23, 9, 5), 1, "2026-10-23", 40.0)
    agora(em(23, 9, 10))
    assert cliente.get("/estufas").json()["alertas"] == []  # já aparece como Não ok na própria conferência


def test_linha_do_tempo_so_mostra_estufa_nao_ok(cliente, logado, agora, faixas):
    agora(em(22, 9))
    logado()
    cliente.post("/turno/entrar", json={"turno_id": 1})
    _conferir(cliente, 3, 36.0, 36.0)
    _conferir(cliente, 4, 43.8, 36.0)
    textos = [i["texto"] for i in cliente.get("/turno/registros").json()["itens"] if i["tipo"] == "estufa"]
    assert textos == ["Estufa 04 · painel não ok (43,8 °C)"]
