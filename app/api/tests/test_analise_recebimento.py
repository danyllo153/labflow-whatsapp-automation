"""APP-057 (Fase E, E2): o app do Recebimento FCOJ, que registra e lança pelas mesmas funções do bot (040). Dados fictícios."""

from datetime import timedelta

import pytest

SENHA = "Senha-de-teste-1"
URL = "/analises/recebimento-fcoj"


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


def test_registrar_mostra_a_previa_e_so_grava_no_confirmar(cliente, logado, hoje):
    logado()
    pedido = {"load": "98701", "item": "99902", "fabrica": "aqa", "lotes": "1-3, 5", "data": str(hoje)}
    r = cliente.post(f"{URL}/registrar", json=pedido)
    assert r.status_code == 200, r.text
    assert r.json()["previa"] and r.json()["novos"] == [1, 2, 3, 5] and r.json()["gravados"] == 0
    assert "Load 98701 novo (item 99902, fábrica AQA): lotes 1-3, 5 (4)" in r.json()["texto"]
    assert cliente.get(f"{URL}/resultados", params={"busca": "98701"}).json()["total"] == 0  # a prévia não grava

    r = cliente.post(f"{URL}/registrar", json={**pedido, "previa": False})
    assert r.status_code == 200 and r.json()["gravados"] == 4
    lotes = cliente.get(f"{URL}/resultados", params={"busca": "98701"}).json()["lotes"]
    assert [(l["lote"], l["fabrica"], l["situacao"]) for l in lotes] == [(n, "AQA", "No prazo") for n in (1, 2, 3, 5)]
    assert lotes[0]["ct"] == {"resultado": None, "nao_ok": False, "prevista": str(hoje + timedelta(days=2)), "liberada": str(hoje + timedelta(days=2))}
    assert lotes[0]["bl72"]["prevista"] == str(hoje + timedelta(days=3)) and lotes[0]["bl72"]["liberada"] == str(hoje + timedelta(days=2))

    r = cliente.post(f"{URL}/registrar", json={**pedido, "lotes": "5-6"})
    assert r.json()["novos"] == [6] and r.json()["repetidos"] == [5]


@pytest.mark.parametrize(
    ("campo", "valor", "mensagem"),
    [("fabrica", "XYZ", "não reconhecida"), ("item", "129", "item 129"), ("lotes", "1-x", "não entendido")],
)
def test_registrar_recusa(cliente, logado, hoje, campo, valor, mensagem):
    logado()
    pedido = {"load": "98702", "item": "99902", "fabrica": "CON", "lotes": "1", "data": str(hoje), campo: valor}
    r = cliente.post(f"{URL}/registrar", json=pedido)
    assert r.status_code == 422 and mensagem in r.json()["detail"]


def test_registrar_recusa_data_futura_e_coletor(cliente, logado, hoje):
    logado()
    pedido = {"load": "98703", "item": "99902", "fabrica": "CON", "lotes": "1", "data": str(hoje + timedelta(days=1))}
    assert cliente.post(f"{URL}/registrar", json=pedido).status_code == 422
    logado("Coletor")
    assert cliente.post(f"{URL}/registrar", json={**pedido, "data": str(hoje)}).status_code == 403
    assert cliente.get(f"{URL}/painel").json()["pode_registrar"] is False


