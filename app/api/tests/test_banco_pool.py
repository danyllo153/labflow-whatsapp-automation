"""Pool de conexões (leva 2 de desempenho): reaproveita conexão, devolve limpa e fecha ao desligar."""

import os

import pytest

from labflow_api import banco

pytestmark = pytest.mark.skipif(not os.environ.get("LABFLOW_DB_URL"), reason="Sem banco de teste (defina LABFLOW_DB_URL).")


@pytest.fixture
def pool_de_1(monkeypatch):
    """Pool com uma conexão só (min=max=1) e espera curta, para provar reaproveitamento, limpeza e timeout."""
    banco.fechar_pool()
    monkeypatch.setattr(banco, "_TAMANHO_MIN", 1)
    monkeypatch.setattr(banco, "_TAMANHO_MAX", 1)
    monkeypatch.setattr(banco, "_ESPERA_S", 0.5)
    yield
    banco.fechar_pool()


def test_conexao_e_reaproveitada(pool_de_1):
    with banco.conectar() as con:
        pid1 = con.info.backend_pid
    with banco.conectar() as con:
        assert con.info.backend_pid == pid1  # a mesma conexão voltou do pool, não abriu outra
        assert con.info.transaction_status.name == "IDLE"


def test_estado_de_sessao_nao_vaza_para_a_proxima_conexao(pool_de_1):
    with banco.conectar() as con:
        pid1 = con.info.backend_pid
        con.execute("SET application_name = 'vazou'")
        con.execute("CREATE TEMP TABLE _lixo_pool (x int)")
    # saiu do `with`: COMMIT feito, então o SET e a TEMP TABLE valem na sessão e só o reset do pool os apaga
    with banco.conectar() as con:
        assert con.info.backend_pid == pid1  # prova que é a mesma sessão, já limpa
        assert con.execute("SELECT current_setting('application_name')").fetchone()[0] != "vazou"
        assert con.execute("SELECT to_regclass('pg_temp._lixo_pool')").fetchone()[0] is None


def test_erro_na_rota_desfaz_e_a_proxima_nao_ve_nada(pool_de_1):
    with pytest.raises(RuntimeError):
        with banco.conectar() as con:
            con.execute("CREATE TEMP TABLE _lixo_pool2 (x int)")
            raise RuntimeError("falha da rota")
    with banco.conectar() as con:
        assert con.execute("SELECT to_regclass('pg_temp._lixo_pool2')").fetchone()[0] is None


def test_pool_esgotado_vira_503_generico(pool_de_1):
    from fastapi import FastAPI
    from fastapi.testclient import TestClient
    from psycopg_pool import PoolTimeout

    from labflow_api.main import app as app_real

    mini = FastAPI()  # app de teste com o MESMO handler do app real, para não depender de rota de tela
    mini.add_exception_handler(PoolTimeout, app_real.exception_handlers[PoolTimeout])

    @mini.get("/x")
    def x():
        with banco.conectar():
            return {}

    with banco.conectar():  # segura a única conexão do pool
        r = TestClient(mini).get("/x")
    assert r.status_code == 503
    assert r.json() == {"detail": "Sistema ocupado. Tente de novo em instantes."}


def test_sem_estado_de_papel_entre_requisicoes():
    banco.fechar_pool()
    with banco.conectar() as a:
        usuario = a.execute("SELECT current_user").fetchone()[0]
        assert a.execute("SELECT current_setting('search_path')").fetchone()[0] == "\"$user\", public"
    with banco.conectar() as b:
        assert b.execute("SELECT current_user").fetchone()[0] == usuario
    banco.fechar_pool()


def test_pool_e_preguicoso_e_fechar_e_seguro():
    banco.fechar_pool()
    assert banco._pool is None
    banco.fechar_pool()  # duas vezes não dá erro
    with banco.conectar():
        assert banco._pool is not None
    banco.fechar_pool()
    assert banco._pool is None
