"""Aba Desvios > "Desvio em análise" digitado no app (migration 139). Dados FICTÍCIOS: nada de empresa, navio, fábrica ou pessoa de verdade."""

import io
import itertools
import re
from pathlib import Path

import psycopg
import pytest
from pydantic import ValidationError

from labflow_api.rotas_desvios_analise import DesvioIn

SENHA = "Senha-de-teste-1"
BASE = "/paginas/desvios-analise"
MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"
FOLHA = {
    "local_ocorrencia": "NAVIO TESTE", "load_batch": "L-77", "lote": "A12", "fabrica": "FÁBRICA X", "tq_tmg": "12", "tq_navio": "3S",
    "analises": "C.T 48h", "inicio": "2026-12-01", "fim": "2026-12-06", "ocorrencia": "Colônia fictícia na leitura.",
    "planejamento": "Repetir com o frasco de arquivo.", "conclusao": "Sem crescimento na repetição.",
}


@pytest.fixture(autouse=True)
def _sem_laudo_automatico_do_app(monkeypatch):
    """Estes testes contam linhas do Histórico e dos laudos: a geração automática dos desvios da demonstração (153) fica para
    tests/test_desvios_do_app.py."""
    from labflow_api import desvios_do_app

    monkeypatch.setattr(desvios_do_app, "sincronizar", lambda con: 0)


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.analise"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def pdf_com_texto(conteudo: bytes) -> str:
    from pypdf import PdfReader

    return PdfReader(io.BytesIO(conteudo)).pages[0].extract_text() or ""


# ---------------------------------------------------------------- validação (sem banco)
def test_pydantic_limita_tamanhos_e_tira_espaco_das_pontas():
    d = DesvioIn(local_ocorrencia="  NAVIO TESTE  ", ocorrencia="linha 1\r\nlinha 2")
    assert d.local_ocorrencia == "NAVIO TESTE" and d.ocorrencia == "linha 1\nlinha 2"
    for campo, limite in [("local_ocorrencia", 60), ("load_batch", 30), ("lote", 20), ("fabrica", 40), ("tq_tmg", 40), ("tq_navio", 60),
                          ("analises", 200), ("ocorrencia", 4000), ("planejamento", 4000), ("conclusao", 4000)]:
        DesvioIn(**{campo: "x" * limite})
        with pytest.raises(ValidationError):
            DesvioIn(**{campo: "x" * (limite + 1)})


@pytest.mark.parametrize("campo,valor", [("local_ocorrencia", "a\x00b"), ("inicio", "1999-12-31"), ("fim", "2101-01-01")])
def test_pydantic_recusa_controle_e_data_impossivel(campo, valor):
    with pytest.raises(ValidationError):
        DesvioIn(**{campo: valor})


# ---------------------------------------------------------------- rotas
def test_precisa_estar_logado(cliente):
    assert cliente.get(BASE).status_code == 401
    assert cliente.post(BASE, json=FOLHA).status_code == 401
    assert cliente.get(f"{BASE}/1/pdf").status_code == 401


@pytest.mark.parametrize("cargo", ["Admin", "Analista", "Consultor", "Coletor"])
def test_liberado_para_qualquer_pessoa_logada(cliente, logado, cargo):
    """Decisão do Danyllo: neste app tudo é liberado para todos, sem nível; só é preciso estar logado."""
    uid = logado(cargo, usuario=f"{cargo.lower()}.libera")
    d = cliente.post(BASE, json=FOLHA)
    assert d.status_code == 201 and d.json()["analista_id"] == uid
    id_ = d.json()["id"]
    assert cliente.put(f"{BASE}/{id_}", json=FOLHA).status_code == 200
    assert cliente.get(BASE).status_code == 200
    assert cliente.get(f"{BASE}/{id_}/pdf").status_code == 200
    assert cliente.get("/turno/pessoas-ativas").status_code == 200  # a lista do campo Analista
    assert cliente.post(f"{BASE}/{id_}/finalizar", json=FOLHA).status_code == 200


def test_rascunho_sem_nada_e_o_analista_e_quem_esta_logado(cliente, logado):
    uid = logado()
    r = cliente.post(BASE, json={})
    assert r.status_code == 201, r.text
    d = r.json()
    assert d["situacao"] == "em_analise" and d["analista_id"] == uid and d["inicio"] is None and d["fim"] is None
    lista = cliente.get(BASE).json()
    assert [x["id"] for x in lista["em_analise"]] == [d["id"]] and lista["finalizados"] == []


