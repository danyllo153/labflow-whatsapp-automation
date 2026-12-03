"""P36 (migration 136): contra amostra do embarque pela revisão da viagem.

Só "NAVIO EXEMPLO" (e "NAVIO ANTIGO" nos casos de coleta antiga), DESTINO A e DESTINO B: dados fictícios.
"""

import io
from datetime import date

import pytest
from pypdf import PdfReader

SENHA = "Senha-de-teste-1"
CAIXA = 931


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.contra"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def cenario(cliente, logado, conexao):
    """Família e caixas de navio (931 e 932), destinos e o navio NAVIO EXEMPLO cadastrado."""
    conexao.execute("INSERT INTO arquivo_familias (nome, caixa_de, caixa_ate) VALUES ('NAVIO EXEMPLO', 931, 932)")
    conexao.execute("INSERT INTO arquivo_caixas (tipo, numero, familia) VALUES ('navio', 931, 'NAVIO EXEMPLO'), ('navio', 932, 'NAVIO EXEMPLO')")
    logado()
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"}).status_code == 201
    return cliente.post("/navios", json={"nome": "NAVIO EXEMPLO"}).json()["id"]


def _tq(codigo, ton, item, loads, destino="DESTINO A"):
    return {"tq_navio": codigo, "ton": ton, "item": item, "loads": loads, "destino": destino, "tts": []}


TANQUES = [_tq("1C", 300, "129", ["50001"]), _tq("2P", 450, "2548", ["50002", "50003"]), _tq("3S", 200, "2548", ["50004"])]


def _criar(cliente, navio_id, tanques=None, viagem="07", numero=1):
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": navio_id, "viagem": viagem, "destino": "DESTINO A", "numero": numero, "data": "2027-01-05",
              "tanques": tanques or TANQUES},
    )
    assert r.status_code == 201, r.text
    return r.json()["viagem_id"]


def _nova_revisao(cliente, viagem_id, tanques, numero):
    r = cliente.post(f"/navios/viagens/{viagem_id}/revisoes", json={"numero": numero, "data": "2027-01-20", "tanques": tanques})
    assert r.status_code == 201, r.text


def _linhas(conexao, viagem_id):
    return conexao.execute(
        "SELECT tq_navio, tipo, loads, quantidade, fora_da_revisao_atual FROM app.navio_contra_amostras WHERE viagem_id = %s ORDER BY id",
        (viagem_id,),
    ).fetchall()


def _itens_da_caixa(cliente, caixa=CAIXA):
    r = cliente.get(f"/arquivo/navio/{caixa}")
    assert r.status_code == 200, r.text
    return {i["tanque"] or i["descricao"]: i for i in r.json()["itens"] if i["item"] in ("pote", "fcoj")}


