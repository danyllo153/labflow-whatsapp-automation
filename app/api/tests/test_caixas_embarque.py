"""Caixas do embarque e bags dos tanques terra (migration 115): faixas por navio, próxima caixa livre, faixa cheia, importar a
planilha, marcar como descartada e desfazer, liberação sozinha e bags. Tudo fictício: navios "NAVIO A/B/C", caixas 9xx."""

import io
from datetime import timedelta

import pytest
from openpyxl import Workbook

SENHA = "Senha-de-teste-1"
REC = "/analises/recebimento-fcoj"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Admin"):
        usuario = f"{cargo.lower()}.caixas"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _faixa(cliente, nome, de, ate):
    r = cliente.put("/arquivo/faixas", json={"nome": nome, "de": de, "ate": ate})
    assert r.status_code == 200, r.text
    return r.json()


def _coleta(cliente, navio, data, previa=False, tanques="1C"):
    r = cliente.post("/analises/tanques/coleta", json={"origem": "navio", "navio": navio, "tanques": tanques, "data": str(data), "previa": previa})
    assert r.status_code == 200, r.text
    return r.json()


def _caixa(cliente, tipo, numero):
    return next(c for c in cliente.get("/arquivo").json()["caixas"] if c["tipo"] == tipo and c["numero"] == numero)


# --- faixas e a próxima caixa livre ----------------------------------------------------------------------------------------


def test_navio_novo_vai_para_a_proxima_caixa_livre_da_faixa_e_faixa_cheia_avisa(cliente, logado, hoje):
    logado()
    assert "criada" in _faixa(cliente, "NAVIO A", 901, 902)["texto"]
    previa = _coleta(cliente, "NAVIO A 1", hoje, previa=True)
    assert "Caixa do arquivo: 901 (a próxima livre da faixa)" in previa["texto"]
    assert _caixa(cliente, "navio", 901)["situacao"] == "Disponível"  # a prévia não reserva
    assert "Caixa do arquivo: 901." in _coleta(cliente, "NAVIO A 1", hoje)["texto"]
    assert _caixa(cliente, "navio", 901)["navio"] == "NAVIO A"
    _coleta(cliente, "NAVIO A 2", hoje)
    assert _caixa(cliente, "navio", 902)["viagem"] == "2"  # a sequência da faixa

    cheia = _coleta(cliente, "NAVIO A 3", hoje, previa=True)
    assert "ATENÇÃO: a faixa de NAVIO A (caixas 901 a 902) está cheia" in cheia["texto"]
    feita = _coleta(cliente, "NAVIO A 3", hoje)  # o registro nunca é impedido
    assert "está cheia" in feita["texto"] and feita["dados"]["caixa_arquivo"]["estado"] == "cheia"
    sem_faixa = _coleta(cliente, "NAVIO Z 1", hoje, previa=True)
    assert "NAVIO Z não tem faixa de caixas" in sem_faixa["texto"]


