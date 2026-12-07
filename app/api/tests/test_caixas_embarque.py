"""Caixas do embarque e bags dos tanques terra (migration 115): faixas por navio, próxima caixa livre, faixa cheia, importar a
planilha, marcar como descartada e desfazer, liberação sozinha e bags. Tudo fictício: navios "NAVIO A/B/C", caixas 9xx."""

import io
from datetime import timedelta

import pytest

from tests.conftest import cadastrar_revisao_do_texto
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


@pytest.fixture(autouse=True)
def _guardar_conexao(conexao):
    global _CON
    _CON = conexao


def _coleta(cliente, navio, data, previa=False, tanques="1C"):
    cadastrar_revisao_do_texto(_CON, navio)  # a coleta de tanque do navio exige a revisão da viagem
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
    # app sem níveis (migration 142): qualquer usuário logado descarta
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "navio", "numero": 961, "previa": False}).status_code == 200
    assert _caixa(cliente, "navio", 961)["situacao"] == "Disponível"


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
    r = cliente.post("/analises/tanques/coleta", json={"origem": "terra", "tipo_tt": "previa", "tanques": tanque, "data": str(data), "previa": False})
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


# --- faixas do recebimento configuráveis (migration 120) e "Arquivado" marcado à mão (migration 121) ----------------------------


def _faixas_rec(cliente):
    return cliente.get("/arquivo/faixas-recebimento").json()


def test_faixas_do_recebimento_vem_da_carga_inicial_e_so_admin_muda(cliente, logado, conexao):
    logado("Analista")
    dados = _faixas_rec(cliente)
    assert [(f["de"], f["ate"], f["caixas"]) for f in dados["faixas"]] == [(121, 153, 33)]  # o que valia até aqui
    assert dados["texto"] == "121 a 153" and dados["pode_configurar"] is False
    assert cliente.put("/arquivo/faixas-recebimento", json={"de": 960, "ate": 961}).status_code == 403
    assert cliente.post("/arquivo/faixas-recebimento/remover", json={"de": 150, "ate": 153}).status_code == 403
    antes = conexao.execute("SELECT count(*) FROM arquivo_caixas WHERE tipo = 'recebimento'").fetchone()[0]
    assert antes == 33


def test_admin_muda_a_faixa_do_recebimento_e_o_arquivar_acompanha_sem_nova_versao(cliente, logado, hoje):
    logado()
    r = cliente.put("/arquivo/faixas-recebimento", json={"de": 960, "ate": 962})
    assert r.status_code == 200 and "960 a 962" in r.json()["texto"]
    assert _faixas_rec(cliente)["texto"] == "121 a 153, 960 a 962"
    assert _caixa(cliente, "recebimento", 961)["situacao"] == "Disponível"
    repetir = cliente.put("/arquivo/faixas-recebimento", json={"de": 960, "ate": 962}).json()
    assert repetir["dados"]["novas"] == 0  # repetir não duplica

    # arquivar numa caixa da faixa nova funciona; fora das faixas recusa e diz quais são
    cliente.post(f"{REC}/registrar", json={"load": "98841", "item": "99902", "fabrica": "TMG", "lotes": "1-3", "data": str(hoje), "previa": False})
    ok = cliente.post("/arquivo/arquivar", json={"load": "98841", "lotes": "1-3", "caixa": 960, "data": str(hoje), "previa": False})
    assert ok.status_code == 200, ok.text
    fora = cliente.post("/arquivo/arquivar", json={"load": "98841", "lotes": "1-3", "caixa": 970, "data": str(hoje), "previa": True})
    assert fora.status_code == 422 and "121 a 153, 960 a 962" in fora.json()["detail"]

    # tirar o fim da faixa antiga (sem amostra) muda o que é recebimento: a 153 passa a ser recusada
    assert cliente.post("/arquivo/faixas-recebimento/remover", json={"de": 150, "ate": 153}).status_code == 200
    assert _faixas_rec(cliente)["texto"] == "121 a 149, 960 a 962"
    recusa = cliente.post("/arquivo/arquivar", json={"load": "98841", "lotes": "1-3", "caixa": 153, "data": str(hoje), "previa": True})
    assert recusa.status_code == 422 and "121 a 149, 960 a 962" in recusa.json()["detail"]


def test_caixa_com_amostra_nao_sai_da_faixa_sem_aviso(cliente, logado, hoje, conexao):
    logado()
    cliente.post(f"{REC}/registrar", json={"load": "98842", "item": "99902", "fabrica": "TMG", "lotes": "1-3", "data": str(hoje), "previa": False})
    assert cliente.post("/arquivo/arquivar", json={"load": "98842", "lotes": "1-3", "caixa": 130, "data": str(hoje), "previa": False}).status_code == 200
    antes = conexao.execute("SELECT count(*) FROM arquivo_caixas WHERE tipo = 'recebimento'").fetchone()[0]
    r = cliente.post("/arquivo/faixas-recebimento/remover", json={"de": 125, "ate": 135})
    assert r.status_code == 422 and "130" in r.json()["detail"] and "Nada foi alterado" in r.json()["detail"]
    assert conexao.execute("SELECT count(*) FROM arquivo_caixas WHERE tipo = 'recebimento'").fetchone()[0] == antes  # nada sumiu
    assert _caixa(cliente, "recebimento", 130)["itens"] == 1
    # descartada também não sai (guarda o histórico)
    assert cliente.post("/arquivo/descartar-manual", json={"tipo": "recebimento", "numero": 130, "previa": False}).status_code == 200
    assert cliente.post("/arquivo/faixas-recebimento/remover", json={"de": 130, "ate": 130}).status_code == 422
    # fora do que é recebimento
    assert "Nenhuma caixa" in cliente.post("/arquivo/faixas-recebimento/remover", json={"de": 800, "ate": 810}).json()["detail"]


