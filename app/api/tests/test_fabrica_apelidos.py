"""Apelidos de fábrica (migration 140), parte com banco: rota, aprendizado na importação e a migration.

Só nomes FICTÍCIOS ("CIDADE TESTE" -> "FTX"): nenhum nome real de cidade ou fábrica entra no repositório.
A regra de resolver (sem banco) está em test_fabrica_apelidos_sem_banco.py.
"""

from datetime import datetime, timedelta
from zoneinfo import ZoneInfo

import psycopg
import pytest

# ---------------------------------------------------------------- com banco
SENHA = "Senha-de-teste-1"
BASE = "/paginas/importar-resultados"
HOJE = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
RECENTE = HOJE - timedelta(days=30)


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        uid = criar_pessoa(usuario=f"{cargo.lower()}.apelido", cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": f"{cargo.lower()}.apelido", "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture(autouse=True)
def fabricas_ficticias(conexao):
    for nome in ("FTX", "FTY"):
        conexao.execute("INSERT INTO fabricas (nome) VALUES (%s) ON CONFLICT DO NOTHING", (nome,))


def _nfc(linhas) -> bytes:
    from tests.test_importar_planilhas_lab import nfc_lab

    return nfc_lab([[None, *l] for l in linhas], extras=False)


def _arquivo(cidade="Cidade Teste", load=95901):
    return _nfc([[RECENTE, load, cidade, "FRESH", 1, 120, 10]])


def test_escolha_na_importacao_vira_apelido_e_a_proxima_ja_entra_resolvida(cliente, logado, conexao):
    logado()
    arq = _arquivo()
    p = cliente.post(f"{BASE}/nfc/previa", content=arq).json()
    assert [f["como_veio"] for f in p["fabricas_a_conferir"]] == ["CIDADE TESTE"]
    r = cliente.post(f"{BASE}/nfc/gravar", params={"arquivo": "a.xlsx", "ajustes_fabricas": '{"CIDADE TESTE": "FTX"}'}, content=arq)
    assert r.status_code == 201 and r.json()["importadas"] == 1
    assert conexao.execute("SELECT a.apelido, f.nome FROM app.fabrica_apelidos a JOIN fabricas f ON f.id = a.fabrica_id").fetchall() == [("CIDADE TESTE", "FTX")]
    # outra planilha com o mesmo nome (outro load): já vem resolvida, fora do quadro
    outro = _arquivo("CIDADE TESTE", 95902)
    p2 = cliente.post(f"{BASE}/nfc/previa", content=outro).json()
    assert p2["fabricas_a_conferir"] == []
    assert p2["fabricas_ajustadas"] == [{"como_veio": "CIDADE TESTE", "para": "FTX", "linhas": 1}]
    assert cliente.post(f"{BASE}/nfc/gravar", content=outro).json()["importadas"] == 1
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados WHERE fabrica = 'FTX'").fetchone()[0] == 2


def test_sem_fabrica_e_o_nome_de_uma_fabrica_do_cadastro_nao_viram_apelido(cliente, logado, conexao):
    logado()
    arq = _arquivo()
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": null}'}, content=arq)
    assert conexao.execute("SELECT count(*) FROM app.fabrica_apelidos").fetchone()[0] == 0


def test_nova_escolha_atualiza_o_apelido_em_vez_de_duplicar(cliente, logado, conexao):
    logado()
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": "FTX"}'}, content=_arquivo(load=95911))
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"cidade teste": "FTY"}'}, content=_arquivo(load=95912))
    assert conexao.execute("SELECT a.apelido, f.nome FROM app.fabrica_apelidos a JOIN fabricas f ON f.id = a.fabrica_id").fetchall() == [("CIDADE TESTE", "FTY")]


def test_importacao_que_nao_grava_nao_ensina(cliente, logado, conexao):
    logado()
    arq = _arquivo(load=95921)
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": "FTX"}'}, content=arq)
    conexao.execute("DELETE FROM app.fabrica_apelidos")
    # as mesmas linhas de novo: "nada novo", então a escolha não é gravada
    assert cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": "FTY"}'}, content=arq).json()["importadas"] == 0
    assert conexao.execute("SELECT count(*) FROM app.fabrica_apelidos").fetchone()[0] == 0


def test_tela_lista_troca_e_remove(cliente, logado, conexao):
    logado()
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": "FTX"}'}, content=_arquivo(load=95931))
    d = cliente.get("/admin/fabrica-apelidos").json()
    assert [(a["apelido"], a["fabrica"]) for a in d["apelidos"]] == [("CIDADE TESTE", "FTX")] and {"FTX", "FTY"} <= set(d["fabricas"])
    i = d["apelidos"][0]["id"]
    assert cliente.put(f"/admin/fabrica-apelidos/{i}", json={"fabrica": "FTY"}).json()["apelidos"][0]["fabrica"] == "FTY"
    assert cliente.put(f"/admin/fabrica-apelidos/{i}", json={"fabrica": "NAO EXISTE"}).status_code == 422
    assert cliente.put("/admin/fabrica-apelidos/999999999", json={"fabrica": "FTX"}).status_code == 404
    assert cliente.delete(f"/admin/fabrica-apelidos/{i}").json()["apelidos"] == []
    assert cliente.delete(f"/admin/fabrica-apelidos/{i}").status_code == 404