def test_trocar_a_caixa_do_navio_a_mao(cliente, logado, hoje):
    logado()
    _faixa(cliente, "NAVIO A", 901, 903)
    _coleta(cliente, "NAVIO A 1", hoje)
    r = cliente.post("/arquivo/trocar-caixa", json={"numero": 901, "nova": 903})
    assert r.status_code == 200 and r.json()["previa"] and "da caixa 901 para a caixa 903" in r.json()["texto"]
    assert _caixa(cliente, "navio", 901)["navio"] == "NAVIO A"  # a prévia não muda
    assert cliente.post("/arquivo/trocar-caixa", json={"numero": 901, "nova": 903, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 903)["viagem"] == "1" and _caixa(cliente, "navio", 901)["situacao"] == "Disponível"
    _coleta(cliente, "NAVIO A 2", hoje)  # a próxima livre agora é a 901
    assert _caixa(cliente, "navio", 901)["viagem"] == "2"
    assert "já está ocupada" in cliente.post("/arquivo/trocar-caixa", json={"numero": 901, "nova": 903}).json()["detail"]
    assert "está vazia" in cliente.post("/arquivo/trocar-caixa", json={"numero": 902, "nova": 903}).json()["detail"]
    assert "não é uma caixa de navio" in cliente.post("/arquivo/trocar-caixa", json={"numero": 901, "nova": 5}).json()["detail"]


def test_cadastro_de_faixas_so_admin_sem_sobreposicao_e_sem_perder_navio(cliente, logado, hoje):
    logado("Analista")
    assert cliente.put("/arquivo/faixas", json={"nome": "NAVIO A", "de": 901, "ate": 902}).status_code == 403
    logado("Admin")
    _faixa(cliente, "NAVIO A", 901, 903)
    r = cliente.put("/arquivo/faixas", json={"nome": "NAVIO B", "de": 903, "ate": 905})
    assert r.status_code == 422 and "já tem caixas da família NAVIO A" in r.json()["detail"]
    r = cliente.put("/arquivo/faixas", json={"nome": "NAVIO B", "de": 150, "ate": 160})
    assert r.status_code == 422 and "recebimento" in r.json()["detail"]
    assert cliente.put("/arquivo/faixas", json={"nome": "NAVIO B", "de": 5, "ate": 2}).status_code == 422
    _coleta(cliente, "NAVIO A 1", hoje)  # caixa 901
    r = cliente.put("/arquivo/faixas", json={"nome": "NAVIO A", "de": 902, "ate": 903})
    assert r.status_code == 422 and "fora da nova faixa" in r.json()["detail"]
    assert cliente.put("/arquivo/faixas", json={"nome": "NAVIO A", "de": 901, "ate": 906}).status_code == 200  # aumentar pode
    faixa = next(f for f in cliente.get("/arquivo/faixas").json()["faixas"] if f["nome"] == "NAVIO A")
    assert (faixa["de"], faixa["ate"], faixa["caixas"], faixa["ocupadas"]) == (901, 906, 6, 1)
    assert cliente.put("/arquivo/faixas", json={"nome": "NAVIO C", "nome_antigo": "NAVIO A", "de": 901, "ate": 906}).status_code == 200
    assert _caixa(cliente, "navio", 901)["familia"] == "NAVIO C"
    r = cliente.post("/arquivo/faixas/remover", json={"nome": "NAVIO C"})
    assert r.status_code == 422 and "tem navio guardado" in r.json()["detail"]
    _faixa(cliente, "NAVIO B", 910, 912)
    assert cliente.post("/arquivo/faixas/remover", json={"nome": "NAVIO B"}).status_code == 200
    assert "NAVIO B" not in [f["nome"] for f in cliente.get("/arquivo/faixas").json()["faixas"]]


# --- importar a planilha (fictícia, gerada aqui) -----------------------------------------------------------------------------


def _planilha(hoje):
    """Planilha FICTÍCIA com a estrutura da real: dois blocos lado a lado, cabeçalho de duas linhas e a legenda das faixas."""
    livro = Workbook()
    aba = livro.active
    aba.title = "EMBARQUE"
    aba["B2"] = "Arquivo de Embarque"
    for col in (2, 7):
        aba.cell(4, col, "Caixa"); aba.cell(4, col + 1, "Embarque"); aba.cell(4, col + 2, "Amostras")
        aba.cell(5, col + 2, "Sim"); aba.cell(5, col + 3, "Não"); aba.cell(5, col + 4, "Data de Descarte")
    linhas = [
        (2, 931, "O.ALFA 221", "X", hoje + timedelta(days=300)),
        (2, 932, "O.ALFA 222", "x", hoje + timedelta(days=200)),
        (2, 933, "O.ALFA 223", "x", hoje - timedelta(days=5)),  # já venceu
        (2, 934, "", "", None),  # livre
        (2, 935, "O.ALFA 225", "", None),  # marcada "Não": sem amostra
        (7, 951, "O.BETA 10", "x", (hoje + timedelta(days=100)).strftime("%d/%m/%Y")),  # data como texto
        (7, 970, "NAVIO SEM FAIXA 3", "x", hoje + timedelta(days=50)),
    ]
    for n, (col, caixa, embarque, sim, dia) in enumerate(linhas):
        linha = 6 + n
        aba.cell(linha, col, caixa); aba.cell(linha, col + 1, embarque or None)
        aba.cell(linha, col + 2, sim or None); aba.cell(linha, col + 4, dia)
        if not sim and embarque:
            aba.cell(linha, col + 3, "x")
    aba["N10"] = "931 até 935"; aba["O10"] = "O.ALFA"
    aba["N11"] = "951 até 955"; aba["O11"] = "O.BETA"
    aba["N12"] = "146 até 156"; aba["O12"] = "O.GAMA"  # pega as caixas do recebimento: a faixa começa na 154
    arquivo = io.BytesIO()
    livro.save(arquivo)
    return arquivo.getvalue()


def test_importar_planilha_ficticia_faixas_e_caixas_ocupadas(cliente, logado, hoje):
    logado()
    r = cliente.put("/arquivo/importar-planilha", content=_planilha(hoje))
    assert r.status_code == 200, r.text
    r = r.json()
    assert r["familias"] == 3 and r["caixas_importadas"] == 4 and r["sem_amostra"] == 2
    assert r["vencidas"] == 1 and r["ignoradas"]["fora_das_faixas"] == 1 and "ja_vencidas" not in r["ignoradas"]
    assert "4 caixas importadas" in r["texto"] and "1 já vencida" in r["texto"]

    faixas = {f["nome"]: f for f in cliente.get("/arquivo/faixas").json()["faixas"]}
    assert (faixas["O.GAMA"]["de"], faixas["O.GAMA"]["ate"]) == (154, 156)  # 146 a 153 são do recebimento
    assert faixas["O.ALFA"]["ocupadas"] == 3 and faixas["O.BETA"]["ocupadas"] == 1
    c = _caixa(cliente, "navio", 931)
    assert (c["navio"], c["viagem"], c["situacao"], c["descarte_em"]) == ("O.ALFA", "221", "Em uso", str(hoje + timedelta(days=300)))
    assert _caixa(cliente, "navio", 951)["descarte_em"] == str(hoje + timedelta(days=100))
    c = _caixa(cliente, "navio", 933)  # a que já venceu na planilha nasce vencida (vermelha), não livre (cinza)
    assert (c["navio"], c["viagem"], c["situacao"], c["descarte_em"]) == ("O.ALFA", "223", "Vencida", str(hoje - timedelta(days=5)))

    again = cliente.put("/arquivo/importar-planilha", content=_planilha(hoje)).json()  # repetir não duplica nada
    assert again["caixas_importadas"] == 0 and again["ignoradas"]["ja_existiam"] == 4
    assert _caixa(cliente, "navio", 933)["situacao"] == "Vencida"  # e abrir a tela de novo não descarta nada

    # o embarque seguinte da família vai direto para a próxima caixa livre da faixa (a 931, a 932 e a 933 já estão ocupadas)
    texto = _coleta(cliente, "O.ALFA 224", hoje, previa=True)["texto"]
    assert "Caixa do arquivo: 934 (a próxima livre da faixa)" in texto


def test_importar_so_admin_e_recusa_arquivo_que_nao_e_planilha(cliente, logado, hoje):
    logado("Analista")
    assert cliente.put("/arquivo/importar-planilha", content=_planilha(hoje)).status_code == 403
    logado("Admin")
    r = cliente.put("/arquivo/importar-planilha", content=b"isto nao e uma planilha")
    assert r.status_code == 422 and "Excel" in r.json()["detail"]
    vazio = io.BytesIO()
    Workbook().save(vazio)
    r = cliente.put("/arquivo/importar-planilha", content=vazio.getvalue())
    assert r.status_code == 422 and "Caixa" in r.json()["detail"]


def test_leitura_da_grade_da_planilha():
    from labflow_api.arquivo_planilha import interpretar

    grade = [[""] * 8 for _ in range(3)]
    grade[0] = ["", "Caixa", "Embarque", "Amostras", "", "", "", ""]
    grade[1] = ["", "", "", "Sim", "Não", "Data de Descarte", "", ""]
    grade[2] = ["", 7, "O.ALFA 12", "X", "", "01/02/2030", "01 at� 20", "O.ALFA"]
    dados = interpretar(grade)
    assert dados["familias"] == [{"nome": "O.ALFA", "de": 1, "ate": 20}]
    assert dados["caixas"] == [{"caixa": 7, "navio": "O.ALFA", "viagem": "12", "descarte": "2030-02-01"}]


# --- marcar como descartada e desfazer; liberar sozinha -------------------------------------------------------------------------


def _ocupar(conexao, caixa, navio, viagem, descarte, familia="NAVIO A"):
    conexao.execute("INSERT INTO arquivo_familias (nome, caixa_de, caixa_ate) VALUES (%s, %s, %s) ON CONFLICT DO NOTHING", (familia, caixa, caixa))
    conexao.execute("INSERT INTO arquivo_caixas (tipo, numero, familia) VALUES ('navio', %s, %s) ON CONFLICT DO NOTHING", (caixa, familia))
    conexao.execute(
        "INSERT INTO arquivo_navios (caixa, navio, viagem, origem, descarte_carga) VALUES (%s, %s, %s, 'carga', %s)", (caixa, navio, viagem, descarte)
    )


def test_marcar_caixa_do_navio_como_descartada_e_desfazer(cliente, logado, conexao, hoje):
    _ocupar(conexao, 961, "NAVIO A", "7", hoje + timedelta(days=400))
    logado()
    previa = cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 961})
    assert previa.status_code == 200 and previa.json()["previa"] and "marcada como descartada e liberada" in previa.json()["texto"]
    assert _caixa(cliente, "navio", 961)["situacao"] == "Em uso"  # a prévia não grava
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 961, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 961)["situacao"] == "Disponível"
    ultimo = cliente.get("/arquivo/descarte/navio/961").json()
    assert ultimo["automatico"] is False and ultimo["por"] and ultimo["reabrivel"] is True  # quem fez e quando ficam guardados
    assert "já está livre" in cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 961}).json()["detail"]

    assert cliente.post("/arquivo/reabrir", json={"tipo": "navio", "numero": 961, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 961)["navio"] == "NAVIO A"
    assert "já está ocupada" in cliente.post("/arquivo/reabrir", json={"tipo": "navio", "numero": 961}).json()["detail"]

    logado("Consultor")
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 961, "previa": False}).status_code == 403


