"""Reativar o navio/viagem: o navio volta no Embarque › Registrar e em Coletas › Tanque navio (e a migration 147 conserta o que ficou).

Os dois seletores usam as mesmas chamadas: GET /navios?so_ativos=true e GET /navios/viagens?navio_id=..&so_andamento=true.
Só NAVIO TESTE (repositório público).
"""

from pathlib import Path

import pytest

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.teste", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "analista.teste", "senha": SENHA}).status_code == 200


def _seletores(cliente, nid):
    """O que os dois seletores (Embarque e Coleta tanque navio) mostram: (nomes de navio, ids de viagem do navio)."""
    navios = [n["id"] for n in cliente.get("/navios", params={"so_ativos": "true"}).json()]
    viagens = [v["id"] for v in cliente.get("/navios/viagens", params={"navio_id": nid, "so_andamento": "true"}).json()]
    return navios, viagens


def test_desativar_some_e_reativar_volta_nos_dois_seletores(cliente, logado, com_revisao, conexao):
    vid = com_revisao("NAVIO TESTE", "190")
    nid = conexao.execute("SELECT navio_id FROM app.navio_viagens WHERE id = %s", (vid,)).fetchone()[0]
    assert _seletores(cliente, nid) == ([nid], [vid])
    assert cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").status_code == 200

    assert cliente.patch(f"/navios/{nid}", json={"ativo": False}).status_code == 200
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "encerrada"}).status_code == 200
    assert _seletores(cliente, nid) == ([], [])

    assert cliente.patch(f"/navios/{nid}", json={"ativo": True}).status_code == 200
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "em andamento"}).status_code == 200
    assert _seletores(cliente, nid) == ([nid], [vid])
    assert cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").status_code == 200


def test_reabrir_a_viagem_reativa_o_navio_desativado(cliente, logado, com_revisao, conexao):
    """O bug do cliente: reabriu a revisão/viagem, mas o navio seguia desativado e sumia dos seletores."""
    vid = com_revisao("NAVIO TESTE", "190")
    nid = conexao.execute("SELECT navio_id FROM app.navio_viagens WHERE id = %s", (vid,)).fetchone()[0]
    cliente.patch(f"/navios/{nid}", json={"ativo": False})
    cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "encerrada"})
    assert _seletores(cliente, nid) == ([], [])
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "em andamento"}).status_code == 200
    assert _seletores(cliente, nid) == ([nid], [vid])
    # encerrar não mexe no navio
    cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "encerrada"})
    assert [n["id"] for n in cliente.get("/navios", params={"so_ativos": "true"}).json()] == [nid]


def test_migration_147_reativa_so_navio_com_viagem_aberta_e_revisao(cliente, logado, com_revisao, conexao):
    v_aberta = com_revisao("NAVIO TESTE", "190")
    v_fechada = com_revisao("NAVIO TESTE FECHADO", "191")
    sem_rev = conexao.execute("INSERT INTO app.navios_nossos (nome, ativo) VALUES ('NAVIO TESTE SEM REVISAO', false) RETURNING id").fetchone()[0]
    conexao.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '192')", (sem_rev,))
    conexao.execute("UPDATE app.navio_viagens SET situacao = 'encerrada' WHERE id = %s", (v_fechada,))
    conexao.execute("UPDATE app.navios_nossos SET ativo = false")
    sql = (Path(__file__).parents[3] / "db" / "migrations" / "147_app_reativar_navio_viagem_aberta.sql").read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", "")
    for _ in range(2):  # idempotente
        conexao.execute(sql)
        ativos = {r[0] for r in conexao.execute("SELECT nome FROM app.navios_nossos WHERE ativo")}
        assert ativos == {"NAVIO TESTE"}
    assert v_aberta
