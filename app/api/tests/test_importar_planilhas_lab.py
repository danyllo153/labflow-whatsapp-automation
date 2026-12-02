"""Importar direto as planilhas do laboratório (migration 118): TAB, Coliformes e NFC recebimento.

As planilhas são FICTÍCIAS, geradas aqui com a mesma estrutura das reais (load 9xxxx, fábrica "FÁBRICA A"): nenhuma planilha, nome de
arquivo, load ou fábrica de verdade entra no teste.
"""

import io
import time
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from openpyxl import Workbook

from labflow_api import importar_planilhas_lab as lab

SENHA = "Senha-de-teste-1"
BASE = "/paginas/importar-resultados"
# "hoje" de Brasília, como o app (o PC/CI pode estar em UTC: à noite o dia de lá já é o seguinte)
HOJE = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
RECENTE = HOJE - timedelta(days=30)
ANTIGO = HOJE - timedelta(days=800)


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.lab"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture(autouse=True)
def fabricas_ficticias(conexao):
    """Só valem as fábricas do cadastro: o teste cadastra as fictícias (nenhuma é criada pela importação)."""
    for nome in ("FÁBRICA A", "FÁBRICA B", "FAB1", "FAB2", "CON"):
        conexao.execute("INSERT INTO fabricas (nome) VALUES (%s) ON CONFLICT DO NOTHING", (nome,))


def salvar(livro: Workbook) -> bytes:
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def aba_tab(livro, nome, linhas, fab="FÁBRICA A", item="9999", com_cabecalho=True):
    ws = livro.create_sheet(nome)
    ws.append(["Análise de TAB"])
    ws.append([None, None, "Item:", item, None, "FAB:", fab])
    ws.append(["Método II - IFU "])
    ws.append([])
    if com_cabecalho:
        ws.append(["Data da análise", "Composta", "Resultado"])
        ws.append([None, None, "TAB", "Guaiacol"])
    for l in linhas:
        ws.append(l)
    return ws


def tab_lab(abas: dict | None = None, extras=True) -> bytes:
    livro = Workbook()
    livro.remove(livro.active)
    abas = abas or {
        "Load 95001": [
            [RECENTE, "Lotes 1-3,5,6", "-", "-"],
            [RECENTE, "Lotes 7-9", "+", "+"],
            [RECENTE + timedelta(days=1), "1 - 4", "-", None],
            [RECENTE + timedelta(days=1), "Bomba 1", "-", None],
            [ANTIGO, "Lotes 1-5", "-", "-"],  # antes de um ano: só entra se a data for mais antiga
            [RECENTE, "Lotes 10-12", None, None],  # sem resultado
            [RECENTE, "Lotes 13-14", "programado", None],  # não reconhecido
            [RECENTE, "Lotes 7-9", "+", "+"],  # repetida (mesma composta e dia)
            [HOJE + timedelta(days=40), "Lotes 20-21", "-", None],  # futuro
        ],
        "Load 95002 (2026) - FÁB B": [[RECENTE, "Lotes 1-2", "-", "-"]],
    }
    for nome, linhas in abas.items():
        aba_tab(livro, nome, linhas, fab="FÁBRICA B" if "FÁB B" in nome else "FÁBRICA A")
    if extras:
        ws = livro.create_sheet("RELATORIO SAFRA")
        ws.append(["Análise de TAB"])
        ws.append([None, "Resultados totais ", "107", "0"])
        aba_tab(livro, "Load 95003", [], com_cabecalho=False)  # parece load mas não tem o cabeçalho
        livro.create_sheet("LIMÃO").append(["algo"])
    return salvar(livro)


