"""Importar o histórico das bombas para os Tanquinhos de FCOJ (migration 127, tarefa C34).

Todas as planilhas são FICTÍCIAS e geradas aqui (mesmo layout da planilha do laboratório: título "BOMBAS - mês", cabeçalho em duas
linhas, uma linha por bomba, marca SWAB depois dos resultados). Os limites também são fictícios.
"""

import io
from datetime import date, datetime

import pytest
from openpyxl import Workbook

from labflow_api import importar_bombas as imp
from labflow_api import rotas_turno
from labflow_api.importar_resultados import ArquivoRecusado
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"
BASE = "/fcoj-micro/importar-bombas"
HOJE = date(2026, 12, 2)


@pytest.fixture(autouse=True)
def relogio(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 12, 2, 10, 0, tzinfo=FUSO))


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.bombas"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def bloco(ws, mes, linhas, de_linha=2, colunas_extra=False):
    """Escreve um bloco no layout do laboratório e devolve a próxima linha livre."""
    ws.cell(de_linha, 2, f"BOMBAS - {mes}")
    ws.cell(de_linha + 2, 2, "Lote")
    ws.cell(de_linha + 2, 3, "Data\nColeta")
    ws.cell(de_linha + 2, 4, "C.T (UFC/mL)\n48h ")
    ws.cell(de_linha + 2, 5, "B.L (UFC/mL)")
    ws.cell(de_linha + 3, 5, "72h")
    ws.cell(de_linha + 3, 6, "120h")
    r = de_linha + 4
    for nome, dia, ct, b72, b120, *resto in linhas:
        ws.cell(r, 2, nome)
        ws.cell(r, 3, dia)
        ws.cell(r, 4, ct)
        ws.cell(r, 5, b72)
        ws.cell(r, 6, b120)
        if resto:
            ws.cell(r, 7, resto[0])
        r += 1
    return r + 1


def planilha(abas: dict[str, list[list]]) -> bytes:
    """abas: nome -> lista de blocos (cada bloco é uma lista de linhas)."""
    livro = Workbook()
    livro.remove(livro.active)
    for nome, blocos in abas.items():
        ws = livro.create_sheet(nome)
        proxima = 2
        for b in blocos:
            proxima = bloco(ws, nome, b, proxima)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


D1, D2 = datetime(2026, 11, 10), datetime(2026, 11, 17)

MODELO = {
    "NOVEMBRO": [
        [
            ("BOMBA 0", D1, 21, 7, 9),
            ("BOMBA 1", D1, "<10", "<10", "<10", "SWAB"),
            ("BOMBA 2", D1, 3, "-", None),
            ("BOMBA 3", D1, "-", "-", "-"),
        ],
        [("BOMBA 4", D2, 4.5, 1, 2)],
    ]
}


def previa(cliente, conteudo):
    return cliente.post(f"{BASE}/previa", content=conteudo)


def gravar(cliente, conteudo):
    return cliente.post(f"{BASE}/gravar", params={"arquivo": "bombas-fake.xlsx"}, content=conteudo)


def tela(cliente):
    return cliente.get("/fcoj-micro/tanquinhos").json()


# --- a leitura (não precisa de banco) ----------------------------------------------------------------------------------


def test_le_dois_blocos_e_separa_o_que_nao_foi_lido():
    lido = imp.ler_bombas(planilha(MODELO), HOJE)
    assert lido.lidas == 5 and len(lido.validas) == 4 and lido.sem_resultado == 1 and lido.erros == []
    assert lido.abas_lidas == 1
    b0, b1, b2, b4 = lido.validas
    assert (b0.bomba, b0.data, float(b0.ct48), b0.ct48_sinal, b0.swab) == (0, date(2026, 11, 10), 21.0, "=", False)
    assert (b1.ct48_sinal, b1.bl72_sinal, b1.bl120_sinal, b1.swab, float(b1.ct48)) == ("<", "<", "<", True, 10.0)
    assert b2.bl72 is None and b2.bl120 is None and float(b2.ct48) == 3.0  # "-" e vazio ficam em branco
    assert (b4.bomba, b4.data, float(b4.ct48)) == (4, date(2026, 11, 17), 4.5)  # o segundo bloco, com outra data
    assert b0.chave == "bombas|2026-11-10|0"


def test_valor_entra_igual_sem_diluicao():
    lido = imp.ler_bombas(planilha({"A": [[("BOMBA 5", D1, 1770, "710", "1.450,5".replace(".", ""))]]}), HOJE)
    b = lido.validas[0]
    assert (float(b.ct48), float(b.bl72), float(b.bl120)) == (1770.0, 710.0, 1450.5)


def test_tanque_bomba_vale_e_data_em_texto_curto():
    lido = imp.ler_bombas(planilha({"A": [[("TANQUE BOMBA 3", "04/03/26", 1, 1, 1)]]}), HOJE)
    assert lido.validas[0].bomba == 3 and lido.validas[0].data == date(2026, 3, 4)