def test_analista_pode_ser_outra_pessoa_ativa_e_so_ativa(cliente, logado, criar_pessoa, conexao):
    logado()
    outra = criar_pessoa(usuario="outra.analise")
    assert cliente.post(BASE, json={"analista_id": outra}).json()["analista_id"] == outra
    inativa = criar_pessoa(usuario="inativa.analise", ativo=False)
    assert cliente.post(BASE, json={"analista_id": inativa}).status_code == 422
    assert cliente.post(BASE, json={"analista_id": 99999999}).status_code == 422


def test_editar_rascunho_e_validacoes(cliente, logado):
    logado()
    id_ = cliente.post(BASE, json={"local_ocorrencia": "NAVIO TESTE"}).json()["id"]
    r = cliente.put(f"{BASE}/{id_}", json=FOLHA)
    assert r.status_code == 200 and r.json()["load_batch"] == "L-77" and r.json()["situacao"] == "em_analise"
    assert cliente.put(f"{BASE}/{id_}", json={**FOLHA, "fim": "2026-11-01"}).status_code == 422  # fim antes do início
    assert cliente.put(f"{BASE}/{id_}", json={**FOLHA, "ocorrencia": "x" * 4001}).status_code == 422
    assert cliente.put(f"{BASE}/999999", json=FOLHA).status_code == 404


def test_texto_com_html_volta_como_texto(cliente, logado):
    logado()
    d = cliente.post(BASE, json={"ocorrencia": "<img src=x onerror=alert(1)>"}).json()
    assert d["ocorrencia"] == "<img src=x onerror=alert(1)>"


def test_sql_por_parametro_aspas_nao_quebram(cliente, logado):
    logado()
    d = cliente.post(BASE, json={"local_ocorrencia": "x'); DROP TABLE app.desvios_em_analise;--"}).json()
    assert d["local_ocorrencia"].startswith("x')")
    assert cliente.get(BASE).status_code == 200


def test_finalizar_exige_conclusao_e_fim(cliente, logado):
    logado()
    id_ = cliente.post(BASE, json=FOLHA).json()["id"]
    r = cliente.post(f"{BASE}/{id_}/finalizar", json={**FOLHA, "conclusao": "   "})
    assert r.status_code == 422 and "Conclusão" in r.json()["detail"]
    r = cliente.post(f"{BASE}/{id_}/finalizar", json={**FOLHA, "fim": None})
    assert r.status_code == 422 and "Fim" in r.json()["detail"]
    assert cliente.get(BASE).json()["em_analise"][0]["situacao"] == "em_analise"


def test_finalizar_vira_laudo_entra_no_historico_e_trava_a_edicao(cliente, logado, conexao):
    uid = logado()
    conexao.execute("INSERT INTO fabricas (nome) VALUES ('FABRICA X') ON CONFLICT DO NOTHING")
    id_ = cliente.post(BASE, json={"local_ocorrencia": "NAVIO TESTE"}).json()["id"]
    r = cliente.post(f"{BASE}/{id_}/finalizar", json=FOLHA)
    assert r.status_code == 200, r.text
    d = r.json()
    assert d["situacao"] == "finalizado" and d["finalizado_em"] and d["conclusao"] == FOLHA["conclusao"]
    lista = cliente.get(BASE).json()
    assert lista["em_analise"] == [] and [x["id"] for x in lista["finalizados"]] == [id_] and lista["total_finalizados"] == 1

    # entrou no Histórico de desvios (126): uma linha, com a fonte nova, e o histórico do app a mostra
    linha = conexao.execute(
        "SELECT i.arquivo, i.linhas, i.importado_por, h.fonte, h.data_ocorrencia, h.navio, h.load, h.tanque_terra, h.tanque_navio, h.fabrica, "
        "h.ocorrencia, h.acao_corretiva, h.situacao, length(h.chave) "
        "FROM app.desvios_importados h JOIN app.importacoes_desvios i ON i.id = h.importacao_id WHERE h.fonte = 'Desvio em análise'"
    ).fetchall()
    assert len(linha) == 1
    arquivo, n, por, fonte, data, navio, load, tmg, tq_navio, fabrica, ocorrencia, acao, situacao, tam = linha[0]
    assert (n, por, fonte, str(data), navio, load, tmg, tq_navio, tam) == (1, uid, "Desvio em análise", "2026-12-01", "NAVIO TESTE", "L-77 · Lote A12", "12", "3S", 64)
    assert fabrica == "FABRICA X" and ocorrencia  # o do cadastro (a digitada tinha acento)
    assert ocorrencia == FOLHA["ocorrencia"] and situacao == "Concluído"
    assert FOLHA["planejamento"] in acao and f"Conclusão: {FOLHA['conclusao']}" in acao
    assert conexao.execute("SELECT historico_chave FROM app.desvios_em_analise WHERE id = %s", (id_,)).fetchone()[0] is not None
    h = cliente.get("/paginas/desvios-historico", params={"busca": "Colônia fictícia"}).json()
    assert h["total"] == 1 and h["itens"][0]["fonte"] == "Desvio em análise"

    # depois de finalizado não se edita nem se finaliza de novo (e nada vai duplicado ao histórico)
    assert cliente.put(f"{BASE}/{id_}", json=FOLHA).status_code == 409
    assert cliente.post(f"{BASE}/{id_}/finalizar", json=FOLHA).status_code == 409
    assert conexao.execute("SELECT count(*) FROM app.desvios_importados WHERE fonte = 'Desvio em análise'").fetchone()[0] == 1


