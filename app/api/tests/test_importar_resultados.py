"""Importar resultados antigos de TAB e Coliformes por planilha (migration 116). Planilhas e nomes FICTÍCIOS, gerados aqui."""

import io
import zipfile
from datetime import date, timedelta

import pytest
from openpyxl import Workbook, load_workbook

from labflow_api import importar_resultados as imp

SENHA = "Senha-de-teste-1"
BASE = "/paginas/importar-resultados"
ANO = date.today().year - 1


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.importar"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture(autouse=True)
def fabricas_ficticias(conexao):
    for nome in ("FÁBRICA A", "FÁBRICA B", "FÁBRICA C"):
        conexao.execute("INSERT INTO fabricas (nome) VALUES (%s) ON CONFLICT DO NOTHING", (nome,))


def linha(coleta=date(ANO, 3, 12), resultado_em=None, origem="Recebimento", ref="90001", navio=None, fabrica="Fábrica A",
          tipo="Composta", lote=None, resultado="Negativo", valor=None, quem="Analista Exemplo", obs=None):
    return [coleta, resultado_em, origem, ref, navio, fabrica, tipo, lote, resultado, valor, quem, obs]


def planilha(linhas, teste="TAB", cabecalho=None, aba=None) -> bytes:
    livro = Workbook()
    ws = livro.active
    ws.title = aba or f"Resultados {teste}"
    ws.append(cabecalho or imp.CABECALHOS)
    for l in linhas:
        ws.append(l)
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


def previa(cliente, conteudo, teste="tab"):
    return cliente.post(f"{BASE}/{teste}/previa", content=conteudo)


def gravar(cliente, conteudo, teste="tab"):
    return cliente.post(f"{BASE}/{teste}/gravar", params={"arquivo": "antigos.xlsx"}, content=conteudo)


def test_modelo_tem_cabecalho_como_preencher_e_listas(cliente, logado):
    logado()
    r = cliente.get(f"{BASE}/tab/modelo")
    assert r.status_code == 200
    assert r.headers["content-type"].startswith("application/vnd.openxmlformats")
    livro = load_workbook(io.BytesIO(r.content))
    assert livro.sheetnames == ["Resultados TAB", "Como preencher", "Listas"]
    assert [c.value for c in livro["Resultados TAB"][1]] == imp.CABECALHOS
    assert livro["Listas"].sheet_state == "hidden"
    formulas = {v.formula1 for v in livro["Resultados TAB"].data_validations.dataValidation}
    assert "=Listas!$A$2:$A$4" in formulas  # Origem
    assert any(v.type == "date" for v in livro["Resultados TAB"].data_validations.dataValidation)
    assert "FÁBRICA A" in [c.value for c in livro["Listas"]["D"]]
    assert load_workbook(io.BytesIO(cliente.get(f"{BASE}/coliformes/modelo").content)).sheetnames[0] == "Resultados Coliformes"