def coliformes_lab(linhas=None, extras=True) -> bytes:
    livro = Workbook()
    ws = livro.active
    ws.title = "Análise Mensal"
    if extras:
        livro.create_sheet("JANEIRO").append(["Mês", "Data"])
    base = livro.create_sheet("Base Análise")
    base.append(["Mês", "Data", "Fábrica", "Load", "Lote(s)", "Item", "Coliformes", "E. coli", "Situação", "Origem"])
    for l in linhas or [
        ["JANEIRO", RECENTE, "FAB1", "95011", "1,2,5,6", "2748", "neg", "neg", "Conforme", "JANEIRO!C7"],
        ["JANEIRO", RECENTE, "FAB1", "95011", "35 - 39", "2796", "Pos.", "neg", "Não conforme", "JANEIRO!C8"],
        ["JANEIRO", RECENTE, "fab2", "95012", "42", "2748", "neg", "neg", "Conforme", "JANEIRO!C9"],
        ["JANEIRO", ANTIGO, "FAB1", "95013", "1", "2748", "neg", "neg", "Conforme", "JANEIRO!C10"],
        ["JANEIRO", RECENTE, "FAB1", "95014", "3", "2748", "talvez", "neg", "Conforme", "JANEIRO!C11"],
        ["JANEIRO", RECENTE, "FAB1", None, "3", "2748", "neg", "neg", "Conforme", "JANEIRO!C12"],
    ]:
        base.append(l)
    return salvar(livro)


def nfc_lab(linhas=None, extras=True) -> bytes:
    livro = Workbook()
    ws = livro.active
    ws.title = "Geral"
    ws.append([])
    ws.append([None, "DATA DA COLETA", "LOAD", "FÁBRICA", "TIPO DE SUCO", "LOTE", "C.T. 48h", "B.L 120h", "LOG CT", "LOG BL"])
    for l in linhas or [
        [None, RECENTE, 95021, "FÁBRICA A", "PASTEURIZADO", "15 ", 1300, 290, 3.11, 2.46],
        [None, RECENTE, 95021, "FÁBRICA A", "FRESH", 49, "<10", 0, 1, "#NUM!"],
        [None, RECENTE, 95022, " fábrica b ", "FRESH", 3, 104, None, 2.0, None],
        [None, RECENTE, 95023, "FÁBRICA A", "FRESH", 3, None, None, None, None],  # sem contagem
        [None, RECENTE, 95024, "FÁBRICA A", "CONGELADO", 3, 10, 10, 1, 1],  # tipo não reconhecido
        [None, RECENTE, 95025, "FÁBRICA A", "FRESH", "x", 10, 10, 1, 1],  # lote inválido
        [None, ANTIGO, 95026, "FÁBRICA A", "FRESH", 4, 10, 10, 1, 1],  # antes de um ano
        [None, RECENTE, 95021, "FÁBRICA A", "FRESH", 49, "<10", 0, 1, "#NUM!"],  # repetida
    ]:
        ws.append(l)
    if extras:
        livro.create_sheet("FÁBRICA A PAST.").append(["subconjunto"])
    return salvar(livro)


def previa(cliente, conteudo, teste, **params):
    return cliente.post(f"{BASE}/{teste}/previa", params=params, content=conteudo)


def gravar(cliente, conteudo, teste, **params):
    return cliente.post(f"{BASE}/{teste}/gravar", params={"arquivo": "lab.xlsx", **params}, content=conteudo)


# ---------------------------------------------------------------- TAB
def test_tab_do_laboratorio_previa_nao_grava_e_conta(cliente, logado, conexao):
    logado()
    r = previa(cliente, tab_lab(), "tab")
    assert r.status_code == 200, r.text
    p = r.json()
    assert p["formato"] == lab.FORMATO_LAB["TAB"]
    assert p["a_partir_de"] == (HOJE - timedelta(days=365)).isoformat()
    assert (p["novas"], p["repetidas_no_arquivo"], p["fora_do_periodo"]) == (5, 1, 1)
    assert p["positivas_novas"] == 1
    assert p["abas_lidas"] == 2 and p["abas_puladas"] == 3 and sorted(p["nomes_abas_puladas"]) == ["LIMÃO", "Load 95003", "RELATORIO SAFRA"]
    assert p["com_erro"] == 3
    motivos = " | ".join(m["motivo"] for m in p["motivos"])
    assert "Sem resultado de TAB" in motivos and "não reconhecido" in motivos and "futuro" in motivos
    assert all(e["aba"] == "Load 95001" for e in p["erros"])
    assert conexao.execute("SELECT count(*) FROM app.resultados_importados").fetchone()[0] == 0


