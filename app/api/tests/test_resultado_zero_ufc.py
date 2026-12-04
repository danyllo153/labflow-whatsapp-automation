"""Pedido do cliente (04/12/2026): em contagem UFC (C.T 48h, B.L 72h, B.L 120h), digitar 0 grava "<10" (swab "<1"; NFC pela diluição).
Dados fictícios. 0 continua valendo onde não é contagem UFC (placas de TAB/Coliformes)."""

import io
from datetime import timedelta

import pytest
from pypdf import PdfReader

from labflow_api.rotas_analise_recebimento import _resultado_ufc

SENHA = "Senha-de-teste-1"
FCOJ = "/analises/recebimento-fcoj"
NFC = "/analises/recebimento-nfc"


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.zero", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "analista.zero", "senha": SENHA}).status_code == 200


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def test_regra_comum():
    assert _resultado_ufc("0") == ("<", 10.0) and _resultado_ufc(" 0,0 ") == ("<", 10.0) and _resultado_ufc("=0") == ("<", 10.0)
    assert _resultado_ufc("0", swab=True) == ("<", 1.0)
    assert _resultado_ufc("0", nfc=True) == ("<", 1.0)  # lido; o banco multiplica pela diluição
    assert _resultado_ufc("<10") == ("<", 10.0) and _resultado_ufc("<1", swab=True) == ("<", 1.0)
    assert _resultado_ufc("5") == ("=", 5.0) and _resultado_ufc("12") == ("=", 12.0) and _resultado_ufc(">300") == (">", 300.0)


def test_recebimento_fcoj_zero_vira_menor_que_10_na_tela_e_no_banco(cliente, logado, hoje, conexao):
    pedido = {"load": "98801", "item": "99902", "fabrica": "COL", "lotes": "1-4", "previa": False, "data": str(hoje - timedelta(days=3))}
    assert cliente.post(f"{FCOJ}/registrar", json=pedido).status_code == 200
    lotes = cliente.get(f"{FCOJ}/resultados", params={"busca": "98801"}).json()["lotes"]
    valores = ["0", "<10", "5", ">300"]
    itens = [{"recebimento_lote_id": l["id"], "resultado": v} for l, v in zip(lotes, valores)]
    assert cliente.post(f"{FCOJ}/lancar", json={"analise": "CT", "itens": itens, "previa": False}).status_code == 200
    lotes = cliente.get(f"{FCOJ}/resultados", params={"busca": "98801"}).json()["lotes"]
    assert [l["ct"]["resultado"] for l in lotes] == ["<10", "<10", "5", ">300"]
    assert [l["ct"]["nao_ok"] for l in lotes] == [False, False, False, True]  # "<10" está dentro do limite, como o 0
    assert conexao.execute("SELECT sinal, valor FROM contagens c JOIN recebimento_lotes r ON r.id = c.recebimento_lote_id WHERE r.id = %s AND c.analise = 'CT'", (lotes[0]["id"],)).fetchone() == ("<", 10)


def test_embarque_zero_vira_menor_que_10(cliente, logado, hoje):
    emb = {"navio": "NAVIO TESTE 951", "linha": 1, "fase": 1, "load": "98802", "item": "99902", "amostras": "1-3", "data": str(hoje), "previa": False}
    assert cliente.post("/analises/embarque/registrar", json=emb).status_code == 200
    am = cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 951"}).json()
    itens = [{"embarque_amostra_id": a["id"], "resultado": v} for a, v in zip(am, ["0", "5", "<10"])]
    assert cliente.post("/analises/embarque/lancar", json={"analise": "CT", "itens": itens, "previa": False}).status_code == 200
    am = cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 951"}).json()
    assert [a["ct"] for a in am] == ["<10", "5", "<10"]