def test_caso_ok_previa_nao_grava_e_gravar_entra_tudo(cliente, logado, conexao):
    logado()
    arq = planilha([
        linha(),
        linha(ref="90002", fabrica="fábrica b", tipo="Lote", lote=2, resultado="positivo", valor="12 UFC/mL", obs="Repetido"),
        linha(origem="Embarque", ref="90003", navio="NAVIO TESTE 1 L1 F1", fabrica="FÁBRICA C"),
        linha(origem="Tank farm", ref="7", fabrica=None, resultado="Positivo", coleta="05/04/%d" % ANO, resultado_em="07/04/%d" % ANO),
    ])
    p = previa(cliente, arq)
    assert p.status_code == 200, p.text
    p = p.json()
    assert (p["lidas"], p["novas"], p["ja_existem"], p["com_erro"], p["positivas_novas"]) == (4, 4, 0, 0, 2)
    assert conexao.execute("SELECT count(*) FROM app.resultados_importados").fetchone()[0] == 0  # a prévia não grava

    g = gravar(cliente, arq)
    assert g.status_code == 201, g.text
    assert g.json()["importadas"] == 4
    lote = conexao.execute("SELECT arquivo, linhas, importado_por FROM app.importacoes_resultados").fetchone()
    assert lote[:2] == ("antigos.xlsx", 4)
    linhas = conexao.execute(
        "SELECT origem, load_ou_tanque, alvo, fabrica, resultado, fonte, valor, observacao, importado_por, status, situacao, navio_fase, tanque "
        "FROM bi.testes WHERE fonte = 'Importado' ORDER BY teste_id DESC"
    ).fetchall()
    assert len(linhas) == 4
    por_ref = {l[1]: l for l in linhas}
    assert por_ref["90002"][2:9] == ("Lote 2", "FÁBRICA B", "Positivo", "Importado", "12 UFC/mL", "Repetido", por_ref["90002"][8])
    assert por_ref["90002"][8]  # quem importou
    assert por_ref["Tanque 7"][0] == "Tank farm" and por_ref["Tanque 7"][12] == "7"
    assert por_ref["90003"][11] == "NAVIO TESTE 1 L1 F1"
    assert {l[9] for l in linhas} == {"Concluído"}
    # a lista de Resultados (a tela) e o Excel mostram os importados
    lista = cliente.get("/paginas/testes", params={"teste": "TAB", "por_pagina": 200}).json()
    assert sum(1 for l in lista["linhas"] if l["fonte"] == "Importado") == 4
    assert cliente.get("/paginas/testes/excel", params={"teste": "TAB"}).status_code == 200
    # Coliformes não vê os de TAB
    coli = cliente.get("/paginas/testes", params={"teste": "Coliformes", "por_pagina": 200}).json()
    assert not any(l["fonte"] == "Importado" for l in coli["linhas"])
    # a lista de importações da tela
    assert cliente.get(f"{BASE}/tab").json()[0]["linhas"] == 4


def test_duplicado_nao_duplica(cliente, logado, conexao):
    logado()
    arq = planilha([linha(), linha(ref="90002"), linha(ref="90002")])  # a 3ª repete a 2ª dentro do arquivo
    p = previa(cliente, arq).json()
    assert (p["novas"], p["repetidas_no_arquivo"], p["ja_existem"]) == (2, 1, 1)
    assert gravar(cliente, arq).json()["importadas"] == 2
    # o mesmo arquivo de novo: tudo já existe e nenhum lote novo
    p2 = previa(cliente, arq).json()
    assert (p2["novas"], p2["ja_importadas"], p2["repetidas_no_arquivo"]) == (0, 2, 1)
    g = gravar(cliente, arq).json()
    assert (g["importacao_id"], g["importadas"]) == (None, 0)
    assert conexao.execute("SELECT count(*) FROM app.resultados_importados").fetchone()[0] == 2
    assert conexao.execute("SELECT count(*) FROM app.importacoes_resultados").fetchone()[0] == 1
    # TAB e Coliformes têm chaves separadas: o mesmo load entra nos dois
    assert gravar(cliente, planilha([linha()], teste="Coliformes"), teste="coliformes").json()["importadas"] == 1


def test_ja_existe_no_app(cliente, logado, conexao):
    """Um teste do app (não importado) no mesmo load e dia: a linha é ignorada, para não contar duas vezes."""
    logado()
    uid = conexao.execute("SELECT id FROM usuarios ORDER BY id DESC LIMIT 1").fetchone()[0]
    item = conexao.execute("INSERT INTO itens (codigo) VALUES ('99950') RETURNING id").fetchone()[0]
    fab = conexao.execute("SELECT id FROM fabricas WHERE nome = 'FÁBRICA A'").fetchone()[0]
    load = conexao.execute("INSERT INTO loads (numero, item_id, fabrica_id) VALUES ('90077', %s, %s) RETURNING id", (item, fab)).fetchone()[0]
    comp = conexao.execute("INSERT INTO compostas (load_id) VALUES (%s) RETURNING id", (load,)).fetchone()[0]
    dia = date(ANO, 6, 1)
    lote = conexao.execute("INSERT INTO recebimento_lotes (load_id, lote, data_recebimento) VALUES (%s, 1, %s) RETURNING id", (load, dia)).fetchone()[0]
    conexao.execute("INSERT INTO composta_lotes (composta_id, recebimento_lote_id) VALUES (%s, %s)", (comp, lote))
    conexao.execute(
        "INSERT INTO testes (tipo, composta_id, status, resultado, data_feito, feito_por) VALUES ('TAB', %s, 'Concluída', 'Negativo', %s, %s)",
        (comp, dia, uid),
    )
    p = previa(cliente, planilha([linha(coleta=dia, ref="90077"), linha(coleta=dia, ref="90078")])).json()
    assert (p["novas"], p["ja_no_app"]) == (1, 1)


