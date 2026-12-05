"""N08 e N13: coleta de tanque do navio pela revisão, recomendado para analisar e tanque terra prévia × definitivo.

Só "NAVIO EXEMPLO", DESTINO A e DESTINO B (repositório público). Sem migration nova (usa 130, 131, 133, 134 e a função 042).
"""

from datetime import timedelta
from pathlib import Path

import pytest

SENHA = "Senha-de-teste-1"
FIXTURE = Path(__file__).parent / "fixtures" / "revisao_navio_exemplo.txt"
# tanques da fixture: 9C e 8C (FCOJ), 2P/2S (NFC, TT 36), 3P/3S (NFC, TT 35), mais um


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


@pytest.fixture
def viagem(cliente, logado):
    """NAVIO EXEMPLO, viagem 999, com a revisão da fixture (DESTINO A com Howard, DESTINO B com TAB individual)."""
    logado()
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"}).status_code == 201
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True}).status_code == 201
    nid = cliente.post("/navios", json={"nome": "NAVIO EXEMPLO"}).json()["id"]
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": nid, "viagem": "999", "destino": "DESTINO A", "numero": 2, "data": "2027-01-05", "tanques": lido["tanques"]},
    )
    assert r.status_code == 201, r.text
    return r.json()["viagem_id"]


@pytest.fixture
def viagem_sem_revisao(conexao):
    nid = conexao.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO SEM REVISAO') RETURNING id").fetchone()[0]
    return conexao.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '7') RETURNING id", (nid,)).fetchone()[0]


def _coletar(cliente, viagem_id, tanques, data, previa=False):
    return cliente.post(
        "/analises/tanques-navio/coleta", json={"viagem_id": viagem_id, "tanques": tanques, "data": str(data), "previa": previa}
    )


def _um(conexao, sql, *p):
    return conexao.execute(sql, p).fetchone()[0]


# ---------------------------------------------------------------------------------------------- N08: coleta do navio
def test_disponiveis_sao_so_os_tanques_da_revisao_atual(cliente, viagem):
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{viagem}/coleta").json()
    assert corpo["tem_revisao"] and corpo["navio"] == "NAVIO EXEMPLO" and corpo["viagem"] == "999"
    codigos = [t["codigo"] for t in corpo["tanques"]]
    # pedido do cliente: a lista mostra só o item 129 (NFC); 9C e 8C (outros itens) ficam de fora
    assert {"2P", "2S", "3P", "3S"} <= set(codigos) and "5P" not in codigos
    assert "9C" not in codigos and "8C" not in codigos
    assert all(t["produto"] == "NFC" and t["item"] == "129" for t in corpo["tanques"])
    assert corpo["sem_nfc"] is False and corpo["mensagem"] is None
    assert all(not t["coletado"] for t in corpo["tanques"])
    por = {t["codigo"]: t for t in corpo["tanques"]}
    assert por["2P"]["tt"] == "36"
    assert {x["tt"] for x in corpo["tt"]["faltando"]} >= {"36", "35"}  # quadro TT: ninguém coletado ainda


def _revisao_so_com(cliente, itens_que_ficam, viagem="777", itens_por_tanque=None, navio="NAVIO EXEMPLO"):
    """Cria NAVIO EXEMPLO com a revisão da fixture, deixando só os tanques cujo item está em `itens_que_ficam`."""
    cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"})
    cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True})
    nid = _navio(cliente, navio)
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    tanques = [t for t in lido["tanques"] if str(t.get("item") or "").split(" ")[0] in itens_que_ficam]
    for t in tanques:
        if itens_por_tanque and t["tq_navio"] in itens_por_tanque:
            t["itens"] = itens_por_tanque[t["tq_navio"]]  # um tanque com vários itens
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": nid, "viagem": viagem, "destino": "DESTINO A", "numero": 1, "data": "2027-01-05", "tanques": tanques},
    )
    assert r.status_code == 201, r.text
    return r.json()["viagem_id"]


def test_lista_de_coleta_so_tem_129_mesmo_com_8c_e_9c_na_revisao(cliente, logado, conexao):
    logado()
    vid = _revisao_so_com(cliente, {"129", "2001", "2002"})
    assert _um(conexao, "SELECT count(*) FROM app.navio_revisao_tanques WHERE tq_navio IN ('8C', '9C')") == 2  # estão na revisão  # 8C e 9C (itens 2002 e 2001) entram na revisão junto com os 129
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").json()
    codigos = {t["codigo"] for t in corpo["tanques"]}
    assert not ({"8C", "9C"} & codigos)
    assert {"2P", "2S", "3P", "3S"} <= codigos
    assert all(t["produto"] == "NFC" for t in corpo["tanques"])


