"""Laudo: "Editar linhas" e ordem por data da análise (11/12/2026). Recebimento NFC e FCOJ, meios e água do processo. Dados fictícios."""

import io
from datetime import timedelta

import pytest
from pypdf import PdfReader

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.linhas"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _nfc(cliente, load, dia, lotes):
    r = cliente.post("/analises/recebimento-nfc/registrar", json={
        "load": load, "fabrica": "UCH", "data": str(dia), "previa": False,
        "lotes": [{"lote": n, "amostra": "fresh", "diluicao": 3} for n in lotes],
    })
    assert r.status_code == 200, r.text


def _paginas(cliente, laudo="recebimento-nfc"):
    return cliente.get(f"/laudos/{laudo}").json()["paginas"]


def _linhas(cliente, pagina, laudo="recebimento-nfc"):
    r = cliente.get(f"/laudos/{laudo}/{pagina}/linhas")
    assert r.status_code == 200, r.text
    return r.json()


def _pagina_com(cliente, load, laudo="recebimento-nfc"):
    for p in _paginas(cliente, laudo):
        if not p["impresso"] and any(l["textos"][0] == load for l in _linhas(cliente, p["id"], laudo)["linhas"]):
            return p["id"]
    raise AssertionError(f"nenhuma folha aberta com o load {load}")


def _datas(corpo):
    return [l["data"] for l in corpo["linhas"] if l["textos"][0].startswith("987")]


def test_linhas_digitadas_fora_de_ordem_saem_ordenadas_pela_data_da_analise(cliente, logado, hoje):
    logado()
    dias = [hoje - timedelta(days=d) for d in (6, 5, 1, 3)]  # digitado 6, 5, 1, 3 dias atrás
    for n, dia in enumerate(dias):
        _nfc(cliente, f"9870{n}", dia, [1])
        _paginas(cliente)  # a linha entra na folha agora: a ordem de entrada é a digitada
    pagina = _pagina_com(cliente, "98700")
    corpo = _linhas(cliente, pagina)
    assert corpo["editavel"] is True and corpo["colunas"][4] == "Data da análise"
    assert _datas(corpo) == [str(d) for d in sorted(dias)]
    texto = PdfReader(io.BytesIO(cliente.get(f"/laudos/recebimento-nfc/{pagina}/pdf").content)).pages[0].extract_text()
    # no PDF a ordem é a da tela: as datas aparecem crescentes
    achadas = [texto.index(d.strftime("%d.%m.%y")) for d in sorted(dias)]
    assert achadas == sorted(achadas)


def test_editar_a_data_reordena_na_tela_e_no_pdf_e_muda_o_registro(cliente, logado, hoje, conexao):
    logado()
    d1, d2, d3 = hoje - timedelta(days=6), hoje - timedelta(days=4), hoje - timedelta(days=2)
    for n, dia in enumerate((d1, d2, d3)):
        _nfc(cliente, f"9871{n}", dia, [1])
    pagina = _pagina_com(cliente, "98710")
    antes = _linhas(cliente, pagina)["linhas"]
    primeira = next(l for l in antes if l["textos"][0] == "98710")
    nova = hoje - timedelta(days=1)
    r = cliente.put(f"/laudos/recebimento-nfc/{pagina}/linhas/{primeira['id']}/data", json={"data": str(nova)})
    assert r.status_code == 200, r.text
    assert _datas(r.json())[-1] == str(nova) and _datas(r.json())[:2] == [str(d2), str(d3)]
    # a fonte mudou: o registro do app está com a data nova (o app e o laudo ficam iguais)
    assert conexao.execute("SELECT data_recebimento FROM recebimento_nfc WHERE id = %s", (primeira["id"],)).fetchone()[0] == nova
    assert conexao.execute("SELECT count(*) FROM historico_alteracoes WHERE tabela = 'public.recebimento_nfc' AND registro_id = %s", (primeira["id"],)).fetchone()[0] == 1
    texto = PdfReader(io.BytesIO(cliente.get(f"/laudos/recebimento-nfc/{pagina}/pdf").content)).pages[0].extract_text()
    assert texto.index(d2.strftime("%d.%m.%y")) < texto.index(d3.strftime("%d.%m.%y")) < texto.index(nova.strftime("%d.%m.%y"))