def test_tab_do_laboratorio_grava_guarda_como_veio_e_nao_duplica(cliente, logado, conexao):
    logado()
    g = gravar(cliente, tab_lab(), "tab")
    assert g.status_code == 201, g.text
    assert g.json()["importadas"] == 5
    linhas = conexao.execute(
        "SELECT load_ou_tanque, alvo, fabrica, resultado, observacao, origem, fonte FROM bi.testes WHERE fonte = 'Importado' ORDER BY teste_id"
    ).fetchall()
    alvos = {(l[0], l[1]) for l in linhas}
    assert ("95001", "Composta, lotes 1-3,5,6") in alvos and ("95001", "Composta, lotes 1 - 4") in alvos and ("95001", "Composta, lotes Bomba 1") in alvos
    positivo = next(l for l in linhas if l[1] == "Composta, lotes 7-9")
    assert positivo[3:6] == ("Positivo", "Item 9999; Guaiacol +", "Recebimento")
    assert {l[2] for l in linhas if l[0] == "95001"} == {"FÁBRICA A"}
    assert next(l for l in linhas if l[0] == "95002")[2] == "FÁBRICA B"
    # de novo: nada novo (anti-duplicado)
    g2 = gravar(cliente, tab_lab(), "tab").json()
    assert (g2["importacao_id"], g2["importadas"]) == (None, 0)
    # a lista de resultados e os gráficos já enxergam
    lista = cliente.get("/paginas/testes", params={"teste": "TAB", "por_pagina": 200}).json()
    assert sum(1 for l in lista["linhas"] if l["fonte"] == "Importado") == 5


def test_tab_a_partir_de_mais_antigo_traz_mais(cliente, logado):
    logado()
    p = previa(cliente, tab_lab(), "tab", a_partir_de=(ANTIGO - timedelta(days=1)).isoformat()).json()
    assert (p["novas"], p["fora_do_periodo"]) == (6, 0)
    p2 = previa(cliente, tab_lab(), "tab", a_partir_de=(RECENTE + timedelta(days=1)).isoformat()).json()
    assert p2["novas"] == 2  # só os dois do dia seguinte


def test_tab_lab_lixeira_desfaz_e_restaura(cliente, logado, conexao):
    logado()
    gravar(cliente, tab_lab(), "tab")
    lote = cliente.get(f"{BASE}/tab").json()[0]["id"]
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote})
    assert r.status_code == 201, r.text
    assert conexao.execute("SELECT count(*) FROM bi.testes WHERE fonte = 'Importado'").fetchone()[0] == 0
    assert cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar").status_code == 200
    assert conexao.execute("SELECT count(*) FROM bi.testes WHERE fonte = 'Importado'").fetchone()[0] == 5


def test_tab_muitas_abas_e_rapido(cliente, logado):
    """Parecido com a planilha real (mais de mil abas): precisa abrir e ler em poucos segundos."""
    logado()
    livro = Workbook()
    livro.remove(livro.active)
    for i in range(1100):
        aba_tab(livro, f"Load {91000 + i}", [[RECENTE, "Lotes 1-5", "-", "-"], [RECENTE, "Lotes 6-10", "+" if i % 7 == 0 else "-", None]])
    conteudo = salvar(livro)
    t = time.time()
    r = previa(cliente, conteudo, "tab")
    assert r.status_code == 200, r.text
    assert r.json()["novas"] == 2200 and r.json()["abas_lidas"] == 1100
    assert time.time() - t < 60


def test_texto_perigoso_e_formula_nao_viram_nada(cliente, logado):
    logado()
    abas = {"Load 95001": [[RECENTE, "=HYPERLINK(\"http://x\")", "-", None], [RECENTE, "Lotes 1-2", "-", None]]}
    p = previa(cliente, tab_lab(abas, extras=False), "tab").json()
    assert p["novas"] == 1 and p["com_erro"] == 1  # a fórmula (sem valor guardado) não é lida nem executada


