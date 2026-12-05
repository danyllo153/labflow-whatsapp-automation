"""Navio de destino do tanque terra e Nossos navios (migration 148). Só dados fictícios (NAVIO TESTE A, B, C).

- "Navio atracado": /navios?so_com_revisao=true e /navios/viagens?so_com_revisao=true (só quem tem revisão atual).
- "Navio que vai embarcar": a frota inteira (GET /navios sem filtro) e o destino aceita navio desativado.
- Excluir navio (DELETE /navios/{id}): só vazio; vai para a Lixeira e restaura; com amostra/coleta, 409 sugerindo desativar.
- Nome de navio novo que termina em número é recusado (a viagem vem da revisão).
"""

import pytest

SENHA = "Senha-de-teste-1"
MSG_NOME = "O nome do navio não leva a viagem: escolha o navio da lista e digite a viagem no campo Viagem."


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


def _navio_de(conexao, vid):
    return conexao.execute("SELECT navio_id FROM app.navio_viagens WHERE id = %s", (vid,)).fetchone()[0]


def _um(conexao, sql, *args):
    return conexao.execute(sql, args).fetchone()[0]


def _ids(resposta):
    assert resposta.status_code == 200, resposta.text
    return [x["id"] for x in resposta.json()]


# ---------------------------------------------------------------------------------------------- 1. navio atracado
def test_atracado_lista_so_navio_com_revisao_atual_e_so_as_viagens_com_revisao(cliente, logado, com_revisao, conexao):
    logado()
    v_a = com_revisao("NAVIO TESTE A", "190")
    a = _navio_de(conexao, v_a)
    sem_viagem = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]  # cadastro sem revisão (navio "digitado")
    v_c = com_revisao("NAVIO TESTE C", "191")
    c = _navio_de(conexao, v_c)
    assert cliente.patch(f"/navios/viagens/{v_c}", json={"situacao": "encerrada"}).status_code == 200  # revisão desativada
    sem_rev = conexao.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '777') RETURNING id", (a,)).fetchone()[0]

    atracados = _ids(cliente.get("/navios", params={"so_ativos": "true", "so_com_revisao": "true"}))
    assert atracados == [a]
    assert sem_viagem not in atracados and c not in atracados
    # as outras telas (sem o parâmetro novo) continuam como eram
    assert set(_ids(cliente.get("/navios", params={"so_ativos": "true"}))) == {a, sem_viagem, c}
    # as viagens: só as que têm revisão atual
    com = _ids(cliente.get("/navios/viagens", params={"navio_id": a, "so_andamento": "true", "so_com_revisao": "true"}))
    assert com == [v_a]
    assert set(_ids(cliente.get("/navios/viagens", params={"navio_id": a, "so_andamento": "true"}))) == {v_a, sem_rev}


def test_atracado_navio_desativado_nao_aparece_e_viagem_sem_revisao_nao(cliente, logado, com_revisao, conexao):
    logado()
    vid = com_revisao("NAVIO TESTE A", "190")
    nid = _navio_de(conexao, vid)
    assert cliente.patch(f"/navios/{nid}", json={"ativo": False}).status_code == 200
    assert _ids(cliente.get("/navios", params={"so_ativos": "true", "so_com_revisao": "true"})) == []


# ---------------------------------------------------------------------------------------------- 2. frota inteira
def test_frota_inteira_inclui_desativado_e_sem_revisao(cliente, logado, com_revisao, conexao):
    logado()
    v_a = com_revisao("NAVIO TESTE A", "190")
    a = _navio_de(conexao, v_a)
    b = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    cliente.patch(f"/navios/{b}", json={"ativo": False})
    nomes = [n["nome"] for n in cliente.get("/navios").json()]
    assert nomes == ["NAVIO TESTE A", "NAVIO TESTE B"]  # ativos e desativados, atracados ou não
    assert {n["id"] for n in cliente.get("/navios").json()} == {a, b}


def test_destino_do_tanque_terra_aceita_navio_desativado(cliente, logado, conexao):
    logado()
    b = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    cliente.patch(f"/navios/{b}", json={"ativo": False})
    r = cliente.post(
        "/analises/tanques/coleta",
        json={"origem": "terra", "tanques": "8801", "data": "2027-01-06", "previa": False, "tipo_tt": "definitivo", "destino_navio_id": b, "destino_viagem": "V001"},
    )
    assert r.status_code == 200, r.text
    assert _um(conexao, "SELECT destino_navio_id FROM coletas WHERE tanque = '8801'") == b


