"""Relatório diário de leituras em Excel (29/11): agrupamentos, "ok" x "= TAB+", "-" no dia vazio, várias abas e o layout do molde.

O molde da empresa não vai para o Git: aqui o molde é fictício, criado no próprio teste.
"""

import io
from datetime import date

import pytest
from openpyxl import Workbook, load_workbook

from labflow_api import relatorio_diario as rd

SENHA = "Senha-de-teste-1"


def _r(bloco, linha, load, numero=None, lotes=None, onde="", alarme=False, resultado=None, lido=True, tanque=None):
    return {"bloco": bloco, "linha": linha, "onde": onde, "load": load, "numero": numero, "lotes": lotes, "composta_id": None, "tanque": tanque,
            "data_coleta": None, "lido": lido, "resultado": resultado, "alarme": alarme}


def _n(bloco, amostra, linha, tanque, navio="", nao_ok=False, contagem=None, lido=True):
    return {"bloco": bloco, "amostra": amostra, "linha": linha, "ordem": 1, "navio": navio, "tanque": tanque, "lido": lido, "nao_ok": nao_ok,
            "contagem": contagem, "repeticao": False}


def _aba(conc, nfc, fin=None, molde=None):
    livro = load_workbook(io.BytesIO(rd.montar_livro([(date(2026, 10, 1), conc, nfc, fin or {})], molde)))
    return livro["01.10.26"]


def test_faixas_de_lotes_como_na_planilha():
    assert rd.faixas(list(range(16, 23))) == "16-22"
    assert rd.faixas([13, 14, 16, 17, 18, 19, 20]) == "13,14,16-20"
    assert rd.faixas([9, 13]) == "9,13"
    assert rd.faixas([1, 2, 3, 4, 5], "A") == "A1-A5"
    assert rd.faixas([]) == ""


def test_recebimento_agrupa_por_load_e_ok_quando_tudo_dentro_do_limite():
    conc = [_r("Recebimento", "C.T 48h", "90001", n) for n in range(16, 23)] + [
        _r("Recebimento", "C.T 48h", "90002", n) for n in (13, 14, 16, 17, 18, 19, 20)
    ]
    a = _aba(conc, [])
    assert a["D4"].value == "90001 (16-22); 90002 (13,14,16-20)"
    assert a["E4"].value == "ok"
    assert (a["D5"].value, a["E5"].value) == ("-", "-")  # sem nada naquele dia


def test_so_conta_o_que_teve_a_leitura_lancada():
    a = _aba([_r("Recebimento", "B.L 72h", "90001", 1, lido=False)], [])
    assert (a["D5"].value, a["E5"].value) == ("-", "-")


def test_item_fora_do_limite_vem_com_o_resultado():
    conc = [_r("Recebimento", "B.L 72h", "90003", n, alarme=(n == 6), resultado=("250" if n == 6 else "<10")) for n in (4, 5, 6)]
    a = _aba(conc, [])
    assert a["D5"].value == "90003 (4-6)" and a["E5"].value == "90003 (6) = 250"


def test_tab_positivo_e_coliformes_com_composta_por_parentese():
    conc = [
        _r("Recebimento", "TAB", "90003", lotes=[9, 13], alarme=True),
        _r("Recebimento", "TAB", "90003", lotes=[14, 15, 16, 17, 18], alarme=True),
        _r("Recebimento", "Coliformes", "90006", lotes=[1, 2, 3], alarme=True),
    ]
    a = _aba(conc, [])
    assert a["D7"].value == "90003 (9,13)(14-18)" and a["E7"].value == "90003 (9,13)(14-18) = TAB+"
    assert a["E8"].value == "90006 (1-3) = Coliformes totais +"
    ok = _aba([_r("Recebimento", "TAB", "90007", lotes=[1, 2])], [])
    assert ok["E7"].value == "ok"


def test_embarque_com_navio_e_amostras():
    conc = [_r("Embarque", "C.T 48h", "90004", n, onde="Navio Teste 001 linha 1 fase 1") for n in range(1, 6)] + [
        _r("Embarque", "C.T 48h", "90005", n, onde="Navio Teste 001 linha 2 fase 1") for n in range(1, 6)
    ]
    a = _aba(conc, [])
    assert a["D12"].value == "Navio Teste 001 - 90004 (A1-A5); 90005 (A1-A5)"
    assert a["E12"].value == "ok"


def test_nfc_tank_farm_navio_e_drops():
    nfc = [
        _n("Tank farm", "Normal", "C.T 48h", "12"),
        _n("Tank farm", "Normal", "C.T 48h", "13", nao_ok=True, contagem="250, <1, <1"),
        _n("Navio", "Normal", "B.L 72h", "1A", navio="Navio Teste 002"),
        _n("Navio", "Normal", "B.L 72h", "1F", navio="Navio Teste 002"),
        _n("Tank farm", "Drops", "Drop 5", "20"),
    ]
    fin = {"desvios": [{"bloco": "Tank farm", "linha": "Drop 5", "tanque": "20", "navio": None, "drop_hoje": True}]}
    a = _aba([], nfc, fin)
    assert a["D21"].value == "12, 13" and a["E21"].value == "13 = 250, <1, <1"
    assert a["D44"].value == "Navio Teste 002 (1A,1F)" and a["E44"].value == "ok"
    assert a["D35"].value == "20" and a["E35"].value == "20 = acima do limite"  # drop não ok pelo desvio aberto
    assert (a["D28"].value, a["E28"].value) == ("-", "-")


