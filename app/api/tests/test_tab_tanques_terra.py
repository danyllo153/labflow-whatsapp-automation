"""159: o TAB dos tanques terra coletados no app (Iniciar análise) e no laudo do TAB. Regras do bot (048); só dados fictícios."""

import io
from datetime import date, timedelta

import pytest
from pypdf import PdfReader

from labflow_api import laudos_analises

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa, monkeypatch):
    monkeypatch.setattr(laudos_analises, "DESDE", date(2026, 1, 1))
    criar_pessoa(usuario="analista.tt", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "analista.tt", "senha": SENHA}).status_code == 200


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _coleta(cliente, tanques, dia, origem="terra", navio=None):
    corpo = {"origem": origem, "tanques": tanques, "data": str(dia), "previa": False}
    if origem == "terra":
        corpo["tipo_tt"] = "previa"
    else:
        corpo["navio"] = navio
    r = cliente.post("/analises/tanques/coleta", json=corpo)
    assert r.status_code == 200, r.text


def _lista(cliente):
    r = cliente.get("/analises/testes/tanques-terra")
    assert r.status_code == 200, r.text
    return {t["tanque"]: t for t in r.json()}


def _iniciar(cliente, coleta_ids, dia, composta_ids=(), previa=False):
    return cliente.post("/analises/testes/feito", json={"tipo": "TAB", "composta_ids": list(composta_ids), "coleta_ids": list(coleta_ids), "data": str(dia), "previa": previa})


def test_tanque_terra_fica_pendente_no_dia_da_coleta_e_so_o_de_terra(cliente, logado, hoje, com_revisao):
    com_revisao("NAVIO TESTE", "959")
    _coleta(cliente, "9951, 9952", hoje)
    _coleta(cliente, "9953", hoje - timedelta(days=90))  # fora da janela de 60 dias
    _coleta(cliente, "1C", hoje, origem="navio", navio="NAVIO TESTE 959")
    lista = _lista(cliente)
    assert {"9951", "9952"} <= set(lista) and "9953" not in lista and "1C" not in lista
    assert lista["9951"]["alvo"] == f"Tanque terra · TQ 9951 · coleta {hoje:%d/%m}"


def test_iniciar_segue_as_regras_do_tab_e_nao_duplica(cliente, logado, hoje, conexao):
    _coleta(cliente, "9954, 9955", hoje)
    ids = [_lista(cliente)[t]["coleta_id"] for t in ("9954", "9955")]
    previa = _iniciar(cliente, ids, hoje, previa=True)
    assert previa.status_code == 200 and previa.json()["previa"] and "TQ 9954" in previa.json()["texto"]
    assert set(_lista(cliente)) >= {"9954", "9955"}  # a prévia não grava

    r = _iniciar(cliente, ids, hoje)
    assert r.status_code == 200 and sorted(r.json()["dados"]["criados"]) == sorted(ids), r.text
    assert not ({"9954", "9955"} & set(_lista(cliente)))
    linhas = conexao.execute("SELECT status, data_feito, espalhar_prevista FROM testes WHERE tipo = 'TAB' AND coleta_id = ANY(%s)", (ids,)).fetchall()
    assert [(s, d, e) for s, d, e in linhas] == [("No caldo", hoje, hoje + timedelta(days=5))] * 2  # espalhar em +5, como o bot

    outra = _iniciar(cliente, ids, hoje)  # de novo: nada novo, nenhuma linha a mais
    assert outra.status_code == 200 and outra.json()["dados"]["criados"] == [] and "já tinham" in outra.json()["texto"].lower()
    assert conexao.execute("SELECT count(*) FROM testes WHERE tipo = 'TAB' AND coleta_id = ANY(%s)", (ids,)).fetchone()[0] == 2

    # depois segue o caminho do TAB: espalhar e negativo
    meus = [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "9954"}).json() if t["teste"] == "Tab"]
    assert len(meus) == 1 and meus[0]["proxima"] == "espalhar"
    assert cliente.post("/analises/testes/acao", json={"acao": "espalhar", "tipo": "TAB", "ids": [meus[0]["teste_id"]]}).json()["dados"]["atualizados"] == 1
    assert cliente.post("/analises/testes/acao", json={"acao": "negativos", "tipo": "TAB", "ids": [meus[0]["teste_id"]]}).json()["dados"]["atualizados"] == 1


def test_coleta_que_o_bot_ja_fez_o_tab_nao_aparece_e_a_funcao_do_bot_segue_igual(cliente, logado, hoje, conexao):
    _coleta(cliente, "9956", hoje)
    quem = conexao.execute("SELECT id FROM usuarios WHERE nome LIKE 'analista.tt%'").fetchone()[0]
    r = conexao.execute("SELECT tab_feito_nfc(%s, %s::jsonb, %s, %s, false)", (quem, '["9956"]', hoje, hoje)).fetchone()[0]
    assert r["criados"] == ["9956"] and not r["sem_coleta"]
    assert "9956" not in _lista(cliente)
    assert "ja_tinham" in r and conexao.execute("SELECT count(*) FROM testes WHERE tipo = 'TAB' AND coleta_id IN (SELECT id FROM coletas WHERE tanque = '9956')").fetchone()[0] == 1