# ---------------------------------------------------------------- Coliformes
def test_coliformes_do_laboratorio(cliente, logado, conexao):
    logado()
    p = previa(cliente, coliformes_lab(), "coliformes").json()
    assert p["formato"] == lab.FORMATO_LAB["Coliformes"]
    assert (p["novas"], p["fora_do_periodo"], p["com_erro"], p["positivas_novas"], p["abas_puladas"]) == (3, 1, 2, 1, 0)
    assert gravar(cliente, coliformes_lab(), "coliformes").json()["importadas"] == 3
    linhas = conexao.execute(
        "SELECT load_ou_tanque, alvo, fabrica, resultado, observacao FROM bi.testes WHERE fonte = 'Importado' AND teste = 'Coliformes' ORDER BY alvo"
    ).fetchall()
    assert len(linhas) == 3
    pos = next(l for l in linhas if l[3] == "Positivo")
    assert pos[:3] == ("95011", "Composta, lotes 35 - 39", "FAB1") and pos[4] == "Item 2796; E. coli neg"
    assert any(l[2] == "FAB2" for l in linhas)  # sigla minúscula vira maiúscula
    assert gravar(cliente, coliformes_lab(), "coliformes").json()["importacao_id"] is None


# ---------------------------------------------------------------- NFC
def test_nfc_do_laboratorio_entra_no_historico(cliente, logado, conexao):
    logado()
    p = previa(cliente, nfc_lab(), "nfc").json()
    assert p["formato"] == lab.FORMATO_LAB[lab.NFC] and p["teste"] == "NFC recebimento"
    assert (p["novas"], p["repetidas_no_arquivo"], p["fora_do_periodo"], p["com_erro"]) == (3, 1, 1, 3)
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados").fetchone()[0] == 0
    g = gravar(cliente, nfc_lab(), "nfc")
    assert g.status_code == 201, g.text
    assert g.json()["importadas"] == 3
    linhas = conexao.execute(
        "SELECT load, lote, amostra, fabrica, analise, resultado, valor_final, sinal, lido, situacao, fonte FROM bi.recebimento_nfc "
        "WHERE fonte = 'Importado' ORDER BY load, lote, amostra, analise"
    ).fetchall()
    assert len(linhas) == 5  # dois testes por registro; o terceiro só tem o C.T
    por = {(l[0], l[1], l[2], l[4]): l for l in linhas}
    assert por[("95021", 15, "Pasteurizado", "C.T 48h")][5:8] == ("1300", 1300, "=")
    assert por[("95021", 15, "Pasteurizado", "B.L 120h")][5] == "290"
    assert por[("95021", 49, "Fresh", "C.T 48h")][5:8] == ("<10", 10, "<")
    assert por[("95021", 49, "Fresh", "B.L 120h")][5] == "0"
    assert ("95022", 3, "Fresh", "B.L 120h") not in por
    assert por[("95022", 3, "Fresh", "C.T 48h")][3] == "FÁBRICA B"  # como veio, normalizado
    assert all(l[8] and l[9] == "Lido" for l in linhas)
    # a tela de Recebimento NFC e o gráfico mostram
    lista = cliente.get("/paginas/recebimento-nfc", params={"por_pagina": 200}).json()
    assert {l["load"] for l in lista["linhas"]} >= {"95021", "95022"}
    assert cliente.get("/paginas/recebimento-nfc/excel").status_code == 200
    assert gravar(cliente, nfc_lab(), "nfc").json()["importacao_id"] is None  # sem duplicar


def test_nfc_lixeira_leva_e_devolve(cliente, logado, conexao):
    logado()
    gravar(cliente, nfc_lab(), "nfc")
    lote = cliente.get(f"{BASE}/nfc").json()[0]["id"]
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote})
    assert r.status_code == 201, r.text
    assert conexao.execute("SELECT count(*) FROM bi.recebimento_nfc WHERE fonte = 'Importado'").fetchone()[0] == 0
    assert cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar").status_code == 200
    assert conexao.execute("SELECT count(*) FROM bi.recebimento_nfc WHERE fonte = 'Importado'").fetchone()[0] == 5


