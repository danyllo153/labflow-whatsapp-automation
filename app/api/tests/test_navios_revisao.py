"""N06/N07/N15: aba Navios (viagens, ler revisão, montar, criar, nova revisão, página do navio, planta).

Só "NAVIO EXEMPLO", DESTINO A e DESTINO B (repositório público). Sem migration nova (usa 130, 131 e 133).
"""

import io
from pathlib import Path

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from labflow_api import planta_navio

SENHA = "Senha-de-teste-1"
FIXTURE = Path(__file__).parent / "fixtures" / "revisao_navio_exemplo.txt"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def destinos(cliente, logado):
    logado()
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b", "grupo": "EUA"}).status_code == 201
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO B", "cor": "#d9534f", "tab_individual": True}).status_code == 201


def _texto() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def _navio(cliente, nome="NAVIO EXEMPLO") -> int:
    return cliente.post("/navios", json={"nome": nome}).json()["id"]


def _contagem(conexao):
    return [
        conexao.execute(f"SELECT count(*) FROM app.{t}").fetchone()[0]
        for t in ("navios_nossos", "navio_viagens", "navio_revisoes", "navio_revisao_tanques", "navio_amostras", "navio_destinos")
    ]


def _pedido_criar(cliente, navio_id, viagem="999", numero=2, tanques=None, **extra):
    lido = cliente.post("/navios/revisao/ler", json={"texto": _texto()}).json()
    corpo = {
        "navio_id": navio_id,
        "viagem": viagem,
        "destino": "DESTINO A",
        "numero": numero,
        "data": "2027-01-05",
        "tanques": tanques if tanques is not None else lido["tanques"],
        **extra,
    }
    return cliente.post("/navios/viagens", json=corpo)


def _tanque(codigo, ton=None, item=None, tts=None, destino=None, **extra):
    return {"tq_navio": codigo, "ton": ton, "item": item, "tts": tts or [], "destino": destino, **extra}


# ------------------------------------------------------------------------------------------------ ler (prévia não grava)
def test_ler_texto_nao_grava_e_acha_o_navio_da_lista(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    antes = _contagem(conexao)
    r = cliente.post("/navios/revisao/ler", json={"texto": _texto()})
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["navio_lido"] == "NAVIO EXEMPLO" and corpo["navio_id"] == nid and corpo["viagem"] == "999"
    assert corpo["numero"] == 2 and corpo["data"] == "2027-01-05" and corpo["viagem_existente"] is None
    assert [t["tq_navio"] for t in corpo["tanques"]][:2] == ["9C", "8C"]
    assert _contagem(conexao) == antes


def test_ler_navio_fora_da_lista_volta_sem_id(cliente, logado):
    logado()
    corpo = cliente.post("/navios/revisao/ler", json={"texto": _texto()}).json()
    assert corpo["navio_id"] is None and corpo["navio_lido"] == "NAVIO EXEMPLO"


def _pdf(texto: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for linha in texto.splitlines():
        c.drawString(40, y, linha)
        y -= 14
    c.save()
    return buf.getvalue()


def test_ler_pdf_enviado_como_corpo_e_recusa_o_que_nao_e_pdf(cliente, logado):
    logado()
    ok = cliente.post("/navios/revisao/ler-arquivo", content=_pdf(_texto()), headers={"Content-Type": "application/pdf"})
    assert ok.status_code == 200 and ok.json()["numero"] == 2 and len(ok.json()["tanques"]) == 7
    wave = (FIXTURE.parent / "revisao_navio_wave.txt").read_text(encoding="utf-8")
    w = cliente.post("/navios/revisao/ler-arquivo", content=_pdf(wave), headers={"Content-Type": "application/pdf"}).json()
    assert all(t["posicao"] for t in w["tanques"])  # a posição do PDF volta para a prévia
    assert cliente.post("/navios/revisao/montar", json={"tanques": w["tanques"]}).status_code == 200
    ruim = cliente.post("/navios/revisao/ler-arquivo", content=b"MZ nao sou pdf", headers={"Content-Type": "application/pdf"})
    assert ruim.status_code == 422
    assert cliente.post("/navios/revisao/ler-arquivo", content=b"", headers={"Content-Type": "application/pdf"}).status_code == 422
    grande = cliente.post("/navios/revisao/ler-arquivo", content=b"%PDF-" + b"0" * (5 * 1024 * 1024), headers={"Content-Type": "application/pdf"})
    assert grande.status_code == 413  # recusado pelo Content-Length, sem ler o corpo
    # sem Content-Length (corpo em pedaços): para de ler ao passar de 5 MB
    def pedacos():
        for _ in range(7):
            yield b"%PDF-" + b"0" * (1024 * 1024)

    em_pedacos = cliente.post("/navios/revisao/ler-arquivo", content=pedacos(), headers={"Content-Type": "application/pdf"})
    assert em_pedacos.status_code == 413
    assert cliente.post("/navios/revisao/ler-arquivo", content=b"%PDF-" + b"0" * (4 * 1024 * 1024), headers={"Content-Type": "application/pdf"}).status_code == 422  # cabe no limite, mas não é uma revisão legível


def test_ler_exige_login_e_texto_valido(cliente, logado):
    cliente.cookies.clear()
    assert cliente.post("/navios/revisao/ler", json={"texto": "x"}).status_code == 401
    logado()
    assert cliente.post("/navios/revisao/ler", json={"texto": 5}).status_code == 422


# ------------------------------------------------------------------------------------------------ montar
def test_montar_analises_por_destino(cliente, logado, destinos):
    tanques = cliente.post("/navios/revisao/ler", json={"texto": _texto()}).json()["tanques"]
    m = cliente.post("/navios/revisao/montar", json={"tanques": tanques}).json()
    por = {t["codigo"]: t for t in m["tanques"]}
    assert por["9C"]["destino"] == "DESTINO A" and por["9C"]["extras"] == ["Coliformes", "Howard"] and len(por["9C"]["amostras"]) == 5
    # DESTINO B: TAB individual por amostra e fora das compostas sugeridas
    assert por["8C"]["extras"] == ["Coliformes", "TAB individual"] and por["8C"]["destino_cor"] == "#d9534f"
    # NFC (item 129): só Normal + Stress, sem extras
    assert por["2P"]["extras"] == [] and [a["analise"] for a in por["2P"]["amostras"]] == ["Normal", "Stress"]
    assert "8C" not in {c for grupo in m["compostas_sugeridas"] for c in grupo}
    assert m["total_amostras"] == sum(len(t["amostras"]) for t in m["tanques"])
    assert m["destinos_desconhecidos"] == []


def test_montar_destino_desconhecido_e_tt_faltando(cliente, logado, destinos):
    m = cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", 900, "2001", ["50"], "DESTINO X")]}).json()
    assert m["destinos_desconhecidos"] == ["DESTINO X"] and m["tanques"][0]["extras"] == ["Coliformes"]
    assert m["tt"]["faltando"] == [{"tt": "50", "tanques": ["1C"]}]
    novo = {"nome": "DESTINO X", "cor": "#123456"}
    m2 = cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", 900, "2001", [], "DESTINO X")], "novos_destinos": [novo]}).json()
    assert m2["destinos_desconhecidos"] == [] and m2["tanques"][0]["destino_cor"] == "#123456"


def test_montar_recusa_tanque_repetido_nome_ruim_e_cor_livre(cliente, logado, destinos):
    assert cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C"), _tanque("1c")]}).status_code == 422
    assert cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("TANQUE-MUITO-LONGO")]}).status_code == 422
    assert cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", destino="<b>x</b>")]}).status_code == 422
    assert cliente.post("/navios/revisao/montar", json={"tanques": [], "novos_destinos": [{"nome": "X", "cor": "url(x)"}]}).status_code == 422