def test_recusas(cliente, logado, hoje, com_revisao, conexao):
    com_revisao("NAVIO TESTE", "960")
    _coleta(cliente, "9957", hoje)
    _coleta(cliente, "2P", hoje, origem="navio", navio="NAVIO TESTE 960")
    assert _iniciar(cliente, [], hoje).status_code == 422
    assert _iniciar(cliente, [999999999], hoje).status_code == 422  # coleta que não existe
    navio = conexao.execute("SELECT id FROM coletas WHERE origem = 'navio' AND tanque = '2P' ORDER BY id DESC").fetchone()[0]
    r = _iniciar(cliente, [navio], hoje)
    assert r.status_code == 422 and "não é de terra" in r.json()["detail"]  # coleta de navio tem outro caminho
    assert cliente.post("/analises/testes/feito", json={"tipo": "COLIFORMES", "coleta_ids": [_lista(cliente)["9957"]["coleta_id"]], "data": str(hoje)}).status_code == 422


def test_composta_e_tanque_numa_gravacao_e_no_laudo_as_compostas_vem_primeiro(cliente, logado, hoje, conexao):
    url = "/analises/recebimento-fcoj"
    cliente.post(f"{url}/registrar", json={"load": "98750", "item": "99902", "fabrica": "AQA", "lotes": "1-6", "data": str(hoje), "previa": False, "compostas": ""})
    cliente.post(f"{url}/compostas", json={"load": "98750", "item": "99902", "grupos": "(1-3)(4-6)", "previa": False})
    compostas = [c["composta_id"] for c in cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json() if c["alvo"].startswith("Load 98750")]
    _coleta(cliente, "9961, 9958", hoje)
    tanques = [_lista(cliente)[t]["coleta_id"] for t in ("9961", "9958")]  # 9961 registrado antes de propósito no pedido
    r = _iniciar(cliente, tanques, hoje, composta_ids=compostas)
    assert r.status_code == 200, r.text
    assert len(r.json()["dados"]["criados"]) == 4 and "TQ 9958" in r.json()["texto"] and "#" in r.json()["texto"]

    paginas = cliente.get("/laudos/tab").json()["paginas"]
    refs = {
        ref: pagina
        for ref, pagina in conexao.execute("SELECT ref, pagina_id FROM app.laudo_linhas WHERE laudo = 'tab' AND pagina_id = ANY(%s)", ([p["id"] for p in paginas],)).fetchall()
    }
    ids = {t: conexao.execute("SELECT id FROM testes WHERE tipo = 'TAB' AND coleta_id = %s", (c,)).fetchone()[0] for t, c in zip(("9961", "9958"), tanques)}
    assert all(str(i) in refs for i in ids.values())  # os tanques entram nas folhas do laudo, sem duplicar
    assert len(set(refs[str(i)] for i in ids.values())) == 1
    pdf = cliente.get(f"/laudos/tab/{refs[str(ids['9958'])]}/pdf")
    texto = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert texto.index("98750 (1-3)") < texto.index("98750 (4-6)") < texto.index("Tanque 9958") < texto.index("Tanque 9961")  # compostas, depois tanques (TQ 9958 antes do 9961)
    assert f"Tanque 9958, {hoje:%d/%m/%Y}" in texto


def test_data_futura_e_recusada_so_nos_tanques(cliente, logado, hoje):
    _coleta(cliente, "9962", hoje)
    cid = _lista(cliente)["9962"]["coleta_id"]
    r = _iniciar(cliente, [cid], hoje + timedelta(days=1))
    assert r.status_code == 422 and "futuro" in r.json()["detail"]
    assert "9962" in _lista(cliente)


def test_folha_finalizada_mantem_a_ordem_antiga_dos_tanques(cliente, logado, hoje, conexao):
    def teste(ref, tanque, coleta):
        return (1, 0, "", "", "", "", "", None, None, "", "", None, None, None, tanque, None, coleta)
    testes = {"1": teste("1", "9961", hoje), "2": teste("2", "9958", hoje - timedelta(days=3)), "3": teste("3", "10001", hoje)}
    linhas = [("1", ""), ("2", ""), ("3", "")]
    assert [r for r, _ in laudos_analises._em_ordem(linhas, testes, aberta=True)] == ["2", "1", "3"]  # data da coleta, depois o número
    assert [r for r, _ in laudos_analises._em_ordem(linhas, testes, aberta=False)] == ["3", "2", "1"]  # a de antes (texto do tanque)