def test_tanque_com_varios_itens_que_inclui_129_aparece_na_lista(cliente, logado):
    logado()
    vid = _revisao_so_com(cliente, {"2001", "2002"}, viagem="779", itens_por_tanque={"9C": ["2001", "129"], "8C": ["2002"]})
    codigos = {t["codigo"] for t in cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").json()["tanques"]}
    assert codigos == {"9C"}  # 9C tem 2001 e 129: aparece; 8C (só 2002) fica de fora
    # o item escrito "2001/129" (uma só string) é dividido por "/"; "129A" não é 129
    vid = _revisao_so_com(cliente, {"2001", "2002"}, viagem="780", itens_por_tanque={"9C": ["2001/129"], "8C": ["129A"]}, navio="NAVIO TESTE")
    codigos = {t["codigo"] for t in cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").json()["tanques"]}
    assert codigos == {"9C"}


def test_tem_item_nfc_le_cada_parte_e_exige_fim_ou_espaco():
    from labflow_api.rotas_tanques_navio import _tem_item_nfc

    def t(*itens):
        return {"itens": list(itens)}

    assert _tem_item_nfc(t("129")) and _tem_item_nfc(t("129 SCL")) and _tem_item_nfc(t(" 129 "))
    assert _tem_item_nfc(t("2001/129")) and _tem_item_nfc(t("2001", "129")) and _tem_item_nfc(t("129/2001"))
    assert not _tem_item_nfc(t("129A")) and not _tem_item_nfc(t("1290")) and not _tem_item_nfc(t("2001/129B"))
    assert not _tem_item_nfc(t("2001", "2002")) and not _tem_item_nfc(t()) and not _tem_item_nfc(t(None, ""))


def test_revisao_sem_nenhum_129_devolve_lista_vazia_e_mensagem(cliente, logado, conexao):
    logado()
    vid = _revisao_so_com(cliente, {"2001", "2002"}, viagem="778")
    assert _um(conexao, "SELECT count(*) FROM app.navio_revisao_tanques") == 2
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").json()
    assert corpo["tem_revisao"] is True and corpo["tanques"] == []
    assert corpo["sem_nfc"] is True and corpo["mensagem"] == "Esta revisão não tem tanques NFC (129)."


def test_viagem_sem_revisao_recusa_a_coleta_do_tanque(cliente, logado, viagem_sem_revisao, hoje, conexao):
    logado()
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{viagem_sem_revisao}/coleta").json()
    assert corpo["tem_revisao"] is False and corpo["tanques"] == []
    r = _coletar(cliente, viagem_sem_revisao, ["1C"], hoje)
    assert r.status_code == 422 and "cadastre a revisão em Navios" in r.json()["detail"]
    assert _um(conexao, "SELECT count(*) FROM coletas WHERE navio_viagem_id = %s", viagem_sem_revisao) == 0


def test_tanque_fora_da_revisao_e_viagem_inexistente_sao_recusados(cliente, viagem, hoje):
    r = _coletar(cliente, viagem, ["5P"], hoje)
    assert r.status_code == 422 and "não está na revisão atual" in r.json()["detail"]
    assert _coletar(cliente, 999999, ["2P"], hoje).status_code == 404


def test_previa_nao_grava_e_confirmar_grava_uma_coleta_por_tanque(cliente, viagem, hoje, conexao):
    antes = _um(conexao, "SELECT count(*) FROM coletas")
    previa = _coletar(cliente, viagem, ["2P", "2S"], hoje, previa=True)
    assert previa.status_code == 200 and previa.json()["previa"] is True and "NAVIO EXEMPLO 999" in previa.json()["texto"]
    assert _um(conexao, "SELECT count(*) FROM coletas") == antes
    r = _coletar(cliente, viagem, ["2P", "2S"], hoje)
    assert r.status_code == 200, r.text
    assert _um(conexao, "SELECT count(*) FROM coletas") == antes + 2  # 2P e 2S = 2 coletas; o TT 36 não vira coleta
    linhas = conexao.execute("SELECT tanque, navio_viagem_id FROM coletas WHERE navio_viagem_id = %s ORDER BY tanque", (viagem,)).fetchall()
    assert linhas == [("2P", viagem), ("2S", viagem)]
    # as amostras previstas (Normal e Stress) dos dois tanques ficaram ligadas à coleta
    assert _um(conexao, "SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s AND coleta_id IS NOT NULL", viagem) == 4
    assert _um(conexao, "SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s AND tq_navio = '9C' AND coleta_id IS NOT NULL", viagem) == 0
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{viagem}/coleta").json()
    assert {t["codigo"] for t in corpo["tanques"] if t["coletado"]} == {"2P", "2S"}


def test_registrar_todos_menos_dois_grava_o_resto_e_duplicada_e_recusada(cliente, viagem, hoje, conexao):
    todos = [t["codigo"] for t in cliente.get(f"/analises/tanques-navio/viagens/{viagem}/coleta").json()["tanques"]]
    resto = list(todos)  # a lista já vem só com os NFC (129)
    assert _coletar(cliente, viagem, resto, hoje).status_code == 200
    assert _um(conexao, "SELECT count(*) FROM coletas WHERE navio_viagem_id = %s", viagem) == len(resto)
    r = _coletar(cliente, viagem, [resto[0]], hoje)
    assert r.status_code == 422 and "Coleta já registrada" in r.json()["detail"]
    assert _um(conexao, "SELECT count(*) FROM coletas WHERE navio_viagem_id = %s", viagem) == len(resto)  # nada a mais


def test_coleta_antiga_sem_ligacao_continua_aparecendo_na_lista_de_coletas(cliente, viagem, hoje, conexao, com_revisao):
    com_revisao("NAVIO ANTIGO", "5")
    # coleta de navio pelo texto (jeito antigo): sem navio_viagem_id; a lista de coletas ainda a mostra
    r = cliente.post("/analises/tanques/coleta", json={"origem": "navio", "navio": "NAVIO ANTIGO 5", "tanques": "1C", "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text
    lista = cliente.get("/analises/tanques/coletas", params={"origem": "navio"}).json()
    assert lista  # aparece
    assert _um(
        conexao,
        "SELECT count(*) FROM coletas c JOIN navios n ON n.id = c.navio_id WHERE n.nome = 'NAVIO ANTIGO' AND c.navio_viagem_id IS NULL",
    ) == 1


# ---------------------------------------------------------------------------------------------- N08: recomendado
def test_recomendado_so_o_coletado_e_ainda_nao_analisado(cliente, viagem, hoje):
    assert cliente.get(f"/analises/tanques-navio/viagens/{viagem}/recomendado").json()["tanques"] == []
    assert _coletar(cliente, viagem, ["2P", "9C"], hoje).status_code == 200
    por = {t["codigo"]: t for t in cliente.get(f"/analises/tanques-navio/viagens/{viagem}/recomendado").json()["tanques"]}
    assert set(por) == {"2P", "9C"}
    assert por["2P"]["nfc"] and por["2P"]["recomendado"] == ["Normal", "Stress"] and por["2P"]["extras"] == []
    assert por["9C"]["nfc"] is False and por["9C"]["extras"] == ["Coliformes", "Howard"]  # FCOJ de DESTINO A (EUA)


def test_recomendado_some_depois_de_analisar_e_o_stress_vem_24h_depois(cliente, viagem, hoje):
    assert _coletar(cliente, viagem, ["2P"], hoje - timedelta(days=2)).status_code == 200
    normal = {"origem": "navio", "navio": "NAVIO EXEMPLO 999", "tanques": "2P", "data": str(hoje - timedelta(days=1)), "frasco": "Normal", "previa": False}
    assert cliente.post("/analises/tanques/analise", json=normal).status_code == 200
    t = cliente.get(f"/analises/tanques-navio/viagens/{viagem}/recomendado").json()["tanques"]
    assert [x["codigo"] for x in t] == ["2P"] and t[0]["recomendado"] == ["Stress"]
    assert t[0]["stress_a_partir"] == str(hoje)  # Normal ontem + 24 h
    stress = {**normal, "frasco": "Stress", "data": str(hoje)}
    assert cliente.post("/analises/tanques/analise", json=stress).status_code == 200
    assert cliente.get(f"/analises/tanques-navio/viagens/{viagem}/recomendado").json()["tanques"] == []


def test_coleta_do_navio_exige_login(cliente, viagem, hoje):
    cliente.cookies.clear()
    assert cliente.get(f"/analises/tanques-navio/viagens/{viagem}/coleta").status_code == 401
    assert _coletar(cliente, viagem, ["2P"], hoje).status_code == 401


# ---------------------------------------------------------------------------------------------- N13: tanque terra
def _terra(cliente, tanques, data, previa=False, **extra):
    return cliente.post("/analises/tanques/coleta", json={"origem": "terra", "tanques": tanques, "data": str(data), "previa": previa, **extra})


def test_coleta_nova_de_terra_sem_destino_e_sem_previa_e_recusada(cliente, logado, hoje, conexao):
    logado()
    antes = _um(conexao, "SELECT count(*) FROM coletas")
    for extra in ({}, {"tipo_tt": "definitivo"}, {"tipo_tt": "previa", "viagem_id": 1}):
        r = _terra(cliente, "9971", hoje, **extra)
        assert r.status_code == 422, (extra, r.text)
    assert _um(conexao, "SELECT count(*) FROM coletas") == antes


def test_terra_previa_grava_sem_destino(cliente, logado, hoje, conexao):
    logado()
    assert _terra(cliente, "9971", hoje, tipo_tt="previa").status_code == 200
    assert conexao.execute("SELECT tipo_tt, navio_viagem_id FROM coletas WHERE tanque = '9971'").fetchone() == ("previa", None)


def test_terra_definitivo_funciona_com_viagem_sem_revisao(cliente, logado, viagem_sem_revisao, hoje, conexao):
    logado()
    assert _terra(cliente, "9972", hoje, tipo_tt="definitivo", viagem_id=viagem_sem_revisao).status_code == 200
    assert conexao.execute("SELECT tipo_tt, navio_viagem_id FROM coletas WHERE tanque = '9972'").fetchone() == ("definitivo", viagem_sem_revisao)
    assert _terra(cliente, "9973", hoje, tipo_tt="definitivo", viagem_id=999999).status_code == 404


# ---------------------------------------------------------------------------------------------- 145: navio que vai embarcar, sem revisão
def _navio(cliente, nome="NAVIO TESTE"):
    return cliente.post("/navios", json={"nome": nome}).json()["id"]


def _destino_futuro(conexao, tanque):
    return conexao.execute(
        "SELECT tipo_tt, navio_viagem_id, destino_navio_id, destino_viagem_texto FROM coletas WHERE tanque = %s", (tanque,)
    ).fetchone()


def test_terra_para_navio_que_vai_embarcar_grava_navio_e_viagem_sem_revisao(cliente, logado, hoje, conexao):
    logado()
    nid = _navio(cliente)
    r = _terra(cliente, "9990", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="  V001  ")
    assert r.status_code == 200, r.text
    assert _destino_futuro(conexao, "9990") == ("definitivo", None, nid, "V001")  # sem espaço nas pontas
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '9990'")
    d = cliente.get(f"/coletas/{cid}").json()
    assert d["tipo_tt"] == "definitivo" and d["destino_sem_revisao"] is True
    assert d["destino"] == "NAVIO TESTE · viagem V001 (sem revisão)"


def test_terra_navio_que_vai_embarcar_o_servidor_recusa_dados_ruins(cliente, logado, hoje, conexao):
    logado()
    nid = _navio(cliente)
    antes = _um(conexao, "SELECT count(*) FROM coletas")
    ruins = [
        {"destino_navio_id": nid},  # sem viagem
        {"destino_navio_id": nid, "destino_viagem": ""},
        {"destino_navio_id": nid, "destino_viagem": "   "},
        {"destino_navio_id": nid, "destino_viagem": "V" * 21},  # passou de 20
        {"destino_navio_id": nid, "destino_viagem": "<b>V1</b>"},
        {"destino_navio_id": nid, "destino_viagem": "V1\nV2"},
        {"destino_viagem": "V001"},  # sem navio
        {"destino_navio_id": nid, "destino_viagem": "V001", "viagem_id": 1},  # os dois destinos juntos
    ]
    for extra in ruins:
        r = _terra(cliente, "9991", hoje, tipo_tt="definitivo", **extra)
        assert r.status_code == 422, (extra, r.status_code, r.text)
    assert _terra(cliente, "9991", hoje, tipo_tt="definitivo", destino_navio_id=999999, destino_viagem="V001").status_code == 404
    assert _terra(cliente, "9991", hoje, tipo_tt="previa", destino_navio_id=nid, destino_viagem="V001").status_code == 422
    assert _um(conexao, "SELECT count(*) FROM coletas") == antes
    assert _terra(cliente, "9991", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="V" * 20).status_code == 200  # 20 cabe


def test_terra_navio_desativado_recebe_destino_sem_revisao(cliente, logado, hoje, conexao):
    """"Navio que vai embarcar" lista a frota inteira (ainda não se sabe qual embarca): navio desativado também vale."""
    logado()
    nid = _navio(cliente)
    conexao.execute("UPDATE app.navios_nossos SET ativo = false WHERE id = %s", (nid,))
    assert _terra(cliente, "9992", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="V001").status_code == 200
    assert _destino_futuro(conexao, "9992") == ("definitivo", None, nid, "V001")


def test_viagem_digitada_que_ja_existe_vira_a_propria_viagem(cliente, viagem, hoje, conexao):
    nid = _um(conexao, "SELECT navio_id FROM app.navio_viagens WHERE id = %s", viagem)
    assert _terra(cliente, "9993", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="0999").status_code == 200
    assert _destino_futuro(conexao, "9993") == ("definitivo", viagem, None, None)


def test_criar_a_revisao_depois_liga_o_tanque_coletado_antes_sem_redigitar(cliente, logado, hoje, conexao):
    logado()
    nid = _navio(cliente, "NAVIO EXEMPLO")
    # o lab coleta o TT 36 e outro TT antes de existir a revisão; uma coleta de OUTRA viagem não pode ser levada junto
    assert _terra(cliente, "36", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="0999").status_code == 200
    assert _terra(cliente, "9994", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="V888").status_code == 200
    assert _um(conexao, "SELECT count(*) FROM app.navio_tt_ligacoes") == 0
    cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"})
    cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True})
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": nid, "viagem": "999", "destino": "DESTINO A", "numero": 1, "data": "2027-01-05", "tanques": lido["tanques"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["tt_adotados"] == 1
    vid = r.json()["viagem_id"]
    assert _destino_futuro(conexao, "36") == ("definitivo", vid, None, None)  # agora aponta para a viagem criada
    assert _destino_futuro(conexao, "9994")[1:] == (None, nid, "V888")  # outra viagem continua esperando
    ligados = conexao.execute(
        """SELECT t.tq_navio FROM app.navio_tt_ligacoes l JOIN app.navio_revisao_tanques t ON t.id = l.revisao_tanque_id ORDER BY t.tq_navio"""
    ).fetchall()
    assert ligados == [("2P",), ("2S",)]  # o TT 36 encheu o 2P e o 2S, sem ninguém redigitar
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{vid}/coleta").json()
    assert "36" in {c["tt"] for c in corpo["tt"]["coletados"]}


def test_outro_navio_com_a_mesma_viagem_digitada_nao_e_adotado(cliente, logado, hoje, conexao):
    logado()
    nid = _navio(cliente, "NAVIO EXEMPLO")
    outro = _navio(cliente, "NAVIO TESTE")
    assert _terra(cliente, "36", hoje, tipo_tt="definitivo", destino_navio_id=outro, destino_viagem="999").status_code == 200
    cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"})
    cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True})
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    r = cliente.post(
        "/navios/viagens",
        json={"navio_id": nid, "viagem": "999", "destino": "DESTINO A", "numero": 1, "data": "2027-01-05", "tanques": lido["tanques"]},
    )
    assert r.status_code == 201, r.text
    assert r.json()["tt_adotados"] == 0
    assert _destino_futuro(conexao, "36") == ("definitivo", None, outro, "999")  # continua esperando o navio dele
    assert _um(conexao, "SELECT count(*) FROM app.navio_tt_ligacoes") == 0