def test_toneladas_mudam_a_quantidade_de_amostras(cliente, logado, destinos):
    def n(ton):
        m = cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", ton, "2001")]}).json()
        return len(m["tanques"][0]["amostras"])

    assert [n(150), n(200), n(201), n(500), n(900), n(1000), n(2000)] == [1, 1, 2, 3, 5, 5, 5]


# ------------------------------------------------------------------------------------------------ criar
def test_criar_grava_tudo_de_uma_vez(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    r = _pedido_criar(cliente, nid)
    assert r.status_code == 201, r.text
    corpo = r.json()
    vid = corpo["viagem_id"]
    assert corpo["tanques"] == 7
    # 9C 900 t = 5 | 8C 2000 t = 5 | 2P,2S,3P,3S,1C NFC = 2 cada (10) | 1C: item da fixture
    banco = conexao.execute("SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s", (vid,)).fetchone()[0]
    assert banco == corpo["amostras"] > 0
    rev = conexao.execute("SELECT numero, atual, cadastrada_por FROM app.navio_revisoes WHERE viagem_id = %s", (vid,)).fetchall()
    assert rev[0][0] == 2 and rev[0][1] is True and rev[0][2] is not None
    # o destino fica ligado ao cadastro
    liga = conexao.execute(
        "SELECT t.destino_id IS NOT NULL FROM app.navio_revisao_tanques t JOIN app.navio_revisoes r ON r.id = t.revisao_id "
        "WHERE r.viagem_id = %s AND t.tq_navio = '9C'",
        (vid,),
    ).fetchone()[0]
    assert liga is True
    cartao = [v for v in cliente.get("/navios/viagens").json() if v["id"] == vid][0]
    assert cartao["navio"] == "NAVIO EXEMPLO" and cartao["revisao"] == 2 and cartao["amostras"] == banco
    # tanque de item diferente de 129 não é coletado por nós: já conta como coletado (9C e 8C do exemplo: 5 + 5 amostras)
    assert cartao["coletadas"] == 10


def test_mesma_viagem_duas_vezes_manda_subir_como_nova_revisao(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    assert _pedido_criar(cliente, nid).status_code == 201
    antes = _contagem(conexao)
    r = _pedido_criar(cliente, nid, viagem="0999")  # "0999" e "999" são a mesma viagem
    assert r.status_code == 409 and "nova revisão" in r.json()["detail"]
    assert _contagem(conexao) == antes
    lido = cliente.post("/navios/revisao/ler", json={"texto": _texto()}).json()
    assert lido["viagem_existente"]["situacao"] == "em andamento"


def test_destino_fora_do_cadastro_nao_grava(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    antes = _contagem(conexao)
    r = _pedido_criar(cliente, nid, tanques=[_tanque("1C", 900, "2001", [], "DESTINO X")])
    assert r.status_code == 422 and "DESTINO X" in r.json()["detail"]
    assert _contagem(conexao) == antes
    # cadastrando junto, grava o destino novo e liga o tanque a ele
    r = _pedido_criar(cliente, nid, tanques=[_tanque("1C", 900, "2001", [], "DESTINO X")], novos_destinos=[{"nome": "DESTINO X", "cor": "#123456", "grupo": "EUA"}])
    assert r.status_code == 201, r.text
    assert conexao.execute("SELECT count(*) FROM app.navio_destinos WHERE nome = 'DESTINO X'").fetchone()[0] == 1


def test_navio_novo_na_hora_e_falha_no_meio_nao_grava_nada(cliente, logado, destinos, conexao, monkeypatch):
    from labflow_api import rotas_navios_revisao as rnr

    antes = _contagem(conexao)

    def quebra(*a, **k):
        raise RuntimeError("falha no meio")

    with monkeypatch.context() as m:
        m.setattr(rnr, "_sincronizar_amostras", quebra)
        with pytest.raises(RuntimeError):
            _pedido_criar(cliente, None, navio_nome="Navio Novo")
    assert _contagem(conexao) == antes  # nem o navio, nem a viagem, nem a revisão
    r = _pedido_criar(cliente, None, navio_nome="Navio Novo")
    assert r.status_code == 201
    assert conexao.execute("SELECT nome FROM app.navios_nossos WHERE id = %s", (r.json()["navio_id"],)).fetchone()[0] == "NAVIO NOVO"
    assert _pedido_criar(cliente, None, navio_nome="Navio Novo", viagem="1").status_code == 409  # nome em uso
    assert _pedido_criar(cliente, None, viagem="1").status_code == 422  # nem navio nem nome


def test_criar_exige_escrever_e_valida(cliente, logado, destinos):
    nid = _navio(cliente)
    logado("Consultor")
    assert _pedido_criar(cliente, nid).status_code == 403
    assert cliente.get("/navios/viagens").status_code == 200  # ler: todos
    logado("Coletor")
    assert _pedido_criar(cliente, nid).status_code == 201  # tudo liberado para quem registra coleta
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "analista.teste", "senha": SENHA}).status_code == 200
    assert _pedido_criar(cliente, 99999, viagem="7").status_code == 404
    assert _pedido_criar(cliente, nid, viagem="com espaço").status_code == 422
    assert _pedido_criar(cliente, nid, viagem="8", tanques=[]).status_code == 422


# ------------------------------------------------------------------------------------------------ página do navio
def _coleta_navio(conexao, vid, tanque, uid=None, hora="14", dia="2027-01-06"):
    nid = conexao.execute("INSERT INTO public.navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '999') ON CONFLICT DO NOTHING RETURNING id").fetchone()
    nid = nid[0] if nid else conexao.execute("SELECT id FROM public.navios WHERE nome = 'NAVIO EXEMPLO' AND viagem = '999'").fetchone()[0]
    cid = conexao.execute(
        """INSERT INTO public.coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id, registrado_em)
           VALUES ('navio', %s, %s, %s, %s, (%s::date + %s::int * interval '1 hour') AT TIME ZONE 'America/Sao_Paulo') RETURNING id""",
        (nid, tanque, dia, vid, dia, int(hora)),
    ).fetchone()[0]
    conexao.execute("UPDATE app.navio_amostras SET coleta_id = %s WHERE viagem_id = %s AND tq_navio = %s", (cid, vid, tanque))
    return cid


def test_pagina_do_navio_amostras_situacao_e_tt(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    vid = _pedido_criar(cliente, nid).json()["viagem_id"]
    cab = cliente.get(f"/navios/viagens/{vid}").json()
    assert cab["navio"] == "NAVIO EXEMPLO" and cab["viagem"] == "999" and cab["revisao_atual"]["numero"] == 2
    _coleta_navio(conexao, vid, "2P")
    # TT 36 definitivo desta viagem: liga ao 2P e ao 2S (sem criar amostra para o TT)
    conexao.execute(
        "INSERT INTO public.coletas (origem, tanque, data_coleta, tipo_tt, navio_viagem_id) VALUES ('terra', '36', '2027-01-04', 'definitivo', %s)",
        (vid,),
    )
    corpo = cliente.get(f"/navios/viagens/{vid}/amostras").json()
    am = corpo["amostras"]
    assert {a["analise"] for a in am if a["tanque"] == "2P"} == {"Normal", "Stress"}
    assert all(a["situacao"] == "Coletada" for a in am if a["tanque"] == "2P")
    assert all(a["situacao"] == "Falta coletar" for a in am if a["tanque"] == "2S")
    assert all(a["tt"] == "36" for a in am if a["tanque"] in ("2P", "2S"))
    assert not any(a["tanque"] == "36" for a in am)  # TT nunca vira amostra de navio
    nove = [a for a in am if a["tanque"] == "9C" and a["analise"] == "Normal"]
    assert [a["numero"] for a in nove] == [1, 2, 3, 4, 5] and nove[0]["extras"] == ["Coliformes", "Howard"] and nove[1]["extras"] == []
    coletado = [c for c in corpo["tt"]["coletados"] if c["tt"] == "36"]
    assert coletado and coletado[0]["tanques"] == ["2P", "2S"] and coletado[0]["tipo"] == "definitivo"
    assert {f["tt"] for f in corpo["tt"]["faltando"]} >= {"35", "11"}
    # ligar ao abrir: grava as ligações do TT 36 (2P e 2S) uma vez só
    assert cliente.post(f"/navios/viagens/{vid}/ligar-tt").json()["ligadas"] == 2
    assert cliente.post(f"/navios/viagens/{vid}/ligar-tt").json()["ligadas"] == 0


def test_viagem_inexistente_e_404_em_tudo(cliente, logado):
    logado()
    for caminho in ("", "/amostras", "/revisoes", "/historico", "/planta"):
        assert cliente.get(f"/navios/viagens/999999{caminho}").status_code == 404, caminho
    assert cliente.patch("/navios/viagens/999999", json={"situacao": "encerrada"}).status_code == 404
    assert cliente.post("/navios/viagens/999999/ligar-tt").status_code == 404
    assert cliente.post("/navios/viagens/999999/revisoes", json={"numero": 1, "data": "2027-01-01", "tanques": []}).status_code == 404
    assert cliente.post("/navios/revisao/montar", json={"tanques": [], "viagem_id": 999999}).status_code == 404


def test_encerrar_e_reabrir_e_filtro_em_andamento(cliente, logado, destinos):
    nid = _navio(cliente)
    vid = _pedido_criar(cliente, nid).json()["viagem_id"]
    assert [v["id"] for v in cliente.get("/navios/viagens", params={"so_andamento": True}).json()] == [vid]
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "encerrada"}).json()["situacao"] == "encerrada"
    assert cliente.get("/navios/viagens", params={"so_andamento": True}).json() == []
    assert cliente.get("/navios/viagens").json()[0]["situacao"] == "encerrada"
    assert cliente.get("/navios/viagens", params={"navio_id": nid + 999}).json() == []
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "qualquer"}).status_code == 422
    assert cliente.patch(f"/navios/viagens/{vid}", json={"situacao": "em andamento"}).status_code == 200