def test_achado_pelo_conteudo_e_nao_pelo_nome_da_aba():
    lido = imp.ler_bombas(planilha({"MAR�O": [[("BOMBA 0", D1, 1, 1, 1)]], "Resumo": []}), HOJE)
    assert len(lido.validas) == 1


def test_linhas_com_erro_sao_recusadas_com_o_motivo():
    futuro = datetime(2027, 1, 5)
    lido = imp.ler_bombas(
        planilha({"A": [[
            ("BOMBA 0", D1, "abc", 1, 1),
            ("BOMBA 1", None, 1, 1, 1),
            ("BOMBA 2", futuro, 1, 1, 1),
            ("BOMBA 3", D1, -5, 1, 1),
            ("BOMBA 7", D1, 1, 1, 1),
            ("BOMBA 4", D1, 1, 1, 1),
            ("BOMBA 4", D1, 2, 2, 2),
        ]]}),
        HOJE,
    )
    assert len(lido.validas) == 1 and lido.validas[0].bomba == 4
    motivos = [m for _, m, _ in lido.erros]
    assert any("inválido" in m for m in motivos) and any("sem data" in m for m in motivos)
    assert any("futuro" in m for m in motivos) and any("negativo" in m for m in motivos)
    assert any("não reconhecida" in m for m in motivos) and any("repetida" in m for m in motivos)
    assert len(lido.erros) == 6


def test_arquivo_que_nao_e_de_bombas_ou_nao_e_xlsx_e_recusado():
    livro = Workbook()
    livro.active.append(["a", "b"])
    saida = io.BytesIO()
    livro.save(saida)
    with pytest.raises(ArquivoRecusado, match="Não achei bombas"):
        imp.ler_bombas(saida.getvalue(), HOJE)
    with pytest.raises(ArquivoRecusado):
        imp.ler_bombas(b"nao e planilha", HOJE)


# --- prévia, gravação e Lixeira (banco) --------------------------------------------------------------------------------


def test_previa_conta_sem_gravar(cliente, logado, conexao):
    logado()
    r = previa(cliente, planilha(MODELO))
    assert r.status_code == 200, r.text
    p = r.json()
    assert (p["lidas"], p["novas"], p["sem_resultado"], p["com_erro"], p["ja_existem"]) == (5, 4, 1, 0, 0)
    assert p["coletas_novas"] == 2 and p["com_swab"] == 1
    assert (p["periodo_de"], p["periodo_ate"]) == ("2026-11-10", "2026-11-17")
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_fcoj").fetchone()[0] == 0  # a prévia nunca grava


def test_grava_aparece_na_tela_e_nao_duplica_ao_reimportar(cliente, logado, conexao):
    logado()
    r = gravar(cliente, planilha(MODELO))
    assert r.status_code == 201, r.text
    assert r.json()["importadas"] == 4
    lista = tela(cliente)["coletas"]
    assert [c["coletado_em"] for c in lista] == ["2026-11-17", "2026-11-10"]
    dia10 = lista[1]["bombas"]
    assert [b["bomba"] for b in dia10] == [0, 1, 2]
    b1 = dia10[1]
    assert b1["swab"] and b1["ct48"] == 10.0 and b1["ct48_sinal"] == "<" and b1["importada"]
    assert dia10[2]["bl72"] is None  # "-" ficou em branco
    # reimportar o mesmo arquivo: nada novo, nada duplicado
    p = previa(cliente, planilha(MODELO)).json()
    assert (p["novas"], p["ja_importadas"], p["ja_existem"]) == (0, 4, 4)
    r2 = gravar(cliente, planilha(MODELO))
    assert r2.json()["importadas"] == 0 and r2.json()["importacao_id"] is None
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_bombas").fetchone()[0] == 4
    assert len(cliente.get(BASE).json()) == 1


def test_arquivo_com_linhas_novas_e_antigas_so_grava_as_novas(cliente, logado):
    logado()
    gravar(cliente, planilha(MODELO))
    mais = {"NOVEMBRO": MODELO["NOVEMBRO"] + [[("BOMBA 5", datetime(2026, 11, 24), 8, 8, 8)]]}
    p = previa(cliente, planilha(mais)).json()
    assert (p["novas"], p["ja_importadas"]) == (1, 4)
    assert gravar(cliente, planilha(mais)).json()["importadas"] == 1
    assert len(cliente.get(BASE).json()) == 2