def test_banco_recusa_destino_sem_revisao_torto(conexao, cliente, logado, hoje):
    import psycopg

    logado()
    nid = _navio(cliente)
    assert _terra(cliente, "9995", hoje, tipo_tt="definitivo", destino_navio_id=nid, destino_viagem="V001").status_code == 200
    for sql in (
        "UPDATE coletas SET destino_viagem_texto = ' V001' WHERE tanque = '9995'",  # espaço na ponta
        "UPDATE coletas SET destino_viagem_texto = repeat('V', 21) WHERE tanque = '9995'",
        "UPDATE coletas SET destino_viagem_texto = NULL WHERE tanque = '9995'",  # navio sem viagem
    ):
        with pytest.raises(psycopg.errors.CheckViolation):
            with conexao.transaction():
                conexao.execute(sql)


def test_previa_vira_definitiva_uma_vez_e_registra_quem_e_quando(cliente, logado, viagem_sem_revisao, hoje, conexao):
    logado()
    assert _terra(cliente, "9974", hoje, tipo_tt="previa").status_code == 200
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '9974'")
    antes = cliente.get(f"/coletas/{cid}").json()
    assert antes["tipo_tt"] == "previa" and antes["destino"] is None
    r = cliente.post(f"/coletas/{cid}/definitiva", json={"viagem_id": viagem_sem_revisao})
    assert r.status_code == 200, r.text
    depois = cliente.get(f"/coletas/{cid}").json()
    assert depois["tipo_tt"] == "definitivo" and depois["destino"] == "NAVIO SEM REVISAO · viagem 7"
    assert depois["virou_definitiva_por"] and depois["virou_definitiva_em"]
    assert cliente.post(f"/coletas/{cid}/definitiva", json={"viagem_id": viagem_sem_revisao}).status_code == 409  # só uma vez


