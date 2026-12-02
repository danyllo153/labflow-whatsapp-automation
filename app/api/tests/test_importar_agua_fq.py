"""Importar pH e CRL da água de consumo semanal por planilha (P25, migration 128).

A planilha é FICTÍCIA, gerada aqui com a mesma estrutura da real (aba "Coleta Semanal", blocos "UNIDADE TMG - data"), usando os pontos
fictícios do banco de teste ("Ponto 1".. no TMG e "Ponto 1" e "Ponto 2" em Santos): nenhuma planilha, ponto ou valor de verdade entra aqui.
"""

import io
import json
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from openpyxl import Workbook

from labflow_api import importar_agua_fq as leitor

SENHA = "Senha-de-teste-1"
BASE = "/aguas/consumo/importar-fq"
HOJE = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
D1 = HOJE - timedelta(days=21)
D2 = HOJE - timedelta(days=14)
D3 = HOJE - timedelta(days=7)


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.fq"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def br(d: date) -> str:
    return d.strftime("%d/%m/%Y")


def bloco(ws, unidade, dia, linhas, cabecalho=True, titulo=None):
    ws.append([titulo or f"UNIDADE {unidade} - {br(dia)}"])
    if cabecalho:
        ws.append(["Pt.", "Ponto de Amostragem", "pH", "CRL (mg/L)"])
    for l in linhas:
        ws.append(list(l))
    ws.append([])


def planilha(montar, aba="Coleta Semanal") -> bytes:
    livro = Workbook()
    ws = livro.active
    ws.title = aba
    ws.append(["MONITORAMENTO FICTÍCIO DA ÁGUA", None, None, None, None, 6.8])
    montar(ws)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


TMG = [(i, f"Ponto {i}", 7.0 + i / 100, 1) for i in range(1, 9)]
SANTOS = [(1, "Ponto 1", 7.4, 2), (2, "Ponto 2", 7.2, 0.25)]


def basica() -> bytes:
    def montar(ws):
        bloco(ws, "TMG", D1, TMG, cabecalho=False)
        bloco(ws, "SANTOS", D1, SANTOS)
        bloco(ws, "TMG", D2, TMG)
        bloco(ws, "SANTOS", D2, SANTOS)

    return planilha(montar)


def previa(cliente, conteudo, **consulta):
    return cliente.post(BASE + "/previa", params=consulta, content=conteudo, headers={"Content-Type": "application/octet-stream"})


def gravar(cliente, conteudo, **consulta):
    return cliente.post(BASE + "/gravar", params=consulta, content=conteudo, headers={"Content-Type": "application/octet-stream"})


# --- a leitura (sem banco) --------------------------------------------------------------------------------------------------


def test_le_os_blocos_das_duas_unidades_com_e_sem_cabecalho():
    lido = leitor.ler(basica(), HOJE)
    assert [(b.unidade, b.dia, len(b.linhas)) for b in lido.blocos] == [("TMG", D1, 8), ("Santos", D1, 2), ("TMG", D2, 8), ("Santos", D2, 2)]
    assert lido.erros == [] and lido.lidas == 20


def test_titulo_sem_traco_e_virgula_decimal_e_arredondamento():
    def montar(ws):
        bloco(ws, "TMG", D1, [(1, "Ponto 1", "7,45", "1,5"), (2, "Ponto 2", 6.783, 0.333)], titulo=f"UNIDADE TMG {br(D1)}")

    lido = leitor.ler(planilha(montar), HOJE)
    assert lido.erros == []
    um, dois = lido.blocos[0].linhas
    assert (str(um.ph), str(um.cloro), um.arredondada) == ("7.45", "1.50", False)
    assert (str(dois.ph), str(dois.cloro), dois.arredondada) == ("6.78", "0.33", True)