# ------------------------------------------------------------------------------------------------ revisões (N07)
def test_nova_revisao_compara_vira_atual_e_guarda_a_antiga(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    base = [
        _tanque("1C", 300, "2001", ["50"], "DESTINO A"),
        _tanque("2P", 1200, "129", ["36"], "DESTINO A"),
        _tanque("2S", 1200, "129", ["36"], "DESTINO A"),
    ]
    vid = _pedido_criar(cliente, nid, numero=1, tanques=base).json()["viagem_id"]
    _coleta_navio(conexao, vid, "2S")  # 2S já coletado
    nova = [
        _tanque("1C", 700, "2001", ["50"], "DESTINO A"),  # toneladas mudam
        _tanque("2P", 1200, "129", ["36"], "DESTINO A"),
        _tanque("3P", 1200, "129", ["37"], "DESTINO B"),  # entra; 2S sai
    ]
    comp = cliente.post("/navios/revisao/montar", json={"tanques": nova, "viagem_id": vid}).json()["comparacao"]
    assert comp["entram"] == ["3P"] and comp["saem"] == ["2S"] and comp["saem_com_coleta"] == ["2S"] and comp["numero_atual"] == 1
    assert comp["mudam"][0]["tanque"] == "1C" and comp["mudam"][0]["campos"]["toneladas"] == [300, 700]
    assert conexao.execute("SELECT count(*) FROM app.navio_revisoes WHERE viagem_id = %s", (vid,)).fetchone()[0] == 1  # prévia não grava
    r = cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 2, "data": "2027-01-07", "tanques": nova})
    assert r.status_code == 201, r.text
    assert r.json()["amostras_fora_da_revisao"] == 2  # Normal e Stress do 2S
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert [(x["numero"], x["atual"]) for x in revs] == [(2, True), (1, False)]
    assert [t["codigo"] for t in revs[1]["tanques"]] == ["1C", "2P", "2S"]  # a antiga continua legível
    assert revs[0]["cadastrada_por"]
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    s2 = [a for a in am if a["tanque"] == "2S"]
    assert s2 and all(a["situacao"] == "Fora da revisão atual" and a["coleta_id"] for a in s2)  # coletada, nunca apagada
    assert {a["analise"] for a in am if a["tanque"] == "3P"} == {"Normal", "Stress"}
    assert max(a["numero"] for a in am if a["tanque"] == "1C" and not a["fora_da_revisao_atual"]) == 4  # 700 t = 4 amostras (eram 2)
    assert cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 2, "data": "2027-01-07", "tanques": nova}).status_code == 409