def _molde_ficticio(tmp_path):
    livro = Workbook()
    aba = livro.active
    aba.title = "modelo"
    for intervalo in rd.MESCLAS:
        aba.merge_cells(intervalo)
    for coluna, largura in rd.LARGURAS.items():
        aba.column_dimensions[coluna].width = largura + 1  # largura própria do molde (a cópia tem de mantê-la)
    aba["C4"] = "C.T 48h (molde)"
    caminho = tmp_path / "relatorio-diario.xlsx"
    livro.save(caminho)
    return caminho


def test_varias_abas_a_mais_nova_primeiro_e_layout_igual_ao_molde(tmp_path):
    molde = _molde_ficticio(tmp_path)
    dias = [(date(2026, 10, d), [], [], {}) for d in (3, 2, 1)]
    livro = load_workbook(io.BytesIO(rd.montar_livro(dias, molde)))
    assert livro.sheetnames == ["03.10.26", "02.10.26", "01.10.26"]  # sem a aba "modelo"
    esperado = sorted(str(r) for r in load_workbook(molde)["modelo"].merged_cells.ranges)
    for aba in livro.worksheets:
        assert sorted(str(r) for r in aba.merged_cells.ranges) == esperado
        assert {k: round(v.width, 2) for k, v in aba.column_dimensions.items() if k in rd.LARGURAS} == {k: round(v + 1, 2) for k, v in rd.LARGURAS.items()}
        assert aba["C4"].value == "C.T 48h (molde)"
        assert aba["D4"].value == "-" and aba["E4"].value == "-"


def test_sem_molde_o_layout_por_codigo_tem_as_mesmas_mesclas_e_larguras():
    aba = load_workbook(io.BytesIO(rd.montar_livro([(date(2026, 10, 1), [], [], {})], None)))["01.10.26"]
    assert sorted(str(r) for r in aba.merged_cells.ranges) == sorted(rd.MESCLAS)
    assert {k: v.width for k, v in aba.column_dimensions.items() if k in rd.LARGURAS} == rd.LARGURAS
    assert aba["C4"].value == "C.T 48h" and aba["C38"].value == "TAB" and aba["C59"].value == "Drop 15"


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="ana.relatorio", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "ana.relatorio", "senha": SENHA}).status_code == 200


def test_rotas_dia_e_periodo_e_nome_do_arquivo(cliente, logado, monkeypatch, tmp_path):
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))  # sem molde na pasta: layout por código
    r = cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-05"})
    assert r.status_code == 200 and "2026.xlsx" in r.headers["content-disposition"]
    assert load_workbook(io.BytesIO(r.content)).sheetnames == ["05.10.26"]
    p = cliente.get("/relatorio-diario/excel", params={"de": "2026-10-01", "ate": "2026-10-03"})
    assert load_workbook(io.BytesIO(p.content)).sheetnames == ["03.10.26", "02.10.26", "01.10.26"]
    assert cliente.get("/relatorio-diario/excel", params={"de": "2026-10-03", "ate": "2026-10-01"}).status_code == 422
    assert cliente.get("/relatorio-diario/excel", params={"de": "2026-10-03"}).status_code == 422
    assert cliente.get("/relatorio-diario/excel", params={"de": "2024-01-01", "ate": "2026-10-01"}).status_code == 422


def test_nome_do_arquivo_com_e_sem_marca(monkeypatch):
    from labflow_api import rotas_relatorio_diario as rr

    monkeypatch.setattr(rr, "prefixo_exportacao", lambda: "Empresa X")
    assert rr.nome_do_arquivo(2026) == "Relatório diário - Empresa X 2026.xlsx"
    monkeypatch.setattr(rr, "prefixo_exportacao", lambda: None)
    assert rr.nome_do_arquivo(2026) == "Relatório diário 2026.xlsx"


def test_exige_login(cliente):
    assert cliente.get("/relatorio-diario/excel").status_code == 401


def test_rota_com_o_molde_na_pasta_dos_modelos_sai_no_molde_da_empresa(cliente, logado, monkeypatch, tmp_path):
    r"""Instalação nova: dados\modelos\relatorio-diario.xlsx presente na primeira abertura (o banco novo não muda nada)."""
    _molde_ficticio(tmp_path)
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))
    r = cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-05"})
    assert r.status_code == 200
    aba = load_workbook(io.BytesIO(r.content))["05.10.26"]
    assert aba["C4"].value == "C.T 48h (molde)"  # só o molde da empresa tem este texto; o layout por código escreve "C.T 48h"
    assert {k: round(v.width, 2) for k, v in aba.column_dimensions.items() if k in rd.LARGURAS} == {k: round(v + 1, 2) for k, v in rd.LARGURAS.items()}