def test_recusa_o_que_nao_e_valido_linha_a_linha():
    def montar(ws):
        bloco(ws, "TMG", D1, [
            (1, "Ponto 1", None, None),  # sem pH e sem CRL
            (2, "Ponto 2", 15, 1),  # pH fora de 0 a 14
            (3, "Ponto 3", "abc", 1),  # texto no pH
            (4, "Ponto 4", 7.1, -1),  # CRL negativo
            (5, "Ponto 5", 7.1, 1),
            (5, "Ponto 5 de novo", 7.2, 1),  # número repetido no bloco
            (6, "", 7.1, 1),  # sem nome
            (7, "Ponto 7", 7.1, None),  # só pH: vale
        ])
        bloco(ws, "TMG", HOJE + timedelta(days=3), TMG[:1])  # no futuro
        bloco(ws, "TMG", D2, TMG[:1], titulo="UNIDADE TMG - 31/02/2026")  # data que não existe
        bloco(ws, "ESCRITORIO", D2, TMG[:1])  # unidade desconhecida
        ws.append([9, "Ponto solto", 7, 1])  # depois de um bloco recusado: não entra

    lido = leitor.ler(planilha(montar), HOJE)
    motivos = sorted(m for _, m in lido.erros)
    assert len(lido.blocos) == 1 and [l.pt for l in lido.blocos[0].linhas] == [5, 7]
    assert lido.blocos_com_erro == 3
    assert any("sem pH" in m for m in motivos) and any("fora de 0 a 14" in m for m in motivos) and any("pH inválido" in m for m in motivos)
    assert any("CRL fora" in m for m in motivos) and any("repetido" in m for m in motivos) and any("vazio" in m for m in motivos)
    assert any("futuro" in m for m in motivos) and any("Data do bloco inválida" in m for m in motivos) and any("Unidade" in m for m in motivos)


def test_arquivo_sem_a_aba_e_arquivo_que_nao_e_xlsx():
    with pytest.raises(leitor.ArquivoRecusado, match="Coleta Semanal"):
        leitor.ler(planilha(lambda ws: None, aba="Outra"), HOJE)
    with pytest.raises(leitor.ArquivoRecusado):
        leitor.ler(b"nao sou um xlsx", HOJE)


def test_formula_nao_e_calculada():
    def montar(ws):
        bloco(ws, "TMG", D1, [(1, "Ponto 1", "=1+6", 1)])

    lido = leitor.ler(planilha(montar), HOJE)
    assert lido.blocos[0].linhas[0].ph is None  # sem valor guardado: a fórmula não é calculada (só o CRL entra)


# --- a prévia e a gravação --------------------------------------------------------------------------------------------------


def test_previa_nao_grava_e_conta(cliente, logado, conexao):
    logado()
    antes = conexao.execute("SELECT count(*) FROM app.coletas_agua_consumo").fetchone()[0]
    r = previa(cliente, basica())
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["blocos_lidos"], p["blocos_novos"], p["linhas_novas"], p["com_erro"], p["ja_existem"]) == (4, 4, 20, 0, 0)
    assert p["por_unidade"] == {"TMG": 2, "Santos": 2} and p["a_conferir"] == []
    assert conexao.execute("SELECT count(*) FROM app.coletas_agua_consumo").fetchone()[0] == antes


def test_grava_uma_coleta_semanal_por_bloco_com_ph_e_cloro(cliente, logado, conexao):
    uid = logado()
    r = gravar(cliente, basica(), arquivo="monitoramento.xlsx")
    assert r.status_code == 201, r.text
    g = r.json()
    assert (g["coletas"], g["linhas"]) == (4, 20)
    coletas = conexao.execute(
        "SELECT unidade, tipo, (coletada_em AT TIME ZONE 'America/Sao_Paulo')::date, coletada_por, fq_analisada_em IS NOT NULL "
        "FROM app.coletas_agua_consumo WHERE importacao_id = %s ORDER BY 3, 1", (g["importacao_id"],)).fetchall()
    assert coletas == [("Santos", "semanal", D1, uid, True), ("TMG", "semanal", D1, uid, True),
                       ("Santos", "semanal", D2, uid, True), ("TMG", "semanal", D2, uid, True)]
    tmg = conexao.execute(
        """SELECT r.ordem, r.ponto, r.ph, r.cloro, r.coliformes, r.ecoli FROM app.resultados_agua_consumo r
           JOIN app.coletas_agua_consumo c ON c.id = r.coleta_id
           WHERE c.importacao_id = %s AND c.unidade = 'TMG' AND (c.coletada_em AT TIME ZONE 'America/Sao_Paulo')::date = %s ORDER BY r.ordem""",
        (g["importacao_id"], D1)).fetchall()
    assert [(o, p) for o, p, *_ in tmg] == [(i, f"Ponto {i}") for i in range(1, 9)]
    assert float(tmg[2][2]) == 7.03 and float(tmg[2][3]) == 1 and tmg[2][4] is None and tmg[2][5] is None  # E.coli fica para Leituras
    # a coleta importada aparece na tela e aguarda só o E.coli e os coliformes
    agua = cliente.get("/aguas/consumo").json()
    importadas = [c for c in agua["coletas"] if c["tipo"] == "semanal" and c["dia"] == D1.isoformat()]
    assert importadas and all("Coliformes" in c["situacao"] for c in importadas)