def test_tt_que_sai_na_revisao_perde_a_ligacao_sem_apagar_a_coleta(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    vid = _pedido_criar(cliente, nid, numero=1, tanques=[_tanque("2P", 1200, "129", ["36"], "DESTINO A")]).json()["viagem_id"]
    cid = conexao.execute(
        "INSERT INTO public.coletas (origem, tanque, data_coleta, tipo_tt) VALUES ('terra', '36', '2027-01-04', 'previa') RETURNING id"
    ).fetchone()[0]
    cliente.post(f"/navios/viagens/{vid}/ligar-tt")
    assert cliente.get(f"/navios/viagens/{vid}/amostras").json()["tt"]["coletados"][0]["tipo"] == "previa"
    nova = [_tanque("2P", 1200, "129", ["40"], "DESTINO A")]  # o 36 sai da revisão
    assert cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 2, "data": "2027-01-07", "tanques": nova}).status_code == 201
    tt = cliente.get(f"/navios/viagens/{vid}/amostras").json()["tt"]
    assert tt["coletados"] == [] and tt["faltando"] == [{"tt": "40", "tanques": ["2P"]}]
    assert conexao.execute("SELECT count(*) FROM public.coletas WHERE id = %s", (cid,)).fetchone()[0] == 1
    ligacoes = conexao.execute(
        "SELECT r.numero FROM app.navio_tt_ligacoes l JOIN app.navio_revisao_tanques t ON t.id = l.revisao_tanque_id "
        "JOIN app.navio_revisoes r ON r.id = t.revisao_id WHERE l.coleta_id = %s",
        (cid,),
    ).fetchall()
    assert ligacoes == [(1,)]  # a ligação ficou só na revisão 1


