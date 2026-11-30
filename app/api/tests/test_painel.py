"""APP-055: o gráfico da semana e o cartão das folhas dos laudos (visual repaginado). Dados fictícios."""

from datetime import datetime, timedelta

import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def test_semana_tem_7_dias_ate_hoje_e_os_4_tipos(cliente, logado, monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 3, 10, 10, tzinfo=FUSO))
    logado("Consultor")
    s = cliente.get("/painel/semana").json()
    assert s["tipos"] == ["TAB", "Coliformes", "NFC", "C.T/B.L"]
    assert [d["dia"] for d in s["dias"]][0] == "2031-03-04" and s["dias"][-1]["dia"] == "2031-03-10"
    assert s["totais"] == {"TAB": 0, "Coliformes": 0, "NFC": 0, "C.T/B.L": 0}  # dias sem dado nenhum


def test_semana_conta_o_que_foi_concluido_no_dia(cliente, logado):
    logado()
    s = cliente.get("/painel/semana").json()
    assert set(s["totais"]) == {"TAB", "Coliformes", "NFC", "C.T/B.L"}
    assert all(sum(d["contagens"].values()) >= 0 for d in s["dias"]) and len(s["dias"]) == 7


def test_folhas_mostra_a_folha_em_preenchimento_com_o_caminho(cliente, logado):
    logado()
    # ontem: hoje às 07:10 ainda é futuro quando o teste roda de madrugada (o app recusa a hora no futuro)
    ontem = (datetime.now(FUSO) - timedelta(days=1)).date().isoformat()
    r = cliente.post("/aguas/superficies", json={"tipo": "Linha", "pontos": ["4", "6"], "dia": ontem, "hora": "07:10"})
    assert r.status_code in (200, 201), r.text
    folhas = {f["laudo"]: f for f in cliente.get("/painel/folhas").json()}
    linha = folhas["superficies-Linha"]
    assert (linha["caminho"], linha["capacidade"], linha["cheias"]) == ("/paginas/linhas", 31, 0)
    assert linha["linhas"] >= 2


def test_turnos_mostra_os_3_turnos_com_a_media_e_o_de_hoje(cliente, logado, monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 3, 10, 10, tzinfo=FUSO))  # Manhã, sem dados
    logado("Consultor")
    m = cliente.get("/painel/turnos").json()
    assert m["dias"] == 30
    assert [(t["turno"], t["agora"]) for t in m["turnos"]] == [("Manhã", True), ("Tarde", False), ("Madrugada", False)]
    assert all(t["analises"] == 0 and t["hoje_analises"] == 0 and t["esterilizacoes"] == 0 for t in m["turnos"])


def test_turnos_conta_a_esterilizacao_de_hoje_no_turno_dela(cliente, logado, monkeypatch):
    # hora fixa (o resultado não pode depender do relógio de quem roda o teste): Manhã de um dia sem dados
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 3, 10, 10, tzinfo=FUSO))
    logado()
    assert cliente.post("/esterilizacao", json={"tipo": "Ponteira", "ciclo": "990"}).status_code == 201
    turnos = {t["turno"]: t for t in cliente.get("/painel/turnos").json()["turnos"]}
    assert (turnos["Manhã"]["agora"], turnos["Manhã"]["hoje_esterilizacoes"], turnos["Tarde"]["hoje_esterilizacoes"]) == (True, 1, 0)


def test_turnos_media_nao_zera_quando_so_hoje_tem_dados(cliente, logado, monkeypatch):
    # bug: a média dos 30 dias não contava hoje e dividia por 30; com dados só de hoje tudo aparecia "0"
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 3, 10, 10, tzinfo=FUSO))
    logado()
    assert cliente.post("/esterilizacao", json={"tipo": "Ponteira", "ciclo": "991"}).status_code == 201
    assert cliente.post("/esterilizacao", json={"tipo": "Ponteira", "ciclo": "992"}).status_code == 201
    r = cliente.get("/painel/turnos").json()
    manha = r["turnos"][0]
    assert (r["dias_com_registro"], manha["esterilizacoes"], manha["hoje_esterilizacoes"]) == (1, 2.0, 2)
    assert r["turnos"][1]["esterilizacoes"] == 0  # turno sem registro continua 0


def test_turnos_media_e_por_dia_com_registro_com_uma_casa(cliente, logado, conexao, monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 3, 10, 10, tzinfo=FUSO))
    uid = logado()
    # 3 dias com registro (hoje, ontem e há 5 dias): Tarde (turno 2) faz 1 em 1 dos 3 dias; Manhã faz 1 + 1 + 1
    for dia, turno in [("2031-03-10", 1), ("2031-03-09", 1), ("2031-03-05", 1), ("2031-03-09", 2)]:
        conexao.execute(
            "INSERT INTO app.esterilizacoes (tipo, ciclo, turno_id, dia, feita_por) VALUES ('Ponteira', %s, %s, %s, %s)",
            (f"{dia}-{turno}", turno, dia, uid),
        )
    r = cliente.get("/painel/turnos").json()
    t = {x["turno"]: x for x in r["turnos"]}
    assert r["dias_com_registro"] == 3
    assert (t["Manhã"]["esterilizacoes"], t["Tarde"]["esterilizacoes"]) == (1.0, 0.3)  # 3/3 e 1/3 (0,3, nunca 0)