def test_data_no_futuro_ou_igual_e_recusada(cliente, logado, hoje):
    logado()
    _nfc(cliente, "98720", hoje - timedelta(days=2), [1])
    pagina = _pagina_com(cliente, "98720")
    linha = _linhas(cliente, pagina)["linhas"][-1]
    url = f"/laudos/recebimento-nfc/{pagina}/linhas/{linha['id']}/data"
    assert cliente.put(url, json={"data": str(hoje + timedelta(days=1))}).status_code == 422
    r = cliente.put(url, json={"data": linha["data"]})
    assert r.status_code == 422 and "igual" in r.json()["detail"]


def test_excluir_a_linha_libera_a_vaga(cliente, logado, hoje):
    logado()
    _nfc(cliente, "98730", hoje - timedelta(days=2), [1, 2, 3])
    pagina = _pagina_com(cliente, "98730")
    ocupadas = next(p for p in _paginas(cliente) if p["id"] == pagina)["linhas"]
    linha = next(l for l in _linhas(cliente, pagina)["linhas"] if l["textos"][3] == "2")
    r = cliente.post("/lixeira/excluir", json={"tipo": "recebimento_nfc", "id": linha["id"]})
    assert r.status_code == 201, r.text
    assert next(p for p in _paginas(cliente) if p["id"] == pagina)["linhas"] == ocupadas - 1
    assert [l["textos"][3] for l in _linhas(cliente, pagina)["linhas"] if l["textos"][0] == "98730"] == ["1", "3"]
    # volta da Lixeira na folha aberta, no lugar certo pela data
    assert cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar").status_code == 200
    assert next(p for p in _paginas(cliente) if p["id"] == pagina)["linhas"] == ocupadas


def test_folha_finalizada_nao_muda_nem_se_edita(cliente, logado, hoje):
    logado()
    d1, d2 = hoje - timedelta(days=5), hoje - timedelta(days=2)
    _nfc(cliente, "98740", d2, [1])
    _paginas(cliente)
    _nfc(cliente, "98741", d1, [1])
    pagina = _pagina_com(cliente, "98740")
    antes = cliente.get(f"/laudos/recebimento-nfc/{pagina}/pdf").content
    linha = next(l for l in _linhas(cliente, pagina)["linhas"] if l["textos"][0] == "98740")
    assert cliente.post(f"/laudos/recebimento-nfc/{pagina}/finalizar").status_code == 200
    fechada = _linhas(cliente, pagina)
    assert fechada["editavel"] is False and fechada["linhas"] == []
    r = cliente.put(f"/laudos/recebimento-nfc/{pagina}/linhas/{linha['id']}/data", json={"data": str(d1)})
    assert r.status_code == 409
    # novas linhas com data antiga NÃO entram nem reordenam a folha finalizada
    _nfc(cliente, "98742", hoje - timedelta(days=6), [1])
    _paginas(cliente)
    depois = cliente.get(f"/laudos/recebimento-nfc/{pagina}/pdf").content
    assert PdfReader(io.BytesIO(depois)).pages[0].extract_text() == PdfReader(io.BytesIO(antes)).pages[0].extract_text()  # o PDF finalizado não muda
    assert all(l["textos"][0] != "98742" for l in _linhas(cliente, pagina)["linhas"])  # vazio: finalizada
    assert next(p for p in _paginas(cliente) if p["id"] == pagina)["linhas"] == 1


def test_paginacao_recalcula_so_as_folhas_em_preenchimento(cliente, logado, hoje):
    """16 linhas: 15 na 1ª folha e 1 na 2ª. Uma linha de data intermediária entra: ela assume o lugar certo e a última da 1ª desce."""
    logado()
    _nfc(cliente, "98749", hoje - timedelta(days=6), [1])  # a âncora: a folha começa nesta data
    _nfc(cliente, "98750", hoje - timedelta(days=1), list(range(1, 16)))
    primeira = _pagina_com(cliente, "98749")
    assert next(p for p in _paginas(cliente) if p["id"] == primeira)["linhas"] == 15
    _nfc(cliente, "98751", hoje - timedelta(days=3), [1])
    _paginas(cliente)
    linhas = _linhas(cliente, primeira)["linhas"]
    assert len(linhas) == 15
    assert [l["textos"][0] for l in linhas[:2]] == ["98749", "98751"]  # a de 3 dias atrás vem logo depois da mais antiga
    assert [l["textos"][3] for l in linhas if l["textos"][0] == "98750"][-1] == "13"  # as de ontem se deslocam: a 14ª e a 15ª vão para a folha seguinte
    outra = next(p["id"] for p in _paginas(cliente) if p["id"] != primeira and not p["impresso"] and any(
        l["textos"][0] == "98750" for l in _linhas(cliente, p["id"])["linhas"]))
    assert sorted(l["textos"][3] for l in _linhas(cliente, outra)["linhas"] if l["textos"][0] == "98750") == ["14", "15"]