def test_historico_junta_revisoes_coletas_e_analises(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    vid = _pedido_criar(cliente, nid, numero=1, tanques=[_tanque("2P", 1200, "129", [], "DESTINO A")]).json()["viagem_id"]
    cid = _coleta_navio(conexao, vid, "2P")
    conexao.execute(
        """INSERT INTO public.analises (coleta_id, frasco, sub_analise, metodo, data_analise, pre_leitura_prevista, leitura_final_prevista, status)
           VALUES (%s, 'Normal', 'CT', 'Profundidade', '2027-01-06', NULL, '2027-01-08', 'Aguardando Leitura Final')""",
        (cid,),
    )
    h = cliente.get(f"/navios/viagens/{vid}/historico").json()
    assert {e["tipo"] for e in h} == {"viagem", "revisão", "coleta", "análise"}
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    assert [a["situacao"] for a in am if a["analise"] == "Normal"] == ["Analisada"]
    assert [a["situacao"] for a in am if a["analise"] == "Stress"] == ["Coletada"]
    cartao = cliente.get("/navios/viagens").json()[0]
    assert (cartao["amostras"], cartao["coletadas"], cartao["analisadas"]) == (2, 2, 1)


# ------------------------------------------------------------------------------------------------ planta (N15)
def _arranjo(codigos):
    t = [{"codigo": c, "vazio": c == "EMPTY"} for c in codigos]
    return t, planta_navio.arranjar(t)


def _desenho(codigos):
    t, a = _arranjo(codigos)
    nome = lambda i: None if i is None else t[i]["codigo"]  # noqa: E731
    return [(nome(l["esq"]), nome(l["centro"]), nome(l["dir"])) for l in a.linhas]


def test_planta_14_tanques():
    cod = ["1C"] + [f"{n}{l}" for n in range(2, 8) for l in "PS"] + ["8C"]
    assert len(cod) == 14
    d = _desenho(cod)
    assert d[0] == (None, "1C", None) and d[1] == ("2P", None, "2S") and d[-2] == ("7P", None, "7S") and d[-1] == (None, "8C", None)
    assert len(d) == 8


def test_planta_15_e_16_tanques_e_ordem_fca():
    quinze = ["1C"] + [f"{n}{l}" for n in range(2, 8) for l in "PS"] + ["8C", "9C"]
    d = _desenho(quinze)
    assert [x[1] for x in d if x[1]][-2:] == ["8C", "9C"] and len(d) == 9
    desc = ["1A", "1F", "1P", "1S"] + [f"{n}{l}" for n in range(2, 8) for l in "PS"]
    assert len(desc) == 16
    d16 = _desenho(desc)
    assert d16[0] == (None, "1F", None) and d16[1] == (None, "1A", None) and d16[2] == ("1P", None, "1S")  # F acima de A, depois o par


def test_planta_letra_estranha_central_com_aviso_combinado_e_empty():
    _, a = _arranjo(["3X", "2PF2PA", "1SF1SA", "OCOPOS"])
    assert any("3X" in av for av in a.avisos)
    t = [{"codigo": c, "vazio": False} for c in ["3X", "2PF2PA", "1SF1SA", "OCOPOS"]]
    r = planta_navio.arranjar(t)
    ordem = [(l["fileira"], l["esq"] is not None, l["centro"] is not None, l["dir"] is not None) for l in r.linhas]
    assert ordem == [(0, False, True, False), (1, False, False, True), (2, True, False, False), (3, False, True, False)]
    assert planta_navio.separar_nomes("2PF2PA") == ["2PF", "2PA"] and planta_navio.separar_nomes("OCOPOS") == ["OC", "OP", "OS"]
    assert planta_navio.separar_nomes("2P") == ["2P"] and planta_navio.separar_nomes("2PF/2PA") == ["2PF", "2PA"]


def test_planta_usa_a_posicao_do_pdf_quando_todos_tem():
    t = [
        {"codigo": "1C", "vazio": False, "posicao": {"pagina": 0, "x": 100, "y": 700, "largura": 20, "altura": 10}},
        {"codigo": "2P", "vazio": False, "posicao": {"pagina": 0, "x": 50, "y": 600, "largura": 20, "altura": 10}},
        {"codigo": "EMPTY", "vazio": True},
    ]
    r = planta_navio.arranjar(t)
    assert r.modo == "pdf" and {p["indice"] for p in r.pdf} == {0, 1}
    cima = [p for p in r.pdf if p["indice"] == 0][0]
    baixo = [p for p in r.pdf if p["indice"] == 1][0]
    assert cima["y"] < baixo["y"]  # o de cima na folha (y maior no PDF) fica em cima na tela
    assert all(0 <= p["x"] <= 1 and 0 <= p["y"] <= 1 for p in r.pdf)


def test_rota_da_planta_cores_por_lote_contorno_do_destino_e_riscado(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    base = [
        _tanque("1C", 900, "2001", ["50"], "DESTINO A"),
        _tanque("2P", 1200, "129", ["36"], "DESTINO B"),
        _tanque("2S", 1200, "129", ["36"], "DESTINO B"),
        {"tq_navio": "OC/OP/OS", "vazio": True},
    ]
    vid = _pedido_criar(cliente, nid, numero=1, tanques=base).json()["viagem_id"]
    _coleta_navio(conexao, vid, "1C", hora="14")
    _coleta_navio(conexao, vid, "2P", hora="21")
    _coleta_navio(conexao, vid, "2S", hora="21")
    conexao.execute("INSERT INTO public.coletas (origem, tanque, data_coleta, tipo_tt, navio_viagem_id) VALUES ('terra', '36', '2027-01-04', 'definitivo', %s)", (vid,))
    p = cliente.get(f"/navios/viagens/{vid}/planta").json()
    assert p["modo"] == "grade" and len(p["lotes"]) == 2
    assert [l["rotulo"] for l in p["lotes"]] == ["Coleta 06/01 às 14h", "Coleta 06/01 às 21h"]
    por = {t["codigo"]: t for t in p["tanques"]}
    assert por["1C"]["lote_cor"] == p["lotes"][0]["cor"] and por["2P"]["lote_cor"] == por["2S"]["lote_cor"] == p["lotes"][1]["cor"]
    assert por["1C"]["destino_cor"] == "#2e9e5b" and por["2P"]["destino_cor"] == "#d9534f"
    assert por["OC/OP/OS"]["vazio"] and por["OC/OP/OS"]["nomes"] == ["OC", "OP", "OS"] and por["OC/OP/OS"]["lote_cor"] is None
    assert por["2P"]["tts_coletados"][0]["tt"] == "36" and por["2P"]["tts_coletados"][0]["data"] == "2027-01-04"
    assert all(__import__("re").fullmatch(r"#[0-9a-f]{6}", l["cor"]) for l in p["lotes"])
    # revisão 2 tira o 2S (coletado): ele continua na planta, riscado
    nova = [t for t in base if t["tq_navio"] != "2S"]
    assert cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 2, "data": "2027-01-07", "tanques": nova}).status_code == 201
    p2 = cliente.get(f"/navios/viagens/{vid}/planta").json()
    riscado = [t for t in p2["tanques"] if t["fora_da_revisao_atual"]]
    assert [t["codigo"] for t in riscado] == ["2S"] and riscado[0]["analises"][0]["situacao"] == "Fora da revisão atual"