def test_previa_vira_definitiva_para_navio_que_vai_embarcar_e_liga_quando_a_revisao_chegar(cliente, logado, hoje, conexao):
    logado()
    nid = _navio(cliente, "NAVIO EXEMPLO")
    assert _terra(cliente, "36", hoje, tipo_tt="previa").status_code == 200
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '36'")
    # a mesma validação do registro
    for extra in ({}, {"destino_navio_id": nid}, {"destino_navio_id": nid, "destino_viagem": "V" * 21}, {"destino_navio_id": nid, "destino_viagem": "<b>"},
                  {"destino_navio_id": nid, "destino_viagem": "999", "viagem_id": 1}):
        assert cliente.post(f"/coletas/{cid}/definitiva", json=extra).status_code == 422, extra
    assert cliente.post(f"/coletas/{cid}/definitiva", json={"destino_navio_id": 999999, "destino_viagem": "999"}).status_code == 404
    r = cliente.post(f"/coletas/{cid}/definitiva", json={"destino_navio_id": nid, "destino_viagem": " 999 "})
    assert r.status_code == 200, r.text
    assert r.json()["sem_revisao"] is True and r.json()["viagem_id"] is None
    assert _destino_futuro(conexao, "36") == ("definitivo", None, nid, "999")
    depois = cliente.get(f"/coletas/{cid}").json()
    assert depois["destino"] == "NAVIO EXEMPLO · viagem 999 (sem revisão)" and depois["virou_definitiva_por"] and depois["virou_definitiva_em"]
    assert cliente.post(f"/coletas/{cid}/definitiva", json={"destino_navio_id": nid, "destino_viagem": "999"}).status_code == 409  # só uma vez
    # a revisão chega: a coleta é ligada sozinha
    cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"})
    cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True})
    lido = cliente.post("/navios/revisao/ler", json={"texto": FIXTURE.read_text(encoding="utf-8")}).json()
    r = cliente.post("/navios/viagens", json={"navio_id": nid, "viagem": "999", "destino": "DESTINO A", "numero": 1, "data": "2027-01-05", "tanques": lido["tanques"]})
    assert r.status_code == 201 and r.json()["tt_adotados"] == 1
    assert _destino_futuro(conexao, "36") == ("definitivo", r.json()["viagem_id"], None, None)
    assert _um(conexao, "SELECT count(*) FROM app.navio_tt_ligacoes") == 2  # 2P e 2S


