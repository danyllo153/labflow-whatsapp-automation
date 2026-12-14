"""APP-061 (Fase E, E3 a E8): os apps de análise gravam pelas mesmas funções do bot (042 a 047). Dados fictícios."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.apps"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _confirmar(cliente, url, pedido):
    """Prévia e Confirmar, como a tela faz: a prévia não grava, o Confirmar grava."""
    previa = cliente.post(url, json={**pedido, "previa": True})
    assert previa.status_code == 200, previa.text
    assert previa.json()["previa"] and previa.json()["texto"]
    feito = cliente.post(url, json={**pedido, "previa": False})
    assert feito.status_code == 200, feito.text
    return previa.json(), feito.json()


# --- E3 tanques ---------------------------------------------------------------------------------------------------


def test_tanques_coleta_analise_leituras_e_placas(cliente, logado, hoje):
    logado()
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": "9901, 9902", "data": str(hoje - timedelta(days=11))}
    previa, _ = _confirmar(cliente, "/analises/tanques/coleta", coleta)
    assert previa["dados"]["tanques"] == ["9901", "9902"]
    r = cliente.post("/analises/tanques/coleta", json={**coleta, "previa": True})
    assert r.status_code == 422 and "já registrada" in r.json()["detail"]  # a mesma regra do bot

    _confirmar(cliente, "/analises/tanques/analise", {**coleta, "tanques": "9901", "frasco": "Normal"})
    leituras = [l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9901"}).json() if l["tanque"] == "9901"]
    assert {l["analise"] for l in leituras} >= {"C.T 48h"} and all(l["situacao"] == "Atrasado" for l in leituras)

    ct = next(l for l in leituras if l["analise"] == "C.T 48h")
    previa, feito = _confirmar(cliente, "/analises/tanques/placas", {
        "itens": [{"analise_id": ct["analise_id"], "etapa": ct["etapa"], "placas": "<1, <1, 2"}]})
    assert "Placas:" in previa["texto"] and feito["dados"]["leituras"] == 1
    outra = next(l for l in leituras if l["analise_id"] != ct["analise_id"])
    r = cliente.post("/analises/tanques/leituras/concluir", json={"itens": [{"analise_id": outra["analise_id"], "etapa": outra["etapa"]}]})
    assert r.status_code == 200 and r.json()["dados"]["concluidas"] == 1
    restantes = {(l["analise_id"], l["etapa"]) for l in cliente.get("/analises/tanques/leituras", params={"busca": "9901"}).json()}
    assert (ct["analise_id"], ct["etapa"]) not in restantes and (outra["analise_id"], outra["etapa"]) not in restantes

    r = cliente.post("/analises/tanques/placas", json={"itens": [{"analise_id": ct["analise_id"], "etapa": "final", "placas": "1 2"}]})
    assert r.status_code == 422 and "3 placas" in r.json()["detail"]


def test_coletor_registra_coleta_mas_nao_analise(cliente, logado, hoje, com_revisao):
    logado("Coletor")
    com_revisao("NAVIO TESTE", "901")
    coleta = {"origem": "navio", "navio": "NAVIO TESTE 901", "tanques": "1C, 2P", "data": str(hoje)}
    assert cliente.post("/analises/tanques/coleta", json=coleta).status_code == 200
    assert cliente.post("/analises/tanques/analise", json={**coleta, "frasco": "Normal"}).status_code == 403


# --- E5 drops e E8 desvios ------------------------------------------------------------------------------------------


def test_drops_concluir_e_desvio(cliente, logado, hoje):
    logado()
    _confirmar(cliente, "/analises/tanques/coleta", {"origem": "terra", "tipo_tt": "previa", "tanques": "9903", "data": str(hoje - timedelta(days=16))})
    pendentes = [d for d in cliente.get("/analises/drops", params={"busca": "9903"}).json()["pendentes"] if d["tanque"] == "9903"]
    assert sorted(d["drop"] for d in pendentes) == ["D10", "D15", "D5"]
    d5, d10 = (next(d for d in pendentes if d["drop"] == x) for x in ("D5", "D10"))
    previa, feito = _confirmar(cliente, "/analises/drops/concluir", {"ids": [d5["drop_id"]]})
    assert feito["dados"]["concluidos"] == 1

    r = cliente.post("/analises/drops/desvio", json={"drop_id": d10["drop_id"]})
    assert r.status_code == 200, r.text
    desvio = next(d for d in cliente.get("/analises/drops", params={"busca": "9903"}).json()["desvios"] if d["tanque"] == "9903")
    # a aba de desvios de drop saiu de Drops: o mesmo desvio aparece na aba principal Desvios (P: abertos_drop)
    na_aba = cliente.get("/analises/desvios", params={"busca": "9903"}).json()["abertos_drop"]
    assert [d["desvio_id"] for d in na_aba] == [desvio["desvio_id"]] and na_aba[0]["drop"] == "D10"
    r = cliente.post(f"/analises/drops/desvio/{desvio['desvio_id']}/fechar", json={"temperaturas": [25, 7]})
    assert r.status_code == 200 and "confirmou em 7, 25" in r.json()["texto"]
    assert cliente.get("/analises/desvios", params={"busca": "9903"}).json()["abertos_drop"] == []


def test_desvio_de_tanque_repeticao_e_finalizar_o_dia(cliente, logado, hoje):
    logado()
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": "9904", "data": str(hoje - timedelta(days=11))}
    _confirmar(cliente, "/analises/tanques/coleta", coleta)
    _confirmar(cliente, "/analises/tanques/analise", {**coleta, "frasco": "Normal"})
    ct = next(l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9904"}).json() if l["analise"] == "C.T 48h")
    _, feito = _confirmar(cliente, "/analises/tanques/placas", {"itens": [{"analise_id": ct["analise_id"], "etapa": ct["etapa"], "placas": ">300, 2, 2"}]})
    assert feito["dados"]["nao_ok"] == 1

    para_abrir = cliente.get("/analises/desvios", params={"busca": "9904"}).json()["para_abrir"]
    assert [(l["analise_id"], l["etapa"]) for l in para_abrir] == [(ct["analise_id"], ct["etapa"])]
    r = cliente.post("/analises/desvios/abrir", json={"analise_id": ct["analise_id"], "etapa": ct["etapa"]})
    assert r.status_code == 200 and "Desvio aberto" in r.json()["texto"]
    assert cliente.post("/analises/desvios/abrir", json={"analise_id": ct["analise_id"], "etapa": ct["etapa"]}).status_code == 422

    aberto = next(d for d in cliente.get("/analises/desvios", params={"busca": "9904"}).json()["abertos"] if d["tanque"] == "9904")
    assert not aberto["repeticao_feita"]
    assert cliente.post(f"/analises/desvios/{aberto['desvio_id']}/repeticao").status_code == 200
    assert next(d for d in cliente.get("/analises/desvios", params={"busca": "9904"}).json()["abertos"] if d["tanque"] == "9904")["repeticao_feita"]

    r = cliente.post("/analises/leitura-do-dia/finalizar", json={"previa": True})
    assert r.status_code == 200 and r.json()["texto"].startswith("Finalizar o dia:")


# --- E4 testes e E6 embarque ----------------------------------------------------------------------------------------


def test_tab_do_recebimento_em_lote(cliente, logado, hoje):
    logado()
    url = "/analises/recebimento-fcoj"
    cliente.post(f"{url}/registrar", json={"load": "98720", "item": "99902", "fabrica": "AQA", "lotes": "1-6", "data": str(hoje), "previa": False, "compostas": ""})
    cliente.post(f"{url}/compostas", json={"load": "98720", "item": "99902", "grupos": "(1-3)(4-6)", "previa": False})
    sem_tab = [c for c in cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json() if c["alvo"].startswith("Load 98720")]
    assert len(sem_tab) == 2
    _confirmar(cliente, "/analises/testes/feito", {"tipo": "TAB", "composta_ids": [c["composta_id"] for c in sem_tab], "data": str(hoje)})

    meus = [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "98720"}).json() if t["teste"] == "Tab"]
    assert len(meus) == 2 and {t["proxima"] for t in meus} == {"espalhar"}
    r = cliente.post("/analises/testes/acao", json={"acao": "espalhar", "tipo": "TAB", "ids": [t["teste_id"] for t in meus]})
    assert r.status_code == 200 and r.json()["dados"]["atualizados"] == 2
    meus = [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "98720"}).json() if t["teste"] == "Tab"]
    assert {t["proxima"] for t in meus} == {"ler"}
    r = cliente.post("/analises/testes/acao", json={"acao": "negativos", "tipo": "TAB", "ids": [t["teste_id"] for t in meus]})
    assert r.json()["dados"]["atualizados"] == 2
    assert not [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "98720"}).json() if t["teste"] == "Tab"]


def test_tab_positivo_marcado_em_qualquer_dia_depois_de_espalhado(cliente, logado, hoje):
    """P34: espalhado hoje (a leitura prevista é daqui a 5 dias), já dá para marcar qual ficou positivo ("Em confirmação")."""
    logado()
    url = "/analises/recebimento-fcoj"
    cliente.post(f"{url}/registrar", json={"load": "98725", "item": "99902", "fabrica": "AQA", "lotes": "1-6", "data": str(hoje), "previa": False, "compostas": ""})
    cliente.post(f"{url}/compostas", json={"load": "98725", "item": "99902", "grupos": "(1-3)(4-6)", "previa": False})
    sem_tab = [c for c in cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json() if c["alvo"].startswith("Load 98725")]
    _confirmar(cliente, "/analises/testes/feito", {"tipo": "TAB", "composta_ids": [c["composta_id"] for c in sem_tab], "data": str(hoje)})
    meus = [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "98725"}).json() if t["teste"] == "Tab"]
    ids = [t["teste_id"] for t in meus]
    assert cliente.post("/analises/testes/acao", json={"acao": "espalhar", "tipo": "TAB", "ids": ids}).json()["dados"]["atualizados"] == 2
    # o dia da leitura ainda não chegou, mas o positivo já pode ser marcado e o outro segue como negativo
    r = cliente.post("/analises/testes/acao", json={"acao": "confirmar", "tipo": "TAB", "ids": [ids[0]]})
    assert r.status_code == 200 and r.json()["dados"]["atualizados"] == 1
    r = cliente.post("/analises/testes/acao", json={"acao": "negativos", "tipo": "TAB", "ids": [ids[1]]})
    assert r.json()["dados"]["atualizados"] == 1
    restantes = [t for t in cliente.get("/analises/testes/pendentes", params={"busca": "98725"}).json() if t["teste"] == "Tab"]
    assert [(t["teste_id"], t["status"]) for t in restantes] == [(ids[0], "Em confirmação")]


def test_embarque_amostras_compostas_resultados_e_howard(cliente, logado, hoje):
    logado()
    embarque = {"navio": "NAVIO TESTE 902", "linha": 1, "fase": 2, "load": "98721", "item": "99902", "amostras": "1-4", "data": str(hoje)}
    previa, _ = _confirmar(cliente, "/analises/embarque/registrar", embarque)
    assert previa["dados"]["novas"] == [1, 2, 3, 4]
    amostras = [a for a in cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 902"}).json()]
    assert [a["amostra"] for a in amostras] == ["A1", "A2", "A3", "A4"] and all(a["ct"] is None for a in amostras)

    _confirmar(cliente, "/analises/embarque/compostas", {"navio": "NAVIO TESTE 902", "linha": 1, "fase": 2, "grupos": "(1-2)(3-4)", "howard": True})
    _confirmar(cliente, "/analises/embarque/lancar", {
        "analise": "CT", "itens": [{"embarque_amostra_id": a["id"], "resultado": "<1"} for a in amostras]})
    amostras = cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 902"}).json()
    assert {a["ct"] for a in amostras} == {"<1"} and all(a["composta"] for a in amostras)

    howard = [c for c in cliente.get("/analises/testes/compostas", params={"tipo": "HOWARD"}).json() if "NAVIO TESTE 902" in c["alvo"]]
    assert len(howard) == 2
    assert cliente.post("/analises/testes/howard", json={"composta_id": howard[0]["composta_id"], "percentual": 31}).status_code == 422
    r = cliente.post("/analises/testes/howard", json={"composta_id": howard[0]["composta_id"], "percentual": 30})
    assert r.status_code == 200 and "15 campos positivos de 50" in r.json()["texto"]



def test_o_que_cada_composta_pede_recebimento_pela_regra_e_navio_pelo_que_foi_marcado(cliente, logado, hoje):
    """27/10: recebimento, TAB em toda composta e Coliformes na primeira do load (COL: em todas); navio, o que foi marcado."""
    logado()
    url = "/analises/recebimento-fcoj"
    for load, fabrica in (("98730", "AQA"), ("98731", "COL")):
        cliente.post(f"{url}/registrar", json={"load": load, "item": "99902", "fabrica": fabrica, "lotes": "1-6", "data": str(hoje), "previa": False, "compostas": ""})
        cliente.post(f"{url}/compostas", json={"load": load, "item": "99902", "grupos": "(1-3)(4-6)", "previa": False})

    def a_fazer(tipo, termo, todas=False):
        return [c for c in cliente.get("/analises/testes/compostas", params={"tipo": tipo, "todas": todas}).json() if termo in c["alvo"]]

    assert len(a_fazer("TAB", "Load 98730")) == 2 and len(a_fazer("TAB", "Load 98731")) == 2
    assert len(a_fazer("COLIFORMES", "Load 98730")) == 1  # só a primeira composta do load
    assert len(a_fazer("COLIFORMES", "Load 98731")) == 2  # COL: toda composta
    assert [c["pede"] for c in a_fazer("COLIFORMES", "Load 98730", todas=True)] == [True, False]  # a mais antiga primeiro (mesmo instante: pelo número)

    embarque = {"navio": "NAVIO TESTE 903", "linha": 1, "fase": 1, "load": "98732", "item": "99902", "amostras": "1-4", "data": str(hoje)}
    _confirmar(cliente, "/analises/embarque/registrar", embarque)
    previa, _ = _confirmar(cliente, "/analises/embarque/compostas", {"navio": "NAVIO TESTE 903", "linha": 1, "fase": 1, "grupos": "(1-2)(3-4)",
                                                                       "tab": True, "coliformes": False, "howard": False})
    assert "Vão esperar: TAB." in previa["texto"]
    assert len(a_fazer("TAB", "NAVIO TESTE 903")) == 2
    assert not a_fazer("COLIFORMES", "NAVIO TESTE 903") and not a_fazer("HOWARD", "NAVIO TESTE 903")
    recentes = [c for c in cliente.get("/analises/embarque/compostas-recentes").json() if "NAVIO TESTE 903" in c["alvo"]]
    assert [(c["tab"], c["coliformes"], c["howard"]) for c in recentes] == [(True, False, False)] * 2
    r = cliente.put(f"/analises/compostas/{recentes[0]['composta_id']}/testes", json={"tab": True, "coliformes": True, "howard": True})
    assert r.status_code == 200
    assert len(a_fazer("COLIFORMES", "NAVIO TESTE 903")) == 1 and len(a_fazer("HOWARD", "NAVIO TESTE 903")) == 1
    composta_do_recebimento = a_fazer("TAB", "Load 98730")[0]["composta_id"]
    assert cliente.put(f"/analises/compostas/{composta_do_recebimento}/testes", json={"tab": True, "coliformes": True, "howard": False}).status_code == 404

# --- E7 NFC recebido ------------------------------------------------------------------------------------------------


def test_nfc_lote_repetido_no_pedido_da_422_e_nao_500(cliente, logado, hoje):
    """A função do banco usa ON CONFLICT e não aceita a mesma linha duas vezes no pedido (CardinalityViolation): agora volta 422."""
    logado()
    pedido = {"load": "98725", "fabrica": "UCH", "data": str(hoje), "previa": True,
              "lotes": [{"lote": 7, "amostra": "fresh", "diluicao": 1}, {"lote": 7, "amostra": "fresh", "diluicao": 2}]}
    r = cliente.post("/analises/recebimento-nfc/registrar", json=pedido)
    assert r.status_code == 422 and "7 fresh" in r.json()["detail"]
    pedido["lotes"][1]["amostra"] = "past"  # mesma lote, amostra diferente: vale
    assert cliente.post("/analises/recebimento-nfc/registrar", json=pedido).status_code == 200


def test_nfc_registrar_e_lancar(cliente, logado, hoje):
    logado()
    pedido = {"load": "98722", "fabrica": "ucH", "data": str(hoje - timedelta(days=3)),
              "lotes": [{"lote": 5, "amostra": "fresh", "diluicao": 1}, {"lote": 5, "amostra": "past", "diluicao": 0}]}
    previa, _ = _confirmar(cliente, "/analises/recebimento-nfc/registrar", pedido)
    assert "Load 98722 (UCH)" in previa["texto"] and "lote 5 fresh 10^1" in previa["texto"]
    pendentes = [p for p in cliente.get("/analises/recebimento-nfc/pendentes", params={"busca": "98722"}).json()]
    assert {(p["amostra"], p["analise"]) for p in pendentes} == {("fresh", "CT"), ("fresh", "BL72"), ("past", "CT"), ("past", "BL72")}
    fresh_ct = next(p for p in pendentes if p["amostra"] == "fresh" and p["analise"] == "CT")
    previa, feito = _confirmar(cliente, "/analises/recebimento-nfc/lancar", {"itens": [{"id": fresh_ct["id"], "analise": "CT", "resultado": "12"}]})
    assert previa["texto"] == "load 98722 lote 5 fresh · C.T 48h: lido 12 → 120 (10^1)" and feito["dados"]["gravados"] == 1
    assert len(cliente.get("/analises/recebimento-nfc/pendentes", params={"busca": "98722"}).json()) == 3
    r = cliente.post("/analises/recebimento-nfc/registrar", json={**pedido, "fabrica": "XYZ"})
    assert r.status_code == 422


def test_nfc_recebidos_hoje_lista_so_o_de_hoje_e_so_le(cliente, logado, hoje):
    """S14: a lista embaixo do Registrar traz só o NFC recebido hoje; o Consultor lê, e a rota não grava nada."""
    logado()
    antigo = {"load": "98726", "fabrica": "UCH", "data": str(hoje - timedelta(days=1)), "lotes": [{"lote": 1, "amostra": "fresh", "diluicao": 0}]}
    de_hoje = {"load": "98727", "fabrica": "UCH", "data": str(hoje), "lotes": [{"lote": 2, "amostra": "past", "diluicao": 1}]}
    _confirmar(cliente, "/analises/recebimento-nfc/registrar", antigo)
    _confirmar(cliente, "/analises/recebimento-nfc/registrar", de_hoje)
    r = cliente.get("/analises/recebimento-nfc/hoje")
    assert r.status_code == 200
    loads = {(x["load"], x["lote"], x["amostra"], x["situacao"]) for x in r.json()}
    assert ("98727", 2, "past", "Em andamento") in loads
    assert not any(x[0] == "98726" for x in loads)
    assert cliente.post("/analises/recebimento-nfc/hoje", json={}).status_code == 405
    logado("Consultor")
    assert cliente.get("/analises/recebimento-nfc/hoje").status_code == 200


def test_o_consultor_ve_mas_nao_grava(cliente, logado):
    logado("Consultor")
    assert cliente.get("/analises/tanques/leituras").status_code == 200
    assert cliente.get("/analises/drops").status_code == 200
    assert cliente.post("/analises/leitura-do-dia/finalizar", json={"previa": True}).status_code == 403


def test_laudo_do_recebimento_nfc_no_modelo_do_fcoj(cliente, logado, hoje):
    """073: folhas próprias do NFC, no mesmo modelo do FCOJ; o lido na placa e, na Observação, o tipo e a diluição."""
    logado()
    pedido = {"load": "98723", "fabrica": "UCH", "data": str(hoje - timedelta(days=2)),
              "lotes": [{"lote": 7, "amostra": "fresh", "diluicao": 3}, {"lote": 7, "amostra": "past", "diluicao": 1}]}
    _confirmar(cliente, "/analises/recebimento-nfc/registrar", pedido)
    ct = next(p for p in cliente.get("/analises/recebimento-nfc/pendentes", params={"busca": "98723"}).json()
              if p["amostra"] == "fresh" and p["analise"] == "CT")
    _confirmar(cliente, "/analises/recebimento-nfc/lancar", {"itens": [{"id": ct["id"], "analise": "CT", "resultado": "2"}]})

    r = cliente.get("/laudos/recebimento-nfc")
    assert r.status_code == 200, r.text
    laudo = r.json()
    assert laudo["titulo"] == "Recebimento NFC" and laudo["paginas"][0]["capacidade"] == 15
    assert cliente.get("/laudos/recebimento-nfc").json()["paginas"][0]["linhas"] == laudo["paginas"][0]["linhas"]  # não entra duas vezes
    pdf = cliente.get(f"/laudos/recebimento-nfc/{laudo['paginas'][0]['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from pypdf import PdfReader
    import io

    texto = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert "98723" in texto and "129" in texto and "fresh 10^3" in texto and "past 10^1" in texto
    assert "2000" not in texto  # o C.T sai como lido na placa (2), não multiplicado
    fcoj = cliente.get("/laudos/recebimento-fcoj").json()["paginas"]
    assert all(p["id"] != laudo["paginas"][0]["id"] for p in fcoj)  # folhas separadas do FCOJ


def test_embarque_com_dois_loads_separados_por_virgula(cliente, logado, hoje):
    """01/11: o app aceita "98741, 98742" (vira 98741/98742, 102); as amostras ficam no primeiro load e aparecem sem composta."""
    logado()
    embarque = {"navio": "NAVIO TESTE 904", "linha": 2, "fase": 1, "load": "98741, 98742", "item": "99902", "amostras": "1-2", "data": str(hoje)}
    previa, _ = _confirmar(cliente, "/analises/embarque/registrar", embarque)
    assert "98742" in previa["texto"]
    amostras = cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 904"}).json()
    assert {a["load"] for a in amostras} == {"98741"} and all(a["composta"] is None for a in amostras)  # sem composta ainda


def test_embarque_ponto_de_milhar_da_revisao_vira_numero_sem_ponto_e_sinal_invalido_continua_recusado(cliente, logado, hoje):
    """"43.865/43.866" (como a revisão escreve) grava "43865/43866", igual aos registros antigos; "43#865" segue recusado."""
    logado()
    base = {"navio": "NAVIO TESTE 907", "linha": 1, "fase": 1, "load": "43.865/43.866", "item": "2.796", "amostras": "1-2", "data": str(hoje)}
    previa, _ = _confirmar(cliente, "/analises/embarque/registrar", base)
    assert "43865" in previa["texto"] and "43.865" not in previa["texto"]
    amostras = cliente.get("/analises/embarque/amostras", params={"busca": "NAVIO TESTE 907"}).json()
    assert {a["load"] for a in amostras} == {"43865"}  # primeiro load, sem ponto (o segundo vai no texto da composta)
    for ruim in ("43#865", "43,8.5", "4.3", "43.86"):  # ponto que não é de milhar e outros sinais não entram
        r = cliente.post("/analises/embarque/registrar", json={**base, "navio": "NAVIO TESTE 908", "load": ruim, "previa": False})
        assert r.status_code in (400, 422), (ruim, r.status_code, r.text)


def test_embarque_linha_e_fase_so_de_1_a_9(cliente, logado, hoje):
    logado()
    base = {"navio": "NAVIO TESTE 905", "linha": 1, "fase": 1, "load": "98751", "item": "99902", "amostras": "1-2", "data": str(hoje)}
    for campo, valor in (("linha", 0), ("linha", 10), ("fase", 0), ("fase", 10)):
        assert cliente.post("/analises/embarque/registrar", json={**base, campo: valor}).status_code == 422
    assert cliente.post("/analises/embarque/registrar", json={**base, "linha": 9, "fase": 9}).status_code == 200


def test_compostas_sugeridas_em_grupos_de_5_e_aceita_qualquer_combinacao(cliente, logado, hoje):
    logado()
    nav = "NAVIO TESTE 906"
    embarque = {"navio": nav, "linha": 1, "fase": 1, "load": "98761", "item": "99902", "amostras": "1-12", "data": str(hoje)}
    _confirmar(cliente, "/analises/embarque/registrar", embarque)
    r = cliente.get("/analises/embarque/compostas-sugeridas", params={"navio": nav, "linha": 1, "fase": 1})
    assert r.status_code == 200 and {k: r.json()[k] for k in ("grupos", "texto")} == {"grupos": ["1-5", "6-10", "11-12"], "texto": "(1-5)(6-10)(11-12)"}  # 149 acrescentou analise e individual
    # a pessoa ajusta: qualquer combinação continua valendo
    _confirmar(cliente, "/analises/embarque/compostas", {"navio": nav, "linha": 1, "fase": 1, "grupos": "(1-3)(4-12)"})
    assert cliente.get("/analises/embarque/compostas-sugeridas", params={"navio": nav, "linha": 1, "fase": 1}).json()["grupos"] == []


def _composta_de_howard(cliente, hoje, navio, load):
    """Uma composta de embarque que pede Howard (dados fictícios)."""
    embarque = {"navio": navio, "linha": 1, "fase": 2, "load": load, "item": "99902", "amostras": "1-2", "data": str(hoje)}
    _confirmar(cliente, "/analises/embarque/registrar", embarque)
    _confirmar(cliente, "/analises/embarque/compostas", {"navio": navio, "linha": 1, "fase": 2, "grupos": "(1-2)", "howard": True})
    return next(c["composta_id"] for c in cliente.get("/analises/testes/compostas", params={"tipo": "HOWARD"}).json() if navio in c["alvo"])


def test_howard_com_data_escolhida_vai_para_o_registro_e_para_o_laudo(cliente, logado, hoje, conexao):
    import io

    from pypdf import PdfReader

    logado()
    composta = _composta_de_howard(cliente, hoje, "NAVIO TESTE 911", "98741")
    dia = hoje - timedelta(days=3)
    r = cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 20, "data": str(dia)})
    assert r.status_code == 200, r.text
    teste_id, gravada = conexao.execute("SELECT id, data_feito FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()
    assert gravada == dia
    pagina = conexao.execute("SELECT pagina_id FROM app.laudo_linhas WHERE laudo = 'howard' AND ref = %s", (str(teste_id),)).fetchone()
    if pagina is None:  # a folha nasce quando o laudo é listado
        cliente.get("/laudos/howard")
        pagina = conexao.execute("SELECT pagina_id FROM app.laudo_linhas WHERE laudo = 'howard' AND ref = %s", (str(teste_id),)).fetchone()
    pdf = cliente.get(f"/laudos/howard/{pagina[0]}/pdf")
    assert pdf.status_code == 200
    assert dia.strftime("%d/%m/%Y") in PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()


def test_howard_sem_data_e_hoje_e_data_futura_e_recusada(cliente, logado, hoje, conexao):
    logado()
    composta = _composta_de_howard(cliente, hoje, "NAVIO TESTE 912", "98742")
    futuro = cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 20, "data": str(hoje + timedelta(days=1))})
    assert futuro.status_code == 422 and "futuro" in futuro.json()["detail"]
    assert conexao.execute("SELECT count(*) FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()[0] == 0
    r = cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 20})
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT data_feito FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()[0] == hoje


def test_a_chamada_antiga_do_bot_continua_valendo(cliente, logado, hoje, conexao):
    """teste_acao (043) não mudou: sem data, grava hoje."""
    logado()
    composta = _composta_de_howard(cliente, hoje, "NAVIO TESTE 913", "98743")
    quem = conexao.execute("SELECT id FROM usuarios WHERE cargo = 'Analista' ORDER BY id DESC LIMIT 1").fetchone()[0]
    conexao.execute("SELECT teste_acao(%s, 'howard', 'HOWARD', %s, NULL, %s)", (quem, [composta], 10))
    assert conexao.execute("SELECT data_feito FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()[0] == hoje


def test_howard_ja_numa_folha_finalizada_nao_e_relancado(cliente, logado, hoje, conexao):
    logado()
    composta = _composta_de_howard(cliente, hoje, "NAVIO TESTE 915", "98745")
    assert cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 20}).status_code == 200
    cliente.get("/laudos/howard")
    teste_id = conexao.execute("SELECT id FROM testes WHERE tipo = 'HOWARD' AND composta_id = %s", (composta,)).fetchone()[0]
    pagina = conexao.execute("SELECT pagina_id FROM app.laudo_linhas WHERE laudo = 'howard' AND ref = %s", (str(teste_id),)).fetchone()[0]
    assert cliente.post(f"/laudos/howard/{pagina}/finalizar").status_code == 200
    r = cliente.post("/analises/testes/howard", json={"composta_id": composta, "percentual": 40, "data": str(hoje - timedelta(days=1))})
    assert r.status_code == 422 and "finalizada" in r.json()["detail"]
    assert conexao.execute("SELECT percentual, data_feito FROM testes WHERE id = %s", (teste_id,)).fetchone() == (20, hoje)