# ------------------------------------------------------------------------------------------------ migration 134: prévia -> gravar -> reler
def test_gravar_e_reler_preserva_nomes_combinados_empty_itens_tts_loads_e_posicao(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    wave = (FIXTURE.parent / "revisao_navio_wave.txt").read_text(encoding="utf-8")
    lido = cliente.post("/navios/revisao/ler-arquivo", content=_pdf(wave), headers={"Content-Type": "application/pdf"}).json()
    for t in lido["tanques"]:
        t["destino"] = None  # o destino não é o assunto deste teste
    antes = {t["tq_navio"]: t for t in lido["tanques"]}
    assert "OC/OP/OS" in antes and "2PF/2PA" in antes
    corpo = {"navio_id": nid, "viagem": "77", "numero": 1, "data": "2027-01-05", "tanques": lido["tanques"]}
    r = cliente.post("/navios/viagens", json=corpo)
    assert r.status_code == 201, r.text
    vid = r.json()["viagem_id"]
    rev = cliente.get(f"/navios/viagens/{vid}/revisoes").json()[0]["tanques"]
    depois = {t["codigo"]: t for t in rev}
    assert set(depois) == set(antes)  # nomes combinados com "/", sem colar
    for cod, a in antes.items():
        d = depois[cod]
        assert d["vazio"] == a["vazio"]
        assert d["ton"] == (None if a["vazio"] else a["ton"])
        assert d["loads"] == a["loads"] and len(a["loads"]) <= 3
        assert d["itens"] == a["itens"] if "itens" in d else True
    linha = conexao.execute(
        "SELECT t.vazio, t.produto, t.toneladas, t.posicao, t.itens, t.tts, t.origens, t.item, t.tt, t.origem FROM app.navio_revisao_tanques t "
        "JOIN app.navio_revisoes r ON r.id = t.revisao_id WHERE r.viagem_id = %s AND t.tq_navio = 'OC/OP/OS'",
        (vid,),
    ).fetchone()
    assert linha[0] is True and linha[1] is None and linha[2] is None  # Empty: sem produto falso e sem 0 t
    assert antes["OC/OP/OS"]["posicao"] is not None and linha[3]["x"] == antes["OC/OP/OS"]["posicao"]["x"]
    # quem tem várias coisas guarda tudo, e a coluna simples fica com o 1º valor
    varios = conexao.execute(
        "SELECT t.tq_navio, t.itens, t.item, t.tts, t.tt, t.origens, t.origem, t.loads FROM app.navio_revisao_tanques t "
        "JOIN app.navio_revisoes r ON r.id = t.revisao_id WHERE r.viagem_id = %s",
        (vid,),
    ).fetchall()
    for cod, itens, item, tts, tt, origens, origem, loads in varios:
        a = antes[cod]
        assert list(tts) == a["tts"] and (tt == (a["tts"][0] if a["tts"] else None))
        assert list(origens) == a["origens"] and (origem == (a["origens"][0] if a["origens"] else None))
        assert item == (itens[0].split()[0] if itens else None)
    assert any(len(l[1]) > 1 for l in varios) or any(len(l[3]) > 1 for l in varios) or any(len(l[7]) == 3 for l in varios)
    # planta: com a posição gravada, desenha como a folha (modo pdf)
    p = cliente.get(f"/navios/viagens/{vid}/planta").json()
    assert p["modo"] == "pdf" and len(p["pdf"]) == len(antes)
    assert {t["codigo"] for t in p["tanques"]} == set(antes)
    assert [t for t in p["tanques"] if t["codigo"] == "OC/OP/OS"][0]["nomes"] == ["OC", "OP", "OS"]


def test_banco_aceita_nome_combinado_ate_20_e_recusa_o_resto(cliente, logado, destinos):
    nid = _navio(cliente)
    ok = cliente.post("/navios/viagens", json={"navio_id": nid, "viagem": "1", "numero": 1, "data": "2027-01-05", "tanques": [_tanque("2PF/2PA", 500, "129"), _tanque("OC/OP/OS", vazio=True)]})
    assert ok.status_code == 201, ok.text
    for ruim in ("ABCDEFG", "A/B/C/D/E/F/G", "AAAAAA/BBBBBB/CCCCCC/D", "A-B"):
        r = cliente.post("/navios/revisao/montar", json={"tanques": [_tanque(ruim)]})
        assert r.status_code == 422, ruim
    assert cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", loads=["1", "2", "3", "4"])]}).status_code == 422
    assert cliente.post("/navios/revisao/montar", json={"tanques": [_tanque("1C", loads=["1", "2", "3"])]}).status_code == 200


def test_posicao_invalida_e_ignorada_e_item_com_sufixo(cliente, logado, destinos, conexao):
    nid = _navio(cliente)
    t = _tanque("1C", 900, itens=["2548 SCL", "2748 SCL"], tts=["15", "16"], posicao={"pagina": 0, "x": "x"})
    r = cliente.post("/navios/viagens", json={"navio_id": nid, "viagem": "2", "numero": 1, "data": "2027-01-05", "tanques": [t]})
    assert r.status_code == 201, r.text
    linha = conexao.execute(
        "SELECT posicao, itens, item, tts, tt FROM app.navio_revisao_tanques t JOIN app.navio_revisoes r ON r.id = t.revisao_id WHERE r.viagem_id = %s",
        (r.json()["viagem_id"],),
    ).fetchone()
    assert linha[0] is None and list(linha[1]) == ["2548 SCL", "2748 SCL"] and linha[2] == "2548" and list(linha[3]) == ["15", "16"] and linha[4] == "15"


def test_gravacao_concorrente_da_mesma_revisao_vira_409_e_nao_500(cliente, logado, destinos, conexao, monkeypatch):
    from labflow_api import rotas_navios_revisao as rnr

    nid = _navio(cliente)
    vid = _pedido_criar(cliente, nid, numero=1, tanques=[_tanque("2P", 1200, "129", ["36"], "DESTINO A")]).json()["viagem_id"]
    antes = _contagem(conexao)
    # a conferência prévia não vê a revisão 1 (outra pessoa gravou no mesmo instante): quem barra é o banco (UNIQUE)
    with monkeypatch.context() as m:
        m.setattr(rnr, "_revisao_existe", lambda *a, **k: False)
        r = cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 1, "data": "2027-01-07", "tanques": [_tanque("2P", 1200, "129")]})
    assert r.status_code == 409 and "já existe" in r.json()["detail"]
    assert _contagem(conexao) == antes  # nada ficou gravado, e a revisão 1 continua a atual
    assert cliente.get(f"/navios/viagens/{vid}/revisoes").json()[0]["atual"] is True


# ---------------------------------------------------------------------------------------------- final14: migration 138 (nome do arquivo)
def _docx_simples(texto: str) -> bytes:
    import zipfile
    from xml.sax.saxutils import escape

    paras = "".join(f'<w:p><w:r><w:t xml:space="preserve">{escape(l)}</w:t></w:r></w:p>' for l in texto.splitlines())
    xml = (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paras}</w:body></w:document>"
    ).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
    return buf.getvalue()


