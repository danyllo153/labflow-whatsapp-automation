"""Tanquinhos de FCOJ e Swab SRK (pedidos P18 e P19, migration 124): registrar, ler, situação por alerta e ação.

Os limites daqui são FICTÍCIOS e entram só nos testes (a tabela real nasce vazia; o Admin digita os valores no app).
"""

from datetime import date, datetime
from decimal import Decimal

import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_fcoj_micro import classificar, limite_em, resumo
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"
D = Decimal


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 12, 2, 10, 0, tzinfo=FUSO))


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def limites(conexao):
    """Põe limites fictícios de uma análise: {(parametro, nivel): valor} a partir de uma vigência."""

    def _por(analise, valores, vigencia="2026-01-01"):
        for (parametro, nivel), valor in valores.items():
            conexao.execute(
                "INSERT INTO app.limites_fcoj_micro (analise, parametro, nivel, valor, vigencia) VALUES (%s, %s, %s, %s, %s)",
                (analise, parametro, nivel, valor, vigencia),
            )

    return _por


# --- regra pura (não precisa de banco) ---------------------------------------------------------------------------------


def test_classificar_abaixo_do_alerta_entre_alerta_e_acao_e_acima():
    assert classificar(D(5), D(10), D(20)) == "ok"
    assert classificar(D(10), D(10), D(20)) == "ok"  # igual não passa
    assert classificar(D(15), D(10), D(20)) == "alerta"
    assert classificar(D(20), D(10), D(20)) == "alerta"
    assert classificar(D("20.01"), D(10), D(20)) == "acao"


def test_sem_limite_nao_pinta_e_sem_resultado_fica_pendente():
    assert classificar(D(999), None, None) == "sem_limite"
    assert classificar(None, D(10), D(20)) == "pendente"
    assert classificar(D(15), None, D(20)) == "ok"  # só a ação cadastrada
    assert classificar(D(25), None, D(20)) == "acao"


def test_resumo_da_linha_e_o_pior_dos_parametros():
    assert resumo(["ok", "acao"]) == "acao"
    assert resumo(["pendente", "alerta"]) == "alerta"
    assert resumo(["sem_limite", "ok"]) == "ok"
    assert resumo(["pendente", "pendente"]) == "pendente"


def test_limite_vale_da_vigencia_em_diante_e_o_antigo_fica_no_historico():
    hist = {("ct", "alerta"): [(date(2026, 1, 1), D(10)), (date(2026, 6, 1), D(30))]}
    assert limite_em(hist, "ct", "alerta", date(2025, 12, 31)) is None
    assert limite_em(hist, "ct", "alerta", date(2026, 5, 31)) == D(10)
    assert limite_em(hist, "ct", "alerta", date(2026, 6, 1)) == D(30)
    assert limite_em(hist, "bl", "alerta", date(2026, 6, 1)) is None


# --- rotas -------------------------------------------------------------------------------------------------------------


def _novo(cliente, qual, previa=False, **campos):
    corpo = {"identificacao": "Amostra 1", "coletado_em": "2026-12-01", "ct": 5, "bl": 5, "previa": previa, **campos}
    return cliente.post(f"/fcoj-micro/{qual}", json=corpo)


def test_sem_limite_cadastrado_nao_pinta_nem_de_verde_nem_de_vermelho(cliente, logado):
    logado()
    r = _novo(cliente, "tanquinhos", ct=999999, bl=999999)
    assert r.status_code == 200, r.text
    assert r.json()["situacao"] == "sem_limite" and r.json()["texto"] == "Sem limite cadastrado"
    lista = cliente.get("/fcoj-micro/tanquinhos").json()
    assert lista["tem_limites"] is False and lista["itens"][0]["situacao"] == "sem_limite"


def test_tanquinhos_abaixo_do_alerta_entre_alerta_e_acao_e_acima(cliente, logado, limites):
    limites("tanquinho", {("ct", "alerta"): 100, ("ct", "acao"): 200, ("bl", "alerta"): 10, ("bl", "acao"): 20})
    logado()
    assert _novo(cliente, "tanquinhos", ct=50, bl=5).json()["situacao"] == "ok"
    entre = _novo(cliente, "tanquinhos", identificacao="Amostra 2", ct=150, bl=5).json()
    assert entre["situacao"] == "alerta" and entre["ct_situacao"] == "alerta" and entre["bl_situacao"] == "ok"
    acima = _novo(cliente, "tanquinhos", identificacao="Amostra 3", ct=150, bl=21).json()
    assert acima["situacao"] == "acao" and acima["texto"] == "Passou da ação"
    lista = cliente.get("/fcoj-micro/tanquinhos").json()
    assert lista["tem_limites"] and lista["nome_da_acao"] == "Ação" and len(lista["itens"]) == 3