def test_fabrica_fora_do_cadastro_entra_sem_fabrica_no_historico(cliente, logado, conexao):
    logado()
    d = cliente.post(BASE, json={**FOLHA, "fabrica": "FÁBRICA QUE NÃO EXISTE"}).json()
    assert cliente.post(f"{BASE}/{d['id']}/finalizar", json={**FOLHA, "fabrica": "FÁBRICA QUE NÃO EXISTE"}).status_code == 200
    assert conexao.execute("SELECT fabrica FROM app.desvios_importados WHERE fonte = 'Desvio em análise'").fetchone()[0] is None


def test_texto_longo_e_cortado_so_no_historico_e_o_laudo_tem_tudo(cliente, logado, conexao):
    logado()
    longa = "palavra " * 400  # 3200 caracteres: passa dos 500 da ocorrência do histórico
    corpo = {**FOLHA, "ocorrencia": longa.strip()}
    id_ = cliente.post(BASE, json=corpo).json()["id"]
    assert cliente.post(f"{BASE}/{id_}/finalizar", json=corpo).status_code == 200
    h = conexao.execute("SELECT length(ocorrencia) FROM app.desvios_importados WHERE fonte = 'Desvio em análise'").fetchone()[0]
    assert h <= 500
    assert len(cliente.get(BASE).json()["finalizados"][0]["ocorrencia"]) == len(longa.strip())


def test_sem_inicio_a_data_do_historico_e_hoje(cliente, logado, conexao):
    logado()
    corpo = {**FOLHA, "inicio": None}
    id_ = cliente.post(BASE, json=corpo).json()["id"]
    assert cliente.post(f"{BASE}/{id_}/finalizar", json=corpo).status_code == 200
    hoje = conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]
    assert conexao.execute("SELECT data_ocorrencia FROM app.desvios_importados WHERE fonte = 'Desvio em análise'").fetchone()[0] == hoje


def test_laudo_pdf_com_os_campos_da_folha(cliente, logado):
    logado("Analista", usuario="analista.teste")
    id_ = cliente.post(BASE, json=FOLHA).json()["id"]
    r = cliente.get(f"{BASE}/{id_}/pdf")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    texto = pdf_com_texto(r.content)
    for esperado in ("DESVIO EM AN", "NAVIO TESTE", "L-77", "A12", "FÁBRICA X", "3S", "C.T 48h", "01/12/2026", "06/12/2026",
                     "Colônia fictícia", "Repetir com o frasco", "Sem crescimento"):
        assert esperado in texto, esperado
    assert cliente.get(f"{BASE}/999999/pdf").status_code == 404


# ---------------------------------------------------------------- migration 139 (aplicar e desfazer sobre o banco de teste)
def _sql(nome: str) -> str:
    """O arquivo sem BEGIN/COMMIT (o ensaio da regra do banco): roda dentro da transação do teste, que a fixture desfaz."""
    texto = (MIGRATIONS / nome).read_text(encoding="utf-8")
    return re.sub(r"^(BEGIN|COMMIT);\s*$", "", texto, flags=re.MULTILINE)


