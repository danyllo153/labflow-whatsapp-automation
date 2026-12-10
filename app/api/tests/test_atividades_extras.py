"""Atividade extra (154): tarefa avulsa com prazo que o Admin dá a uma pessoa. Dados fictícios."""

from datetime import date, datetime, timedelta

import psycopg
import pytest

from labflow_api import rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"
URL = "/atividades-extras"


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT app.atividade_extra_hoje()").fetchone()[0]


@pytest.fixture(autouse=True)
def _agora_no_turno_da_manha(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 10, 22, 9, 0, tzinfo=FUSO))


@pytest.fixture
def entrar(cliente, criar_pessoa):
    """Cria a pessoa, entra com ela e (se pedido) a coloca no turno da manhã. Devolve o id."""

    def _entrar(usuario, cargo="Analista", no_turno=True):
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        if no_turno:
            assert cliente.post("/turno/entrar", json={"turno_id": 1}).status_code == 200
        return uid

    return _entrar


def _criar(cliente, uid, texto="Organizar a câmara fria", dias=30, inicio=None, hoje=None):
    corpo = {"usuario_id": uid, "texto": texto, "prazo": str((hoje or date.today()) + timedelta(days=dias))}
    if inicio:
        corpo["inicio"] = str(inicio)
    return cliente.post(URL, json=corpo)


def test_admin_cria_varias_para_a_mesma_pessoa_e_lista_em_pessoas(cliente, entrar, hoje):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    assert _criar(cliente, alvo, "Primeira", hoje=hoje).status_code == 201
    assert _criar(cliente, alvo, "Segunda", dias=7, hoje=hoje).status_code == 201
    lista = cliente.get(URL).json()["itens"]
    assert [a["texto"] for a in lista] == ["Segunda", "Primeira"]  # a de prazo mais perto primeiro
    assert {a["usuario_id"] for a in lista} == {alvo} and all(a["estado"] == "aberta" and a["pode_concluir"] for a in lista)
    assert lista[0]["dias_restantes"] == 7 and lista[1]["dias_restantes"] == 30 and not lista[0]["vencida"]


def test_so_admin_cria_edita_e_exclui(cliente, entrar, hoje):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    aid = _criar(cliente, alvo, hoje=hoje).json()["id"]
    for cargo in ("Analista", "Coletor", "Consultor"):
        entrar(f"{cargo.lower()}.teste", cargo=cargo, no_turno=False)
        assert _criar(cliente, alvo, hoje=hoje).status_code == 403
        assert cliente.get(URL).status_code == 403
        assert cliente.put(f"{URL}/{aid}", json={"texto": "x", "inicio": str(hoje), "prazo": str(hoje)}).status_code == 403
        assert cliente.delete(f"{URL}/{aid}").status_code == 403


def test_banco_recusa_quem_nao_e_admin_mesmo_chamando_a_funcao(conexao, criar_pessoa, hoje):
    alvo = criar_pessoa(usuario="pessoa.teste")
    analista = criar_pessoa(usuario="analista.teste", cargo="Analista")
    conexao.execute("SET ROLE labflow_app_web")
    try:
        with pytest.raises(psycopg.errors.RaiseException):
            with conexao.transaction():
                conexao.execute("SELECT app.atividade_extra_criar(%s, %s, 'x', %s, %s)", (analista, alvo, hoje, hoje))
        with pytest.raises(psycopg.errors.InsufficientPrivilege):  # o app só lê a tabela
            with conexao.transaction():
                conexao.execute("DELETE FROM app.atividades_extras")
        with pytest.raises(psycopg.errors.InsufficientPrivilege):
            with conexao.transaction():
                conexao.execute(
                    "INSERT INTO app.atividades_extras (usuario_id, texto, inicio, prazo) VALUES (%s, 'x', %s, %s)", (alvo, hoje, hoje)
                )
    finally:
        conexao.execute("RESET ROLE")