def test_lancar_previa_alarme_e_painel(cliente, logado, hoje):
    logado()
    pedido = {"load": "98704", "item": "99902", "fabrica": "COL", "lotes": "1-2", "previa": False}
    cliente.post(f"{URL}/registrar", json={**pedido, "data": str(hoje - timedelta(days=3))})  # C.T atrasado, B.L 72h para hoje
    lotes = cliente.get(f"{URL}/resultados", params={"busca": "98704"}).json()["lotes"]
    assert [l["situacao"] for l in lotes] == ["Atrasado", "Atrasado"]

    painel = cliente.get(f"{URL}/painel").json()
    assert painel["pode_registrar"]
    col = next((f for f in painel["fabricas"] if f["fabrica"] == "COL"), {"nao_ok": 0, "lidos": 0})
    grupos = {(g["analise"], g["situacao"]): g for g in painel["hoje"]}
    assert "L 98704 (1-2)" in grupos[("C.T 48h", "Atrasado")]["loads"]
    assert "L 98704 (1-2)" in grupos[("B.L 72h", "Para hoje")]["loads"]

    itens = [{"recebimento_lote_id": lotes[0]["id"], "resultado": "<1"}, {"recebimento_lote_id": lotes[1]["id"], "resultado": "210"}]
    r = cliente.post(f"{URL}/lancar", json={"analise": "CT", "itens": itens})
    assert r.status_code == 200, r.text
    assert r.json()["previa"] and r.json()["alarmes"] == 1 and "Acima do limite" in r.json()["texto"]
    assert all(l["ct"]["resultado"] is None for l in cliente.get(f"{URL}/resultados", params={"busca": "98704"}).json()["lotes"])

    r = cliente.post(f"{URL}/lancar", json={"analise": "CT", "itens": itens, "previa": False})
    assert r.json()["gravados"] == 2
    lotes = cliente.get(f"{URL}/resultados", params={"busca": "98704"}).json()["lotes"]
    assert [(l["ct"]["resultado"], l["ct"]["nao_ok"], l["situacao"]) for l in lotes] == [("<1", False, "Para hoje"), ("210", True, "Não ok")]
    depois = next(f for f in cliente.get(f"{URL}/painel").json()["fabricas"] if f["fabrica"] == "COL")
    assert (depois["nao_ok"] - col["nao_ok"], depois["lidos"] - col["lidos"]) == (1, 2)
    assert cliente.get(f"{URL}/resultados", params={"fabrica": "COL", "so_pendentes": True}).json()["total"] >= 2


def test_lancar_recusa_resultado_invalido(cliente, logado):
    logado()
    r = cliente.post(f"{URL}/lancar", json={"analise": "CT", "itens": [{"recebimento_lote_id": 1, "resultado": "abc"}]})
    assert r.status_code == 422 and "inválido" in r.json()["detail"]
    r = cliente.post(f"{URL}/lancar", json={"analise": "CT", "itens": [{"recebimento_lote_id": 999999999, "resultado": "<1"}]})
    assert r.status_code == 422 and "não encontrado" in r.json()["detail"]


def test_o_app_chama_as_funcoes_do_bot(conexao):
    for assinatura in (
        "registrar_recebimento(bigint, text, text, text, int[], date, boolean, boolean)",
        "lancar_contagem(bigint, text, jsonb, boolean)",
    ):
        assert conexao.execute("SELECT has_function_privilege('labflow_app_web', %s, 'EXECUTE')", (assinatura,)).fetchone()[0]


@pytest.mark.parametrize(
    ("n", "tamanhos"),
    [(1, [1]), (5, [5]), (6, [6]), (7, [3, 4]), (8, [4, 4]), (10, [5, 5]), (12, [6, 6]), (13, [4, 4, 5]), (18, [4, 4, 5, 5]),
     (20, [5, 5, 5, 5])],
)
def test_recomendar_compostas(n, tamanhos):
    from labflow_api.rotas_analise_recebimento import recomendar_compostas

    grupos = recomendar_compostas(list(range(1, n + 1)))
    assert [len(g) for g in grupos] == tamanhos
    assert sum(grupos, []) == list(range(1, n + 1))  # todos os lotes, na ordem, uma vez só