_contador = itertools.count(10)


def _fonte_aceita(conexao, fonte: str) -> bool:
    """Tenta gravar uma linha do histórico com esta fonte, dentro de um ponto de salvamento."""
    n = next(_contador)
    uid = conexao.execute(
        "INSERT INTO usuarios (telefone, nome, cargo) VALUES (%s, 'Teste 139', 'Analista') RETURNING id", (f"55000001390{n:02d}",)
    ).fetchone()[0]
    lote = conexao.execute("INSERT INTO app.importacoes_desvios (linhas, importado_por) VALUES (1, %s) RETURNING id", (uid,)).fetchone()[0]
    try:
        with conexao.transaction():
            conexao.execute(
                "INSERT INTO app.desvios_importados (importacao_id, chave, fonte, linha, data_ocorrencia, ocorrencia) VALUES (%s, %s, %s, 1, CURRENT_DATE, 'x')",
                (lote, f"{n:064d}", fonte),
            )
        return True
    except Exception:
        return False


def test_migration_139_estado_final(conexao):
    assert conexao.execute("SELECT to_regclass('app.desvios_em_analise') IS NOT NULL").fetchone()[0]
    assert conexao.execute("SELECT relrowsecurity FROM pg_class WHERE oid = 'app.desvios_em_analise'::regclass").fetchone()[0]
    assert conexao.execute("SELECT count(*) FROM pg_policies WHERE schemaname = 'app' AND tablename = 'desvios_em_analise'").fetchone()[0] == 1
    privs = {p: conexao.execute("SELECT has_table_privilege('labflow_app_web', 'app.desvios_em_analise', %s)", (p,)).fetchone()[0]
             for p in ("SELECT", "INSERT", "DELETE")}
    assert privs == {"SELECT": True, "INSERT": True, "DELETE": False}
    # UPDATE só nas colunas da folha (grant por coluna): nada de mexer em criado_por, criado_em e id
    assert conexao.execute("SELECT has_column_privilege('labflow_app_web', 'app.desvios_em_analise', 'conclusao', 'UPDATE')").fetchone()[0]
    assert not conexao.execute("SELECT has_column_privilege('labflow_app_web', 'app.desvios_em_analise', 'criado_por', 'UPDATE')").fetchone()[0]
    assert _fonte_aceita(conexao, "Desvio em análise") and not _fonte_aceita(conexao, "Outra fonte")


def test_migration_139_desfaz_e_aplica_de_novo(conexao):
    conexao.execute(_sql("139_app_desvios_em_analise_desfazer.sql"))
    assert not conexao.execute("SELECT to_regclass('app.desvios_em_analise') IS NOT NULL").fetchone()[0]
    assert not _fonte_aceita(conexao, "Desvio em análise") and _fonte_aceita(conexao, "Desvio geral")
    conexao.execute(_sql("139_app_desvios_em_analise.sql"))
    assert conexao.execute("SELECT to_regclass('app.desvios_em_analise') IS NOT NULL").fetchone()[0]
    assert _fonte_aceita(conexao, "Desvio em análise")
    conexao.execute(_sql("139_app_desvios_em_analise.sql"))  # idempotente


def test_migration_139_check_finalizado_exige_conclusao_e_fim(conexao):
    uid = conexao.execute("INSERT INTO usuarios (telefone, nome, cargo) VALUES ('5500000013902', 'Teste 139', 'Analista') RETURNING id").fetchone()[0]
    id_ = conexao.execute("INSERT INTO app.desvios_em_analise (analista_id, criado_por) VALUES (%s, %s) RETURNING id", (uid, uid)).fetchone()[0]
    # caminho que passa pelo gatilho (em_analise -> finalizado) e cai no CHECK: sem conclusão, sem fim
    with pytest.raises(psycopg.errors.CheckViolation) as e, conexao.transaction():
        conexao.execute("UPDATE app.desvios_em_analise SET situacao = 'finalizado', finalizado_em = now() WHERE id = %s", (id_,))
    assert e.value.sqlstate == "23514"


def _usuario_139(conexao, n: int) -> int:
    return conexao.execute(
        "INSERT INTO usuarios (telefone, nome, cargo) VALUES (%s, 'Teste 139', 'Analista') RETURNING id", (f"55000001391{n:02d}",)
    ).fetchone()[0]