def test_importar_de_novo_nao_duplica(cliente, logado, conexao):
    logado()
    assert gravar(cliente, basica()).status_code == 201
    p = previa(cliente, basica()).json()
    assert (p["blocos_novos"], p["ja_importados"], p["ja_existem"]) == (0, 4, 4)
    r = gravar(cliente, basica())
    assert r.status_code == 201 and r.json()["coletas"] == 0 and r.json()["importacao_id"] is None
    assert conexao.execute("SELECT count(*) FROM app.coletas_agua_consumo WHERE importacao_id IS NOT NULL").fetchone()[0] == 4


def test_dia_que_ja_tem_coleta_digitada_nao_e_duplicado(cliente, logado, conexao):
    logado()
    uid = conexao.execute("SELECT min(id) FROM usuarios").fetchone()[0]
    conexao.execute("INSERT INTO app.coletas_agua_consumo (unidade, tipo, coletada_em, coletada_por) VALUES ('TMG', 'semanal', %s, %s)",
                    (datetime(D1.year, D1.month, D1.day, 9, tzinfo=ZoneInfo("America/Sao_Paulo")), uid))
    p = previa(cliente, basica()).json()
    assert (p["blocos_novos"], p["ja_no_app"]) == (3, 1)
    assert gravar(cliente, basica()).json()["coletas"] == 3


def test_coleta_excluida_nao_conta_como_existente(cliente, logado, conexao):
    logado()
    uid = conexao.execute("SELECT min(id) FROM usuarios").fetchone()[0]
    conexao.execute(
        "INSERT INTO app.coletas_agua_consumo (unidade, tipo, coletada_em, coletada_por, excluida_em, excluida_por, motivo_exclusao) "
        "VALUES ('TMG', 'semanal', %s, %s, now(), %s, 'teste de exclusao')",
        (datetime(D1.year, D1.month, D1.day, 9, tzinfo=ZoneInfo("America/Sao_Paulo")), uid, uid))
    assert previa(cliente, basica()).json()["ja_no_app"] == 0


def test_bloco_repetido_no_arquivo_entra_uma_vez(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "TMG", D1, TMG)
        bloco(ws, "TMG", D1, TMG)

    p = previa(cliente, planilha(montar)).json()
    assert (p["blocos_novos"], p["repetidos_no_arquivo"]) == (1, 1)


def test_filtro_de_data_na_importacao(cliente, logado, conexao):
    logado()
    p = previa(cliente, basica(), de=D2.isoformat()).json()
    assert (p["blocos_novos"], p["fora_do_periodo"], p["periodo_de"]) == (2, 2, D2.isoformat())
    p = previa(cliente, basica(), de=D1.isoformat(), ate=D1.isoformat()).json()
    assert (p["blocos_novos"], p["fora_do_periodo"]) == (2, 2)
    assert gravar(cliente, basica(), ate=D1.isoformat()).json()["coletas"] == 2


def test_ponto_que_nao_casa_pede_escolha_e_so_grava_depois(cliente, logado, conexao):
    logado()

    def montar(ws):
        bloco(ws, "SANTOS", D1, [(1, "Nome antigo do ponto", 7.4, 2), (2, "Ponto 2", 7.2, 1)])
        bloco(ws, "SANTOS", D2, [(1, "Nome antigo do ponto", 7.1, 1), (2, "Ponto 2", 7.2, 1)])

    arquivo = planilha(montar)
    p = previa(cliente, arquivo).json()
    assert len(p["a_conferir"]) == 1
    item = p["a_conferir"][0]
    assert (item["unidade"], item["pt"], item["blocos"]) == ("Santos", 1, 2)
    ponto1 = next(x["id"] for x in p["pontos_do_app"]["Santos"] if x["nome"] == "Ponto 1")
    assert item["sugestao"] == ponto1  # o ponto de mesmo número
    r = gravar(cliente, arquivo)  # sem escolher: recusa
    assert r.status_code == 422 and "Escolha" in r.json()["detail"]
    r = gravar(cliente, arquivo, ajustes=json.dumps({item["chave"]: ponto1}))
    assert r.status_code == 201 and (r.json()["coletas"], r.json()["linhas"]) == (2, 4)
    nomes = {n for (n,) in conexao.execute("SELECT ponto FROM app.resultados_agua_consumo r JOIN app.coletas_agua_consumo c ON c.id = r.coleta_id WHERE c.importacao_id = %s", (r.json()["importacao_id"],)).fetchall()}
    assert nomes == {"Ponto 1", "Ponto 2"}  # o nome do app, não o da planilha