def test_tela_exige_login_mas_qualquer_cargo_logado_mexe(cliente, logado):
    assert cliente.get("/admin/fabrica-apelidos").status_code == 401
    for cargo in ("Coletor", "Consultor"):
        logado(cargo)
        assert cliente.get("/admin/fabrica-apelidos").status_code == 200


def test_ajuste_dos_ja_importados_sugere_pelo_apelido_e_ensina(cliente, logado, conexao):
    logado()
    cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": '{"CIDADE TESTE": "FTX"}'}, content=_arquivo(load=95941))
    conexao.execute("UPDATE app.resultados_nfc_importados SET fabrica = 'OUTRO TESTE'")
    conexao.execute("INSERT INTO app.fabrica_apelidos (apelido, fabrica_id) SELECT 'OUTRO TESTE', id FROM fabricas WHERE nome = 'FTY'")
    itens = cliente.get(f"{BASE}/nfc/fabricas-importadas").json()["a_conferir"]
    assert [(i["como_veio"], i["sugestao"]) for i in itens] == [("OUTRO TESTE", "FTY")]
    assert cliente.post(f"{BASE}/nfc/fabricas-importadas", json={"ajustes": {"OUTRO TESTE": "FTY"}}).json()["importadas"] == 1


# ---------------------------------------------------------------- a migration 140
def test_migration_140_tabela_rls_e_grants(conexao):
    assert conexao.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'app.fabrica_apelidos'::regclass").fetchone()[0]
    assert conexao.execute("SELECT count(*) FROM pg_policies WHERE schemaname = 'app' AND tablename = 'fabrica_apelidos'").fetchone()[0] == 1
    privs = {p for (p,) in conexao.execute(
        "SELECT p FROM unnest(ARRAY['SELECT','INSERT','UPDATE','DELETE','TRUNCATE']) p WHERE has_table_privilege('labflow_app_web', 'app.fabrica_apelidos', p)")}
    assert privs == {"SELECT", "INSERT", "DELETE"}  # UPDATE só em colunas (conferido abaixo), nunca TRUNCATE


def test_migration_140_apelido_unico_e_normalizado(conexao):
    fid = conexao.execute("SELECT id FROM fabricas WHERE nome = 'FTX'").fetchone()[0]
    conexao.execute("INSERT INTO app.fabrica_apelidos (apelido, fabrica_id) VALUES ('CIDADE TESTE', %s)", (fid,))
    for ruim in ("CIDADE TESTE", "cidade minuscula", "", "X" * 41):
        with pytest.raises(psycopg.Error):
            with conexao.transaction():
                conexao.execute("INSERT INTO app.fabrica_apelidos (apelido, fabrica_id) VALUES (%s, %s)", (ruim, fid))


def test_migration_140_app_so_troca_a_fabrica_nao_o_apelido(conexao):
    assert conexao.execute("SELECT has_column_privilege('labflow_app_web', 'app.fabrica_apelidos', 'fabrica_id', 'UPDATE')").fetchone()[0]
    assert not conexao.execute("SELECT has_column_privilege('labflow_app_web', 'app.fabrica_apelidos', 'apelido', 'UPDATE')").fetchone()[0]


def test_migration_140_desfazer_e_reaplicar(conexao):
    from pathlib import Path

    pasta = Path(__file__).resolve().parents[3] / "db" / "migrations"
    conexao.execute((pasta / "140_app_fabrica_apelidos_desfazer.sql").read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", ""))
    assert conexao.execute("SELECT to_regclass('app.fabrica_apelidos')").fetchone()[0] is None
    conexao.execute((pasta / "140_app_fabrica_apelidos.sql").read_text(encoding="utf-8").replace("BEGIN;", "").replace("COMMIT;", ""))
    assert conexao.execute("SELECT to_regclass('app.fabrica_apelidos')").fetchone()[0] is not None


def test_nome_com_caractere_de_controle_e_recusado_sem_gravar_nem_criar_apelido(cliente, logado, conexao, monkeypatch):
    """O openpyxl não deixa pôr NUL numa célula; então o nome sujo entra DEPOIS da leitura da planilha (como se viesse de uma forjada)."""
    from labflow_api import importar_planilhas_lab as lab

    leitor = lab.ler_nfc_lab

    def sujo(*args, **kw):
        lido = leitor(*args, **kw)
        for l in lido.validas:
            if l.fabrica == "Cidade Suja":
                l.fabrica = "Cidade\x00Teste"
        return lido

    monkeypatch.setattr(lab, "ler_nfc_lab", sujo)
    logado()
    arq = _nfc([[RECENTE, 95951, "Cidade Suja", "FRESH", 1, 120, 10], [RECENTE, 95952, "Outra Cidade", "FRESH", 2, 30, 0]])
    ajustes = '{"Cidade\u0000Teste": "FTX", "OUTRA CIDADE": "FTY"}'
    r = cliente.post(f"{BASE}/nfc/gravar", params={"ajustes_fabricas": ajustes}, content=arq)
    assert r.status_code == 422 and "inválido" in r.json()["detail"]  # recusa limpa (sem 500): nada é gravado
    assert conexao.execute("SELECT count(*) FROM app.resultados_nfc_importados").fetchone()[0] == 0
    assert conexao.execute("SELECT apelido FROM app.fabrica_apelidos").fetchall() == []