def test_linhas_com_erro_mostram_numero_e_motivo(cliente, logado):
    logado()
    futuro = date.today() + timedelta(days=3)
    arq = planilha([
        linha(),                                          # 2 ok
        linha(coleta=None),                               # 3 sem data
        linha(origem="Mar"),                              # 4 origem
        linha(tipo="Lote", lote=None, ref="90005"),       # 5 lote sem número
        linha(resultado="Talvez", ref="90006"),           # 6 resultado
        linha(fabrica="Fábrica Z", ref="90007"),          # 7 fábrica fora do cadastro
        linha(origem="Embarque", navio=None, ref="90008"),  # 8 embarque sem navio
        linha(coleta=futuro, ref="90009"),                # 9 futuro
        linha(coleta=date(ANO, 5, 1), resultado_em=date(ANO, 4, 1), ref="90010"),  # 10 resultado antes da coleta
        linha(coleta="31/02/2024", ref="90011"),          # 11 data impossível
        linha(obs="=1+1", ref="90012"),                   # 12 começa com =
        linha(ref="90013", resultado="Positivo"),         # 13 ok
        linha(ref="90013", resultado="Negativo"),         # 14 mesma coleta, resultado diferente
    ])
    p = previa(cliente, arq).json()
    assert (p["lidas"], p["novas"], p["com_erro"]) == (13, 2, 11)
    erros = {e["linha"]: e["motivo"] for e in p["erros"]}
    assert sorted(erros) == [3, 4, 5, 6, 7, 8, 9, 10, 11, 12, 14]
    assert "data da coleta" in erros[3].lower() and "origem" in erros[4].lower() and "lote" in erros[5].lower()
    assert "fábrica" in erros[7].lower() and "navio" in erros[8].lower() and "futuro" in erros[9].lower()
    assert "fórmula" in erros[12] and "linha 13" in erros[14]
    # confirmar entra só as válidas (as com erro ficam de fora, e dá para importar de novo depois de corrigir)
    assert gravar(cliente, arq).json()["importadas"] == 2


def test_formula_na_celula_e_recusada(cliente, logado):
    logado()
    livro = Workbook()
    ws = livro.active
    ws.title = "Resultados TAB"
    ws.append(imp.CABECALHOS)
    ws.append(linha())
    ws["D3"] = "=1+1"
    ws["A3"], ws["C3"], ws["G3"], ws["I3"] = date(ANO, 2, 2), "Recebimento", "Composta", "Negativo"
    saida = io.BytesIO()
    livro.save(saida)
    p = previa(cliente, saida.getvalue()).json()
    assert p["novas"] == 1 and p["com_erro"] == 1 and "fórmula" in p["erros"][0]["motivo"]


def test_arquivo_grande_demais(cliente, logado, monkeypatch):
    logado()
    arq = planilha([linha()])
    r = previa(cliente, arq + b"\0" * (imp.LIMITE_BYTES + 1))
    assert r.status_code == 422 and "MB" in r.json()["detail"]
    assert gravar(cliente, arq + b"\0" * (imp.LIMITE_BYTES + 1)).status_code == 422
    monkeypatch.setattr(imp, "LIMITE_LINHAS", 3)
    r = previa(cliente, planilha([linha(ref=str(90100 + i)) for i in range(4)]))
    assert r.status_code == 422 and "mais de" in r.json()["detail"]
    assert previa(cliente, planilha([linha(ref=str(90100 + i)) for i in range(3)])).status_code == 200


def test_nao_xlsx(cliente, logado):
    logado()
    assert previa(cliente, b"data,origem\n2024-01-01,Recebimento\n").status_code == 422  # csv
    assert previa(cliente, b"").status_code == 422
    assert previa(cliente, b"\xd0\xcf\x11\xe0" + b"\0" * 200).status_code == 422  # .xls antigo
    falso = io.BytesIO()
    with zipfile.ZipFile(falso, "w") as z:
        z.writestr("qualquer.txt", "oi")
    r = previa(cliente, falso.getvalue())
    assert r.status_code == 422 and "xlsx" in r.json()["detail"]
    macro = io.BytesIO(planilha([linha()]))
    with zipfile.ZipFile(macro, "a") as z:
        z.writestr("xl/vbaProject.bin", b"x")
    r = previa(cliente, macro.getvalue())
    assert r.status_code == 422 and "macro" in r.json()["detail"].lower()
    # aba ou colunas erradas
    assert previa(cliente, planilha([linha()], aba="Outra")).status_code == 422
    r = previa(cliente, planilha([linha()], cabecalho=imp.CABECALHOS[:-1]))
    assert r.status_code == 422 and "Observação" in r.json()["detail"]
    r = previa(cliente, planilha([linha()], teste="Coliformes"))  # modelo do Coliformes na tela do TAB
    assert r.status_code == 422 and "Coliformes" in r.json()["detail"]


