"""Pendências para o próximo turno (migration 143): passar, herdar entre turnos, resolver, rastro, relatório e Excel.

22/10/2026 é quinta-feira. A hora "agora" é fixada com monkeypatch em rotas_turno._agora. Só dados fictícios.
"""

import io
from datetime import datetime

import psycopg
import pytest
from openpyxl import load_workbook

from labflow_api import pendencias_turno, rotas_turno
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


def em(dia: int, hora: int, minuto: int = 0) -> datetime:
    return datetime(2026, 10, dia, hora, minuto, tzinfo=FUSO)


@pytest.fixture
def agora(monkeypatch):
    def _fixar(quando: datetime):
        monkeypatch.setattr(rotas_turno, "_agora", lambda con: quando)

    return _fixar


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Operador", usuario=None):
        usuario = usuario or f"{cargo.lower()}.teste"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def _passar(cliente, *itens):
    return cliente.post("/turno/pendencias", json={"itens": list(itens)})


LIVRE = {"tipo": "livre", "texto": "Conferir a balança da bancada 2"}


def test_a_caixa_traz_as_listas_fixas_do_servidor(cliente, logado, agora):
    agora(em(22, 9))
    logado()
    corpo = cliente.get("/turno/pendencias").json()
    assert corpo["meios"] == ["OSA", "PDA", "Wort", "PCA", "YEGCA", "Caldo BAT", "Meio BAT", "CR ES", "UPEB"]
    assert corpo["itens_esterilizar"] == ["Frascos", "Conexões", "Frascos de coleta", "Ponteiras", "Descarte"]
    assert corpo["pode_passar"] and corpo["passadas"] == [] and corpo["turno"] == "Manhã"


def test_passar_varias_de_uma_vez_grava_texto_final_e_quem(cliente, logado, agora, conexao):
    agora(em(22, 9))
    uid = logado()
    r = _passar(
        cliente,
        LIVRE,
        {"tipo": "preparar", "meio": "OSA", "plaquear": True},
        {"tipo": "preparar", "meio": "Caldo BAT", "plaquear": False},
        {"tipo": "esterilizar", "item": "Frascos de coleta"},
    )
    assert r.status_code == 201
    textos = [p["texto"] for p in r.json()["passadas"]]
    assert textos == [
        "Conferir a balança da bancada 2", "Preparar OSA e plaquear", "Preparar Caldo BAT", "Esterilizar Frascos de coleta",
    ]
    linhas = conexao.execute("SELECT tipo, criada_por, criada_dia, resolvida_em FROM app.pendencias_turno ORDER BY id").fetchall()
    assert [(t, p) for t, p, _, _ in linhas] == [("livre", uid), ("preparar", uid), ("preparar", uid), ("esterilizar", uid)]
    assert all(rez is None for *_, rez in linhas)
    # no próprio turno elas ainda não são herdadas
    assert cliente.get("/turno/atividades").json()["pendencias"] == []


def test_herda_no_turno_seguinte_com_o_turno_de_origem(cliente, logado, agora):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    _passar(cliente, LIVRE, {"tipo": "preparar", "meio": "PDA", "plaquear": False})
    agora(em(22, 17))
    logado(usuario="bia.recebe")
    tarde = cliente.get("/turno/atividades").json()
    assert tarde["turno"] == "Tarde"
    assert [(p["texto"], p["turno"], p["dia"], p["quem"]) for p in tarde["pendencias"]] == [
        ("Conferir a balança da bancada 2", "Manhã", "2026-10-22", "ana.passa (teste)"),
        ("Preparar PDA", "Manhã", "2026-10-22", "ana.passa (teste)"),
    ]
    # não vira "não feito": fica fora das atividades fixas e dos recados
    assert all(a["estado"] is None for a in tarde["atividades"])
    assert tarde["total"] == len(tarde["atividades"]) - sum(a["opcional"] for a in tarde["atividades"])


def test_continua_herdada_depois_de_dois_turnos_sem_ninguem_marcar(cliente, logado, agora):
    agora(em(22, 9))
    logado()
    _passar(cliente, {"tipo": "esterilizar", "item": "Ponteiras"})
    for hora in (17, 23):  # Tarde e depois a Madrugada: ninguém marca nada
        agora(em(22, hora, 30))
        corpo = cliente.get("/turno/atividades").json()
        assert [p["texto"] for p in corpo["pendencias"]] == ["Esterilizar Ponteiras"], corpo["turno"]
    agora(em(23, 9))  # e no dia seguinte, na Manhã
    corpo = cliente.get("/turno/atividades").json()
    assert corpo["turno"] == "Manhã" and [p["turno"] for p in corpo["pendencias"]] == ["Manhã"]
    assert corpo["pendencias"][0]["dia"] == "2026-10-22"