def test_fcoj_editar_data_reordena_na_folha_aberta(cliente, logado, hoje, conexao):
    logado()
    dias = [hoje - timedelta(days=d) for d in (3, 3)]
    for n in range(2):
        r = cliente.post("/analises/recebimento-fcoj/registrar", json={"load": f"9876{n}", "item": "99902", "fabrica": "CON", "lotes": "1", "data": str(dias[n]), "previa": False})
        assert r.status_code == 200, r.text
    pagina = _pagina_com(cliente, "98760", "recebimento-fcoj")
    corpo = _linhas(cliente, pagina, "recebimento-fcoj")
    assert corpo["colunas"][4] == "Data da análise" and corpo["tipo"] == "recebimento_lotes"
    primeira = next(l for l in corpo["linhas"] if l["textos"][0] == "98760")
    nova = hoje - timedelta(days=1)
    r = cliente.put(f"/laudos/recebimento-fcoj/{pagina}/linhas/{primeira['id']}/data", json={"data": str(nova)})
    assert r.status_code == 200, r.text
    ordem = [l["textos"][0] for l in r.json()["linhas"] if l["textos"][0] in ("98760", "98761")]
    assert ordem == ["98761", "98760"]  # a mais antiga primeiro
    assert conexao.execute("SELECT data_recebimento FROM recebimento_lotes WHERE id = %s", (primeira["id"],)).fetchone()[0] == nova


def test_laudo_sem_editor_da_404_e_a_lista_diz_quais_tem_editar_linhas(cliente, logado, hoje):
    logado()
    assert cliente.get("/laudos/fluxo-laminar/1/linhas").status_code == 404
    assert cliente.get("/laudos/recebimento-nfc").json()["editar_linhas"] is True
    assert cliente.get("/laudos/fluxo-laminar").json()["editar_linhas"] is False


def test_meios_editar_data_muda_o_lote(cliente, logado, hoje, conexao):
    logado()
    uid = conexao.execute("SELECT id FROM usuarios ORDER BY id DESC LIMIT 1").fetchone()[0]
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('meios-OSA') RETURNING id").fetchone()[0]
    ids = [
        conexao.execute(
            "INSERT INTO app.lotes_meio (meio, lote, recebido_em, conservacao, ph, cadastrado_por, pagina_id) VALUES ('OSA', %s, %s, 'Bom', '5,6', %s, %s) RETURNING id",
            (f"L{n}", hoje - timedelta(days=d), uid, pagina),
        ).fetchone()[0]
        for n, d in enumerate((5, 3))
    ]
    corpo = _linhas(cliente, pagina, "meios-OSA")
    assert [l["textos"][2] for l in corpo["linhas"]] == ["L0", "L1"]
    r = cliente.put(f"/laudos/meios-OSA/{pagina}/linhas/{ids[0]}/data", json={"data": str(hoje - timedelta(days=1))})
    assert r.status_code == 200, r.text
    assert [l["textos"][2] for l in r.json()["linhas"]] == ["L1", "L0"]
    assert conexao.execute("SELECT recebido_em FROM app.lotes_meio WHERE id = %s", (ids[0],)).fetchone()[0] == hoje - timedelta(days=1)


def test_consultor_nao_muda_data_nem_lista_linhas(cliente, logado, hoje):
    logado()
    _nfc(cliente, "98770", hoje - timedelta(days=2), [1])
    pagina = _pagina_com(cliente, "98770")
    linha = _linhas(cliente, pagina)["linhas"][-1]
    logado("Consultor")
    assert cliente.put(f"/laudos/recebimento-nfc/{pagina}/linhas/{linha['id']}/data", json={"data": str(hoje - timedelta(days=1))}).status_code == 403
    assert cliente.get(f"/laudos/recebimento-nfc/{pagina}/linhas").status_code == 403