def test_nfc_nao_tem_modelo(cliente, logado):
    logado()
    assert cliente.get(f"{BASE}/nfc/modelo").status_code == 404


# ---------------------------------------------------------------- reconhecer o formato e cuidar do arquivo
def test_planilha_de_outro_teste_da_dica(cliente, logado):
    logado()
    r = previa(cliente, coliformes_lab(), "tab")
    assert r.status_code == 422 and "Coliformes" in r.json()["detail"]
    r = previa(cliente, nfc_lab(), "coliformes")
    assert r.status_code == 422 and "NFC" in r.json()["detail"]
    r = previa(cliente, tab_lab(), "nfc")
    assert r.status_code == 422 and "TAB" in r.json()["detail"]


def test_o_modelo_do_app_continua_valendo_e_ignora_a_data(cliente, logado):
    from labflow_api import importar_resultados as imp

    logado()
    livro = Workbook()
    ws = livro.active
    ws.title = "Resultados TAB"
    ws.append(imp.CABECALHOS)
    ws.append([ANTIGO, None, "Recebimento", "95001", None, None, "Composta", None, "Negativo", None, None, None])
    p = previa(cliente, salvar(livro), "tab", a_partir_de=HOJE.isoformat()).json()
    assert p["formato"] == "Modelo do app" and p["a_partir_de"] is None and p["novas"] == 1


def test_arquivo_ruim_continua_recusado(cliente, logado):
    logado()
    assert previa(cliente, b"nao e planilha", "nfc").status_code == 422
    assert previa(cliente, nfc_lab(), "nfc", a_partir_de="1999-01-01").status_code == 422


# ---------------------------------------------------------------- xlsx forjado (DoS)
def _forjar_dimensao(conteudo: bytes) -> bytes:
    """Troca a dimensão declarada de cada aba por A1:XFD1048576 (o que faria cada linha ter 16 mil células no openpyxl read_only)."""
    import re
    import zipfile

    saida = io.BytesIO()
    with zipfile.ZipFile(io.BytesIO(conteudo)) as origem, zipfile.ZipFile(saida, "w", zipfile.ZIP_DEFLATED) as destino:
        for item in origem.infolist():
            dados = origem.read(item.filename)
            if item.filename.startswith("xl/worksheets/sheet"):
                dados = re.sub(rb'<dimension ref="[^"]*"\s*/>', b'<dimension ref="A1:XFD1048576"/>', dados)
            destino.writestr(item, dados)
    return saida.getvalue()


def test_xlsx_com_dimensao_forjada_le_so_as_primeiras_colunas(cliente, logado):
    logado()
    forjado = _forjar_dimensao(tab_lab())
    assert forjado != tab_lab()
    t = time.time()
    r = previa(cliente, forjado, "tab")
    assert r.status_code == 200, r.text
    assert (r.json()["novas"], r.json()["repetidas_no_arquivo"]) == (5, 1)
    assert time.time() - t < 10
    # tabela única (Coliformes): o cabeçalho também lê só as primeiras colunas
    r2 = previa(cliente, _forjar_dimensao(coliformes_lab()), "coliformes")
    assert r2.status_code == 200, r2.text
    assert r2.json()["novas"] >= 1
    # modelo do app (importar_resultados)
    from labflow_api import importar_resultados as imp

    assert imp.MAX_COLUNAS == lab.MAX_COLUNAS == 40


# ---------------------------------------------------------------- P16, P17 e P20 (leva 02/12): NFC desde 2018 e fábrica só do cadastro
ANTIGO_2018 = date(2018, 3, 14)


def nfc_com(linhas) -> bytes:
    return nfc_lab([[None, *l] for l in linhas], extras=False)