def test_ponto_ignorado_nao_entra(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "SANTOS", D1, [(1, "Nome antigo", 7.4, 2), (2, "Ponto 2", 7.2, 1)])

    arquivo = planilha(montar)
    chave = previa(cliente, arquivo).json()["a_conferir"][0]["chave"]
    p = previa(cliente, arquivo, ajustes=json.dumps({chave: 0})).json()
    assert (p["linhas_novas"], p["linhas_ignoradas"], p["a_conferir"]) == (1, 1, [])


def test_dois_pontos_da_planilha_no_mesmo_ponto_do_app_e_erro(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "SANTOS", D1, [(1, "Ponto 1", 7.4, 2), (2, "Outro nome", 7.2, 1)])

    arquivo = planilha(montar)
    p = previa(cliente, arquivo).json()
    ponto1 = next(x["id"] for x in p["pontos_do_app"]["Santos"] if x["nome"] == "Ponto 1")
    p = previa(cliente, arquivo, ajustes=json.dumps({p["a_conferir"][0]["chave"]: ponto1})).json()
    assert (p["linhas_novas"], p["com_erro"]) == (1, 1) and "mesmo ponto" in p["erros"][0]["motivo"]


def test_escolha_de_ponto_de_outra_unidade_ou_inventado_e_recusada(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "SANTOS", D1, [(1, "Nome antigo", 7.4, 2)])

    arquivo = planilha(montar)
    chave = previa(cliente, arquivo).json()["a_conferir"][0]["chave"]
    tmg = previa(cliente, arquivo).json()["pontos_do_app"]["TMG"][0]["id"]
    assert previa(cliente, arquivo, ajustes=json.dumps({chave: tmg})).status_code == 422
    assert previa(cliente, arquivo, ajustes=json.dumps({chave: 999999})).status_code == 422
    assert previa(cliente, arquivo, ajustes="[1]").status_code == 422
    assert previa(cliente, arquivo, ajustes="{nao json").status_code == 422


def test_mensal_nao_tem_fq_so_pontos_semanais_valem(cliente, logado, conexao):
    """Ponto que só existe no mensal não casa: a físico-química é só dos pontos do semanal."""
    logado()
    conexao.execute("INSERT INTO app.pontos_agua_consumo (unidade, tipo, nome, ordem) VALUES ('TMG', 'mensal', 'Ponto so do mensal', 20)")

    def montar(ws):
        bloco(ws, "TMG", D1, [(1, "Ponto so do mensal", 7.0, 1)])

    p = previa(cliente, planilha(montar)).json()
    assert len(p["a_conferir"]) == 1 and p["a_conferir"][0]["sugestao"] != None  # noqa: E711  (sugere o ponto 1 do semanal; a pessoa decide)
    assert all(x["nome"] != "Ponto so do mensal" for x in p["pontos_do_app"]["TMG"])


def test_ponto_inativo_nao_casa(cliente, logado, conexao):
    logado()
    conexao.execute("UPDATE app.pontos_agua_consumo SET ativo = false WHERE unidade = 'Santos' AND tipo = 'semanal' AND nome = 'Ponto 2'")
    p = previa(cliente, basica()).json()
    assert [(x["unidade"], x["pt"]) for x in p["a_conferir"]] == [("Santos", 2)]


# --- desfazer pela Lixeira ----------------------------------------------------------------------------------------------------