def test_compostas_recomenda_previa_e_cria(cliente, logado, hoje):
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98706", "item": "99902", "fabrica": "UCH", "lotes": "1-20", "data": str(hoje), "previa": False, "compostas": ""})
    load = next(l for l in cliente.get(f"{URL}/compostas").json() if l["load"] == "98706")
    assert (load["livres"], load["n_livres"], load["compostas"]) == ("1-20", 20, [])
    assert load["recomendado"] == "(1-5)(6-10)(11-15)(16-20)"

    pedido = {"load": "98706", "item": "99902", "grupos": "(1-3)(4-6)"}
    r = cliente.post(f"{URL}/compostas", json=pedido)
    assert r.status_code == 200, r.text
    assert r.json()["previa"] and r.json()["criadas"] == 0 and "2 compostas no load 98706" in r.json()["texto"]
    r = cliente.post(f"{URL}/compostas", json={**pedido, "previa": False})
    assert r.json()["criadas"] == 2

    load = cliente.get(f"{URL}/compostas", params={"busca": "98706"}).json()[0]
    assert load["livres"] == "7-20" and [c["lotes"] for c in load["compostas"]] == ["1-3", "4-6"]
    assert load["recomendado"] == "(7-10)(11-15)(16-20)"  # 14 livres: 4+5+5

    r = cliente.post(f"{URL}/compostas", json={**pedido, "grupos": "(6-8)", "previa": True})
    assert r.status_code == 422 and "já está na composta" in r.json()["detail"]
    r = cliente.post(f"{URL}/compostas", json={**pedido, "grupos": "nada"})
    assert r.status_code == 422


def test_coletor_nao_cria_composta(cliente, logado):
    logado("Coletor")
    assert cliente.post(f"{URL}/compostas", json={"load": "1", "item": "1", "grupos": "(1)"}).status_code == 403


def test_lotes_que_faltam_na_sequencia():
    from labflow_api.rotas_analise_recebimento import lotes_que_faltam

    assert lotes_que_faltam([23, 24, 25, 26, 27, 28, 29, 30, 31, 32, 35, 36, 39, 40]) == [33, 34, 37, 38]  # o "*" da foto
    assert lotes_que_faltam(list(range(20, 35))) == []
    assert lotes_que_faltam([]) == []


def test_modelo_do_recebimento_e_deitado():
    from labflow_api.rotas_analise_recebimento import _demonstracao, modelo_deitado_valido

    modelo_deitado_valido(_demonstracao())
    with pytest.raises(ValueError, match="A4 deitado"):
        from reportlab.lib.pagesizes import A4
        from reportlab.pdfgen import canvas
        import io

        saida = io.BytesIO()
        c = canvas.Canvas(saida, pagesize=A4)
        c.showPage()
        c.save()
        modelo_deitado_valido(saida.getvalue())


