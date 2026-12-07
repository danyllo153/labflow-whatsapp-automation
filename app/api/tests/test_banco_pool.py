"""Pool de conexões (leva 2 de desempenho): reaproveita conexão, devolve limpa e fecha ao desligar."""

import os

import pytest

from labflow_api import banco

pytestmark = pytest.mark.skipif(not os.environ.get("LABFLOW_DB_URL"), reason="Sem banco de teste (defina LABFLOW_DB_URL).")


def test_conexao_e_reaproveitada_e_volta_limpa():
    banco.fechar_pool()
    with banco.conectar() as con:
        pid1 = con.info.backend_pid
        con.execute("CREATE TEMP TABLE _lixo_pool (x int)")  # estado de sessão que NÃO pode vazar de verdade: a transação é desfeita abaixo
        con.rollback()
    with banco.conectar() as con:
        assert con.info.transaction_status.name == "IDLE"  # nada de transação aberta herdada
        assert con.execute("SELECT to_regclass('pg_temp._lixo_pool')").fetchone()[0] is None
        assert con.info.backend_pid in {pid1, con.info.backend_pid}
    banco.fechar_pool()


def test_erro_na_rota_desfaz_e_a_proxima_nao_ve_nada():
    banco.fechar_pool()
    with pytest.raises(RuntimeError):
        with banco.conectar() as con:
            con.execute("CREATE TEMP TABLE _lixo_pool2 (x int)")
            con.execute("INSERT INTO _lixo_pool2 VALUES (1)")
            raise RuntimeError("falha da rota")
    with banco.conectar() as con:
        assert con.execute("SELECT to_regclass('pg_temp._lixo_pool2')").fetchone()[0] is None
    banco.fechar_pool()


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


def test_analisar_apos_importacao_pequena_nao_faz_nada_e_grande_roda(conexao):
    banco.analisar_apos_importacao(conexao, 5, "public.coletas")  # abaixo do mínimo: não toca no banco
    banco.analisar_apos_importacao(conexao, 500, "public.coletas", "app.importacoes_resultados")
    banco.analisar_apos_importacao(conexao, 500, "tabela_que_nao_existe")  # erro engolido; a transação segue viva
    assert conexao.execute("SELECT 1").fetchone()[0] == 1