def test_nfc_aceita_datas_desde_2018(cliente, logado, conexao):
    logado()
    arq = nfc_com([[ANTIGO_2018, 95101, "FÁBRICA A", "FRESH", 1, 120, 10], [RECENTE, 95102, "FÁBRICA A", "FRESH", 2, 30, 0]])
    assert previa(cliente, arq, "nfc").json()["novas"] == 1  # o padrão (1 ano) deixa a de 2018 de fora, sem erro
    p = previa(cliente, arq, "nfc", a_partir_de="2018-01-01").json()
    assert (p["novas"], p["com_erro"], p["fora_do_periodo"], p["periodo_de"]) == (2, 0, 0, "2018-03-14")
    assert gravar(cliente, arq, "nfc", a_partir_de="2018-01-01").json()["importadas"] == 2
    assert gravar(cliente, arq, "nfc", a_partir_de="2018-01-01").json()["importacao_id"] is None  # reimportar não duplica


def test_com_vira_con_e_aparece_no_filtro_do_grafico(cliente, logado, conexao):
    """P20 + P17: "Com" (Excel estragou) vira CON; o filtro de fábrica do gráfico traz importado e digitado juntos."""
    logado()
    arq = nfc_com([[RECENTE, 95111, "Com", "FRESH", 1, 120, 10], [RECENTE, 95112, "CON", "FRESH", 2, 30, 0]])
    p = previa(cliente, arq, "nfc").json()
    assert p["fabricas_ajustadas"] == [{"como_veio": "COM", "para": "CON", "linhas": 1}]
    assert p["fabricas_a_conferir"] == [] and "CON" in p["fabricas_cadastro"]
    assert gravar(cliente, arq, "nfc").json()["importadas"] == 2
    assert {r[0] for r in conexao.execute("SELECT fabrica FROM app.resultados_nfc_importados").fetchall()} == {"CON"}
    # um digitado no app, da mesma fábrica
    load_id = conexao.execute("SELECT id FROM loads ORDER BY id LIMIT 1").fetchone()[0]
    conexao.execute("UPDATE loads SET fabrica_id = (SELECT id FROM fabricas WHERE nome = 'CON') WHERE id = %s", (load_id,))
    rid = conexao.execute(
        "INSERT INTO recebimento_nfc (load_id, lote, amostra, diluicao, data_recebimento) VALUES (%s, 7, 'fresh', 3, CURRENT_DATE - 2) RETURNING id", (load_id,)
    ).fetchone()[0]
    conexao.execute("INSERT INTO contagens_nfc (analise, recebimento_nfc_id, sinal, valor, valor_lido, diluicao) VALUES ('CT', %s, '=', 14000, 14, 3)", (rid,))
    # o gráfico filtrado pela fábrica traz o digitado e os importados juntos (antes, o texto "Com" ficava de fora)
    r = cliente.get("/paginas/recebimento-nfc/resultados", params={"fabrica": "CON"})
    assert r.status_code == 200, r.text
    assert {p["fabrica"] for p in r.json()["pontos"]} == {"CON"}
    assert len(r.json()["pontos"]) >= 3  # 1 digitado + 2 importados (C.T 48h)
    assert {p["load"] for p in r.json()["pontos"]} >= {"95111", "95112"}


def test_nome_fora_do_padrao_pede_confirmacao_e_nao_cria_fabrica(cliente, logado, conexao):
    logado()
    arq = nfc_com([[RECENTE, 95121, "Fábrica Aa", "FRESH", 1, 120, 10], [RECENTE, 95122, "Zzzz qualquer", "FRESH", 2, 30, 0]])
    p = previa(cliente, arq, "nfc").json()
    por = {f["como_veio"]: f for f in p["fabricas_a_conferir"]}
    assert por["FÁBRICA AA"]["sugestao"] == "FÁBRICA A"  # a mais parecida, para a pessoa confirmar
    assert por["ZZZZ QUALQUER"]["sugestao"] is None  # sem sugestão segura: a pessoa escolhe
    antes = conexao.execute("SELECT count(*) FROM fabricas").fetchone()[0]
    # sem escolha, nada vai com fábrica inventada: fica sem fábrica
    assert gravar(cliente, arq, "nfc").json()["importadas"] == 2
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados WHERE fabrica IS NULL").fetchone()[0] == 2
    assert conexao.execute("SELECT count(*) FROM fabricas").fetchone()[0] == antes