def test_swab_srk_usa_limite_e_a_diluicao_padrao_e_1(cliente, logado, limites):
    limites("swab_srk", {("ct", "alerta"): 10, ("ct", "acao"): 20, ("bl", "alerta"): 3, ("bl", "acao"): 6})
    logado()
    padrao = _novo(cliente, "swab-srk", ct=4, bl=1).json()
    assert padrao["diluicao"] == 1 and padrao["situacao"] == "ok"
    passou = _novo(cliente, "swab-srk", identificacao="Ponto B", ct=4, bl=7, diluicao=10).json()
    assert passou["situacao"] == "acao" and passou["texto"] == "Passou do limite" and passou["diluicao"] == 10
    lista = cliente.get("/fcoj-micro/swab-srk").json()
    assert lista["nome_da_acao"] == "Limite" and lista["itens"][0]["diluicao"] == 10


def test_limites_de_uma_analise_nao_valem_para_a_outra(cliente, logado, limites):
    limites("swab_srk", {("ct", "alerta"): 1, ("ct", "acao"): 2})
    logado()
    assert _novo(cliente, "tanquinhos", ct=500).json()["situacao"] == "sem_limite"


def test_a_vigencia_vale_pela_data_da_coleta(cliente, logado, limites):
    limites("tanquinho", {("ct", "alerta"): 100, ("ct", "acao"): 200}, "2026-01-01")
    limites("tanquinho", {("ct", "alerta"): 400, ("ct", "acao"): 800}, "2026-11-15")
    logado()
    velha = _novo(cliente, "tanquinhos", coletado_em="2026-11-01", ct=300, bl=None).json()
    nova = _novo(cliente, "tanquinhos", coletado_em="2026-11-20", ct=300, bl=None).json()
    assert velha["situacao"] == "acao" and nova["situacao"] == "ok"


def test_previa_nao_grava(cliente, logado):
    logado()
    r = _novo(cliente, "tanquinhos", previa=True).json()
    assert r["id"] is None
    assert cliente.get("/fcoj-micro/tanquinhos").json()["itens"] == []
    assert _novo(cliente, "tanquinhos", previa=False).json()["id"] is not None
    assert len(cliente.get("/fcoj-micro/tanquinhos").json()["itens"]) == 1


@pytest.mark.parametrize(
    "campos",
    [{"ct": -1}, {"bl": -0.5}, {"ct": "abc"}, {"ct": None, "bl": None}, {"identificacao": "  "},
     {"coletado_em": "2026-12-03"}, {"coletado_em": "2020-01-01"}, {"diluicao": 0}],
)
def test_entradas_invalidas_sao_recusadas(cliente, logado, campos):
    logado()
    assert _novo(cliente, "swab-srk", **campos).status_code == 422
    assert cliente.get("/fcoj-micro/swab-srk").json()["itens"] == []


def test_completar_so_preenche_o_que_esta_vazio(cliente, logado):
    logado()
    id_ = _novo(cliente, "tanquinhos", ct=7, bl=None).json()["id"]
    r = cliente.put(f"/fcoj-micro/tanquinhos/{id_}", json={"bl": 9})
    assert r.status_code == 200
    assert (r.json()["itens"][0]["ct"], r.json()["itens"][0]["bl"]) == (7, 9)
    assert cliente.put(f"/fcoj-micro/tanquinhos/{id_}", json={"ct": 1}).status_code == 409  # não troca o que já está gravado
    assert cliente.put("/fcoj-micro/tanquinhos/99999999", json={"ct": 1}).status_code == 404
    assert cliente.put(f"/fcoj-micro/tanquinhos/{id_}", json={}).status_code == 422


def test_quem_pode_registrar_e_quem_pode_ver(cliente, logado):
    logado("Consultor")
    assert cliente.get("/fcoj-micro/tanquinhos").status_code == 200
    assert _novo(cliente, "tanquinhos").status_code == 403
    logado("Coletor")
    assert cliente.get("/fcoj-micro/swab-srk").status_code == 403
    assert _novo(cliente, "swab-srk").status_code == 403
    cliente.cookies.clear()
    assert cliente.get("/fcoj-micro/tanquinhos").status_code == 401


def test_analise_desconhecida_e_recusada(cliente, logado):
    logado()
    assert cliente.get("/fcoj-micro/outra").status_code == 422


def test_o_app_nao_apaga_amostra_nem_limite(conexao):
    for tabela in ("tanquinhos_fcoj", "swabs_srk_fcoj", "limites_fcoj_micro"):
        conexao.execute("SET ROLE labflow_app_web")
        with pytest.raises(Exception, match="permission denied"):
            conexao.execute(f"DELETE FROM app.{tabela}")
        conexao.rollback()