@pytest.mark.parametrize(
    "corpo,trecho",
    [
        ({"texto": "   ", "prazo": "2099-01-01"}, "Escreva"),
        ({"texto": "x" * 301, "prazo": "2099-01-01"}, None),  # a validação da API recusa antes do banco
        ({"texto": "ok", "inicio": "2099-02-01", "prazo": "2099-01-01"}, "data limite"),
    ],
)
def test_validacoes_do_formulario(cliente, entrar, corpo, trecho):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    r = cliente.post(URL, json={"usuario_id": alvo, **corpo})
    assert r.status_code == 422
    if trecho:
        assert trecho in r.json()["detail"]


def test_pessoa_inexistente_da_404(cliente, entrar, hoje):
    entrar("admin.teste", cargo="Admin", no_turno=False)
    assert _criar(cliente, 999999, hoje=hoje).status_code == 404


def test_turno_so_mostra_quem_esta_no_turno_e_so_depois_do_inicio(cliente, entrar, hoje):
    a = entrar("pessoa.teste")
    b = entrar("colega.teste")
    fora = entrar("fora.teste", no_turno=False)  # não está no turno
    entrar("admin.teste", cargo="Admin", no_turno=False)
    _criar(cliente, a, "Da pessoa", hoje=hoje)
    _criar(cliente, b, "Do colega", dias=3, hoje=hoje)
    _criar(cliente, fora, "De quem está fora", hoje=hoje)
    _criar(cliente, a, "Começa amanhã", inicio=hoje + timedelta(days=1), hoje=hoje)
    _criar(cliente, a, "Já vencida", inicio=hoje - timedelta(days=20), dias=-5, hoje=hoje)

    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "pessoa.teste", "senha": SENHA}).status_code == 200
    r = cliente.get(f"{URL}/turno").json()
    assert r["turno"] == "Manhã"
    por_texto = {i["texto"]: i for i in r["itens"]}
    assert set(por_texto) == {"Da pessoa", "Do colega", "Já vencida"}
    assert por_texto["Do colega"]["dias_restantes"] == 3 and por_texto["Do colega"]["sou_eu"] is False
    assert por_texto["Da pessoa"]["sou_eu"] is True
    assert por_texto["Já vencida"]["vencida"] is True and por_texto["Já vencida"]["dias_restantes"] < 0
    # quem está logado vê sempre as suas, mesmo sem estar no turno
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "fora.teste", "senha": SENHA}).status_code == 200
    assert "De quem está fora" in {i["texto"] for i in cliente.get(f"{URL}/turno").json()["itens"]}


def test_concluir_com_data_desfazer_e_historico(cliente, conexao, entrar, hoje):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    aid = _criar(cliente, alvo, inicio=hoje - timedelta(days=5), hoje=hoje).json()["id"]
    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "pessoa.teste", "senha": SENHA})
    cliente.post("/turno/entrar", json={"turno_id": 1})

    ontem = hoje - timedelta(days=1)
    assert cliente.post(f"{URL}/{aid}/concluir", json={"sanada_em": str(hoje + timedelta(days=1))}).status_code == 422  # futuro
    assert cliente.post(f"{URL}/{aid}/concluir", json={"sanada_em": str(hoje - timedelta(days=9))}).status_code == 422  # antes do início
    assert cliente.post(f"{URL}/{aid}/concluir", json={"sanada_em": str(ontem)}).status_code == 200
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 422  # já está feita

    item = cliente.get(f"{URL}/turno").json()["itens"][0]
    assert (item["estado"], item["sanada_em"], item["feita_por"] is not None) == ("feita", str(ontem), True)

    assert cliente.post(f"{URL}/{aid}/desfazer").status_code == 200
    item = cliente.get(f"{URL}/turno").json()["itens"][0]
    assert (item["estado"], item["sanada_em"]) == ("aberta", None)
    assert cliente.post(f"{URL}/{aid}/desfazer").status_code == 422  # já está aberta

    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 200  # sem data: hoje
    assert cliente.get(f"{URL}/turno").json()["itens"][0]["sanada_em"] == str(hoje)

    linha = conexao.execute(
        "SELECT criada_por IS NOT NULL, concluida_por, desfeita_por FROM app.atividades_extras WHERE id = %s", (aid,)
    ).fetchone()
    assert linha[0] and linha[1] == alvo and linha[2] == alvo
    motivos = [m for (m,) in conexao.execute("SELECT motivo FROM historico_alteracoes WHERE tabela = 'atividades_extras' AND registro_id = %s ORDER BY id", (aid,))]
    assert motivos == ["feita", "reaberta", "feita"]