# ---------------------------------------------------------------------------------------------- 5. etiqueta de situação
def test_situacao_atracado_ativo_desativado(cliente, logado, com_revisao, conexao):
    logado()
    v_a = com_revisao("NAVIO TESTE A", "190")
    a = _navio_de(conexao, v_a)
    b = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    c = cliente.post("/navios", json={"nome": "Navio Teste C"}).json()["id"]
    cliente.patch(f"/navios/{c}", json={"ativo": False})
    por_id = {n["id"]: n for n in cliente.get("/navios").json()}
    assert (por_id[a]["situacao"], por_id[a]["viagem_atracada"]) == ("atracado", "190")
    assert (por_id[b]["situacao"], por_id[b]["viagem_atracada"]) == ("ativo", None)
    assert (por_id[c]["situacao"], por_id[c]["viagem_atracada"]) == ("desativado", None)
    # viagem encerrada: deixa de ser atracado (volta a "ativo")
    cliente.patch(f"/navios/viagens/{v_a}", json={"situacao": "encerrada"})
    assert {n["id"]: n["situacao"] for n in cliente.get("/navios").json()}[a] == "ativo"


# ---------------------------------------------------------------------------------------------- 4. nome sem viagem
@pytest.mark.parametrize("nome", ["Navio Y 114", "NAVIO Y114", "navio y 7", "NAVIO Y 114 "])
def test_nome_que_termina_em_numero_e_recusado_no_cadastro(cliente, logado, nome):
    logado()
    r = cliente.post("/navios", json={"nome": nome})
    assert r.status_code == 422
    assert r.json()["detail"] == MSG_NOME
    assert cliente.get("/navios").json() == []


def test_nome_com_viagem_colada_e_recusado_em_criar_navio_e_montar(cliente, logado, conexao):
    logado()
    cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b"})
    tanques = [{"tq_navio": "2P", "ton": 1200, "item": "129", "tts": [], "destino": "DESTINO A"}]
    corpo = {"navio_nome": "Navio Y 114", "viagem": "114", "numero": 1, "data": "2027-01-05", "tanques": tanques}
    r = cliente.post("/navios/viagens", json=corpo)
    assert r.status_code == 422 and r.json()["detail"] == MSG_NOME
    assert _um(conexao, "SELECT count(*) FROM app.navios_nossos") == 0
    ok = cliente.post("/navios/viagens", json={**corpo, "navio_nome": "Navio Y"})
    assert ok.status_code == 201, ok.text


def test_nomes_antigos_com_numero_nao_mudam_e_renomear_continua_livre(cliente, logado, conexao):
    logado()
    conexao.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO Y 114')")  # já existia: continua listado e abre
    assert [n["nome"] for n in cliente.get("/navios").json()] == ["NAVIO Y 114"]
    nid = cliente.get("/navios").json()[0]["id"]
    assert cliente.patch(f"/navios/{nid}", json={"nome": "Navio Y"}).status_code == 200


# ---------------------------------------------------------------------------------------------- 3 e 6. excluir navio
def _coleta_do_navio(conexao, vid, tanque="2P"):
    pub = conexao.execute("INSERT INTO public.navios (nome, viagem) VALUES ('NAVIO TESTE A', %s) RETURNING id", (f"v{vid}",)).fetchone()[0]
    return conexao.execute(
        "INSERT INTO public.coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id) VALUES ('navio', %s, %s, '2027-01-06', %s) RETURNING id",
        (pub, tanque, vid),
    ).fetchone()[0]


def test_excluir_navio_vazio_leva_viagens_e_revisoes_para_a_lixeira_e_restaura(cliente, logado, com_revisao, conexao):
    logado()
    vid = com_revisao("NAVIO TESTE A", "190")
    nid = _navio_de(conexao, vid)
    cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "encerrada"})  # revisão desativada, sem amostra
    conexao.execute("INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO TESTE ANTIGO', '2026-01-01')", (nid,))

    previa = cliente.get(f"/navios/{nid}/exclusao").json()
    assert previa["pode_excluir"] is True and (previa["viagens"], previa["revisoes"]) == (1, 1) and previa["registrado"] == {}

    r = cliente.delete(f"/navios/{nid}")
    assert r.status_code == 200, r.text
    assert (r.json()["viagens"], r.json()["revisoes"]) == (1, 1)
    assert cliente.get("/navios").json() == []
    assert _um(conexao, "SELECT count(*) FROM app.navio_viagens WHERE id = %s", vid) == 0
    assert _um(conexao, "SELECT count(*) FROM app.navio_revisoes WHERE viagem_id = %s", vid) == 0
    item = [i for i in cliente.get("/lixeira").json()["itens"] if i["tipo"] == "navios_nossos"]
    assert len(item) == 1 and item[0]["rotulo"] == "Navio NAVIO TESTE A" and item[0]["tela"] == "Nossos navios"

    assert cliente.post(f"/lixeira/{item[0]['id']}/restaurar").status_code == 200
    voltou = cliente.get("/navios").json()
    assert [(n["id"], n["nome"], n["viagens"]) for n in voltou] == [(nid, "NAVIO TESTE A", 1)]
    assert voltou[0]["nomes_antigos"][0]["nome"] == "NAVIO TESTE ANTIGO"
    assert _um(conexao, "SELECT count(*) FROM app.navio_viagens WHERE id = %s", vid) == 1  # mesmos ids