def test_previa_vira_definitiva_com_viagem_digitada_que_ja_existe_grava_como_viagem_normal(cliente, viagem, hoje, conexao):
    nid = _um(conexao, "SELECT navio_id FROM app.navio_viagens WHERE id = %s", viagem)
    assert _terra(cliente, "36", hoje, tipo_tt="previa").status_code == 200
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '36'")
    r = cliente.post(f"/coletas/{cid}/definitiva", json={"destino_navio_id": nid, "destino_viagem": "0999"})
    assert r.status_code == 200 and r.json()["viagem_id"] == viagem and r.json()["sem_revisao"] is False and r.json()["ligadas"] == 2
    assert _destino_futuro(conexao, "36") == ("definitivo", viagem, None, None)


def test_coleta_antiga_sem_tipo_abre_e_edita_sem_exigir_tipo(cliente, logado, hoje, conexao):
    uid = logado() or _um(conexao, "SELECT id FROM usuarios ORDER BY id DESC LIMIT 1")
    cid = conexao.execute(
        "INSERT INTO coletas (origem, tanque, data_coleta, registrado_por) VALUES ('terra', '9975', %s, %s) RETURNING id", (hoje, uid)
    ).fetchone()[0]
    assert cliente.get(f"/coletas/{cid}").json()["tipo_tt"] is None
    r = cliente.put(f"/coletas/{cid}", json={"tanque": "9976"})
    assert r.status_code == 200, r.text
    assert cliente.post(f"/coletas/{cid}/definitiva", json={"viagem_id": 1}).status_code in (404, 422)  # só prévia vira definitiva