def test_revisao_enviada_por_pdf_e_docx_grava_com_o_nome_do_arquivo(cliente, logado, destinos, conexao):
    """O CHECK da 130 (colchetes mal fechados) era inválido no PostgreSQL e dava 500 em todo envio com nome de arquivo (corrigido na 138)."""
    nid = _navio(cliente)
    pdf = cliente.post("/navios/revisao/ler-arquivo", content=_pdf(_texto()), headers={"Content-Type": "application/pdf"})
    assert pdf.status_code == 200
    r = _pedido_criar(cliente, nid, numero=1, tanques=pdf.json()["tanques"], nome_arquivo="revisao 1 navio exemplo.pdf")
    assert r.status_code == 201, r.text
    vid = r.json()["viagem_id"]
    assert conexao.execute("SELECT nome_arquivo FROM app.navio_revisoes WHERE viagem_id = %s", (vid,)).fetchone()[0] == "revisao 1 navio exemplo.pdf"
    docx = cliente.post(
        "/navios/revisao/ler-arquivo", content=_docx_simples(_texto()),
        headers={"Content-Type": "application/vnd.openxmlformats-officedocument.wordprocessingml.document"},
    )
    assert docx.status_code == 200, docx.text
    nova = cliente.post(
        f"/navios/viagens/{vid}/revisoes",
        json={"numero": 2, "data": "2027-01-06", "tanques": docx.json()["tanques"], "nome_arquivo": "revisão 2 – navio.docx"},
    )
    assert nova.status_code == 201, nova.text
    nomes = [n for (n,) in conexao.execute("SELECT nome_arquivo FROM app.navio_revisoes WHERE viagem_id = %s ORDER BY numero", (vid,))]
    assert nomes == ["revisao 1 navio exemplo.pdf", "revisão 2 – navio.docx"]


BARRA = chr(92)


@pytest.mark.parametrize("ruim", ["../revisao.pdf", "a/b.pdf", "a" + BARRA + "b.pdf", "C:" + BARRA + "x" + BARRA + "rev.pdf", "rev" + chr(7) + ".pdf"])
def test_nome_de_arquivo_com_barra_ou_controle_e_recusado_na_api(cliente, logado, destinos, conexao, ruim):
    nid = _navio(cliente)
    antes = _contagem(conexao)
    assert _pedido_criar(cliente, nid, nome_arquivo=ruim).status_code == 422
    assert _contagem(conexao) == antes
    vid = _pedido_criar(cliente, nid, numero=1, nome_arquivo="ok.pdf").json()["viagem_id"]
    lido = cliente.post("/navios/revisao/ler", json={"texto": _texto()}).json()
    r = cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": 2, "data": "2027-01-06", "tanques": lido["tanques"], "nome_arquivo": ruim})
    assert r.status_code == 422


def test_banco_tambem_recusa_nome_de_arquivo_ruim_e_aceita_bom(cliente, logado, destinos, conexao):
    import psycopg

    vid = _pedido_criar(cliente, _navio(cliente), numero=1).json()["viagem_id"]
    uid = conexao.execute("SELECT id FROM usuarios ORDER BY id LIMIT 1").fetchone()[0]
    sql = "INSERT INTO app.navio_revisoes (viagem_id, numero, data_revisao, atual, cadastrada_por, nome_arquivo) VALUES (%s, %s, '2027-01-07', false, %s, %s)"
    for i, ruim in enumerate(["a/b.pdf", "a" + BARRA + "b.pdf", "x" + chr(10) + "y.pdf", "z" * 256], start=10):
        conexao.execute("SAVEPOINT s")
        with pytest.raises(psycopg.errors.CheckViolation):
            conexao.execute(sql, (vid, i, uid, ruim))
        conexao.execute("ROLLBACK TO SAVEPOINT s")
    conexao.execute(sql, (vid, 20, uid, "z" * 255))


def test_cartao_da_viagem_traz_a_proxima_acao_do_servidor(cliente, logado, destinos, conexao):
    """S10: o campo `proxima_acao` vem calculado no servidor e acompanha as coletas."""
    nid = _navio(cliente)
    assert _pedido_criar(cliente, nid).status_code == 201
    cartao = cliente.get("/navios/viagens").json()[0]
    # os tanques de item diferente de 129 (10 amostras no exemplo) não entram na conta de coleta
    assert cartao["proxima_acao"] == f"faltam {cartao['amostras'] - 10} coletas"
    conexao.execute("UPDATE app.navio_viagens SET situacao = 'encerrada' WHERE id = %s", (cartao["id"],))
    assert cliente.get("/navios/viagens").json()[0]["proxima_acao"] == "Viagem encerrada"


def _embarque_do_navio(conexao, viagem_id, linha=1, fase=1, ligado=True):
    """Embarque fictício do navio O.ALFA (public.navios) com o item/load de teste; devolve (embarque_id, load_id)."""
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '999') ON CONFLICT (nome, viagem) DO UPDATE SET nome = EXCLUDED.nome RETURNING id").fetchone()[0]
    emb = conexao.execute("INSERT INTO embarques (navio_id, linha, fase, navio_viagem_id) VALUES (%s, %s, %s, %s) RETURNING id", (nav, linha, fase, viagem_id if ligado else None)).fetchone()[0]
    item = conexao.execute("INSERT INTO itens (codigo) VALUES ('99902') ON CONFLICT (codigo) DO UPDATE SET codigo = EXCLUDED.codigo RETURNING id").fetchone()[0]
    load = conexao.execute("INSERT INTO loads (numero, item_id) VALUES ('98801', %s) ON CONFLICT DO NOTHING RETURNING id", (item,)).fetchone()
    if load is None:
        load = conexao.execute("SELECT id FROM loads WHERE numero = '98801' AND item_id = %s", (item,)).fetchone()
    return emb, load[0]