def test_permissao_igual_a_registrar_resultado(cliente, logado):
    arq = planilha([linha()])
    assert previa(cliente, arq).status_code == 401  # sem login
    logado("Consultor")
    assert cliente.get(f"{BASE}/tab/modelo").status_code == 403
    assert previa(cliente, arq).status_code == 403
    assert gravar(cliente, arq).status_code == 403
    logado("Admin", "admin.importar")
    assert previa(cliente, arq).status_code == 200


def test_desfazer_pela_lixeira_e_restaurar(cliente, logado, conexao):
    logado()
    gravar(cliente, planilha([linha(), linha(ref="90002", resultado="Positivo")]))
    lote = cliente.get(f"{BASE}/tab").json()[0]["id"]
    prev = cliente.get("/lixeira/previa", params={"tipo": "importacoes_resultados", "id": lote}).json()
    assert prev["junto"] == [{"o_que": "resultados importados", "quantidade": 2}] or prev["junto"][0]["quantidade"] == 2
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_resultados", "id": lote})
    assert r.status_code == 201, r.text
    assert r.json()["itens"] == 3 and "Importação de TAB" in r.json()["rotulo"]
    assert conexao.execute("SELECT count(*) FROM bi.testes WHERE fonte = 'Importado'").fetchone()[0] == 0
    assert cliente.get(f"{BASE}/tab").json() == []
    assert not [p for p in cliente.get("/paginas/tab/positivos", params={"ano": ANO}).json() if p["referencia"] in ("90001", "90002")]
    # o mesmo arquivo pode entrar de novo (as chaves saíram junto)...
    # ...mas aqui restauramos o lote, igual ao que era
    r = cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar")
    assert r.status_code == 200, r.text
    assert conexao.execute("SELECT count(*) FROM bi.testes WHERE fonte = 'Importado'").fetchone()[0] == 2
    assert cliente.get(f"{BASE}/tab").json()[0]["linhas"] == 2


def test_grafico_conta_os_importados(cliente, logado):
    logado()
    gravar(cliente, planilha([
        linha(coleta=date(ANO, 1, 10), ref="90001", resultado="Positivo", fabrica="Fábrica A"),
        linha(coleta=date(ANO, 1, 11), ref="90002", resultado="Positivo", fabrica="Fábrica B", tipo="Lote", lote=1),
        linha(coleta=date(ANO, 2, 5), ref="90003", resultado="Negativo", fabrica="Fábrica A"),
        linha(coleta=date(ANO, 7, 9), origem="Embarque", ref="90004", navio="NAVIO TESTE 1 L1 F1", resultado="Positivo", fabrica="Fábrica A"),
    ]))
    r = cliente.get("/paginas/tab/positivos", params={"ano": ANO})
    assert r.status_code == 200
    lista = [p for p in r.json() if p["referencia"] in ("90001", "90002", "90003", "NAVIO TESTE 1 L1 F1")]
    assert len(lista) == 3  # o negativo não conta
    assert {(p["data"][:7], p["fabrica"]) for p in lista} == {(f"{ANO}-01", "FÁBRICA A"), (f"{ANO}-01", "FÁBRICA B"), (f"{ANO}-07", "FÁBRICA A")}
    assert [p["referencia"] for p in lista if p["origem"] == "Embarque"] == ["NAVIO TESTE 1 L1 F1"]
    so_a = cliente.get("/paginas/testes/positivos", params={"ano": ANO, "teste": "TAB", "fabrica": "fábrica b"}).json()
    assert [p["referencia"] for p in so_a if p["referencia"].startswith("9000")] == ["90002"]
    coli = cliente.get("/paginas/testes/positivos", params={"ano": ANO, "teste": "Coliformes"}).json()
    assert not [p for p in coli if p["referencia"].startswith("9000")]
