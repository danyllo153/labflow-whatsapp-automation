"""160: Repetição FQ no Recebimento FCOJ e no Embarque FCOJ. Dados fictícios (loads 9880x, navio de teste)."""

import io
from datetime import timedelta

import pytest
from pypdf import PdfReader

SENHA = "Senha-de-teste-1"
REC = "/analises/recebimento-fcoj"
EMB = "/analises/embarque"
NAVIO = "NAVIO TESTE R 201"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.repeticao"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _receber(cliente, hoje, load="98801", lotes="1-3", dias_atras=1):
    r = cliente.post(f"{REC}/registrar", json={"load": load, "item": "99902", "fabrica": "COL", "lotes": lotes,
                                              "data": str(hoje - timedelta(days=dias_atras)), "previa": False, "compostas": ""})
    assert r.status_code == 200, r.text


def _repetir(cliente, hoje, lotes="2", load="98801", previa=False):
    return cliente.post(f"{REC}/repeticao", json={"load": load, "item": "99902", "lotes": lotes, "data": str(hoje), "previa": previa})


def _pdf_do_laudo(cliente, nome, pagina_id):
    pdf = cliente.get(f"/laudos/{nome}/{pagina_id}/pdf")
    assert pdf.status_code == 200, pdf.text
    return PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()


def _folha_com_repeticao(cliente, nome, conexao, texto="Repetição FQ"):
    for p in cliente.get(f"/laudos/{nome}").json()["paginas"]:
        if texto in _pdf_do_laudo(cliente, nome, p["id"]):
            return p["id"]
    raise AssertionError("nenhuma folha com a repetição")


# --- recebimento ----------------------------------------------------------------------------------------------------------


def test_previa_nao_grava_e_confirmar_cria_a_repeticao_sem_mexer_no_lote(cliente, logado, hoje, conexao):
    logado()
    _receber(cliente, hoje)
    antes = conexao.execute("SELECT count(*) FROM recebimento_lotes").fetchone()[0]
    previa = _repetir(cliente, hoje, previa=True).json()
    assert previa["previa"] and "lote 2 (repetição 1)" in previa["texto"] and "Repetição FQ" in previa["texto"]
    assert conexao.execute("SELECT count(*) FROM app.repeticoes_fcoj").fetchone()[0] == 0
    assert _repetir(cliente, hoje).json()["criadas"] == 1
    assert _repetir(cliente, hoje).json()["texto"].count("repetição 2") == 1  # a segunda repetição do mesmo lote
    assert conexao.execute("SELECT numero FROM app.repeticoes_fcoj ORDER BY numero").fetchall() == [(1,), (2,)]
    assert conexao.execute("SELECT count(*) FROM recebimento_lotes").fetchone()[0] == antes  # o lote continua um só
    assert conexao.execute("SELECT count(*) FROM composta_lotes cl JOIN recebimento_lotes r ON r.id = cl.recebimento_lote_id JOIN loads l ON l.id = r.load_id WHERE r.lote = 2 AND l.numero = '98801'").fetchone()[0] == 0


def test_o_registro_do_lote_repetido_devolve_o_lote_em_repetidos_para_o_botao(cliente, logado, hoje):
    logado()
    _receber(cliente, hoje)
    r = cliente.post(f"{REC}/registrar", json={"load": "98801", "item": "99902", "fabrica": "COL", "lotes": "2-4", "data": str(hoje), "previa": True, "compostas": ""})
    assert r.json()["repetidos"] == [2, 3] and r.json()["novos"] == [4]


def test_recusas_da_repeticao(cliente, logado, hoje):
    logado()
    _receber(cliente, hoje, dias_atras=2)
    r = _repetir(cliente, hoje, lotes="9")
    assert r.status_code == 422 and "lote 9" in r.json()["detail"] and "ainda não foi recebido" in r.json()["detail"]
    r = _repetir(cliente, hoje, load="98899")
    assert r.status_code == 422 and "não foi recebido" in r.json()["detail"]
    r = cliente.post(f"{REC}/repeticao", json={"load": "98801", "item": "99902", "lotes": "1", "data": str(hoje - timedelta(days=5)), "previa": False})
    assert r.status_code == 422 and "antes do recebimento" in r.json()["detail"]
    r = cliente.post(f"{REC}/repeticao", json={"load": "98801", "item": "99902", "lotes": "1", "data": str(hoje + timedelta(days=1)), "previa": False})
    assert r.status_code == 422
    r = cliente.post(f"{REC}/repeticao", json={"load": "98801", "item": "129", "lotes": "1", "data": str(hoje), "previa": False})
    assert r.status_code == 422 and "NFC" in r.json()["detail"]


def test_quem_nao_registra_nao_cria_repeticao(cliente, logado, hoje):
    logado()
    _receber(cliente, hoje)
    logado("Consultor")
    assert _repetir(cliente, hoje).status_code == 403