def test_excluir_navio_sem_viagem_nenhuma(cliente, logado):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    assert cliente.delete(f"/navios/{nid}").status_code == 200
    assert cliente.get("/navios").json() == []


def test_excluir_navio_com_amostra_coletada_da_409_e_sugere_desativar(cliente, logado, com_revisao, conexao):
    logado()
    vid = com_revisao("NAVIO TESTE A", "190")
    nid = _navio_de(conexao, vid)
    cid = _coleta_do_navio(conexao, vid)
    conexao.execute(
        "INSERT INTO app.navio_amostras (viagem_id, tq_navio, tipo, revisao_id, coleta_id) "
        "SELECT %s, '2P', 'Normal', id, %s FROM app.navio_revisoes WHERE viagem_id = %s",
        (vid, cid, vid),
    )
    r = cliente.delete(f"/navios/{nid}")
    assert r.status_code == 409
    assert "desative em vez de excluir" in r.json()["detail"] and "NAVIO TESTE A" in r.json()["detail"]
    assert "1 amostra coletada e 1 coleta registrada:" in r.json()["detail"]  # concordância no singular
    assert cliente.get(f"/navios/{nid}/exclusao").json()["pode_excluir"] is False
    assert _um(conexao, "SELECT count(*) FROM app.navios_nossos WHERE id = %s", nid) == 1  # nada foi apagado
    assert _um(conexao, "SELECT count(*) FROM app.lixeira WHERE tipo = 'navios_nossos'") == 0


def test_excluir_navio_com_coleta_de_destino_sem_revisao_da_409(cliente, logado, conexao):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    r = cliente.post(
        "/analises/tanques/coleta",
        json={"origem": "terra", "tanques": "8802", "data": "2027-01-06", "previa": False, "tipo_tt": "definitivo", "destino_navio_id": nid, "destino_viagem": "V001"},
    )
    assert r.status_code == 200, r.text
    r = cliente.delete(f"/navios/{nid}")  # coletas.destino_navio_id (migration 145)
    assert r.status_code == 409 and "desative" in r.json()["detail"]


def test_excluir_navio_permissao_e_inexistente(cliente, logado):
    logado()
    nid = cliente.post("/navios", json={"nome": "Navio Teste B"}).json()["id"]
    assert cliente.delete("/navios/999999").status_code == 404
    assert cliente.get("/navios/999999/exclusao").status_code == 404
    logado("Consultor")  # a mesma permissão de desativar: consultor não
    assert cliente.patch(f"/navios/{nid}", json={"ativo": False}).status_code == 403
    assert cliente.delete(f"/navios/{nid}").status_code == 403
    cliente.cookies.clear()
    assert cliente.delete(f"/navios/{nid}").status_code == 401


def test_toda_tabela_que_aponta_para_o_navio_esta_na_conferencia_do_excluir(conexao):
    """Se uma tabela nova passar a apontar para navio/viagem/revisão, este teste obriga a decidir se ela trava o excluir."""
    achadas = {
        r[0]
        for r in conexao.execute(
            """SELECT k.conrelid::regclass::text FROM pg_constraint k
               WHERE k.contype = 'f' AND k.confrelid IN ('app.navios_nossos'::regclass, 'app.navio_viagens'::regclass,
                     'app.navio_revisoes'::regclass, 'app.navio_revisao_tanques'::regclass, 'app.navio_amostras'::regclass)"""
        )
    }
    conhecidas = {
        # saem junto (vazios): nomes antigos, viagens, revisões, tanques da revisão, amostras só previstas, contra amostra, ligações TT
        "app.navio_nomes", "app.navio_viagens", "app.navio_revisoes", "app.navio_revisao_tanques", "app.navio_amostras",
        "app.navio_contra_amostras", "app.navio_tt_ligacoes",
        # travam o excluir (rotas_navios._REGISTRADOS)
        "coletas", "embarques", "arquivo_navios", "app.coletas_agua_consumo", "app.navio_anexos",
    }
    assert achadas <= conhecidas, f"tabela nova aponta para o navio: {achadas - conhecidas}"