def test_gravar_com_as_escolhas_da_pessoa(cliente, logado, conexao):
    logado()
    arq = nfc_com([[RECENTE, 95131, "Fábrica Aa", "FRESH", 1, 120, 10], [RECENTE, 95132, "Zzzz qualquer", "FRESH", 2, 30, 0]])
    ajustes = '{"FÁBRICA AA": "FÁBRICA A", "ZZZZ QUALQUER": null}'
    assert gravar(cliente, arq, "nfc", ajustes_fabricas=ajustes).json()["importadas"] == 2
    got = dict(conexao.execute("SELECT load, fabrica FROM app.resultados_nfc_importados ORDER BY load").fetchall())
    assert got == {"95131": "FÁBRICA A", "95132": None}


def test_escolha_fora_do_cadastro_e_ajuste_malformado_sao_recusados(cliente, logado, conexao):
    logado()
    arq = nfc_com([[RECENTE, 95141, "Zzzz qualquer", "FRESH", 1, 120, 10]])
    assert gravar(cliente, arq, "nfc", ajustes_fabricas='{"ZZZZ QUALQUER": "FÁBRICA NOVA"}').status_code == 422
    assert previa(cliente, arq, "nfc").status_code == 200
    assert gravar(cliente, arq, "nfc", ajustes_fabricas="[1, 2]").status_code == 422
    assert gravar(cliente, arq, "nfc", ajustes_fabricas="{isso nao e json").status_code == 422
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados").fetchone()[0] == 0


def test_ajustar_fabricas_dos_ja_importados(cliente, logado, conexao):
    """Os já importados com nome fora do padrão ("Com") ganham o ajuste por prévia + Confirmar. (Precisa do GRANT UPDATE da migration nova.)"""
    uid = logado()
    conexao.execute("GRANT UPDATE (fabrica) ON app.resultados_nfc_importados, app.resultados_importados TO labflow_app_web")  # o que a migration nova faz
    lote = conexao.execute("INSERT INTO app.importacoes_resultados (teste, arquivo, linhas, importado_por) VALUES ('NFC recebimento', 'x.xlsx', 2, %s) RETURNING id", (uid,)).fetchone()[0]
    for i, fab in enumerate(("COM", "ZZZZ QUALQUER", "FÁBRICA A")):
        conexao.execute(
            "INSERT INTO app.resultados_nfc_importados (importacao_id, chave, linha, data_coleta, load, fabrica, lote, amostra, ct_sinal, ct) "
            "VALUES (%s, %s, %s, %s, %s, %s, %s, 'Fresh', '=', 10)", (lote, f"c|{i}", i + 1, RECENTE, f"9515{i}", fab, i + 1),
        )
    p = cliente.get(f"{BASE}/nfc/fabricas-importadas").json()
    por = {f["como_veio"]: f for f in p["a_conferir"]}
    assert set(por) == {"COM", "ZZZZ QUALQUER"} and por["COM"]["sugestao"] == "CON" and por["ZZZZ QUALQUER"]["sugestao"] is None
    # a prévia não gravou nada
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados WHERE fabrica = 'COM'").fetchone()[0] == 1
    assert cliente.post(f"{BASE}/nfc/fabricas-importadas", json={"ajustes": {"COM": "FÁBRICA NOVA"}}).status_code == 422
    r = cliente.post(f"{BASE}/nfc/fabricas-importadas", json={"ajustes": {"COM": "CON", "ZZZZ QUALQUER": None, "FÁBRICA A": "CON"}})
    assert r.status_code == 200 and r.json()["importadas"] == 2  # a fábrica do cadastro nunca é trocada por aqui
    got = dict(conexao.execute("SELECT load, fabrica FROM app.resultados_nfc_importados ORDER BY load").fetchall())
    assert got == {"95150": "CON", "95151": None, "95152": "FÁBRICA A"}
    assert cliente.get(f"{BASE}/nfc/fabricas-importadas").json()["a_conferir"] == []


def test_ajustar_exige_login_e_cargo(cliente, logado):
    assert cliente.get(f"{BASE}/nfc/fabricas-importadas").status_code in (401, 403)
    logado(cargo="Coletor")
    assert cliente.get(f"{BASE}/nfc/fabricas-importadas").status_code == 403
