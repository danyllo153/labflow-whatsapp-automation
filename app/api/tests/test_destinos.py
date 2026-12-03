"""N16 (migration 133): cadastro de Destinos e analises extras por destino. So DESTINO A / DESTINO B (repositorio publico)."""

import pytest

from labflow_api.destinos_analises import RegraDestino, analises_extras

SENHA = "Senha-de-teste-1"
URL = "/navios/destinos"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


def _novo(cliente, nome="DESTINO A", cor="#00AA00", grupo=None, tab=False):
    return cliente.post(URL, json={"nome": nome, "cor": cor, "grupo": grupo, "tab_individual": tab})


def test_permissoes(cliente, logado):
    logado("Consultor")
    assert cliente.get(URL).status_code == 200
    assert _novo(cliente).status_code == 403
    logado("Coletor")
    assert cliente.get(URL).status_code == 200 and _novo(cliente).status_code == 201
    cliente.cookies.clear()
    assert cliente.get(URL).status_code == 401 and _novo(cliente, "DESTINO B").status_code == 401
    logado("Analista")
    assert [d["nome"] for d in cliente.get(URL).json()] == ["DESTINO A"]


def test_incluir_editar_desativar(cliente, logado):
    logado()
    [d] = _novo(cliente, grupo="EUA", tab=True).json()
    assert d["exige_howard"] is True and d["tab_individual"] is True and d["cor"] == "#00aa00" and d["ativo"] is True
    r = cliente.put(f"{URL}/{d['id']}", json={"nome": "DESTINO B", "cor": "#112233", "grupo": None, "tab_individual": False})
    assert r.status_code == 200 and r.json()[0]["nome"] == "DESTINO B" and r.json()[0]["exige_howard"] is False
    assert cliente.put(f"{URL}/{d['id']}/ativo", json={"ativo": False}).json()[0]["ativo"] is False
    assert cliente.put(f"{URL}/999999/ativo", json={"ativo": False}).status_code == 404
    assert cliente.put(f"{URL}/999999", json={"nome": "X", "cor": "#112233"}).status_code == 404


def test_nome_duplicado_recusado_mesmo_com_outra_caixa(cliente, logado):
    logado()
    assert _novo(cliente).status_code == 201
    assert _novo(cliente, "destino a").status_code == 409
    [_, b] = _novo(cliente, "DESTINO B").json()
    r = cliente.put(f"{URL}/{b['id']}", json={"nome": "Destino A", "cor": "#112233"})
    assert r.status_code == 409
    assert len(cliente.get(URL).json()) == 2


@pytest.mark.parametrize("cor", ["red", "#12345", "#1234567", "#GGGGGG", "url(x)", "#112233; x", "#112233\n", "", "expression(1)"])
def test_cor_fora_de_rrggbb_recusada(cliente, logado, cor):
    logado()
    assert _novo(cliente, cor=cor).status_code == 422
    assert cliente.get(URL).json() == []


@pytest.mark.parametrize("nome", ["<script>alert(1)</script>", "A<b>", "   ", "", "x" * 61, "linha\nquebrada"])
def test_nome_ruim_recusado(cliente, logado, nome):
    logado()
    assert _novo(cliente, nome=nome).status_code == 422
    assert _novo(cliente, grupo="<img src=x>").status_code == 422
    assert cliente.get(URL).json() == []


def test_banco_recusa_cor_e_nome_ruins(conexao):
    uid = conexao.execute("INSERT INTO usuarios (telefone, nome, cargo) VALUES ('55000000008099','t','Admin') RETURNING id").fetchone()[0]
    for nome, cor in (("OK", "azul"), ("<b>", "#112233"), ("", "#112233")):
        with pytest.raises(Exception):
            with conexao.transaction():
                conexao.execute("INSERT INTO app.navio_destinos (nome, cor, criado_por) VALUES (%s,%s,%s)", (nome, cor, uid))


def test_app_so_altera_as_colunas_permitidas(cliente, conexao, logado):
    logado()
    [d] = _novo(cliente).json()
    conexao.execute("SET ROLE labflow_app_web")
    try:
        for coluna, valor in (("criado_por", 1), ("criado_em", "2020-01-01"), ("id", 99)):
            with pytest.raises(Exception):
                with conexao.transaction():
                    conexao.execute(f"UPDATE app.navio_destinos SET {coluna} = %s WHERE id = %s", (valor, d["id"]))
        with pytest.raises(Exception):
            with conexao.transaction():
                conexao.execute("DELETE FROM app.navio_destinos WHERE id = %s", (d["id"],))
    finally:
        conexao.execute("RESET ROLE")


# ---- analises extras (funcao pura)
A = RegraDestino(grupo=None, tab_individual=False)
EUA = RegraDestino(grupo="EUA")
DESTINO_TAB = RegraDestino(tab_individual=True)


def test_nfc_nunca_recebe_extras():
    for regra in (A, EUA, DESTINO_TAB, RegraDestino("EUA", True), None):
        for item in ("129", 129, " 129 ", 129.0):
            assert analises_extras(regra, item) == []


def test_fcoj_coliformes_sempre():
    assert analises_extras(A, "2033") == ["Coliformes"]
    assert analises_extras(None, "2033") == ["Coliformes"]  # destino desconhecido


def test_fcoj_howard_so_para_grupo_eua():
    assert analises_extras(EUA, "2033") == ["Coliformes", "Howard"]
    assert analises_extras(RegraDestino(grupo=" eua "), "2033") == ["Coliformes", "Howard"]
    assert analises_extras(RegraDestino(grupo="EUROPA"), "2033") == ["Coliformes"]


def test_tab_individual_so_com_a_flag_e_sem_tab_automatico():
    assert analises_extras(DESTINO_TAB, "2033") == ["Coliformes", "TAB individual"]
    assert analises_extras(RegraDestino("EUA", True), 2202) == ["Coliformes", "Howard", "TAB individual"]
    assert "TAB individual" not in analises_extras(EUA, "2033")