def test_migration_139_insert_ja_finalizado_falha(conexao):
    uid = _usuario_139(conexao, 1)
    with pytest.raises(psycopg.errors.CheckViolation, match="nasce"), conexao.transaction():
        conexao.execute(
            "INSERT INTO app.desvios_em_analise (analista_id, criado_por, situacao, conclusao, fim, finalizado_em) "
            "VALUES (%s, %s, 'finalizado', 'x', CURRENT_DATE, now())", (uid, uid)
        )


def test_migration_139_update_em_finalizado_falha_e_finalizar_pela_via_normal_funciona(conexao):
    uid = _usuario_139(conexao, 2)
    id_ = conexao.execute("INSERT INTO app.desvios_em_analise (analista_id, criado_por) VALUES (%s, %s) RETURNING id", (uid, uid)).fetchone()[0]
    conexao.execute("UPDATE app.desvios_em_analise SET ocorrencia = 'ainda edita' WHERE id = %s", (id_,))  # rascunho: pode
    conexao.execute(
        "UPDATE app.desvios_em_analise SET situacao = 'finalizado', conclusao = 'ok', fim = CURRENT_DATE, finalizado_em = now() WHERE id = %s", (id_,)
    )  # em_analise -> finalizado: pode
    for sql in ("UPDATE app.desvios_em_analise SET ocorrencia = 'mudou' WHERE id = %s",
                "UPDATE app.desvios_em_analise SET situacao = 'em_analise' WHERE id = %s",
                "UPDATE app.desvios_em_analise SET conclusao = 'outra' WHERE id = %s"):
        with pytest.raises(psycopg.errors.CheckViolation, match="já foi finalizado"), conexao.transaction():
            conexao.execute(sql, (id_,))
    assert conexao.execute("SELECT ocorrencia, situacao FROM app.desvios_em_analise WHERE id = %s", (id_,)).fetchone() == ("ainda edita", "finalizado")


def test_migration_139_desfazer_tira_o_gatilho_e_a_funcao(conexao):
    conexao.execute(_sql("139_app_desvios_em_analise_desfazer.sql"))
    assert conexao.execute("SELECT to_regprocedure('app.desvios_em_analise_travar()') IS NULL").fetchone()[0]


def _finalizado(cliente, **campos) -> int:
    id_ = cliente.post(BASE, json={}).json()["id"]
    assert cliente.post(f"{BASE}/{id_}/finalizar", json={**FOLHA, **campos}).status_code == 200
    return id_


def test_filtros_do_laudo_navio_analise_recebimento_e_periodo(cliente, logado):
    logado()
    a = _finalizado(cliente, local_ocorrencia="Recebimento NAVIO ALFA", tq_navio="1P", analises="C.T 48h", inicio="2026-11-10", fim="2026-11-12")
    b = _finalizado(cliente, local_ocorrencia="Embarque NAVIO BETA", tq_navio="4S", analises="Bolores 5d", inicio="2026-12-01", fim="2026-12-06")
    ids = lambda **p: sorted(x["id"] for x in cliente.get(BASE, params=p).json()["finalizados"])  # noqa: E731
    assert ids() == sorted([a, b])
    assert ids(navio="alfa") == [a] and ids(navio="4s") == [b]
    assert ids(analise="bolor") == [b]
    assert ids(recebimento="recebimento") == [a] and ids(recebimento="embarque") == [b]
    assert ids(de="2026-11-15") == [b] and ids(ate="2026-11-30") == [a]
    assert ids(de="2026-11-01", ate="2026-12-31") == sorted([a, b])
    assert ids(navio="alfa", analise="bolor") == []  # os filtros valem juntos ("e")
    assert ids(navio="%") == []  # % digitado vale como letra, não como curinga
    assert ids(navio="x' OR '1'='1") == []  # aspas não quebram o SQL
    assert cliente.get(BASE, params={"de": "lixo"}).status_code == 422
    assert cliente.get(BASE).json()["total_finalizados"] == 2


def test_filtros_nao_escondem_os_rascunhos(cliente, logado):
    logado()
    rascunho = cliente.post(BASE, json={"local_ocorrencia": "NAVIO TESTE"}).json()["id"]
    lista = cliente.get(BASE, params={"navio": "nada-a-ver"}).json()
    assert [x["id"] for x in lista["em_analise"]] == [rascunho] and lista["finalizados"] == []