def test_marcar_caixa_do_recebimento_como_descartada_e_desfazer(cliente, logado, hoje):
    logado("Analista")
    r = cliente.post(f"{REC}/registrar", json={"load": "98831", "item": "99902", "fabrica": "TMG", "lotes": "1-3", "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text
    pedido = {"load": "98831", "lotes": "1-3", "caixa": 142, "data": str(hoje), "previa": False}
    assert cliente.post("/arquivo/arquivar", json=pedido).status_code == 200
    assert _caixa(cliente, "recebimento", 142)["situacao"] == "Em uso"
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "recebimento", "numero": 142, "previa": False}).status_code == 200
    assert _caixa(cliente, "recebimento", 142)["situacao"] == "Disponível"
    assert cliente.get("/arquivo/descarte/recebimento/142").json()["reabrivel"] is True
    assert cliente.post("/arquivo/reabrir", json={"tipo": "recebimento", "numero": 142, "previa": False}).status_code == 200
    assert _caixa(cliente, "recebimento", 142)["itens"] == 1


def test_caixa_vencida_fica_vermelha_e_nao_se_descarta_sozinha(cliente, logado, conexao, hoje):
    _ocupar(conexao, 962, "NAVIO A", "8", hoje - timedelta(days=1))
    _ocupar(conexao, 963, "NAVIO A", "9", hoje - timedelta(days=2))
    logado()
    for _ in range(2):  # abrir a tela (e abrir de novo) nunca descarta: a caixa vencida segue em "Para descartar"
        caixas = cliente.get("/arquivo").json()["caixas"]
        assert next(c for c in caixas if c["tipo"] == "navio" and c["numero"] == 962)["situacao"] == "Vencida"
        assert next(c for c in caixas if c["tipo"] == "navio" and c["numero"] == 963)["situacao"] == "Vencida"
    assert cliente.get("/arquivo/bags").status_code == 200
    assert cliente.get("/arquivo/descarte/navio/962").json() is None  # nada foi descartado
    assert cliente.put("/arquivo/liberacao", json={"tipo": "navio", "ativa": True}).status_code in (404, 405)  # a chave saiu

    # só descarta quem clica em "Marcar como descartada"; e o "desfazer" devolve a caixa vencida
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 962, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 962)["situacao"] == "Disponível"
    assert cliente.post("/arquivo/reabrir", json={"tipo": "navio", "numero": 962, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 962)["situacao"] == "Vencida"
    assert conexao.execute("SELECT count(*) FROM arquivo_liberacao_auto WHERE ativa").fetchone()[0] == 0  # as três chaves desligadas


# --- bags dos tanques terra --------------------------------------------------------------------------------------------


def _coleta_terra(cliente, tanque, data):
    r = cliente.post("/analises/tanques/coleta", json={"origem": "terra", "tanques": tanque, "data": str(data), "previa": False})
    assert r.status_code == 200, r.text


def test_bags_por_tanque_descartar_a_mao_desfazer_e_detalhe(cliente, logado, hoje):
    logado()
    _coleta_terra(cliente, "34", hoje - timedelta(days=10))
    dados = cliente.get("/arquivo/bags").json()
    tanque = next(t for t in dados["tanques"] if t["tanque"] == "34")
    assert [b["situacao"] for b in tanque["bags"]] == ["Arquivado"]
    bag = tanque["bags"][0]
    assert bag["data_descarte"] == str(hoje - timedelta(days=10) + timedelta(days=365))  # 1 bag por coleta, 1 ano
    assert {t["tanque"] for t in dados["tanques"]} >= {"34", "49"}  # todos os tanques, mesmo sem bag

    det = cliente.get(f"/arquivo/bags/{bag['id']}").json()
    assert det["rastreio"] == f"/paginas/tanques-terra/{bag['coleta_id']}" and det["folhas_nfc"] == []

    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "tanque", "numero": 34, "id": bag["id"]}).json()["previa"] is True
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "tanque", "numero": 34, "id": bag["id"], "previa": False}).status_code == 200
    assert next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "34")["bags"] == []
    feita = next(t for t in cliente.get("/arquivo/bags", params={"descartadas": True}).json()["tanques"] if t["tanque"] == "34")["bags"][0]
    assert feita["situacao"] == "Descartado" and feita["descartado_por"] and feita["descartado_em"] and feita["automatico"] is False
    assert "já está descartada" in cliente.post("/arquivo/descartar-manual", json={"tipo": "tanque", "numero": 34, "id": bag["id"]}).json()["detail"]

    assert cliente.post("/arquivo/reabrir", json={"tipo": "tanque", "numero": 34, "id": bag["id"], "previa": False}).status_code == 200
    assert next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "34")["bags"][0]["situacao"] == "Arquivado"
    assert cliente.get("/arquivo/bags/999999999").status_code == 404


def test_bag_vencida_continua_na_lista_como_vencida_e_nao_se_descarta_sozinha(cliente, logado, hoje):
    logado()
    _coleta_terra(cliente, "35", hoje - timedelta(days=400))
    bags = next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "35")["bags"]
    assert [b["situacao"] for b in bags] == ["Vencido"] and bags[0]["automatico"] is False and bags[0]["descartado_por"] is None
    logado("Consultor")
    assert cliente.get("/arquivo/bags").json()["pode_gravar"] is False


def test_importar_recusa_arquivo_grande_e_planilha_com_linhas_demais(cliente, logado):
    logado()
    r = cliente.put("/arquivo/importar-planilha", content=b"x" * (5 * 1024 * 1024 + 10))
    assert r.status_code == 422 and "passa de 5 MB" in r.json()["detail"]
    livro = Workbook()
    aba = livro.active
    aba.title = "EMBARQUE"
    for n in range(1, 15_050):
        aba.cell(n, 1, n)
    grande = io.BytesIO()
    livro.save(grande)
    r = cliente.put("/arquivo/importar-planilha", content=grande.getvalue())
    assert r.status_code == 422 and "grande demais" in r.json()["detail"]
