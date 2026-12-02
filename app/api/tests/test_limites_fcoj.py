"""Admin › Limites (tarefa C20, migration 124): só o Admin grava, com vigência, e o valor antigo fica no histórico.

Os números daqui são FICTÍCIOS e só existem nos testes (a tabela real nasce vazia).
"""

from datetime import datetime

import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 12, 2, 10, 0, tzinfo=FUSO))


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Admin"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


def _nivel(limites, analise, parametro, nivel):
    a = next(x for x in limites["analises"] if x["analise"] == analise)
    p = next(x for x in a["parametros"] if x["parametro"] == parametro)
    return next(n for n in p["niveis"] if n["nivel"] == nivel)


def _situacao(cliente, dia: str, ct48: float) -> str:
    """Registra uma coleta de uma bomba nesse dia com esse C.T 48h e devolve a situação que a tela mostra."""
    bomba = cliente.post(
        "/fcoj-micro/tanquinhos", json={"coletado_em": dia, "bombas": [{"bomba": 0}], "previa": False}
    ).json()["bombas"][0]["id"]
    lista = cliente.put(f"/fcoj-micro/tanquinhos/bombas/{bomba}", json={"ct48": ct48}).json()
    return next(b["situacao"] for c in lista["coletas"] for b in c["bombas"] if b["id"] == bomba)


def _gravar(cliente, **campos):
    corpo = {"analise": "tanquinho", "parametro": "ct", "vigencia": "2026-12-01", "alerta": 10, "acao": 20, **campos}
    return cliente.put("/admin/limites", json=corpo)


def test_nasce_vazio_e_mostra_as_duas_analises(cliente, logado):
    logado()
    limites = cliente.get("/admin/limites").json()
    assert [a["analise"] for a in limites["analises"]] == ["tanquinho", "swab_srk"]
    assert _nivel(limites, "tanquinho", "ct", "alerta")["vigente"] is None
    assert _nivel(limites, "swab_srk", "bl", "acao")["rotulo"] == "Limite"
    assert _nivel(limites, "tanquinho", "bl", "acao")["rotulo"] == "Ação"


def test_so_o_admin_le_e_grava(cliente, logado):
    for cargo in ("Analista", "Consultor", "Coletor"):
        logado(cargo)
        assert cliente.get("/admin/limites").status_code == 403
        assert _gravar(cliente).status_code == 403
    cliente.cookies.clear()
    assert cliente.get("/admin/limites").status_code == 401
    assert _gravar(cliente).status_code == 401
    logado("Admin")
    assert cliente.get("/admin/limites").json()["analises"][0]["parametros"][0]["niveis"][0]["vigente"] is None  # nada gravado pelos recusados


def test_gravar_cria_o_limite_vigente_e_ele_vale_na_tela_de_resultados(cliente, logado):
    logado()
    r = _gravar(cliente)
    assert r.status_code == 200, r.text
    alerta = _nivel(r.json(), "tanquinho", "ct", "alerta")["vigente"]
    assert (alerta["valor"], alerta["vigencia"]) == (10, "2026-12-01") and alerta["criado_por"]
    assert _nivel(r.json(), "tanquinho", "ct", "acao")["vigente"]["valor"] == 20
    assert _nivel(r.json(), "swab_srk", "ct", "alerta")["vigente"] is None  # a outra análise não muda
    assert [_situacao(cliente, "2026-12-02", ct) for ct in (5, 15, 25)] == ["ok", "alerta", "acao"]


def test_valor_novo_vale_da_vigencia_e_o_antigo_fica_no_historico(cliente, logado):
    logado()
    _gravar(cliente, vigencia="2026-01-01", alerta=10, acao=20)
    r = _gravar(cliente, vigencia="2026-12-02", alerta=50, acao=90)
    nivel = _nivel(r.json(), "tanquinho", "ct", "alerta")
    assert nivel["vigente"]["valor"] == 50
    assert [(h["valor"], h["vigencia"]) for h in nivel["historico"]] == [(50, "2026-12-02"), (10, "2026-01-01")]
    # uma coleta de antes da nova vigência continua avaliada pelo valor antigo
    assert _situacao(cliente, "2026-06-01", 30) == "acao"
    assert _situacao(cliente, "2026-12-02", 30) == "ok"


def test_vigencia_futura_ainda_nao_vale_hoje(cliente, logado):
    logado()
    _gravar(cliente, vigencia="2026-01-01", alerta=10, acao=20)
    r = _gravar(cliente, vigencia="2027-01-01", alerta=100, acao=200)
    nivel = _nivel(r.json(), "tanquinho", "ct", "alerta")
    assert nivel["vigente"]["valor"] == 10 and len(nivel["historico"]) == 2


def test_mesma_vigencia_e_recusada_com_409_e_nada_e_sobrescrito(cliente, logado):
    logado()
    _gravar(cliente, alerta=10, acao=20)
    r = _gravar(cliente, alerta=12, acao=24)
    assert r.status_code == 409 and "use outra data" in r.json()["detail"]
    nivel = _nivel(cliente.get("/admin/limites").json(), "tanquinho", "ct", "alerta")
    assert nivel["vigente"]["valor"] == 10 and len(nivel["historico"]) == 1
    # só um dos níveis repetido também recusa, e o outro nível não é gravado pela metade
    assert _gravar(cliente, alerta=None, acao=30).status_code == 409
    assert _nivel(cliente.get("/admin/limites").json(), "tanquinho", "ct", "acao")["vigente"]["valor"] == 20
    assert _gravar(cliente, vigencia="2026-12-02", alerta=12, acao=24).status_code == 200  # outra data vale


def test_pode_gravar_so_o_alerta_ou_so_a_acao(cliente, logado):
    logado()
    r = _gravar(cliente, analise="swab_srk", parametro="bl", alerta=None, acao=7)
    assert r.status_code == 200
    assert _nivel(r.json(), "swab_srk", "bl", "alerta")["vigente"] is None
    assert _nivel(r.json(), "swab_srk", "bl", "acao")["vigente"]["valor"] == 7


@pytest.mark.parametrize(
    "campos",
    [{"alerta": -1}, {"acao": -0.01}, {"alerta": "abc"}, {"alerta": None, "acao": None}, {"alerta": 30, "acao": 20},
     {"vigencia": "2019-12-31"}, {"vigencia": "2028-01-01"}, {"vigencia": "ontem"}, {"alerta": 1e12}, {"analise": "outra"},
     {"parametro": "ph"}],
)
def test_entradas_invalidas_sao_recusadas_e_nada_e_gravado(cliente, logado, campos):
    logado()
    assert _gravar(cliente, **campos).status_code == 422
    limites = cliente.get("/admin/limites").json()
    assert all(n["historico"] == [] for a in limites["analises"] for p in a["parametros"] for n in p["niveis"])


def test_acao_menor_que_o_alerta_vigente_tambem_e_recusada(cliente, logado):
    logado()
    _gravar(cliente, alerta=50, acao=80)
    assert _gravar(cliente, alerta=None, acao=40, vigencia="2026-12-02").status_code == 422


def test_valor_decimal_e_aceito_e_so_com_duas_casas(cliente, logado):
    logado()
    r = _gravar(cliente, alerta=0.5, acao=1.25)
    assert _nivel(r.json(), "tanquinho", "ct", "acao")["vigente"]["valor"] == 1.25