def test_faixa_do_recebimento_nao_pega_caixa_de_navio_e_valida_entrada(cliente, logado):
    logado()
    _faixa(cliente, "NAVIO A", 901, 902)
    r = cliente.put("/arquivo/faixas-recebimento", json={"de": 900, "ate": 903})
    assert r.status_code == 422 and "NAVIO A" in r.json()["detail"]
    assert cliente.put("/arquivo/faixas-recebimento", json={"de": 970, "ate": 960}).status_code == 422
    assert cliente.put("/arquivo/faixas-recebimento", json={"de": 0, "ate": 5}).status_code == 422
    # e a faixa do navio também não pega o recebimento (mensagem lê a faixa do banco)
    r2 = cliente.put("/arquivo/faixas", json={"nome": "NAVIO B", "de": 150, "ate": 160})
    assert r2.status_code == 422 and "recebimento (121 a 153)" in r2.json()["detail"]


def test_bag_nasce_pendente_para_arquivar_e_ganha_quem_e_quando_ao_marcar(cliente, logado, hoje):
    logado("Analista")
    _coleta_terra(cliente, "36", hoje - timedelta(days=3))
    bag = next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "36")["bags"][0]
    assert bag["pendente_arquivar"] is True and bag["arquivado_por"] is None and bag["arquivado_em"] is None
    cx = cliente.get("/arquivo/tanque/36").json()
    assert cx["caixa"]["pendentes"] == 1 and cx["itens"][0]["pendente_arquivar"] is True

    r = cliente.post("/arquivo/marcar-arquivado", json={"item": "bag", "ref_id": bag["id"]})
    assert r.status_code == 200, r.text
    bag = next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "36")["bags"][0]
    assert bag["pendente_arquivar"] is False and bag["arquivado_por"] and bag["arquivado_em"]
    cx = cliente.get("/arquivo/tanque/36").json()
    assert cx["caixa"]["pendentes"] == 0 and cx["itens"][0]["pendente_arquivar"] is False and cx["itens"][0]["arquivado_por"]
    assert "já está marcado" in cliente.post("/arquivo/marcar-arquivado", json={"item": "bag", "ref_id": bag["id"]}).json()["detail"]

    assert cliente.post("/arquivo/desmarcar-arquivado", json={"item": "bag", "ref_id": bag["id"]}).status_code == 200
    assert next(t for t in cliente.get("/arquivo/bags").json()["tanques"] if t["tanque"] == "36")["bags"][0]["pendente_arquivar"] is True
    assert cliente.post("/arquivo/desmarcar-arquivado", json={"item": "bag", "ref_id": bag["id"]}).status_code == 422


def test_marcar_a_caixa_inteira_e_so_quem_pode(cliente, logado, hoje):
    logado()
    _coleta_terra(cliente, "37", hoje - timedelta(days=3))
    _coleta_terra(cliente, "37", hoje - timedelta(days=2))
    assert cliente.get("/arquivo/tanque/37").json()["caixa"]["pendentes"] == 2
    logado("Consultor")
    assert cliente.post("/arquivo/marcar-caixa", json={"tipo": "tanque", "numero": 37}).status_code == 403
    logado("Analista")
    r = cliente.post("/arquivo/marcar-caixa", json={"tipo": "tanque", "numero": 37})
    assert r.status_code == 200 and r.json()["dados"]["marcados"] == 2
    assert cliente.get("/arquivo/tanque/37").json()["caixa"]["pendentes"] == 0
    assert "Nada pendente" in cliente.post("/arquivo/marcar-caixa", json={"tipo": "tanque", "numero": 37}).json()["detail"]
    assert cliente.post("/arquivo/marcar-arquivado", json={"item": "bag", "ref_id": 999999999}).status_code == 422
    assert cliente.post("/arquivo/marcar-arquivado", json={"item": "recebimento", "ref_id": 1}).status_code == 422


def test_detalhe_das_bags_da_caixa_numa_chamada_so_igual_ao_detalhe_de_cada_bag(cliente, logado, hoje):
    """Leva 3: a tela da caixa pedia uma chamada por bag; agora uma só traz todas (descartadas inclusive), as mesmas do detalhe."""
    assert cliente.get("/arquivo/bags-da-caixa/34").status_code == 401  # sem login, nada
    logado("Analista")
    _coleta_terra(cliente, "34", hoje - timedelta(days=10))
    _coleta_terra(cliente, "34", hoje - timedelta(days=20))
    _coleta_terra(cliente, "35", hoje - timedelta(days=5))
    todas = next(t for t in cliente.get("/arquivo/bags", params={"descartadas": True}).json()["tanques"] if t["tanque"] == "34")["bags"]
    assert len(todas) == 2
    lote = cliente.get("/arquivo/bags-da-caixa/34")
    assert lote.status_code == 200
    assert lote.json() == [cliente.get(f"/arquivo/bags/{b['id']}").json() for b in todas]  # mesmo conteúdo, mesma ordem
    assert {d["bag"]["tanque"] for d in lote.json()} == {"34"}  # a bag do tanque 35 não vem junto
    assert cliente.get("/arquivo/bags-da-caixa/9999").json() == []  # caixa sem bag: lista vazia
    assert cliente.get("/arquivo/bags-da-caixa/abc").status_code == 422