def test_tt_definitivo_liga_aos_tanques_da_revisao_e_tt_fora_da_revisao_grava_sem_ligacao(cliente, viagem, hoje, conexao):
    # TT 36 encheu o 2P e o 2S da viagem
    assert _terra(cliente, "36", hoje, tipo_tt="definitivo", viagem_id=viagem).status_code == 200
    ligados = conexao.execute(
        """SELECT t.tq_navio FROM app.navio_tt_ligacoes l JOIN app.navio_revisao_tanques t ON t.id = l.revisao_tanque_id ORDER BY t.tq_navio"""
    ).fetchall()
    assert ligados == [("2P",), ("2S",)]
    corpo = cliente.get(f"/analises/tanques-navio/viagens/{viagem}/coleta").json()
    assert "36" in {c["tt"] for c in corpo["tt"]["coletados"]} and "36" not in {c["tt"] for c in corpo["tt"]["faltando"]}
    # TT que nenhum tanque da revisão usa: grava, sem ligação
    assert _terra(cliente, "9980", hoje, tipo_tt="definitivo", viagem_id=viagem).status_code == 200
    assert _um(conexao, "SELECT count(*) FROM app.navio_tt_ligacoes") == 2


def test_previa_vira_definitiva_e_liga_na_hora(cliente, viagem, hoje, conexao):
    assert _terra(cliente, "35", hoje, tipo_tt="previa").status_code == 200
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '35' AND tipo_tt = 'previa'")
    assert cliente.post(f"/coletas/{cid}/definitiva", json={"viagem_id": viagem}).json()["ligadas"] == 2  # 3P e 3S
    assert _um(conexao, "SELECT count(*) FROM app.navio_tt_ligacoes WHERE coleta_id = %s", cid) == 2