def _laudo_texto(cliente, caixa=CAIXA):
    folhas = cliente.get(f"/arquivo/navio/{caixa}/laudo").json()
    assert len(folhas) == 1
    pdf = cliente.get(f"/laudos/contra-embarque/{folhas[0]['pagina_id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    return PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()


def _coleta_com_drops(conexao, viagem_id, tanque, lidos, dia_leitura="2027-03-10 12:00:00-03"):
    """Coleta de navio ligada à viagem, com D5/D10/D15; `lidos` = quantos drops (na ordem) já foram concluídos."""
    nid = conexao.execute(
        "INSERT INTO navios (nome, viagem) VALUES ('NAVIO ANTIGO', %s) ON CONFLICT (nome, viagem) DO UPDATE SET nome = EXCLUDED.nome RETURNING id",
        (f"v{viagem_id}",),
    ).fetchone()[0]
    cid = conexao.execute(
        "INSERT INTO coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id) VALUES ('navio', %s, %s, %s, %s) RETURNING id",
        (nid, tanque, date(2027, 2, 1), viagem_id),
    ).fetchone()[0]
    for n, dia in enumerate((5, 10, 15)):
        if n < lidos:
            conexao.execute(
                "INSERT INTO drops (coleta_id, dia, data_prevista, status, concluido_em) VALUES (%s, %s, %s, 'Concluído', %s)",
                (cid, dia, date(2027, 2, 1), dia_leitura),
            )
        else:
            conexao.execute("INSERT INTO drops (coleta_id, dia, data_prevista) VALUES (%s, %s, %s)", (cid, dia, date(2027, 2, 1)))
    return cid


# ------------------------------------------------------------------------------------------------ o que o laudo mostra

def test_revisao_cria_as_linhas_na_caixa_do_navio_e_o_laudo_mostra_o_load(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    assert _linhas(conexao, viagem) == [
        ("1C", "NFC", "50001", 1, False),
        ("2P", "FCOJ", "50002/50003", 3, False),  # 450 t = 3 amostras
        ("3S", "FCOJ", "50004", 1, False),
    ]
    caixa = conexao.execute("SELECT caixa, navio, viagem FROM arquivo_navios WHERE navio_viagem_id = %s", (viagem,)).fetchone()
    assert caixa == (CAIXA, "NAVIO EXEMPLO", "7")
    itens = _itens_da_caixa(cliente)
    assert set(itens) == {"1C", "2P", "3S"}
    assert itens["1C"]["item"] == "pote" and itens["1C"]["load"] == "50001" and itens["1C"]["quantidade"] == 1
    assert itens["2P"]["item"] == "fcoj" and itens["2P"]["load"] == "50002/50003" and itens["2P"]["quantidade"] == 3
    texto = _laudo_texto(cliente)
    assert "50001" in texto and "50002/50003" in texto and "50004" in texto  # o load, não o código do tanque
    assert "NAVIO EXEMPLO 7" in texto  # Observação = navio + viagem


def test_sem_load_na_revisao_o_laudo_continua_com_o_codigo_do_tanque(cliente, cenario, conexao):
    _criar(cliente, cenario, tanques=[_tq("1C", 300, "129", [])])
    assert _itens_da_caixa(cliente)["1C"]["load"] is None
    assert "1C" in _laudo_texto(cliente)


def test_repetir_nao_duplica_e_nova_revisao_ajusta_sem_apagar_o_arquivado(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    antes = conexao.execute("SELECT id, tq_navio FROM app.navio_contra_amostras WHERE viagem_id = %s ORDER BY id", (viagem,)).fetchall()
    r = cliente.post(f"/navios/viagens/{viagem}/contra-amostra")
    assert r.status_code == 200 and (r.json()["criadas"], r.json()["ajustadas"], r.json()["caixa"]) == (0, 0, CAIXA)
    assert conexao.execute("SELECT count(*) FROM arquivo_navios WHERE navio_viagem_id = %s", (viagem,)).fetchone()[0] == 1
    # a pessoa marca o pote do 1C e o FCOJ do 3S como arquivados
    itens = _itens_da_caixa(cliente)
    assert cliente.post("/arquivo/marcar-arquivado", json={"item": "pote", "ref_id": itens["1C"]["ref_id"]}).status_code == 200
    assert cliente.post("/arquivo/marcar-arquivado", json={"item": "fcoj", "ref_id": itens["3S"]["ref_id"]}).status_code == 200
    # a revisão 2: o 1C troca de load, o 2P muda de load e de toneladas, o 3S sai e o 4P entra
    _nova_revisao(cliente, viagem, [_tq("1C", 300, "129", ["50099"]), _tq("2P", 650, "2548", ["50002"]), _tq("4P", 100, "129", ["50005"])], 2)
    linhas = {c: (t, lo, q, f) for c, t, lo, q, f in _linhas(conexao, viagem)}
    assert linhas["1C"] == ("NFC", "50001", 1, False)  # já arquivado: não muda
    assert linhas["2P"] == ("FCOJ", "50002", 4, False)  # 650 t = 4 amostras (ajustado)
    assert linhas["3S"] == ("FCOJ", "50004", 1, True)  # saiu da revisão, mas nada foi apagado
    assert linhas["4P"] == ("NFC", "50005", 1, False)
    ids = conexao.execute("SELECT id FROM app.navio_contra_amostras WHERE viagem_id = %s ORDER BY id", (viagem,)).fetchall()
    assert [x[0] for x in ids[:3]] == [a[0] for a in antes]  # as três primeiras são as mesmas linhas (nada recriado)
    assert set(_itens_da_caixa(cliente)) == {"1C", "2P", "3S", "4P"}  # o 3S segue visível porque já estava arquivado
    # o que saiu e não foi arquivado some da caixa
    _nova_revisao(cliente, viagem, [_tq("1C", 300, "129", ["50099"])], 3)
    assert set(_itens_da_caixa(cliente)) == {"1C", "3S"}  # 2P e 4P saíram sem arquivo; o 3S fica (arquivado)
    assert len(_linhas(conexao, viagem)) == 4  # nenhuma linha apagada


def test_caixa_descartada_nao_muda_e_o_endpoint_avisa(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    conexao.execute("UPDATE arquivo_navios SET descartado_em = now() WHERE navio_viagem_id = %s", (viagem,))
    r = cliente.post(f"/navios/viagens/{viagem}/contra-amostra")
    assert r.status_code == 409 and "descartada" in r.json()["detail"]
    _nova_revisao(cliente, viagem, [_tq("9P", 100, "129", ["50077"])], 2)  # a revisão sobe do mesmo jeito
    assert [l[0] for l in _linhas(conexao, viagem)] == ["1C", "2P", "3S"]


def test_sem_familia_ou_sem_caixa_livre_a_revisao_sobe_e_o_passo_repete_depois(cliente, cenario, conexao):
    conexao.execute("DELETE FROM arquivo_caixas WHERE numero = 932")
    conexao.execute("UPDATE arquivo_familias SET caixa_ate = 931")
    primeiro = _criar(cliente, cenario, viagem="07")
    segundo = _criar(cliente, cenario, viagem="08", tanques=[_tq("1C", 300, "129", ["50011"])])
    assert conexao.execute("SELECT caixa FROM arquivo_navios WHERE navio_viagem_id = %s", (primeiro,)).fetchone() == (931,)
    assert conexao.execute("SELECT count(*) FROM arquivo_navios WHERE navio_viagem_id = %s", (segundo,)).fetchone() == (0,)
    assert len(_linhas(conexao, segundo)) == 1  # as linhas existem; esperam a caixa
    r = cliente.post(f"/navios/viagens/{segundo}/contra-amostra")
    assert r.status_code == 200 and r.json()["sem_caixa"] is True
    conexao.execute("UPDATE arquivo_navios SET descartado_em = now() WHERE navio_viagem_id = %s", (primeiro,))  # a 931 libera
    r = cliente.post(f"/navios/viagens/{segundo}/contra-amostra")
    assert r.json()["caixa"] == 931 and r.json()["criadas"] == 0 and len(_linhas(conexao, segundo)) == 1


def test_caixa_ja_reservada_pelo_nome_e_ligada_a_viagem(cliente, cenario, conexao):
    conexao.execute("INSERT INTO arquivo_navios (caixa, navio, viagem) VALUES (932, 'NAVIO EXEMPLO', '7')")
    viagem = _criar(cliente, cenario)
    assert conexao.execute("SELECT caixa FROM arquivo_navios WHERE navio_viagem_id = %s", (viagem,)).fetchone() == (932,)
    assert set(_itens_da_caixa(cliente, 932)) == {"1C", "2P", "3S"}


def test_linhas_antigas_da_mesma_viagem_nao_duplicam_na_caixa(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    cid = _coleta_com_drops(conexao, viagem, "1C", lidos=0)
    conexao.execute("INSERT INTO arquivo_amostras (coleta_id, tipo, data_descarte) VALUES (%s, 'pote', '2028-02-01')", (cid,))
    r = cliente.get(f"/arquivo/navio/{CAIXA}").json()["itens"]
    assert [i["tanque"] for i in r if i["item"] == "pote"] == ["1C"]  # só a da revisão


# ------------------------------------------------------------------------------------------------ a data de liberação

def _datas(cliente):
    return {t: i["data_descarte"] for t, i in _itens_da_caixa(cliente).items()}


def test_liberacao_a_definir_ate_o_ultimo_drop_ser_lido_e_depois_partida_mais_5_dias(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    # sem nenhuma coleta: a definir
    assert _datas(cliente) == {"1C": None, "2P": None, "3S": None}
    caixa = cliente.get(f"/arquivo/navio/{CAIXA}").json()["caixa"]
    assert caixa["descarte_em"] is None and caixa["situacao"] == "Em uso"
    # duas coletas; os drops D5 e D10 lidos, o D15 não: ainda a definir
    c1 = _coleta_com_drops(conexao, viagem, "1C", lidos=2)
    c2 = _coleta_com_drops(conexao, viagem, "2P", lidos=3, dia_leitura="2027-03-12 09:00:00-03")
    assert _datas(cliente)["1C"] is None
    assert "2028" not in _laudo_texto(cliente) and "2029" not in _laudo_texto(cliente)  # data em branco no laudo
    # o último drop da primeira coleta é lido em 10/03 (a outra, em 12/03): partida = 12/03 + 5 = 17/03/2027
    conexao.execute(
        "UPDATE drops SET status = 'Concluído', concluido_em = '2027-03-10 12:00:00-03' WHERE coleta_id = %s AND dia = 15", (c1,)
    )
    d = _datas(cliente)
    assert d["1C"] == "2028-03-17"  # NFC: 1 ano
    assert d["2P"] == "2029-03-17" and d["3S"] == "2029-03-17"  # FCOJ: 2 anos
    assert "17/03/2028" in _laudo_texto(cliente) and "17/03/2029" in _laudo_texto(cliente)
    assert cliente.get(f"/arquivo/navio/{CAIXA}").json()["caixa"]["descarte_em"] == "2029-03-17"  # a caixa libera na maior data
    assert c2 != c1


def test_sem_data_a_caixa_nao_vence_nem_pode_ser_descartada(cliente, cenario, conexao):
    viagem = _criar(cliente, cenario)
    caixa = cliente.get(f"/arquivo/navio/{CAIXA}").json()["caixa"]
    assert caixa["situacao"] == "Em uso" and caixa["descarte_em"] is None
    r = cliente.post("/arquivo/descartar", json={"tipo": "navio", "numero": CAIXA, "previa": False})
    assert r.status_code == 422 and "ainda não tem data de liberação" in r.json()["detail"]
    assert conexao.execute("SELECT descartado_em FROM arquivo_navios WHERE navio_viagem_id = %s", (viagem,)).fetchone() == (None,)


def test_data_inicial_escolhida_a_mao_vale_no_lugar_da_partida(cliente, cenario, conexao):
    _criar(cliente, cenario)
    assert cliente.post("/arquivo/data-inicial", json={"numero": CAIXA, "data": "2027-04-01", "previa": False}).status_code == 200
    d = _datas(cliente)
    assert d["1C"] == "2028-04-01" and d["2P"] == "2029-04-01"


def test_so_quem_registra_coleta_gera_e_a_viagem_precisa_existir(cliente, cenario, logado):
    viagem = _criar(cliente, cenario)
    assert cliente.post("/navios/viagens/999999/contra-amostra").status_code == 404
    logado("Consultor")
    assert cliente.post(f"/navios/viagens/{viagem}/contra-amostra").status_code == 403
    cliente.cookies.clear()
    assert cliente.post(f"/navios/viagens/{viagem}/contra-amostra").status_code == 401