def test_resolver_grava_quem_e_quando_e_some_da_lista(cliente, logado, agora, conexao):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    _passar(cliente, LIVRE, {"tipo": "preparar", "meio": "Wort", "plaquear": True})
    agora(em(22, 17))
    resolvedor = logado(usuario="bia.resolve")
    herdadas = cliente.get("/turno/atividades").json()["pendencias"]
    r = cliente.put(f"/turno/pendencias/{herdadas[1]['id']}/resolver")
    assert r.status_code == 200
    assert [p["texto"] for p in r.json()["pendencias"]] == ["Conferir a balança da bancada 2"]
    turno_id, dia, por, quando = conexao.execute(
        "SELECT resolvida_turno_id, resolvida_dia, resolvida_por, resolvida_em FROM app.pendencias_turno WHERE id = %s", (herdadas[1]["id"],)
    ).fetchone()
    assert (por, str(dia)) == (resolvedor, "2026-10-22") and quando is not None and turno_id == 2
    # resolvida não volta nos turnos seguintes; a outra continua
    agora(em(23, 9))
    assert [p["texto"] for p in cliente.get("/turno/atividades").json()["pendencias"]] == ["Conferir a balança da bancada 2"]
    # resolver de novo (ou uma que não é herdada daqui) dá 404
    assert cliente.put(f"/turno/pendencias/{herdadas[1]['id']}/resolver").status_code == 404
    assert cliente.put("/turno/pendencias/999999/resolver").status_code == 404


def test_nao_resolve_a_do_proprio_turno(cliente, logado, agora):
    agora(em(22, 9))
    logado()
    nova = _passar(cliente, LIVRE).json()["passadas"][0]
    assert cliente.put(f"/turno/pendencias/{nova['id']}/resolver").status_code == 404


def test_ja_resolvi_resolve_no_proprio_turno_e_nao_chega_ao_proximo(cliente, logado, agora, conexao):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    passadas = _passar(cliente, LIVRE, {"tipo": "esterilizar", "item": "Conexões"}).json()["passadas"]
    pid = passadas[0]["id"]
    agora(em(22, 10))
    logado(usuario="bia.resolve")  # outra pessoa do mesmo turno também pode marcar; fica registrado quem
    r = cliente.put(f"/turno/pendencias/{pid}/retirar")
    assert r.status_code == 200, r.text
    assert [(p["texto"], p["resolvida"]) for p in r.json()["passadas"]] == [
        ("Conferir a balança da bancada 2", True), ("Esterilizar Conexões", False)
    ]
    por, turno_id, dia = conexao.execute("SELECT resolvida_por, resolvida_turno_id, resolvida_dia FROM app.pendencias_turno WHERE id = %s", (pid,)).fetchone()
    assert por is not None and turno_id == 1 and str(dia) == "2026-10-22"
    assert conexao.execute("SELECT count(*) FROM app.pendencias_turno").fetchone()[0] == 2  # nada foi apagado
    # de novo: 404; uma que não existe: 404
    assert cliente.put(f"/turno/pendencias/{pid}/retirar").status_code == 404
    assert cliente.put("/turno/pendencias/999999/retirar").status_code == 404
    # no turno seguinte só a não resolvida chega
    agora(em(22, 17))
    assert [p["texto"] for p in cliente.get("/turno/atividades").json()["pendencias"]] == ["Esterilizar Conexões"]


def test_ja_resolvi_nao_vale_para_pendencia_de_outro_turno_nem_sem_login(cliente, logado, agora):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    pid = _passar(cliente, LIVRE).json()["passadas"][0]["id"]
    agora(em(22, 17))  # outro turno: a pendência é herdada, não passada aqui (para ela existe o /resolver)
    logado(usuario="bia.resolve")
    assert cliente.put(f"/turno/pendencias/{pid}/retirar").status_code == 404
    cliente.cookies.clear()
    assert cliente.put(f"/turno/pendencias/{pid}/retirar").status_code == 401