# ---------------------------------------------------------------------------------------------- migration 137 e rota antiga
def test_migration_137_aceita_tanque_do_modelo_wave_e_viagem_com_letra(cliente, logado, hoje, conexao):
    logado()
    nid = cliente.post("/navios", json={"nome": "NAVIO WAVE"}).json()["id"]
    tanques = [{"tq_navio": c, "ton": 500, "item": "129", "tts": [], "destino": None} for c in ("1CF", "2PF/2PA", "OC/OP/OS", "1C")]
    r = cliente.post("/navios/viagens", json={"navio_id": nid, "viagem": "99A", "numero": 1, "data": "2027-01-05", "tanques": tanques})
    assert r.status_code == 201, r.text
    vid = r.json()["viagem_id"]
    r = _coletar(cliente, vid, ["1CF", "2PF/2PA", "OC/OP/OS", "1C"], hoje)
    assert r.status_code == 200, r.text
    achadas = conexao.execute(
        "SELECT tanque FROM coletas WHERE navio_viagem_id = %s ORDER BY tanque", (vid,)
    ).fetchall()
    assert [a[0] for a in achadas] == ["1C", "1CF", "2PF/2PA", "OC/OP/OS"]
    assert conexao.execute("SELECT viagem FROM navios WHERE nome = 'NAVIO WAVE'").fetchone()[0] == "99A"
    assert _um(conexao, "SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s AND coleta_id IS NOT NULL", vid) == 8  # Normal + Stress de 4 tanques


def test_funcao_do_banco_continua_recusando_tanque_invalido(cliente, logado, hoje, com_revisao):
    logado()
    com_revisao("NAVIO ROTA", "5")
    for ruim in ("1C$X", "ABCDEFGHI", "2P//2S", "1C-2"):
        r = cliente.post("/analises/tanques/coleta", json={"origem": "navio", "navio": "NAVIO ROTA 5", "tanques": ruim, "data": str(hoje), "previa": False})
        assert r.status_code == 422, (ruim, r.text)


def test_rota_antiga_recusa_tanque_do_navio_sem_revisao_mas_terra_continua_livre(cliente, logado, hoje, viagem_sem_revisao, com_revisao, conexao):
    logado()
    corpo = {"origem": "navio", "navio": "NAVIO SEM REVISAO 7", "tanques": "1C", "data": str(hoje), "previa": False}
    r = cliente.post("/analises/tanques/coleta", json=corpo)
    assert r.status_code == 422 and "cadastre a revisão em Navios" in r.json()["detail"]
    assert cliente.post("/analises/tanques/coleta", json={**corpo, "navio": "NAVIO NUNCA CADASTRADO 3"}).status_code == 422
    assert cliente.post("/analises/tanques/coleta", json={**corpo, "previa": True}).status_code == 422  # nem a prévia
    com_revisao("NAVIO SEM REVISAO", "7")
    assert cliente.post("/analises/tanques/coleta", json=corpo).status_code == 200
    assert _terra(cliente, "9990", hoje, tipo_tt="previa").status_code == 200  # terra continua livre


