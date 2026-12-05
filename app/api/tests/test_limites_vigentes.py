"""Rota de leitura do limite vigente (CT-C6, S5). Números FICTÍCIOS, só nos testes."""

from datetime import datetime

import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 12, 2, 10, 0, tzinfo=FUSO))


def _logar(cliente, criar_pessoa, cargo):
    usuario = f"{cargo.lower()}.teste"
    criar_pessoa(usuario=usuario, cargo=cargo)
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200


def _gravar(cliente, vigencia, alerta, acao, analise="tanquinho"):
    corpo = {"analise": analise, "parametro": "ct", "vigencia": vigencia, "alerta": alerta, "acao": acao}
    assert cliente.put("/admin/limites", json=corpo).status_code == 200


def test_sem_limite_cadastrado_vem_tudo_nulo(cliente, criar_pessoa):
    _logar(cliente, criar_pessoa, "Analista")
    r = cliente.get("/fcoj-micro/limites-vigentes")
    assert r.status_code == 200
    assert r.json()["tanquinho"]["ct"] == {"alerta": None, "acao": None}


def test_devolve_o_limite_que_valia_no_dia(cliente, criar_pessoa):
    _logar(cliente, criar_pessoa, "Admin")
    _gravar(cliente, "2026-11-01", 10, 15)
    _gravar(cliente, "2026-12-01", 12, 20)
    _gravar(cliente, "2026-12-01", 1, 2, analise="swab_srk")
    assert cliente.get("/fcoj-micro/limites-vigentes?dia=2026-11-15").json()["tanquinho"]["ct"] == {"alerta": 10.0, "acao": 15.0}
    j = cliente.get("/fcoj-micro/limites-vigentes?dia=2026-12-02").json()
    assert j["tanquinho"]["ct"] == {"alerta": 12.0, "acao": 20.0}
    assert j["swab_srk"]["ct"] == {"alerta": 1.0, "acao": 2.0}
    assert cliente.get("/fcoj-micro/limites-vigentes?dia=2026-10-01").json()["tanquinho"]["ct"] == {"alerta": None, "acao": None}


def test_sem_login_e_coletor_nao_leem(cliente, criar_pessoa):
    cliente.cookies.clear()
    assert cliente.get("/fcoj-micro/limites-vigentes").status_code == 401
    _logar(cliente, criar_pessoa, "Coletor")
    assert cliente.get("/fcoj-micro/limites-vigentes").status_code == 403


def test_data_invalida_e_recusada(cliente, criar_pessoa):
    _logar(cliente, criar_pessoa, "Analista")
    assert cliente.get("/fcoj-micro/limites-vigentes?dia=lixo").status_code == 422