def test_relatorio_e_excel_mostram_resolvida_no_proprio_turno_e_por_quem(cliente, logado, agora, monkeypatch, tmp_path):
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))
    agora(em(22, 9))
    logado(cargo="Admin", usuario="admin.teste")
    pid = _passar(cliente, LIVRE).json()["passadas"][0]["id"]
    cliente.put(f"/turno/pendencias/{pid}/retirar")
    rel = cliente.get("/turno/relatorio").json()
    (p,) = rel["pendencias_passadas"]
    assert p["resolvida_no_proprio_turno"] is True and p["resolvida_por"] == "admin.teste (teste)" and p["resolvida_as"] is not None
    assert rel["pendencias_resolvidas"] == []  # não repete na lista das herdadas
    aba = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-22"}).content))["22.10.26"]
    assert aba["E63"].value == "Resolvida"
    assert "resolvida por admin.teste (teste)" in aba["F63"].value and "no próprio turno" in aba["F63"].value
    itens = cliente.get("/turno/registros").json()["itens"]
    assert "Pendência resolvida: Conferir a balança da bancada 2" in [i["texto"] for i in itens if i["tipo"] == "pendencia"]


def test_texto_longo_vazio_e_itens_fora_da_lista_sao_recusados(cliente, logado, agora, conexao):
    agora(em(22, 9))
    logado()
    assert _passar(cliente, {"tipo": "livre", "texto": "x" * (pendencias_turno.LIMITE_TEXTO + 1)}).status_code == 422
    assert _passar(cliente, {"tipo": "livre", "texto": "   "}).status_code == 422
    assert _passar(cliente, {"tipo": "preparar", "meio": "Inventado"}).status_code == 422
    assert _passar(cliente, {"tipo": "esterilizar", "item": "Inventado"}).status_code == 422
    assert _passar(cliente, {"tipo": "troca"}).status_code == 422
    assert cliente.post("/turno/pendencias", json={"itens": []}).status_code == 422
    assert cliente.post("/turno/pendencias", json={"itens": [LIVRE] * (pendencias_turno.LIMITE_ITENS + 1)}).status_code == 422
    assert _passar(cliente, {"tipo": "livre", "texto": "x" * pendencias_turno.LIMITE_TEXTO}).status_code == 201  # no limite passa
    assert conexao.execute("SELECT count(*) FROM app.pendencias_turno").fetchone()[0] == 1


def test_sem_login_nao_passa_nem_resolve(cliente):
    assert cliente.get("/turno/pendencias").status_code == 401
    assert _passar(cliente, LIVRE).status_code == 401
    assert cliente.put("/turno/pendencias/1/resolver").status_code == 401


def test_banco_trava_apagar_e_mexer_em_resolvida(cliente, logado, agora, conexao):
    agora(em(22, 9))
    uid = logado()
    pid = _passar(cliente, LIVRE).json()["passadas"][0]["id"]
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # o app não tem DELETE
        with conexao.transaction():
            conexao.execute("SET LOCAL ROLE labflow_app_web")
            conexao.execute("DELETE FROM app.pendencias_turno WHERE id = %s", (pid,))
    with pytest.raises(psycopg.errors.CheckViolation):  # nem o dono do banco: a trava apaga nada
        with conexao.transaction():
            conexao.execute("DELETE FROM app.pendencias_turno WHERE id = %s", (pid,))
    with pytest.raises(psycopg.errors.InsufficientPrivilege):  # o app não reescreve o texto
        with conexao.transaction():
            conexao.execute("SET LOCAL ROLE labflow_app_web")
            conexao.execute("UPDATE app.pendencias_turno SET texto = 'outro' WHERE id = %s", (pid,))
    conexao.execute(
        "UPDATE app.pendencias_turno SET resolvida_turno_id = 2, resolvida_dia = %s, resolvida_por = %s, resolvida_em = now() WHERE id = %s",
        (em(22, 17).date(), uid, pid),
    )
    with pytest.raises(psycopg.errors.CheckViolation):  # resolvida não muda mais
        with conexao.transaction():
            conexao.execute("UPDATE app.pendencias_turno SET resolvida_por = NULL, resolvida_turno_id = NULL, resolvida_dia = NULL, resolvida_em = NULL WHERE id = %s", (pid,))


