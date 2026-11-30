"""Marca da instalação (Lite, spec 12): pasta com marca.json, logo.png e estilo.css. Valores fictícios."""

import json

import pytest
from fastapi.testclient import TestClient

from labflow_api import marca
from labflow_api.main import app

PNG_MINIMO = marca.ASSINATURA_PNG + b"\x00" * 16


@pytest.fixture
def pasta(tmp_path, monkeypatch):
    monkeypatch.setenv("LABFLOW_MARCA_DIR", str(tmp_path))
    marca.marca.cache_clear()
    yield tmp_path
    marca.marca.cache_clear()


def test_sem_pasta_fica_o_labflow(monkeypatch):
    monkeypatch.delenv("LABFLOW_MARCA_DIR", raising=False)
    marca.marca.cache_clear()
    resposta = TestClient(app).get("/marca")
    assert resposta.status_code == 200
    assert resposta.json() == {"nome": "LabFlow", "cor_principal": None, "cor_secundaria": None, "logo": False, "estilo": False}
    assert TestClient(app).get("/marca/logo.png").status_code == 404
    assert TestClient(app).get("/marca/estilo.css").status_code == 404
    marca.marca.cache_clear()


def test_marca_completa(pasta):
    (pasta / "marca.json").write_text(
        json.dumps({"nome": "Laboratório Exemplo", "cor_principal": "#0A7C4A", "cor_secundaria": "#123"}), encoding="utf-8"
    )
    (pasta / "logo.png").write_bytes(PNG_MINIMO)
    (pasta / "estilo.css").write_text(".marca-nome { letter-spacing: 1px; }", encoding="utf-8")
    cliente = TestClient(app)
    assert cliente.get("/marca").json() == {
        "nome": "Laboratório Exemplo", "cor_principal": "#0a7c4a", "cor_secundaria": "#123", "logo": True, "estilo": True,
    }
    logo = cliente.get("/marca/logo.png")
    assert logo.headers["content-type"] == "image/png" and logo.content == PNG_MINIMO
    assert "letter-spacing" in cliente.get("/marca/estilo.css").text


def test_cada_arquivo_errado_e_ignorado_sozinho(pasta):
    (pasta / "marca.json").write_text(json.dumps({"nome": "  Exemplo  ", "cor_principal": "verde", "cor_secundaria": "#1e283d"}))
    (pasta / "logo.png").write_bytes(b"GIF89a nao e png")
    m = marca.carregar(pasta)
    assert (m.nome, m.cor_principal, m.cor_secundaria, m.logo) == ("Exemplo", None, "#1e283d", None)


def test_json_quebrado_nao_impede_o_resto(pasta):
    (pasta / "marca.json").write_text("{ nome: sem aspas }")
    (pasta / "logo.png").write_bytes(PNG_MINIMO)
    m = marca.carregar(pasta)
    assert m.nome == "LabFlow" and m.logo == PNG_MINIMO


def test_limites_de_tamanho(pasta):
    (pasta / "marca.json").write_text(json.dumps({"nome": "X" * 200}))
    (pasta / "logo.png").write_bytes(PNG_MINIMO + b"\x00" * marca.LOGO_MAXIMO)
    (pasta / "estilo.css").write_bytes(b"a" * (marca.ESTILO_MAXIMO + 1))
    m = marca.carregar(pasta)
    assert len(m.nome) == marca.TAMANHO_NOME and m.logo is None and m.estilo is None


SVG_MINIMO = b'<?xml version="1.0"?>\n<svg xmlns="http://www.w3.org/2000/svg" width="10" height="10"><rect width="10" height="10" fill="#fff"/></svg>'


def test_logo_branca_svg_vai_para_o_menu_azul(pasta):
    (pasta / "logo-branco.svg").write_bytes(SVG_MINIMO)
    cliente = TestClient(app)
    assert cliente.get("/marca").json()["logo_branco"] is True
    resposta = cliente.get("/marca/logo-branco")
    assert resposta.status_code == 200 and resposta.headers["content-type"] == "image/svg+xml" and resposta.content == SVG_MINIMO
    assert "sandbox" in resposta.headers["content-security-policy"] and resposta.headers["x-content-type-options"] == "nosniff"


def test_logo_branca_png_e_aceita_e_svg_tem_prioridade(pasta):
    (pasta / "logo-branco.png").write_bytes(PNG_MINIMO)
    assert marca.carregar(pasta).logo_branco_tipo == "image/png"
    (pasta / "logo-branco.svg").write_bytes(SVG_MINIMO)
    assert marca.carregar(pasta).logo_branco_tipo == "image/svg+xml"


def test_logo_branca_errada_e_ignorada(pasta):
    (pasta / "logo-branco.svg").write_bytes(b"<html><script>alert(1)</script></html>")
    (pasta / "logo-branco.png").write_bytes(b"GIF89a nao e png")
    m = marca.carregar(pasta)
    assert m.logo_branco is None
    cliente = TestClient(app)
    assert "logo_branco" not in cliente.get("/marca").json()
    assert cliente.get("/marca/logo-branco").status_code == 404


def test_logo_branca_svg_grande_demais_e_ignorada(pasta):
    (pasta / "logo-branco.svg").write_bytes(SVG_MINIMO + b" " * marca.LOGO_BRANCO_SVG_MAXIMO)
    assert marca.carregar(pasta).logo_branco is None


def test_so_nome_janela_na_lite_vira_o_nome_da_marca(pasta, monkeypatch):
    """Sem marca.json, o nome-janela.txt vale em GET /marca (nome e nome_janela); sem ele, LabFlow."""
    from fastapi.testclient import TestClient

    from labflow_api import marca as modulo
    from labflow_api.main import app

    monkeypatch.setenv("LABFLOW_LITE", "1")
    monkeypatch.setenv("LABFLOW_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("LABFLOW_MARCA_DIR", str(pasta))
    modulo.marca.cache_clear()
    from tests.clientes import cliente_http

    c = cliente_http("http://127.0.0.1:8765", porta=5)
    assert c.get("/marca").json()["nome"] == "LabFlow"
    (pasta / "nome-janela.txt").write_text("Empresa X Lab", encoding="utf-8")
    corpo = c.get("/marca").json()
    assert corpo["nome"] == "Empresa X Lab" and corpo["nome_janela"] == "Empresa X Lab"
    modulo.marca.cache_clear()
