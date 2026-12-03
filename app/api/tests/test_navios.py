"""Navios › Nossos navios (tarefa N03, migration 130). Só "Navio Exemplo" e dados fictícios."""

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


def test_criar_e_listar(cliente, logado):
    logado()
    r = cliente.post("/navios", json={"nome": "  navio   exemplo  "})
    assert r.status_code == 201
    assert r.json()["nome"] == "NAVIO EXEMPLO" and r.json()["ativo"] is True
    assert [n["nome"] for n in cliente.get("/navios").json()] == ["NAVIO EXEMPLO"]


def test_nome_duplicado_recusado(cliente, logado):
    logado()
    assert cliente.post("/navios", json={"nome": "Navio Exemplo"}).status_code == 201
    assert cliente.post("/navios", json={"nome": "NAVIO EXEMPLO"}).status_code == 409


def test_nome_perigoso_ou_grande_recusado(cliente, logado):
    logado()
    assert cliente.post("/navios", json={"nome": "<script>alert(1)</script>"}).status_code == 422
    assert cliente.post("/navios", json={"nome": "A" * 200}).status_code == 422
    assert cliente.post("/navios", json={"nome": "   "}).status_code == 422
    assert cliente.post("/navios", json={"nome": 5}).status_code == 422
    assert cliente.get("/navios").json() == []


def test_renomear_guarda_o_nome_antigo(cliente, logado):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Exemplo"}).json()["id"]
    r = cliente.patch(f"/navios/{nid}", json={"nome": "Navio Exemplo II"})
    assert r.status_code == 200
    assert r.json()["nome"] == "NAVIO EXEMPLO II"
    assert r.json()["nomes_antigos"] == [{"nome": "NAVIO EXEMPLO", "ate": "2026-12-02"}]
    # o nome antigo continua ocupado: ninguém cadastra outro navio com ele
    assert cliente.post("/navios", json={"nome": "Navio Exemplo"}).status_code == 409
    # voltar ao nome antigo do mesmo navio funciona e tira o nome de "antigos"
    volta = cliente.patch(f"/navios/{nid}", json={"nome": "Navio Exemplo"}).json()
    assert volta["nome"] == "NAVIO EXEMPLO" and [a["nome"] for a in volta["nomes_antigos"]] == ["NAVIO EXEMPLO II"]
    assert cliente.patch(f"/navios/{nid}", json={"nome": "Navio Exemplo II"}).json()["nomes_antigos"] == [{"nome": "NAVIO EXEMPLO", "ate": "2026-12-02"}]
    # renomear para um nome de outro navio é recusado
    outro = cliente.post("/navios", json={"nome": "Navio Teste"}).json()["id"]
    assert cliente.patch(f"/navios/{outro}", json={"nome": "navio exemplo ii"}).status_code == 409


def test_desativado_some_do_seletor_mas_continua_listado(cliente, logado):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Exemplo"}).json()["id"]
    assert cliente.patch(f"/navios/{nid}", json={"ativo": False}).json()["ativo"] is False
    assert cliente.get("/navios", params={"so_ativos": "true"}).json() == []
    assert [n["nome"] for n in cliente.get("/navios").json()] == ["NAVIO EXEMPLO"]
    assert cliente.patch(f"/navios/{nid}", json={"ativo": True}).json()["ativo"] is True


def test_patch_sem_nada_e_navio_inexistente(cliente, logado):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Exemplo"}).json()["id"]
    assert cliente.patch(f"/navios/{nid}", json={}).status_code == 422
    assert cliente.patch("/navios/999999", json={"ativo": False}).status_code == 404


def test_apelidos_aparecem(cliente, logado, conexao):
    logado()
    conexao.execute("INSERT INTO navio_apelidos (apelido, nome) VALUES ('EXEMPLO', 'NAVIO EXEMPLO')")
    cliente.post("/navios", json={"nome": "Navio Exemplo"})
    assert cliente.get("/navios").json()[0]["apelidos"] == ["EXEMPLO"]
    assert cliente.post("/navios", json={"nome": "Exemplo"}).status_code == 409  # apelido de outro nome


def test_sem_login_e_permissoes(cliente, logado):
    logado("Consultor")
    assert cliente.get("/navios").status_code == 200  # consulta
    assert cliente.post("/navios", json={"nome": "Navio Exemplo"}).status_code == 403  # consultor não cadastra
    cliente.cookies.clear()
    assert cliente.get("/navios").status_code == 401
    assert cliente.post("/navios", json={"nome": "Navio Exemplo"}).status_code == 401
    logado("Analista")  # a mesma permissão das coletas: não é a de configurar turnos
    assert cliente.post("/navios", json={"nome": "Navio Exemplo"}).status_code == 201