def test_linha_de_outra_folha_ou_outro_laudo_da_404(cliente, logado, hoje):
    logado()
    _nfc(cliente, "98780", hoje - timedelta(days=2), [1])
    pagina = _pagina_com(cliente, "98780")
    linha = _linhas(cliente, pagina)["linhas"][-1]
    nova = str(hoje - timedelta(days=1))
    assert cliente.put(f"/laudos/recebimento-nfc/{pagina}/linhas/999999/data", json={"data": nova}).status_code == 404  # id que não é da folha
    assert cliente.put(f"/laudos/recebimento-nfc/{pagina + 999}/linhas/{linha['id']}/data", json={"data": nova}).status_code == 404  # folha que não existe
    # a mesma linha pedida pelo laudo errado (FCOJ): a folha não é daquele laudo
    assert cliente.put(f"/laudos/recebimento-fcoj/{pagina}/linhas/{linha['id']}/data", json={"data": nova}).status_code == 404


def test_o_banco_recusa_a_data_de_folha_finalizada_mesmo_sem_a_api(cliente, logado, hoje, conexao):
    logado()
    _nfc(cliente, "98790", hoje - timedelta(days=2), [1])
    pagina = _pagina_com(cliente, "98790")
    linha = _linhas(cliente, pagina)["linhas"][-1]
    assert cliente.post(f"/laudos/recebimento-nfc/{pagina}/finalizar").status_code == 200
    uid = conexao.execute("SELECT id FROM usuarios WHERE cargo = 'Analista' ORDER BY id DESC LIMIT 1").fetchone()[0]
    import psycopg

    with pytest.raises(psycopg.errors.RaiseException, match="finalizada"):
        with conexao.transaction():
            conexao.execute("SELECT app.laudo_mudar_data(%s, 'recebimento_nfc', %s, %s)", (uid, linha["id"], hoje - timedelta(days=1)))


def test_howard_editar_data_muda_o_registro_e_o_laudo_e_excluir_vai_para_a_lixeira(cliente, logado, hoje, conexao):
    logado()
    embarque = {"navio": "NAVIO TESTE 914", "linha": 1, "fase": 2, "load": "98744", "item": "99902", "amostras": "1-2", "data": str(hoje), "previa": False}
    assert cliente.post("/analises/embarque/registrar", json=embarque).status_code == 200
    assert cliente.post("/analises/embarque/compostas", json={"navio": "NAVIO TESTE 914", "linha": 1, "fase": 2, "grupos": "(1-2)", "howard": True, "previa": False}).status_code == 200
    composta = next(c["composta_id"] for c in cliente.get("/analises/testes/compostas", params={"tipo": "HOWARD"}).json() if "NAVIO TESTE 914" in c["alvo"])
    assert cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 20}).status_code == 200  # lançado "hoje" por engano
    teste_id = conexao.execute("SELECT id FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()[0]
    assert cliente.get("/laudos/howard").json()["editar_linhas"] is True
    pagina = next(p["id"] for p in _paginas(cliente, "howard") if not p["impresso"] and any(l["id"] == teste_id for l in _linhas(cliente, p["id"], "howard")["linhas"]))
    corpo = _linhas(cliente, pagina, "howard")
    assert corpo["tipo"] == "testes" and corpo["colunas"][1] == "Data da análise"
    nova = hoje - timedelta(days=2)
    r = cliente.put(f"/laudos/howard/{pagina}/linhas/{teste_id}/data", json={"data": str(nova)})
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT data_feito FROM testes WHERE id = %s", (teste_id,)).fetchone()[0] == nova
    assert conexao.execute("SELECT dia FROM app.laudo_linhas WHERE laudo = 'howard' AND ref = %s", (str(teste_id),)).fetchone()[0] == nova
    assert conexao.execute("SELECT count(*) FROM historico_alteracoes WHERE tabela = 'public.testes' AND registro_id = %s", (teste_id,)).fetchone()[0] == 1
    assert nova.strftime("%d/%m/%Y") in PdfReader(io.BytesIO(cliente.get(f"/laudos/howard/{pagina}/pdf").content)).pages[0].extract_text()
    assert cliente.put(f"/laudos/howard/{pagina}/linhas/{teste_id}/data", json={"data": str(hoje + timedelta(days=1))}).status_code == 422