def test_relatorio_do_turno_mostra_passadas_e_resolvidas_com_quem(cliente, logado, agora):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    _passar(cliente, {"tipo": "preparar", "meio": "UPEB", "plaquear": True})
    manha = cliente.get("/turno/relatorio").json()
    assert [(p["texto"], p["passada_por"]) for p in manha["pendencias_passadas"]] == [("Preparar UPEB e plaquear", "ana.passa (teste)")]
    assert manha["pendencias_resolvidas"] == []

    agora(em(22, 17))
    logado(usuario="bia.resolve")
    pid = cliente.get("/turno/atividades").json()["pendencias"][0]["id"]
    cliente.put(f"/turno/pendencias/{pid}/resolver")
    tarde = cliente.get("/turno/relatorio").json()
    assert tarde["pendencias_passadas"] == []
    (res,) = tarde["pendencias_resolvidas"]
    assert (res["texto"], res["turno_origem"], res["dia_origem"], res["passada_por"], res["resolvida_por"]) == (
        "Preparar UPEB e plaquear", "Manhã", "2026-10-22", "ana.passa (teste)", "bia.resolve (teste)",
    )
    assert res["resolvida_as"] is not None


def test_quem_fez_o_que_lista_a_passagem_e_a_resolucao(cliente, logado, agora):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    _passar(cliente, {"tipo": "esterilizar", "item": "Conexões"})
    itens = cliente.get("/turno/registros").json()["itens"]
    assert [(i["tipo"], i["texto"], i["quem"]) for i in itens if i["tipo"] == "pendencia"] == [
        ("pendencia", "Passou 1 pendência: Esterilizar Conexões", "ana.passa (teste)")
    ]
    agora(em(22, 17))
    logado(usuario="bia.resolve")
    pid = cliente.get("/turno/atividades").json()["pendencias"][0]["id"]
    cliente.put(f"/turno/pendencias/{pid}/resolver")
    itens = cliente.get("/turno/registros").json()["itens"]
    assert [(i["texto"], i["quem"]) for i in itens if i["tipo"] == "pendencia"] == [
        ("Pendência resolvida: Esterilizar Conexões", "bia.resolve (teste)")
    ]


def test_relatorio_do_dia_excel_traz_o_bloco_de_pendencias(cliente, logado, agora, monkeypatch, tmp_path):
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))  # sem molde: layout por código
    agora(em(22, 9))
    logado(cargo="Admin", usuario="admin.teste")
    _passar(cliente, LIVRE)
    agora(em(22, 17))
    pid = cliente.get("/turno/atividades").json()["pendencias"][0]["id"]
    cliente.put(f"/turno/pendencias/{pid}/resolver")
    r = cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-22"})
    assert r.status_code == 200
    aba = load_workbook(io.BytesIO(r.content))["22.10.26"]
    assert aba["C61"].value == "Pendências para o próximo turno"
    assert [aba[f"{c}63"].value for c in "CDE"] == ["Manhã 22/10", "Conferir a balança da bancada 2", "Resolvida"]
    assert "Passada por admin.teste (teste)" in aba["F63"].value and "resolvida por admin.teste (teste)" in aba["F63"].value
    # um dia sem pendência sai igual ao molde, sem o bloco
    outro = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-05"}).content))["05.10.26"]
    assert outro["C61"].value is None


def test_excel_texto_que_comeca_com_igual_sai_como_texto_e_nao_como_formula(cliente, logado, agora, monkeypatch, tmp_path):
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))
    agora(em(22, 9))
    logado(cargo="Admin", usuario="admin.teste")
    perigosos = ["=1+1", '=HYPERLINK("http://exemplo.invalido","clique")', "+2", "-3", "@SOMA(1)"]
    _passar(cliente, *[{"tipo": "livre", "texto": t} for t in perigosos])
    r = cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-22"})
    aba = load_workbook(io.BytesIO(r.content))["22.10.26"]
    celulas = {aba[f"D{n}"].value: aba[f"D{n}"] for n in range(63, 63 + len(perigosos))}
    assert set(celulas) == set(perigosos)
    for texto, c in celulas.items():
        assert c.data_type == "s", texto  # texto puro: o Excel não calcula
        assert c.quotePrefix