def test_lancar_resultado_da_repeticao_e_lista_a_parte(cliente, logado, hoje):
    logado()
    _receber(cliente, hoje, dias_atras=2)
    _repetir(cliente, hoje)
    lista = cliente.get(f"{REC}/repeticoes").json()
    assert len(lista) == 1 and lista[0]["repeticao"] == 1 and lista[0]["lote"] == 2 and lista[0]["ct"]["resultado"] is None
    assert all(l["repeticao"] == 0 and l["repeticao_id"] is None for l in cliente.get(f"{REC}/resultados").json()["lotes"])
    rid = lista[0]["repeticao_id"]
    itens = [{"repeticao_id": rid, "resultado": "250"}]
    previa = cliente.post(f"{REC}/lancar", json={"analise": "CT", "itens": itens, "previa": True}).json()
    assert "250" in previa["texto"] and "não ok" in previa["texto"] and previa["gravados"] == 0
    assert cliente.get(f"{REC}/repeticoes").json()[0]["ct"]["resultado"] is None
    feito = cliente.post(f"{REC}/lancar", json={"analise": "CT", "itens": itens, "previa": False}).json()
    assert feito["gravados"] == 1 and feito["alarmes"] == 1
    # B.L aceita "<10" e ">N"; 0 vira "<10"
    cliente.post(f"{REC}/lancar", json={"analise": "BL72", "itens": [{"repeticao_id": rid, "resultado": "0"}], "previa": False})
    cliente.post(f"{REC}/lancar", json={"analise": "BL120", "itens": [{"repeticao_id": rid, "resultado": ">300"}], "previa": False})
    linha = cliente.get(f"{REC}/repeticoes").json()[0]
    assert (linha["ct"]["resultado"], linha["bl72"]["resultado"], linha["bl120"]["resultado"]) == ("250", "<10", ">300")
    assert linha["situacao"] == "Não ok"
    # o lote original não ganhou resultado
    original = next(l for l in cliente.get(f"{REC}/resultados").json()["lotes"] if l["lote"] == 2)
    assert original["ct"]["resultado"] is None


def test_item_precisa_de_lote_ou_repeticao_nunca_os_dois(cliente, logado, hoje):
    logado()
    _receber(cliente, hoje)
    for item in ({"resultado": "5"}, {"recebimento_lote_id": 1, "repeticao_id": 1, "resultado": "5"}):
        assert cliente.post(f"{REC}/lancar", json={"analise": "CT", "itens": [item], "previa": True}).status_code == 422


def test_laudo_do_recebimento_leva_a_linha_com_repeticao_fq_e_o_editor_nao_a_lista(cliente, logado, hoje, conexao):
    logado()
    _receber(cliente, hoje, lotes="1-3", dias_atras=0)  # a folha é de um dia só: lote e repetição do mesmo dia ficam juntos
    _repetir(cliente, hoje, lotes="2")
    rid = cliente.get(f"{REC}/repeticoes").json()[0]["repeticao_id"]
    cliente.post(f"{REC}/lancar", json={"analise": "CT", "itens": [{"repeticao_id": rid, "resultado": "<10"}], "previa": False})
    cliente.get("/laudos/recebimento-fcoj")  # prepara (distribui as linhas)
    pagina = _folha_com_repeticao(cliente, "recebimento-fcoj", conexao)
    texto = _pdf_do_laudo(cliente, "recebimento-fcoj", pagina)
    assert texto.count("98801") >= 1 and "Repetição FQ" in texto
    linhas = cliente.get(f"/laudos/recebimento-fcoj/{pagina}/linhas").json()["linhas"]
    assert [l["textos"][3] for l in linhas if l["textos"][0] == "98801"] == ["1", "2", "3"]  # o editor só lista os lotes
    # contagem da folha: 3 lotes + 1 repetição
    assert next(p for p in cliente.get("/laudos/recebimento-fcoj").json()["paginas"] if p["id"] == pagina)["linhas"] == 4


def test_repeticao_vai_para_folha_aberta_e_resultado_nao_muda_em_folha_finalizada(cliente, logado, hoje, conexao):
    logado()
    _receber(cliente, hoje, lotes="1-3")
    cliente.get("/laudos/recebimento-fcoj")
    pagina_do_lote = cliente.get("/laudos/recebimento-fcoj").json()["paginas"][-1]["id"]
    assert cliente.post(f"/laudos/recebimento-fcoj/{pagina_do_lote}/impresso").status_code == 200  # finaliza a folha dos lotes
    _repetir(cliente, hoje, lotes="2")
    cliente.get("/laudos/recebimento-fcoj")
    nova = conexao.execute("SELECT pagina_id FROM app.repeticoes_fcoj").fetchone()[0]
    assert nova is not None and nova != pagina_do_lote  # a folha finalizada não ganhou a linha
    assert "Repetição FQ" not in _pdf_do_laudo(cliente, "recebimento-fcoj", pagina_do_lote)
    # finaliza a folha da repetição: o resultado dela não muda mais
    assert cliente.post(f"/laudos/recebimento-fcoj/{nova}/impresso").status_code == 200
    rid = cliente.get(f"{REC}/repeticoes").json()[0]["repeticao_id"]
    r = cliente.post(f"{REC}/lancar", json={"analise": "CT", "itens": [{"repeticao_id": rid, "resultado": "5"}], "previa": False})
    assert r.status_code == 422 and "finalizado" in r.json()["detail"]
    assert cliente.get(f"{REC}/repeticoes").json()[0]["ct"]["resultado"] is None