def test_bomba_que_o_app_ja_tem_no_dia_nao_e_sobrescrita(cliente, logado, conexao):
    logado()
    # o app já registrou a Bomba 0 do dia 10/11 pela tela
    r = cliente.post("/fcoj-micro/tanquinhos", json={"coletado_em": "2026-11-10", "bombas": [{"bomba": 0}], "previa": False})
    assert r.status_code == 200, r.text
    p = previa(cliente, planilha(MODELO)).json()
    assert (p["novas"], p["ja_no_app"]) == (3, 1)
    assert gravar(cliente, planilha(MODELO)).json()["importadas"] == 3
    b0 = conexao.execute(
        "SELECT ct48 FROM app.tanquinhos_bombas b JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id "
        "WHERE t.coletado_em = '2026-11-10' AND b.bomba = 0"
    ).fetchall()
    assert b0 == [(None,)]  # o que o app tinha ficou como estava


def test_importadas_nao_entram_no_laudo(cliente, logado, conexao):
    logado()
    gravar(cliente, planilha(MODELO))
    cliente.post("/fcoj-micro/tanquinhos", json={"coletado_em": "2026-11-20", "bombas": [{"bomba": 2}], "previa": False})
    from labflow_api.rotas_fcoj_micro import distribuir_bombas

    distribuir_bombas(conexao)
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_laudo").fetchone()[0] == 1  # só a bomba feita no app


def test_limite_com_menor_que_nunca_passa(cliente, logado, conexao):
    logado()
    for nivel, valor in (("alerta", 5), ("acao", 7)):
        conexao.execute(
            "INSERT INTO app.limites_fcoj_micro (analise, parametro, nivel, valor, vigencia) VALUES ('tanquinho', 'ct', %s, %s, '2026-01-01')",
            (nivel, valor),
        )
    gravar(cliente, planilha({"A": [[("BOMBA 0", D1, "<10", 1, 1), ("BOMBA 1", D1, 9, 1, 1)]]}))
    bombas = {b["bomba"]: b for b in tela(cliente)["coletas"][0]["bombas"]}
    assert bombas[0]["ct_situacao"] == "ok"  # "<10" não é prova de passar de 7
    assert bombas[1]["ct_situacao"] == "acao"


def test_desfazer_pela_lixeira_e_restaurar(cliente, logado, conexao):
    logado()
    gravar(cliente, planilha(MODELO))
    lote = cliente.get(BASE).json()[0]["id"]
    prev = cliente.get("/lixeira/previa", params={"tipo": "importacoes_resultados", "id": lote})
    assert prev.status_code == 200, prev.text
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote})
    assert r.status_code == 201, r.text
    assert "Bombas" in r.json()["rotulo"]
    assert tela(cliente)["coletas"] == [] and cliente.get(BASE).json() == []
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_bombas").fetchone()[0] == 0
    # depois de desfazer, o mesmo arquivo entra de novo...
    assert gravar(cliente, planilha(MODELO)).json()["importadas"] == 4
    # ...e o lote antigo não volta por cima do novo (chave repetida: a restauração recusa e nada se perde)
    assert cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar").status_code >= 400
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_bombas").fetchone()[0] == 4


def test_restaurar_devolve_o_lote_igual(cliente, logado, conexao):
    logado()
    gravar(cliente, planilha(MODELO))
    lote = cliente.get(BASE).json()[0]["id"]
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote})
    r = cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar")
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT count(*) FROM app.tanquinhos_bombas WHERE chave IS NOT NULL").fetchone()[0] == 4
    assert cliente.get(BASE).json()[0]["linhas"] == 4


def test_quem_pode_importar(cliente, logado):
    arq = planilha(MODELO)
    r = previa(cliente, arq)
    assert r.status_code == 401  # sem login
    logado("Coletor", "coletor.bombas")
    assert previa(cliente, arq).status_code == 403
    assert gravar(cliente, arq).status_code == 403
    assert cliente.get(BASE).status_code == 403
    logado("Admin", "admin.bombas")
    assert previa(cliente, arq).status_code == 200


def test_arquivo_invalido_e_recusado_com_mensagem(cliente, logado):
    logado()
    r = previa(cliente, b"isto nao e uma planilha")
    assert r.status_code == 422
    assert "xlsx" in r.json()["detail"]
    assert gravar(cliente, b"").status_code == 422


# --- exportar no padrão da planilha (ida e volta) ----------------------------------------------------------------------


def _valores(lido):
    return sorted(
        (l.data, l.bomba, l.swab, l.ct48, l.ct48_sinal, l.bl72, l.bl72_sinal, l.bl120, l.bl120_sinal) for l in lido.validas
    )


def exportar(cliente, **params):
    return cliente.get(f"{BASE}/exportar", params=params)


