"""Modelos de laudo que vêm no pacote da Lite (dados/modelos/<nome>.pdf): entram só se faltarem. PDFs fictícios gerados aqui."""

import io

import pytest
from reportlab.lib.pagesizes import A4, landscape
from reportlab.pdfgen import canvas

from labflow_api import modelos_do_pacote as mp


def _pdf(tamanho=A4, paginas=1) -> bytes:
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=tamanho)
    for i in range(paginas):
        c.drawString(40, 40, f"Modelo fictício {i}")
        c.showPage()
    c.save()
    return saida.getvalue()


@pytest.fixture
def admin(conexao):
    return conexao.execute(
        "INSERT INTO usuarios (telefone, nome, cargo) VALUES ('5500000007701', 'Admin (teste)', 'Admin') RETURNING id"
    ).fetchone()[0]


def _no_banco(conexao, nome):
    return conexao.execute("SELECT pdf FROM app.modelos_documento WHERE nome = %s", (nome,)).fetchone()


def test_carrega_quando_esta_vazio(conexao, admin, tmp_path):
    (tmp_path / "laudo-esterilizacao.pdf").write_bytes(_pdf())
    (tmp_path / "nfc-tanques.pdf").write_bytes(_pdf(landscape(A4)))
    (tmp_path / "material-asseptico.pdf").write_bytes(_pdf(paginas=2))  # folha extra vazia? tem texto: recusa
    gravados = mp.carregar(conexao, tmp_path)
    assert sorted(gravados) == ["laudo-esterilizacao", "nfc-tanques"]
    assert _no_banco(conexao, "laudo-esterilizacao") and _no_banco(conexao, "nfc-tanques")
    assert _no_banco(conexao, "material-asseptico") is None
    # idempotente
    assert mp.carregar(conexao, tmp_path) == []


def test_nao_substitui_modelo_ja_enviado(conexao, admin, tmp_path):
    antigo = _pdf()
    conexao.execute("INSERT INTO app.modelos_documento (nome, pdf, enviado_por) VALUES ('howard', %s, %s)", (antigo, admin))
    (tmp_path / "howard.pdf").write_bytes(_pdf(paginas=1) + b"\n% outro")
    assert mp.carregar(conexao, tmp_path) == []
    assert bytes(_no_banco(conexao, "howard")[0]) == antigo


def test_nome_fora_da_lista_e_ignorado(conexao, admin, tmp_path):
    (tmp_path / "qualquer-coisa.pdf").write_bytes(_pdf())
    (tmp_path / "..%2fhoward.pdf").write_bytes(_pdf())
    (tmp_path / "HOWARD.PDF").write_bytes(_pdf())
    (tmp_path / "tab.txt").write_bytes(_pdf())
    assert mp.carregar(conexao, tmp_path) == []
    assert _no_banco(conexao, "qualquer-coisa") is None and _no_banco(conexao, "tab") is None


def test_pdf_invalido_ou_grande_nao_derruba(conexao, admin, tmp_path, monkeypatch):
    (tmp_path / "tab.pdf").write_bytes(b"isto nao e um pdf")
    (tmp_path / "coliformes.pdf").write_bytes(_pdf(landscape(A4)))  # deitado onde o laudo pede em pé
    (tmp_path / "howard.pdf").write_bytes(_pdf())
    monkeypatch.setattr(mp, "MAXIMO_DO_MODELO", 100)
    (tmp_path / "limpeza-superficies.pdf").write_bytes(_pdf())  # passa do teto
    monkeypatch.setattr(mp, "MAXIMO_DO_MODELO", 8_000_000)
    monkeypatch.setattr(mp, "_ler", lambda a: (_ for _ in ()).throw(ValueError("passa do teto de 8 MB")) if a.name == "limpeza-superficies.pdf" else a.read_bytes())
    assert mp.carregar(conexao, tmp_path) == ["howard"]
    for nome in ("tab", "coliformes", "limpeza-superficies"):
        assert _no_banco(conexao, nome) is None


def test_leitura_recusa_arquivo_acima_do_teto(tmp_path, monkeypatch):
    monkeypatch.setattr(mp, "MAXIMO_DO_MODELO", 50)
    arquivo = tmp_path / "tab.pdf"
    arquivo.write_bytes(b"%PDF" + b"0" * 100)
    with pytest.raises(ValueError):
        mp._ler(arquivo)


def test_sem_admin_adia(conexao, tmp_path):
    if conexao.execute("SELECT 1 FROM usuarios WHERE cargo = 'Admin'").fetchone():
        pytest.skip("o banco de teste já tem Admin")
    (tmp_path / "howard.pdf").write_bytes(_pdf())
    assert mp.carregar(conexao, tmp_path) == []


def test_ao_iniciar_so_na_lite(monkeypatch, tmp_path):
    chamadas = []
    monkeypatch.setattr(mp.banco, "conectar", lambda: chamadas.append(1) or (_ for _ in ()).throw(RuntimeError("não deveria")))
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))
    monkeypatch.delenv("LABFLOW_LITE", raising=False)  # Completa: não carrega
    mp.ao_iniciar()
    monkeypatch.setenv("LABFLOW_LITE", "0")
    mp.ao_iniciar()
    assert chamadas == []
    monkeypatch.setenv("LABFLOW_LITE", "1")
    mp.ao_iniciar()  # a Lite tenta (e o erro do banco não derruba)
    assert chamadas == [1]


def test_lista_fixa_tem_os_21_modelos():
    assert set(mp.modelos_conhecidos()) == {
        "laudo-esterilizacao", "material-asseptico", "meios-cultura", "fluxo-laminar", "incubacao", "agua-processo",
        "limpeza-superficies", "agua-consumo-mensal", "agua-consumo-fq-Santos", "agua-consumo-fq-TMG",
        "agua-consumo-micro-Santos", "agua-consumo-micro-TMG", "tab", "coliformes", "howard", "nfc-tanques",
        "embarque-fcoj", "contra-embarque", "contra-recebimento", "recebimento-fcoj", "laudo-desvio",
    }


@pytest.mark.parametrize("caminho", ["/laudos/howard/modelo", "/material-asseptico/laudos/modelo"])
def test_put_do_modelo_recusa_pdf_acima_de_8mb(cliente, criar_pessoa, caminho):
    criar_pessoa(usuario="admin.modelo", cargo="Admin")
    assert cliente.post("/login", json={"usuario": "admin.modelo", "senha": "Senha-de-teste-1"}).status_code == 200
    r = cliente.put(caminho, content=b"%PDF" + b"0" * 8_000_000)
    assert r.status_code == 422 and "8 MB" in r.json()["detail"]