# --- embarque -------------------------------------------------------------------------------------------------------------


def _embarcar(cliente, hoje, amostras="1-3", dias_atras=1):
    r = cliente.post(f"{EMB}/registrar", json={"navio": NAVIO, "linha": 1, "fase": 1, "load": "98811", "item": "99902", "amostras": amostras,
                                              "data": str(hoje - timedelta(days=dias_atras)), "previa": False})
    assert r.status_code == 200, r.text


def _repetir_emb(cliente, hoje, amostras="2", previa=False, navio=NAVIO):
    return cliente.post(f"{EMB}/repeticao", json={"navio": navio, "linha": 1, "fase": 1, "amostras": amostras, "data": str(hoje), "previa": previa})


def test_embarque_registro_repetido_devolve_existentes_e_repeticao_cria_linha(cliente, logado, hoje, conexao):
    logado()
    _embarcar(cliente, hoje)
    r = cliente.post(f"{EMB}/registrar", json={"navio": NAVIO, "linha": 1, "fase": 1, "load": "98811", "item": "99902", "amostras": "2-4", "data": str(hoje), "previa": True})
    assert [e["numero"] for e in r.json()["dados"]["existentes"]] == [2, 3]
    previa = _repetir_emb(cliente, hoje, previa=True).json()
    assert "A2 (repetição 1)" in previa["texto"] and conexao.execute("SELECT count(*) FROM app.repeticoes_fcoj").fetchone()[0] == 0
    assert _repetir_emb(cliente, hoje).status_code == 200
    lista = cliente.get(f"{EMB}/repeticoes").json()
    assert len(lista) == 1 and lista[0]["amostra"] == "A2" and lista[0]["repeticao"] == 1
    assert all(a["repeticao"] == 0 for a in cliente.get(f"{EMB}/amostras", params={"busca": NAVIO}).json())  # as compostas não veem a repetição
    assert conexao.execute("SELECT count(*) FROM embarque_amostras").fetchone()[0] >= 3


def test_embarque_recusas_e_lancar_na_repeticao(cliente, logado, hoje):
    logado()
    _embarcar(cliente, hoje, dias_atras=2)
    r = _repetir_emb(cliente, hoje, amostras="9")
    assert r.status_code == 422 and "A9" in r.json()["detail"]
    assert _repetir_emb(cliente, hoje, navio="NAVIO TESTE X 1").status_code == 422
    _repetir_emb(cliente, hoje)
    rid = cliente.get(f"{EMB}/repeticoes").json()[0]["repeticao_id"]
    r = cliente.post(f"{EMB}/lancar", json={"analise": "CT", "itens": [{"repeticao_id": rid, "resultado": "300"}], "previa": False})
    assert r.status_code == 200, r.text
    linha = cliente.get(f"{EMB}/repeticoes").json()[0]
    assert linha["ct"] == "300" and linha["situacao"] == "Não ok"


def test_laudo_do_embarque_tem_a_linha_da_repeticao_com_repeticao_fq(cliente, logado, hoje, conexao, monkeypatch):
    from labflow_api import laudos_analises

    monkeypatch.setattr(laudos_analises, "DESDE", hoje - timedelta(days=30))
    logado()
    _embarcar(cliente, hoje, amostras="1-2")
    _repetir_emb(cliente, hoje, amostras="2")
    rid = cliente.get(f"{EMB}/repeticoes").json()[0]["repeticao_id"]
    cliente.post(f"{EMB}/lancar", json={"analise": "CT", "itens": [{"repeticao_id": rid, "resultado": "<10"}], "previa": False})
    cliente.get("/laudos/embarque-fcoj")
    pagina = _folha_com_repeticao(cliente, "embarque-fcoj", conexao)
    texto = _pdf_do_laudo(cliente, "embarque-fcoj", pagina)
    assert texto.count("A2") == 2 and "Repetição FQ" in texto and "<10" in texto
    # amostra apagada (cascata): a linha da repetição sai da folha
    conexao.execute("DELETE FROM embarque_amostras WHERE numero = 2 AND embarque_id IN (SELECT e.id FROM embarques e JOIN navios n ON n.id = e.navio_id WHERE n.nome = 'NAVIO TESTE R')")
    assert conexao.execute("SELECT count(*) FROM app.laudo_linhas WHERE laudo = 'embarque-fcoj' AND ref LIKE 'r%'").fetchone()[0] == 0