def test_feita_de_outro_dia_sai_do_aviso_mas_fica_em_pessoas(cliente, conexao, entrar, hoje):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    aid = _criar(cliente, alvo, hoje=hoje).json()["id"]
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 200
    conexao.execute("UPDATE app.atividades_extras SET concluida_em = now() - interval '2 days' WHERE id = %s", (aid,))
    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "pessoa.teste", "senha": SENHA})
    assert cliente.get(f"{URL}/turno").json()["itens"] == []
    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "admin.teste", "senha": SENHA})
    em_pessoas = cliente.get(URL).json()["itens"]
    assert [a["estado"] for a in em_pessoas] == ["feita"]  # o Admin reabre por aqui
    assert cliente.post(f"{URL}/{aid}/desfazer").status_code == 200


def test_quem_pode_concluir_e_desfazer(cliente, entrar, hoje):
    alvo = entrar("pessoa.teste", cargo="Coletor")
    outro = entrar("outro.teste", cargo="Coletor")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    aid = _criar(cliente, alvo, hoje=hoje).json()["id"]

    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "outro.teste", "senha": SENHA})
    cliente.post("/turno/entrar", json={"turno_id": 1})
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 403  # Coletor não conclui a de outra pessoa
    assert cliente.get(f"{URL}/turno").json()["itens"][0]["pode_concluir"] is False

    entrar("analista.teste", cargo="Analista")
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 200  # Analista pode
    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "outro.teste", "senha": SENHA})
    assert cliente.post(f"{URL}/{aid}/desfazer").status_code == 403
    cliente.cookies.clear()
    cliente.post("/login", json={"usuario": "pessoa.teste", "senha": SENHA})  # a própria pessoa reabre
    assert cliente.post(f"{URL}/{aid}/desfazer").status_code == 200
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 200  # e conclui a sua
    assert outro != alvo


def test_editar_e_excluir_somem_do_aviso_e_ficam_no_historico(cliente, conexao, entrar, hoje):
    alvo = entrar("pessoa.teste")
    entrar("admin.teste", cargo="Admin", no_turno=False)
    aid = _criar(cliente, alvo, "Texto velho", hoje=hoje).json()["id"]
    r = cliente.put(f"{URL}/{aid}", json={"texto": "Texto novo", "inicio": str(hoje), "prazo": str(hoje + timedelta(days=2))})
    assert r.status_code == 200
    assert cliente.put(f"{URL}/{aid}", json={"texto": "x", "inicio": str(hoje), "prazo": str(hoje - timedelta(days=1))}).status_code == 422
    item = cliente.get(URL).json()["itens"][0]
    assert (item["texto"], item["dias_restantes"]) == ("Texto novo", 2)
    assert cliente.delete(f"{URL}/{aid}").status_code == 200
    assert cliente.get(URL).json()["itens"] == []
    assert cliente.delete(f"{URL}/{aid}").status_code == 404
    assert cliente.post(f"{URL}/{aid}/concluir", json={}).status_code == 404
    tipos = [t for (t,) in conexao.execute("SELECT tipo FROM historico_alteracoes WHERE tabela = 'atividades_extras' AND registro_id = %s ORDER BY id", (aid,))]
    assert tipos == ["corrigido", "excluido"]
    assert conexao.execute("SELECT excluida_por IS NOT NULL FROM app.atividades_extras WHERE id = %s", (aid,)).fetchone()[0]