def test_wave_ponta_a_ponta_coleta_analise_e_resultado_de_1cf_e_2pf_2pa(cliente, logado, hoje, conexao):
    logado()
    nid = cliente.post("/navios", json={"nome": "NAVIO WAVE"}).json()["id"]
    tanques = [{"tq_navio": c, "ton": 500, "item": "129", "tts": [], "destino": None} for c in ("1CF", "2PF/2PA")]
    vid = cliente.post("/navios/viagens", json={"navio_id": nid, "viagem": "99A", "numero": 1, "data": "2027-01-05", "tanques": tanques}).json()["viagem_id"]
    coleta = hoje - timedelta(days=4)
    assert _coletar(cliente, vid, ["1CF", "2PF/2PA"], coleta).status_code == 200
    rec = cliente.get(f"/analises/tanques-navio/viagens/{vid}/recomendado").json()["tanques"]
    assert {t["codigo"] for t in rec} == {"1CF", "2PF/2PA"}
    analise = {"origem": "navio", "navio": "NAVIO WAVE 99A", "tanques": "1CF, 2PF/2PA", "data": str(hoje - timedelta(days=3)), "frasco": "Normal"}
    assert cliente.post("/analises/tanques/analise", json={**analise, "previa": False}).status_code == 200
    leituras = [l for l in cliente.get("/analises/tanques/leituras").json() if l["navio"] == "NAVIO WAVE 99A"]
    assert {l["tanque"] for l in leituras} == {"1CF", "2PF/2PA"}
    alvo = [{"analise_id": l["analise_id"], "etapa": l["etapa"], "placas": "<1, <1, 2"} for l in leituras if l["analise"].startswith("C.T")]
    assert alvo
    r = cliente.post("/analises/tanques/placas", json={"itens": alvo, "previa": False})
    assert r.status_code == 200, r.text
    # o Normal analisado sai do recomendado; o Stress vale 24 h depois do Normal
    rec = {t["codigo"]: t for t in cliente.get(f"/analises/tanques-navio/viagens/{vid}/recomendado").json()["tanques"]}
    assert rec["1CF"]["recomendado"] == ["Stress"] and rec["1CF"]["stress_a_partir"] == str(hoje - timedelta(days=2))
    assert _um(conexao, "SELECT count(*) FROM leituras_placas p JOIN analises a ON a.id = p.analise_id JOIN coletas c ON c.id = a.coleta_id WHERE c.navio_viagem_id = %s", vid) > 0


def test_embarque_e_caixa_do_arquivo_aceitam_viagem_com_letra(cliente, logado, hoje, conexao):
    logado()
    r = cliente.post("/analises/embarque/registrar", json={"navio": "NAVIO WAVE 99A", "linha": 1, "fase": 1, "load": "98701", "item": "99902", "amostras": "1-2", "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT viagem FROM navios WHERE nome = 'NAVIO WAVE' AND viagem = '99A'").fetchone() is not None
    info = conexao.execute("SELECT arquivo_caixa_do_navio('NAVIO WAVE 99A')->>'estado'").fetchone()[0]
    assert info in ("sem_faixa", "reservada", "proxima", "cheia")  # leu nome e viagem (não caiu em "sem_viagem")


def test_virar_definitiva_perdendo_a_corrida_devolve_409_e_nao_troca_o_destino(cliente, logado, viagem_sem_revisao, viagem, hoje, conexao, monkeypatch):  # a fixture viagem já entra no app
    assert _terra(cliente, "9991", hoje, tipo_tt="previa").status_code == 200
    cid = _um(conexao, "SELECT id FROM coletas WHERE tanque = '9991'")
    # simula o outro pedido: a checagem inicial ainda vê "prévia", mas a coleta já virou definitiva no banco
    from labflow_api import rotas_tanques_navio as m

    original = m._viagem

    def _viagem_e_vira(con, vid):
        r = original(con, vid)
        con.execute("UPDATE public.coletas SET tipo_tt = 'definitivo', navio_viagem_id = %s, virou_definitiva_por = (SELECT id FROM usuarios LIMIT 1) WHERE id = %s", (viagem_sem_revisao, cid))
        return r

    monkeypatch.setattr(m, "_viagem", _viagem_e_vira)
    r = cliente.post(f"/coletas/{cid}/definitiva", json={"viagem_id": viagem})
    assert r.status_code == 409 and "já é definitiva" in r.json()["detail"]
    assert _um(conexao, "SELECT navio_viagem_id FROM coletas WHERE id = %s", cid) == viagem_sem_revisao