def test_tanquinhos_zero_vira_10_e_com_swab_vira_1(cliente, logado):
    corpo = {"coletado_em": "2026-12-01", "bombas": [{"bomba": 0, "swab": False}, {"bomba": 1, "swab": True}], "previa": False}
    b0, b1 = [b["id"] for b in cliente.post("/fcoj-micro/tanquinhos", json=corpo).json()["bombas"]]
    r = cliente.put(f"/fcoj-micro/tanquinhos/bombas/{b0}", json={"ct48": 0, "bl72": 5, "bl120": "<10"})
    assert r.status_code == 200, r.text
    r = cliente.put(f"/fcoj-micro/tanquinhos/bombas/{b1}", json={"ct48": "0", "bl72": "<1", "bl120": 12})
    assert r.status_code == 200, r.text
    bombas = {b["bomba"]: b for b in r.json()["coletas"][0]["bombas"]}
    assert (bombas[0]["ct48"], bombas[0]["ct48_sinal"], bombas[0]["bl72"], bombas[0]["bl72_sinal"], bombas[0]["bl120_sinal"]) == (10, "<", 5, None, "<")
    assert (bombas[1]["ct48"], bombas[1]["ct48_sinal"], bombas[1]["bl72"], bombas[1]["bl72_sinal"], bombas[1]["bl120"], bombas[1]["bl120_sinal"]) == (1, "<", 1, "<", 12, None)


@pytest.mark.parametrize("dil,esperado", [(0, "<1"), (1, "<10"), (2, "<100"), (3, "<1000")])
def test_nfc_zero_vira_menor_que_pela_diluicao(cliente, logado, hoje, conexao, dil, esperado):
    pedido = {"load": f"9881{dil}", "fabrica": "UCH", "data": str(hoje - timedelta(days=3)), "previa": False,
              "lotes": [{"lote": 5, "amostra": "fresh", "diluicao": dil}]}
    assert cliente.post(f"{NFC}/registrar", json=pedido).status_code == 200
    ct = next(p for p in cliente.get(f"{NFC}/pendentes", params={"busca": pedido["load"]}).json() if p["analise"] == "CT")
    r = cliente.post(f"{NFC}/lancar", json={"itens": [{"id": ct["id"], "analise": "CT", "resultado": "0"}], "previa": False})
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT resultado FROM bi.recebimento_nfc WHERE load = %s AND analise = 'C.T 48h'", (pedido["load"],)).fetchone()[0] == esperado
    laudo = cliente.get("/laudos/recebimento-nfc").json()["paginas"][0]
    pdf = cliente.get(f"/laudos/recebimento-nfc/{laudo['id']}/pdf").content
    texto = PdfReader(io.BytesIO(pdf)).pages[0].extract_text()
    assert esperado in texto.replace(" ", "")


def test_nfc_resultados_normais_nao_mudam(cliente, logado, hoje, conexao):
    pedido = {"load": "98820", "fabrica": "UCH", "data": str(hoje - timedelta(days=3)), "previa": False,
              "lotes": [{"lote": 5, "amostra": "fresh", "diluicao": 2}]}
    cliente.post(f"{NFC}/registrar", json=pedido)
    ct = next(p for p in cliente.get(f"{NFC}/pendentes", params={"busca": "98820"}).json() if p["analise"] == "CT")
    cliente.post(f"{NFC}/lancar", json={"itens": [{"id": ct["id"], "analise": "CT", "resultado": "12"}], "previa": False})
    assert conexao.execute("SELECT resultado FROM bi.recebimento_nfc WHERE load = '98820' AND analise = 'C.T 48h'").fetchone()[0] == "1200"


def test_fora_da_lista_zero_continua_zero(cliente, logado, hoje):
    """Placas de TAB/Coliformes (presença/ausência por placa) e temperatura/pH não passam pela regra: 0 segue 0."""
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": "9951", "data": str(hoje - timedelta(days=11)), "previa": False}
    assert cliente.post("/analises/tanques/coleta", json=coleta).status_code == 200
    assert cliente.post("/analises/tanques/analise", json={**coleta, "frasco": "Normal"}).status_code == 200
    ct = next(l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9951"}).json() if l["analise"] == "C.T 48h")
    r = cliente.post("/analises/tanques/placas", json={"itens": [{"analise_id": ct["analise_id"], "etapa": ct["etapa"], "placas": "0, 0, 0"}], "previa": False})
    assert r.status_code == 200, r.text