def test_exportado_tem_o_padrao_do_laboratorio(cliente, logado):
    from openpyxl import load_workbook

    logado()
    gravar(cliente, planilha(MODELO))
    r = exportar(cliente)
    assert r.status_code == 200 and "spreadsheetml" in r.headers["content-type"]
    ws = load_workbook(io.BytesIO(r.content)).worksheets[0]
    assert ws.title == "NOVEMBRO" and ws["B2"].value == "BOMBAS - NOVEMBRO"
    assert {str(m) for m in ws.merged_cells.ranges} >= {"B2:F3", "B4:B5", "C4:C5", "D4:D5", "E4:F4"}
    assert [ws["B4"].value, ws["C4"].value, ws["D4"].value, ws["E4"].value, ws["E5"].value, ws["F5"].value] == [
        "Lote", "Data\nColeta", "C.T (UFC/mL)\n48h ", "B.L (UFC/mL)", "72h", "120h",
    ]
    assert [ws.cell(6, c).value for c in (2, 4, 5, 6, 7)] == ["BOMBA 0", 21, 7, 9, None]
    assert [ws.cell(7, c).value for c in (2, 4, 5, 6, 7)] == ["BOMBA 1", "<10", "<10", "<10", "SWAB"]
    assert [ws.cell(8, c).value for c in (4, 5, 6)] == [3, "-", "-"]  # "-" onde não houve leitura
    assert ws["C6"].value == datetime(2026, 11, 10) and ws["C6"].number_format == "dd/mm/yy"
    assert ws["B6"].font.b and ws["B6"].border.left.style == "thin" and ws["D6"].alignment.horizontal == "center"
    assert (ws.column_dimensions["B"].width, ws.column_dimensions["C"].width, ws.column_dimensions["D"].width) == (17.57, 10.71, 17.43)
    assert ws["B10"].value == "BOMBAS - NOVEMBRO"  # o segundo bloco (outro dia) na mesma aba, com uma linha em branco antes
    assert ws["B9"].value is None


def test_ida_e_volta_nao_duplica_nem_perde(cliente, logado):
    logado()
    original = imp.ler_bombas(planilha(MODELO), HOJE)
    gravar(cliente, planilha(MODELO))
    cliente.post("/fcoj-micro/tanquinhos", json={"coletado_em": "2026-10-05", "bombas": [{"bomba": 3, "swab": True}], "previa": False})
    arquivo = exportar(cliente).content
    # 1) reimportar no mesmo banco: nada novo, nada duplicado (a do app já existe, as importadas já foram importadas)
    p = previa(cliente, arquivo).json()
    assert (p["novas"], p["com_erro"]) == (0, 0) and p["ja_importadas"] == 4 and p["ja_no_app"] == 1
    # 2) o que o arquivo guarda é igual ao que entrou (sem perder valor, sinal, Swab nem data)
    volta = imp.ler_bombas(arquivo, HOJE)
    assert _valores(volta)[1:] == _valores(original)
    assert len(volta.validas) == 5  # as 4 importadas + a do app (só Swab, sem resultado)


def test_ida_e_volta_em_banco_vazio_recupera_tudo(cliente, logado):
    logado()
    gravar(cliente, planilha(MODELO))
    arquivo = exportar(cliente).content
    lote = cliente.get(BASE).json()[0]["id"]
    assert cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote}).status_code == 201
    assert tela(cliente)["coletas"] == []
    assert gravar(cliente, arquivo).json()["importadas"] == 4  # o exportado entra inteiro...
    assert gravar(cliente, arquivo).json()["importadas"] == 0  # ...e não duplica na segunda vez
    assert exportar(cliente).content and _valores(imp.ler_bombas(exportar(cliente).content, HOJE)) == _valores(imp.ler_bombas(planilha(MODELO), HOJE))


def test_exportar_respeita_o_periodo_e_varios_anos(cliente, logado):
    from openpyxl import load_workbook

    logado()
    gravar(cliente, planilha({"A": [[("BOMBA 0", datetime(2025, 12, 3), 1, 1, 1)], [("BOMBA 1", datetime(2026, 11, 10), 2, 2, 2)], [("BOMBA 2", datetime(2026, 11, 20), 3, 3, 3)]]}))
    todos = load_workbook(io.BytesIO(exportar(cliente).content))
    assert todos.sheetnames == ["NOVEMBRO 2026", "DEZEMBRO 2025"]  # a mais nova primeiro; com mais de um ano a aba leva o ano
    so = load_workbook(io.BytesIO(exportar(cliente, de="2026-11-15", ate="2026-11-30").content))
    assert so.sheetnames == ["NOVEMBRO"] and so.worksheets[0]["B6"].value == "BOMBA 2"
    assert exportar(cliente, de="2026-12-01", ate="2026-11-01").status_code == 422
    vazio = load_workbook(io.BytesIO(exportar(cliente, de="2020-01-01", ate="2020-01-02").content))
    assert vazio.sheetnames == ["BOMBAS"]


def test_exportar_quem_pode(cliente, logado):
    assert exportar(cliente).status_code == 401
    logado("Coletor", "coletor.exporta")
    assert exportar(cliente).status_code == 403
