"""Desvio concluído no app entra sozinho no Histórico e na aba Laudo, e excluir o desvio (Lixeira) o esconde (migration 153).
Dados FICTÍCIOS (tanque 9951, terra)."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"
HIST = "/paginas/desvios-historico"
LAUDOS = "/paginas/desvios-analise"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.desvapp"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _desvio_de_drop_aberto(cliente, hoje, tanque="9951") -> int:
    pedido = {"origem": "terra", "tipo_tt": "previa", "tanques": tanque, "data": str(hoje - timedelta(days=16)), "previa": False}
    assert cliente.post("/analises/tanques/coleta", json=pedido).status_code == 200
    d10 = next(d for d in cliente.get("/analises/drops", params={"busca": tanque}).json()["pendentes"] if d["tanque"] == tanque and d["drop"] == "D10")
    assert cliente.post("/analises/drops/desvio", json={"drop_id": d10["drop_id"]}).status_code == 200
    return cliente.get("/analises/desvios", params={"busca": tanque}).json()["abertos_drop"][0]["desvio_id"]


def _fechar(cliente, desvio_id, temperaturas=(13,)):
    r = cliente.post(f"/analises/drops/desvio/{desvio_id}/fechar", json={"temperaturas": list(temperaturas)})
    assert r.status_code == 200, r.text


def _no_historico(cliente, tanque="9951"):
    return [i for i in cliente.get(HIST).json()["itens"] if i["tanque_terra"] == tanque]


def _laudos(cliente, tanque="9951"):
    return [d for d in cliente.get(LAUDOS).json()["finalizados"] if d["tq_tmg"] == tanque]


def test_concluir_desvio_de_drop_gera_laudo_e_entra_no_historico(cliente, logado, hoje):
    uid = logado()
    id_ = _desvio_de_drop_aberto(cliente, hoje)
    assert _no_historico(cliente) == [] and _laudos(cliente) == []  # aberto ainda não tem laudo
    _fechar(cliente, id_)

    [linha] = _no_historico(cliente)
    assert linha["situacao"] == "Concluído" and linha["origem_tipo"] == "drop" and linha["origem_id"] == id_
    assert linha["data_ocorrencia"] == str(hoje) and "9951" in linha["ocorrencia"] and "13 °C" in (linha["acao_corretiva"] or "")
    assert cliente.get(HIST).json()["itens"][0]["id"] == linha["id"]  # a data mais nova fica no topo
    pdf = cliente.get(f"{HIST}/laudo/historico/{linha['id']}")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")

    [laudo] = _laudos(cliente)
    assert laudo["situacao"] == "finalizado" and laudo["analista_id"] == uid and "13 °C" in laudo["conclusao"] and laudo["analises"].startswith("D10")
    assert cliente.get(f"{LAUDOS}/{laudo['id']}/pdf").status_code == 200

    # abrir as telas de novo não duplica
    cliente.get(HIST), cliente.get(LAUDOS)
    assert len(_no_historico(cliente)) == 1 and len(_laudos(cliente)) == 1


def test_desvio_ja_concluido_sem_laudo_ganha_na_proxima_vez_que_a_tela_abre(cliente, logado, conexao, hoje):
    quem = logado()
    id_ = _desvio_de_drop_aberto(cliente, hoje, "9952")
    # fecha por fora do app (como o bot): sem passar pela rota, o laudo não nasce na hora
    conexao.execute("RESET ROLE")
    conexao.execute("SELECT fechar_desvio_drop(%s, %s, %s)", (quem, id_, [7]))
    conexao.execute("SET ROLE labflow_app_web")
    assert conexao.execute("SELECT count(*) FROM app.desvios_importados WHERE origem_tipo = 'drop' AND origem_id = %s", (id_,)).fetchone()[0] == 0
    assert len(_no_historico(cliente, "9952")) == 1 and len(_laudos(cliente, "9952")) == 1


@pytest.mark.parametrize("cargo", ["Admin", "Analista", "Consultor", "Coletor"])
def test_excluir_desvio_some_das_listas_vai_para_a_lixeira_e_volta(cliente, logado, hoje, cargo):
    logado("Analista")  # quem abre o desvio
    id_ = _desvio_de_drop_aberto(cliente, hoje, "9953")
    if cargo != "Analista":
        logado(cargo)  # quem exclui: qualquer cargo (a mesma regra da Lixeira)
    assert cliente.get("/lixeira/previa", params={"tipo": "desvios_drop", "id": id_}).status_code == 200  # a confirmação da tela
    r = cliente.post("/lixeira/excluir", json={"tipo": "desvios_drop", "id": id_})
    assert r.status_code == 201 and r.json()["rotulo"].startswith("Desvio de drop")
    assert cliente.get("/analises/desvios", params={"busca": "9953"}).json()["abertos_drop"] == []
    if cargo != "Coletor":  # o Coletor não vê as páginas de dados
        assert cliente.get("/paginas/desvios", params={"tanque": "9953"}).json()["linhas"] == []
    [item] = [i for i in cliente.get("/lixeira").json()["itens"] if i["tipo"] == "desvios_drop"]
    assert item["excluido_por"]  # quem excluiu fica guardado

    assert cliente.post(f"/lixeira/{item['id']}/restaurar").status_code == 200
    assert [d["desvio_id"] for d in cliente.get("/analises/desvios", params={"busca": "9953"}).json()["abertos_drop"]] == [id_]


def test_excluir_exige_login_e_tipo_da_lista(cliente):
    assert cliente.post("/lixeira/excluir", json={"tipo": "desvios_drop", "id": 1}).status_code == 401


def test_excluir_desvio_concluido_tira_do_historico_do_laudo_e_dos_resultados(cliente, logado, hoje):
    logado()
    id_ = _desvio_de_drop_aberto(cliente, hoje, "9954")
    _fechar(cliente, id_)
    assert len(_no_historico(cliente, "9954")) == 1 and len(_laudos(cliente, "9954")) == 1
    linhas = [l for l in cliente.get("/paginas/desvios", params={"tanque": "9954"}).json()["linhas"]]
    assert len(linhas) == 1 and linhas[0]["desvio_id"] == id_ and linhas[0]["tipo"] == "Drop"  # o id que a tela usa para excluir
    total_laudos = cliente.get(LAUDOS).json()["total_finalizados"]

    assert cliente.post("/lixeira/excluir", json={"tipo": "desvios_drop", "id": id_}).status_code == 201
    assert _no_historico(cliente, "9954") == [] and _laudos(cliente, "9954") == []
    assert cliente.get(LAUDOS).json()["total_finalizados"] == total_laudos - 1
    assert cliente.get("/paginas/desvios", params={"tanque": "9954"}).json()["linhas"] == []

    [item] = [i for i in cliente.get("/lixeira").json()["itens"] if i["tipo"] == "desvios_drop"]
    assert cliente.post(f"/lixeira/{item['id']}/restaurar").status_code == 200
    assert len(_no_historico(cliente, "9954")) == 1 and len(_laudos(cliente, "9954")) == 1  # voltou, sem laudo em dobro


def test_trava_ocupada_pula_a_geracao_sem_esperar(cliente, logado, conexao, hoje):
    import os

    import psycopg

    from labflow_api import desvios_do_app

    logado()
    id_ = _desvio_de_drop_aberto(cliente, hoje, "9955")
    conexao.execute("RESET ROLE")
    quem = conexao.execute("SELECT usuario_id FROM app.credenciais ORDER BY usuario_id DESC LIMIT 1").fetchone()[0]
    conexao.execute("SELECT fechar_desvio_drop(%s, %s, %s)", (quem, id_, [7]))
    conexao.execute("SET ROLE labflow_app_web")
    with psycopg.connect(os.environ["LABFLOW_DB_URL"]) as outra:  # outro pedido segurando a trava
        outra.execute("SELECT pg_advisory_lock(%s)", (desvios_do_app.TRAVA,))
        try:
            assert desvios_do_app.sincronizar(conexao) == 0  # não espera e não gera
            assert conexao.execute("SELECT count(*) FROM app.desvios_importados WHERE origem_tipo = 'drop' AND origem_id = %s", (id_,)).fetchone()[0] == 0
        finally:
            outra.execute("SELECT pg_advisory_unlock(%s)", (desvios_do_app.TRAVA,))
    assert desvios_do_app.sincronizar(conexao) >= 1  # solta a trava, gera
    assert len(_no_historico(cliente, "9955")) == 1


def test_banco_de_teste_tem_o_fuso_de_sao_paulo_como_o_servidor(conexao):
    """CURRENT_DATE nas funções do banco (abrir/fechar desvio) é o "hoje" de Brasília, mesmo às 23h50 de lá (02h50 UTC do dia seguinte)."""
    assert conexao.execute("SHOW timezone").fetchone()[0] == "America/Sao_Paulo"
    dia = conexao.execute(
        "SELECT (timestamptz '2026-12-11 02:50+00' AT TIME ZONE 'America/Sao_Paulo')::date, "
        "(SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date = CURRENT_DATE)"
    ).fetchone()
    assert str(dia[0]) == "2026-12-10" and dia[1] is True  # 23h50 de 10/12 em SP, não 11/12