def test_laudo_recebe_os_loads_sozinho_e_gera_o_pdf(cliente, logado, hoje):
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98707", "item": "99902", "fabrica": "TMG", "lotes": "1-2, 4", "data": str(hoje), "previa": False})
    lotes = cliente.get(f"{URL}/resultados", params={"busca": "98707"}).json()["lotes"]
    cliente.post(f"{URL}/lancar", json={"analise": "CT", "previa": False, "itens": [{"recebimento_lote_id": l["id"], "resultado": "<1"} for l in lotes]})

    r = cliente.get("/laudos/recebimento-fcoj")
    assert r.status_code == 200, r.text
    laudo = r.json()
    assert laudo["titulo"] == "Recebimento de FCOJ" and laudo["paginas"]
    pagina = laudo["paginas"][0]
    assert pagina["capacidade"] == 15 and pagina["linhas"] >= 1 and not pagina["impresso"]  # uma linha por lote
    assert cliente.get("/laudos/recebimento-fcoj").json()["paginas"][0]["linhas"] == pagina["linhas"]  # não entra duas vezes

    pdf = cliente.get(f"/laudos/recebimento-fcoj/{pagina['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    from pypdf import PdfReader
    import io

    texto = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
    assert "98707" in texto and "TMG" in texto and "<1" in texto and "* 3" in texto  # o lote 3 faltou
    assert "analista.teste" in texto  # Analista Responsável: quem registrou


def test_laudo_do_recebimento_no_banco(conexao):
    assert conexao.execute("SELECT has_table_privilege('labflow_app_web', 'app.recebimento_laudo', 'INSERT')").fetchone()[0]
    assert not conexao.execute("SELECT has_table_privilege('labflow_app_web', 'app.recebimento_laudo', 'DELETE')").fetchone()[0]


def test_amostra_pulada_avisa_no_registrar_e_no_painel(cliente, logado, hoje):
    logado()
    pedido = {"load": "98708", "item": "99902", "fabrica": "AQA", "lotes": "1-2, 5-10", "data": str(hoje)}
    r = cliente.post(f"{URL}/registrar", json=pedido).json()
    assert r["previa"] and r["pulados"] == [3, 4]  # o aviso aparece já na prévia
    cliente.post(f"{URL}/registrar", json={**pedido, "previa": False})
    pulo = next(p for p in cliente.get(f"{URL}/painel").json()["pulados"] if p["load"] == "98708")
    assert pulo == {"load": "98708", "item": "99902", "fabrica": "AQA", "faltam": "3-4"}

    r = cliente.post(f"{URL}/registrar", json={**pedido, "lotes": "3", "previa": False}).json()
    assert r["pulados"] == [4]
    cliente.post(f"{URL}/registrar", json={**pedido, "lotes": "4", "previa": False})
    assert all(p["load"] != "98708" for p in cliente.get(f"{URL}/painel").json()["pulados"])  # chegou tudo: sai do aviso


def test_dispensar_o_aviso_de_amostra_pulada(cliente, logado, hoje):
    logado()
    pedido = {"load": "98710", "item": "99902", "fabrica": "ITA", "lotes": "1, 4-6", "data": str(hoje), "previa": False}
    cliente.post(f"{URL}/registrar", json=pedido)
    dispensa = {"load": "98710", "item": "99902", "lotes": "2", "motivo": "amostra perdida no transporte"}
    r = cliente.post(f"{URL}/pulados/dispensar", json=dispensa)
    assert r.status_code == 200, r.text
    assert next(p for p in r.json()["pulados"] if p["load"] == "98710")["faltam"] == "3"  # o 2 saiu do aviso
    assert cliente.post(f"{URL}/registrar", json={**pedido, "lotes": "7", "previa": True}).json()["pulados"] == [3]

    r = cliente.post(f"{URL}/pulados/dispensar", json={**dispensa, "lotes": "5"})
    assert r.status_code == 422 and "Não há aviso" in r.json()["detail"]  # o 5 chegou
    cliente.post(f"{URL}/pulados/dispensar", json={**dispensa, "lotes": "3", "motivo": ""})
    assert all(p["load"] != "98710" for p in cliente.get(f"{URL}/painel").json()["pulados"])

    logado("Coletor")
    assert cliente.post(f"{URL}/pulados/dispensar", json=dispensa).status_code == 403


def test_registrar_ja_cria_as_compostas_recomendadas_no_mesmo_confirmar(cliente, logado, hoje):
    """25/10 (APP-066): sem a aba Compostas; o registro já mostra e cria as compostas (~5 lotes por composta)."""
    logado()
    pedido = {"load": "98731", "item": "99902", "fabrica": "aqa", "lotes": "1-7", "data": str(hoje)}
    r = cliente.post(f"{URL}/registrar", json=pedido).json()
    assert r["compostas"] == "(1-3)(4-7)" and r["texto_compostas"]  # 7 vira 3 + 4
    assert cliente.get(f"{URL}/compostas", params={"busca": "98731"}).json() == []  # a prévia não grava nada

    r = cliente.post(f"{URL}/registrar", json={**pedido, "compostas": "(1-4)(5-7)", "previa": False}).json()
    assert r["gravados"] == 7 and r["compostas"] == "(1-4)(5-7)"
    load = cliente.get(f"{URL}/compostas", params={"busca": "98731"}).json()[0]
    assert load["n_livres"] == 0 and [c["lotes"] for c in load["compostas"]] == ["1-4", "5-7"]


def test_registrar_sem_compostas_quando_o_analista_apaga(cliente, logado, hoje):
    logado()
    pedido = {"load": "98732", "item": "99902", "fabrica": "aqa", "lotes": "1-3", "data": str(hoje), "compostas": ""}
    r = cliente.post(f"{URL}/registrar", json={**pedido, "previa": False}).json()
    assert r["gravados"] == 3 and r["compostas"] == "" and r["texto_compostas"] == ""
    assert cliente.get(f"{URL}/compostas", params={"busca": "98732"}).json()[0]["n_livres"] == 3


def test_caixa_no_registro_liga_os_lotes_ao_arquivo_e_marca_o_laudo(cliente, logado, hoje, conexao):
    """O campo Caixa: os lotes do registro entram na caixa do arquivo de contra-amostra de recebimento (a mesma função do
    Arquivo), com registrado_por = quem estava logado, e o laudo traz "CX: n" uma vez, na Observação da linha do load (lote sem "*CX")."""
    import io

    from pypdf import PdfReader

    logado()
    pedido = {"load": "98711", "item": "99902", "fabrica": "aqa", "lotes": "1-3", "data": str(hoje), "caixa": 121}
    previa = cliente.post(f"{URL}/registrar", json=pedido).json()
    assert previa["previa"] and "Caixa 121" in previa["texto_caixa"]
    assert conexao.execute("SELECT count(*) FROM arquivo_recebimento").fetchone()[0] == 0  # a prévia não grava
    r = cliente.post(f"{URL}/registrar", json={**pedido, "previa": False})
    assert r.status_code == 200 and r.json()["gravados"] == 3 and "Caixa 121" in r.json()["texto_caixa"]
    caixa, lotes, por = conexao.execute("SELECT caixa, lotes, registrado_por FROM arquivo_recebimento").fetchone()
    assert (caixa, lotes) == (121, [1, 2, 3]) and por is not None
    itens = conexao.execute("SELECT caixa FROM vw_arquivo_itens WHERE caixa_tipo = 'recebimento' AND load = '98711'").fetchall()
    assert itens and all(i[0] == 121 for i in itens)  # aparece dentro da caixa no Arquivo (e vai para a contra-amostra)
    pagina = cliente.get("/laudos/recebimento-fcoj").json()["paginas"][0]
    texto = PdfReader(io.BytesIO(cliente.get(f"/laudos/recebimento-fcoj/{pagina['id']}/pdf").content)).pages[0].extract_text()
    assert "CX: 121" in texto and texto.count("CX: 121") == 1 and "*CX" not in texto


def test_caixa_inexistente_ou_lote_ja_arquivado_recusa_e_nao_grava(cliente, logado, hoje, conexao):
    logado()
    pedido = {"load": "98712", "item": "99902", "fabrica": "aqa", "lotes": "1-2", "data": str(hoje), "previa": False}
    r = cliente.post(f"{URL}/registrar", json={**pedido, "caixa": 999})
    assert r.status_code == 422 and "caixas do recebimento" in r.json()["detail"]
    assert cliente.get(f"{URL}/resultados", params={"busca": "98712"}).json()["total"] == 0  # nada ficou gravado
    assert cliente.post(f"{URL}/registrar", json={**pedido, "caixa": 122}).status_code == 200
    r = cliente.post(f"{URL}/registrar", json={**pedido, "lotes": "2-3", "caixa": 123})  # o lote 2 já está na caixa 122
    assert r.status_code == 422 and "caixa 122" in r.json()["detail"]
    assert cliente.post(f"{URL}/registrar", json={**pedido, "load": "98713"}).status_code == 200  # sem caixa: nada muda
    assert conexao.execute("SELECT count(*) FROM arquivo_recebimento").fetchone()[0] == 1


# --- folhas do laudo: cada dia tem a sua folha (29/11) ---------------------------------------------------------------


def _registrar(cliente, load, lotes, dia, **extra):
    pedido = {"load": load, "item": "99902", "fabrica": "CON", "lotes": lotes, "data": str(dia), "previa": False, **extra}
    r = cliente.post(f"{URL}/registrar", json=pedido)
    assert r.status_code == 200, r.text
    return r


def _folhas(conexao, loads):
    """pagina_id -> [(load, lote, data)] das folhas do laudo, só dos loads do teste."""
    por = {}
    for pagina, load, lote, dia in conexao.execute(
        """
        SELECT x.pagina_id, l.numero, r.lote, r.data_recebimento FROM app.recebimento_laudo x
        JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id JOIN loads l ON l.id = r.load_id
        WHERE l.numero = ANY(%s) ORDER BY x.pagina_id, l.numero, r.lote
        """,
        (loads,),
    ).fetchall():
        por.setdefault(pagina, []).append((load, lote, dia))
    return por


def test_dois_dias_diferentes_ficam_em_folhas_diferentes(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98801", "1-3", hoje - timedelta(days=1))
    _registrar(cliente, "98802", "1-3", hoje)
    cliente.get("/laudos/recebimento-fcoj")  # a folha recebe os lotes sozinha
    folhas = _folhas(conexao, ["98801", "98802"])
    assert len(folhas) == 2
    for linhas in folhas.values():
        assert len({dia for _, _, dia in linhas}) == 1  # nunca duas datas na mesma folha
    assert {tuple(sorted({l for l, _, _ in v})) for v in folhas.values()} == {("98801",), ("98802",)}


def test_mesmo_dia_dois_registros_entram_na_mesma_folha(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98803", "1-3", hoje, caixa=None)
    cliente.get("/laudos/recebimento-fcoj")
    _registrar(cliente, "98804", "1-4", hoje)
    _registrar(cliente, "98803", "4-5", hoje)  # lotes novos do mesmo load: ficam junto dos outros
    cliente.get("/laudos/recebimento-fcoj")
    folhas = _folhas(conexao, ["98803", "98804"])
    assert len(folhas) == 1
    linhas = next(iter(folhas.values()))
    assert len(linhas) == 9 and {d for _, _, d in linhas} == {hoje}


def test_35_lotes_num_dia_abrem_duas_folhas_sem_repetir_nem_sobrepor(cliente, logado, hoje, conexao):
    import io

    from pypdf import PdfReader

    logado()
    _registrar(cliente, "98805", "1-35", hoje, caixa=None)
    paginas = cliente.get("/laudos/recebimento-fcoj").json()["paginas"]
    folhas = _folhas(conexao, ["98805"])
    assert len(folhas) == 3  # 15 + 15 + 5: 35 lotes são mais que uma folha, o load continua na seguinte
    assert sorted(len(v) for v in folhas.values()) == [5, 15, 15]
    todos = [lote for v in folhas.values() for _, lote, _ in v]
    assert sorted(todos) == list(range(1, 36))  # todos aparecem, uma vez cada
    assert {d for v in folhas.values() for _, _, d in v} == {hoje}
    for pagina in paginas:
        if pagina["id"] in folhas:
            pdf = cliente.get(f"/laudos/recebimento-fcoj/{pagina['id']}/pdf")
            texto = PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()
            assert texto.count("98805") == 1  # Load repetido só na 1ª linha de cada folha (continuação)


def test_load_que_cabe_numa_folha_nao_e_partido_no_fim_da_folha_do_dia(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98806", "1-10", hoje)
    _registrar(cliente, "98807", "1-8", hoje)  # só sobram 5 linhas: o load inteiro vai para a folha seguinte do mesmo dia
    cliente.get("/laudos/recebimento-fcoj")
    folhas = _folhas(conexao, ["98806", "98807"])
    assert sorted(len(v) for v in folhas.values()) == [8, 10]
    assert all(len({l for l, _, _ in v}) == 1 for v in folhas.values())


def test_bl72_aparece_com_o_ct_48h_mas_so_atrasa_depois_dos_72h(cliente, logado, hoje):
    """P33: recebido há 2 dias, o B.L 72h já está liberado (junto com o C.T 48h) e ainda não está atrasado."""
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98740", "item": "99902", "fabrica": "AQA", "lotes": "1", "data": str(hoje - timedelta(days=2)), "previa": False, "compostas": ""})
    lote = cliente.get(f"{URL}/resultados", params={"busca": "98740"}).json()["lotes"][0]
    assert lote["bl72"]["liberada"] <= str(hoje) < lote["bl72"]["prevista"]
    assert lote["situacao"] == "Para hoje"  # nada atrasado: o C.T 48h vence hoje e o B.L 72h só atrasa amanhã
    painel = cliente.get(f"{URL}/painel").json()
    mine = [g for g in painel["hoje"] if "98740" in g["loads"]]
    assert {(g["analise"], g["situacao"]) for g in mine} == {("C.T 48h", "Para hoje"), ("B.L 72h", "Para hoje")}
    # aceita a digitação do B.L 72h com 48h
    r = cliente.post(f"{URL}/lancar", json={"analise": "BL72", "itens": [{"recebimento_lote_id": lote["id"], "resultado": "<10"}], "previa": False})
    assert r.status_code == 200 and r.json()["gravados"] == 1
    # o B.L 120h segue como estava: só aos 5 dias
    assert lote["bl120"]["liberada"] == str(hoje + timedelta(days=3))


def test_bl72_com_3_dias_fica_atrasado(cliente, logado, hoje):
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98741", "item": "99902", "fabrica": "AQA", "lotes": "1", "data": str(hoje - timedelta(days=4)), "previa": False, "compostas": ""})
    painel = cliente.get(f"{URL}/painel").json()
    mine = {(g["analise"], g["situacao"]) for g in painel["hoje"] if "98741" in g["loads"]}
    assert ("B.L 72h", "Atrasado") in mine


def test_bi_contagens_bl72_vence_hoje_aos_48h(conexao, cliente, logado, hoje):
    """A view do Início e do "O que falta ler" (migration 135): B.L 72h "Vence hoje" aos 48h, "Atrasado" só depois dos 72h."""
    logado()
    cliente.post(f"{URL}/registrar", json={"load": "98742", "item": "99902", "fabrica": "AQA", "lotes": "1", "data": str(hoje - timedelta(days=2)), "previa": False, "compostas": ""})
    # a view usa CURRENT_DATE do banco (pode diferir do dia de São Paulo à noite): fixa o dia pelo relógio do banco
    conexao.execute("UPDATE recebimento_lotes SET data_recebimento = CURRENT_DATE - 2 WHERE load_id = (SELECT id FROM loads WHERE numero = '98742')")
    linhas = dict(conexao.execute("SELECT analise, situacao FROM bi.contagens WHERE load = '98742'").fetchall())
    assert linhas == {"C.T 48h": "Vence hoje", "B.L 72h": "Vence hoje", "B.L 120h": "No prazo"}
    conexao.execute("UPDATE recebimento_lotes SET data_recebimento = data_recebimento - 1 WHERE load_id = (SELECT id FROM loads WHERE numero = '98742')")
    linhas = dict(conexao.execute("SELECT analise, situacao FROM bi.contagens WHERE load = '98742'").fetchall())
    assert linhas["B.L 72h"] == "Vence hoje" and linhas["C.T 48h"] == "Atrasado"
    conexao.execute("UPDATE recebimento_lotes SET data_recebimento = data_recebimento - 1 WHERE load_id = (SELECT id FROM loads WHERE numero = '98742')")
    assert dict(conexao.execute("SELECT analise, situacao FROM bi.contagens WHERE load = '98742'").fetchall())["B.L 72h"] == "Atrasado"