def test_excluir_a_importacao_leva_as_coletas_e_restaurar_devolve(cliente, logado, conexao):
    logado()
    g = gravar(cliente, basica()).json()
    lote = g["importacao_id"]
    lista = cliente.get(BASE).json()
    assert [(i["id"], i["coletas"]) for i in lista] == [(lote, 4)]
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_agua_fq", "id": lote})
    assert r.status_code in (200, 201), r.text
    assert conexao.execute("SELECT count(*) FROM app.coletas_agua_consumo WHERE importacao_id IS NOT NULL").fetchone()[0] == 0
    assert conexao.execute("SELECT count(*) FROM app.resultados_agua_consumo WHERE ponto LIKE 'Ponto %' AND ph IS NOT NULL").fetchone()[0] == 0
    assert cliente.get(BASE).json() == []
    # com as coletas fora, a mesma planilha entra de novo
    assert previa(cliente, basica()).json()["blocos_novos"] == 4
    lixeira_id = r.json()["lixeira_id"]
    quem = conexao.execute("SELECT min(id) FROM usuarios").fetchone()[0]
    conexao.execute("DELETE FROM app.coletas_agua_consumo WHERE importacao_id IS NOT NULL")  # nada novo no caminho
    conexao.execute("SELECT app.lixeira_restaurar(%s, %s)", (lixeira_id, quem))
    assert conexao.execute("SELECT count(*) FROM app.coletas_agua_consumo WHERE importacao_id = %s", (lote,)).fetchone()[0] == 4
    assert conexao.execute(
        "SELECT count(*) FROM app.resultados_agua_consumo r JOIN app.coletas_agua_consumo c ON c.id = r.coleta_id WHERE c.importacao_id = %s", (lote,)
    ).fetchone()[0] == 20


# --- segurança ---------------------------------------------------------------------------------------------------------------


def test_sem_login_e_sem_permissao_nao_importa(cliente, logado):
    assert previa(cliente, basica()).status_code == 401
    assert gravar(cliente, basica()).status_code == 401
    assert cliente.get(BASE).status_code == 401
    logado(cargo="Coletor")
    assert previa(cliente, basica()).status_code == 403
    assert gravar(cliente, basica()).status_code == 403


def test_arquivo_ruim_vira_422_sem_detalhe_tecnico(cliente, logado):
    logado()
    r = previa(cliente, b"isto nao e uma planilha")
    assert r.status_code == 422 and "Traceback" not in r.text
    r = previa(cliente, planilha(lambda ws: None, aba="Outra"))
    assert r.status_code == 422 and "Coleta Semanal" in r.json()["detail"]


def test_texto_da_planilha_nao_vira_html_no_servidor(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "SANTOS", D1, [(1, "<img src=x onerror=alert(1)>", 7.4, 2)])

    p = previa(cliente, planilha(montar)).json()
    assert p["a_conferir"][0]["nome"] == "<img src=x onerror=alert(1)>"  # a API devolve o texto cru; a tela o mostra como texto


# --- o filtro de data da lista de coletas ---------------------------------------------------------------------------------------


def test_lista_de_coletas_filtra_por_data(cliente, logado):
    logado()
    assert gravar(cliente, basica()).status_code == 201
    base = "/aguas/consumo/coletas"
    todas = cliente.get(base, params={"unidade": "TMG", "tipo": "semanal"}).json()
    assert [c["dia"] for c in todas] == [D2.isoformat(), D1.isoformat()]
    assert [c["dia"] for c in cliente.get(base, params={"unidade": "TMG", "tipo": "semanal", "de": D2.isoformat()}).json()] == [D2.isoformat()]
    assert [c["dia"] for c in cliente.get(base, params={"unidade": "TMG", "tipo": "semanal", "ate": D1.isoformat()}).json()] == [D1.isoformat()]
    assert cliente.get(base, params={"unidade": "Santos", "tipo": "semanal", "de": D3.isoformat()}).json() == []
    assert cliente.get(base, params={"unidade": "TMG", "tipo": "semanal", "de": D2.isoformat(), "ate": D1.isoformat()}).status_code == 422
    assert cliente.get(base, params={"unidade": "Navio", "tipo": "semanal"}).status_code == 422


def test_valor_com_sinal_entra_sem_o_sinal_e_a_previa_avisa(cliente, logado):
    logado()

    def montar(ws):
        bloco(ws, "TMG", D1, [(1, "Ponto 1", 7.1, "<0,1"), (2, "Ponto 2", ">8", 1), (3, "Ponto 3", 7.2, 1)])

    arquivo = planilha(montar)
    lido = leitor.ler(arquivo, HOJE)
    assert [str(l.cloro) for l in lido.blocos[0].linhas][:1] == ["0.10"]
    p = previa(cliente, arquivo).json()
    assert p["com_aviso"] == 2 and p["linhas_novas"] == 3
    assert sorted(a["motivo"] for a in p["avisos"]) == ["CRL '<0,1' entra como 0,1", "pH '>8' entra como 8"]
    assert {a["linha"] for a in p["avisos"]} == {4, 5}