def test_excel_comum_tambem_protege_textos_livres():
    from labflow_api import excel

    livro = excel.planilha("T", [("a", "A")], [{"a": "=1+1"}, {"a": "normal"}], [])
    aba = load_workbook(io.BytesIO(livro)).active
    assert (aba["A2"].value, aba["A2"].data_type) == ("=1+1", "s")
    assert aba["A3"].value == "normal"


def test_quem_fez_o_que_tem_um_registro_por_envio(cliente, logado, agora):
    agora(em(22, 9))
    logado(usuario="ana.passa")
    _passar(cliente, LIVRE, {"tipo": "preparar", "meio": "OSA", "plaquear": True}, {"tipo": "esterilizar", "item": "Frascos"})
    _passar(cliente, {"tipo": "esterilizar", "item": "Ponteiras"})
    itens = [i for i in cliente.get("/turno/registros").json()["itens"] if i["tipo"] == "pendencia"]
    assert sorted(i["texto"] for i in itens) == [
        "Passou 1 pendência: Esterilizar Ponteiras",
        "Passou 3 pendências: Conferir a balança da bancada 2, Preparar OSA e plaquear, Esterilizar Frascos",
    ]


def test_excel_lista_a_herdada_ainda_aberta_nos_dias_seguintes(cliente, logado, agora, monkeypatch, tmp_path):
    monkeypatch.setenv("LABFLOW_MODELOS_DIR", str(tmp_path))
    agora(em(22, 9))
    logado(cargo="Admin", usuario="admin.teste")
    _passar(cliente, LIVRE)
    seguinte = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-23"}).content))["23.10.26"]
    assert [seguinte[f"{c}63"].value for c in "CDE"] == ["Manhã 22/10", "Conferir a balança da bancada 2", "Aberta (herdada de 22/10)"]
    agora(em(23, 9))
    pid = cliente.get("/turno/atividades").json()["pendencias"][0]["id"]
    cliente.put(f"/turno/pendencias/{pid}/resolver")
    # no dia em que foi resolvida: Resolvida; no dia seguinte já não aparece
    do_dia = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-23"}).content))["23.10.26"]
    assert do_dia["E63"].value == "Resolvida"
    depois = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-24"}).content))["24.10.26"]
    assert depois["C61"].value is None
    # e no dia em que foi passada ela segue "Aberta", pois só foi resolvida depois
    antes = load_workbook(io.BytesIO(cliente.get("/relatorio-diario/excel", params={"dia": "2026-10-22"}).content))["22.10.26"]
    assert antes["E63"].value == "Aberta"


def test_molde_com_formula_continua_formula_e_o_texto_livre_sai_texto(tmp_path):
    from datetime import date

    from openpyxl import Workbook

    from labflow_api import relatorio_diario

    molde = Workbook()
    aba = molde.active
    aba.title = relatorio_diario.ABA_DO_MOLDE
    aba["A1"], aba["A2"], aba["A3"] = 1, 2, "=SUM(A1:A2)"
    caminho = tmp_path / "molde.xlsx"
    molde.save(caminho)
    pendencias = [
        {"turno": "Manhã 22/10", "texto": "=1+1", "situacao": "Aberta", "rastro": "x"},
        {"turno": "Manhã 22/10", "texto": '=HYPERLINK("http://exemplo.invalido","a")', "situacao": "Aberta", "rastro": "y"},
    ]
    fin = {"finalizado_por": None, "finalizado_as": None, "desvios": [], "desvios_tanque": []}
    saida = load_workbook(io.BytesIO(relatorio_diario.montar_livro([(date(2026, 10, 22), [], [], fin, pendencias)], caminho)))["22.10.26"]
    assert (saida["A3"].value, saida["A3"].data_type) == ("=SUM(A1:A2)", "f")  # a fórmula do molde segue calculando
    for n, texto in ((63, "=1+1"), (64, '=HYPERLINK("http://exemplo.invalido","a")')):
        assert (saida[f"D{n}"].value, saida[f"D{n}"].data_type) == (texto, "s")


def test_modelo_de_importacao_protege_a_fabrica_que_comeca_com_igual():
    from labflow_api import importar_resultados

    livro = load_workbook(io.BytesIO(importar_resultados.gerar_modelo("TAB", ["=1+1", "Fábrica A"])))
    achadas = [c for aba in livro.worksheets for linha in aba.iter_rows() for c in linha if c.value == "=1+1"]
    assert achadas and all(c.data_type == "s" for c in achadas)