def _composta(conexao, emb, load, numeros, tab=None, coliformes=True, howard=False):
    """Composta do embarque com as amostras `numeros`; `tab=None` = sem marca (regra antiga: Coliformes + Howard)."""
    cid = conexao.execute("INSERT INTO compostas (embarque_id) VALUES (%s) RETURNING id", (emb,)).fetchone()[0]
    for n in numeros:
        ea = conexao.execute(
            "INSERT INTO embarque_amostras (embarque_id, load_id, numero, data_embarque) VALUES (%s, %s, %s, '2027-01-06') "
            "ON CONFLICT (embarque_id, numero) DO UPDATE SET numero = EXCLUDED.numero RETURNING id", (emb, load, n)).fetchone()[0]
        conexao.execute("INSERT INTO composta_lotes (composta_id, embarque_amostra_id) VALUES (%s, %s)", (cid, ea))
    if tab is not None:
        conexao.execute("INSERT INTO app.compostas_testes (composta_id, tab, coliformes, howard) VALUES (%s, %s, %s, %s)", (cid, tab, coliformes, howard))
    return cid


def _teste(conexao, composta, tipo):
    conexao.execute("INSERT INTO testes (tipo, composta_id, status, data_feito) VALUES (%s, %s, 'No caldo', '2027-01-07')", (tipo, composta))


def _tudo_coletado_e_analisado(conexao, vid):
    conexao.execute("UPDATE app.navio_amostras SET fora_da_revisao_atual = true WHERE viagem_id = %s", (vid,))  # sem amostras de tanque: só as compostas contam
    rev = conexao.execute("SELECT id FROM app.navio_revisoes WHERE viagem_id = %s AND atual", (vid,)).fetchone()[0]
    uid = conexao.execute("SELECT id FROM usuarios ORDER BY id LIMIT 1").fetchone()[0]
    conexao.execute("INSERT INTO app.navio_amostras (viagem_id, tq_navio, tipo, revisao_id, fora_da_revisao_atual) VALUES (%s, 'ZZ', 'Normal', %s, false)", (vid, rev))
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('ZZ EXEMPLO', %s) RETURNING id", (str(vid),)).fetchone()[0]
    col = conexao.execute("INSERT INTO coletas (origem, navio_id, tanque, data_coleta, registrado_por) VALUES ('navio', %s, 'ZZ', '2027-01-06', %s) RETURNING id", (nav, uid)).fetchone()[0]
    conexao.execute("UPDATE app.navio_amostras SET coleta_id = %s WHERE viagem_id = %s AND tq_navio = 'ZZ'", (col, vid))
    conexao.execute("INSERT INTO analises (coleta_id, frasco, sub_analise, metodo, data_analise, leitura_final_prevista, status) VALUES (%s, 'Normal', 'CT', 'Profundidade', '2027-01-06', '2027-01-08', 'Concluído')", (col,))


def test_cartao_mostra_a_composta_que_falta_e_o_mais_urgente(cliente, logado, destinos, conexao):
    """S10: com coletas e análises em dia, o cartão diz qual teste de qual composta falta (TAB 1x1 incluso), do mais urgente ao menos."""
    vid = _pedido_criar(cliente, _navio(cliente, "O.ALFA")).json()["viagem_id"]
    emb, load = _embarque_do_navio(conexao, vid)
    _tudo_coletado_e_analisado(conexao, vid)
    cartao = lambda: next(c for c in cliente.get("/navios/viagens").json() if c["id"] == vid)["proxima_acao"]  # noqa: E731
    assert cartao() == "Concluída"  # sem compostas, nada falta

    tab1 = _composta(conexao, emb, load, [1], tab=True, coliformes=False)      # TAB individual da amostra 1
    tab2 = _composta(conexao, emb, load, [2], tab=True, coliformes=False)      # TAB individual da amostra 2
    grupo = _composta(conexao, emb, load, [1, 2], tab=False, coliformes=True, howard=True)
    antiga = _composta(conexao, emb, load, [3])                                # sem marca: Coliformes + Howard (regra da 081)
    assert cartao() == f"Falta TAB da composta #{tab1} (+5)"

    _teste(conexao, tab1, "TAB")
    assert cartao() == f"Falta TAB da composta #{tab2} (+4)"
    _teste(conexao, tab2, "TAB")
    assert cartao() == f"Falta Coliformes da composta #{grupo} (+3)"
    _teste(conexao, grupo, "COLIFORMES")
    _teste(conexao, antiga, "COLIFORMES")
    assert cartao() == f"Falta Howard da composta #{grupo} (+1)"
    _teste(conexao, grupo, "HOWARD")
    assert cartao() == f"Falta Howard da composta #{antiga}"
    # folha apagada (146): a marca "oculta" tira a análise da lista
    conexao.execute("INSERT INTO compostas_ocultas (composta_id, tipo, lixeira_id) VALUES (%s, 'COLIFORMES', 1)", (antiga,))
    _teste(conexao, antiga, "HOWARD")
    assert cartao() == "Concluída"
    # viagem encerrada volta ao texto antigo
    conexao.execute("UPDATE app.navio_viagens SET situacao = 'encerrada' WHERE id = %s", (vid,))
    assert cartao() == "Viagem encerrada"


def test_cartao_acha_o_embarque_antigo_pelo_nome_e_nao_mistura_viagens(cliente, logado, destinos, conexao):
    vid = _pedido_criar(cliente, _navio(cliente, "O.ALFA")).json()["viagem_id"]
    outra = _pedido_criar(cliente, _navio(cliente, "O.BETA"), viagem="500").json()["viagem_id"]
    _tudo_coletado_e_analisado(conexao, vid)
    _tudo_coletado_e_analisado(conexao, outra)
    emb, load = _embarque_do_navio(conexao, vid, ligado=False)  # antigo: sem navio_viagem_id; o nome NAVIO EXEMPLO 999 não bate com O.ALFA
    c = _composta(conexao, emb, load, [1], tab=True, coliformes=False)
    textos = {x["id"]: x["proxima_acao"] for x in cliente.get("/navios/viagens").json()}
    assert textos[vid] == "Concluída" and textos[outra] == "Concluída"
    conexao.execute("UPDATE navios SET nome = 'O.ALFA', viagem = '999' WHERE id = (SELECT navio_id FROM embarques WHERE id = %s)", (emb,))
    textos = {x["id"]: x["proxima_acao"] for x in cliente.get("/navios/viagens").json()}
    assert textos[vid] == f"Falta TAB da composta #{c}" and textos[outra] == "Concluída"
