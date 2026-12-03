"""Migrations 130 e 131 (cadastro de navios, revisões, amostras, ligação das antigas e tanque terra prévia/definitivo).

Só dado fictício ("Navio Exemplo"). Cada teste desfaz o que gravou (a fixture `conexao` dá ROLLBACK).
"""

import psycopg
import pytest


def _pessoa(con):
    return con.execute(
        "INSERT INTO usuarios (telefone, nome, cargo) VALUES ('55000000009901', 'Ana Teste', 'Admin') RETURNING id"
    ).fetchone()[0]


def _viagem(con, quem, nome="NAVIO EXEMPLO", viagem="190"):
    nid = con.execute("INSERT INTO app.navios_nossos (nome, criado_por) VALUES (%s, %s) RETURNING id", (nome, quem)).fetchone()[0]
    return nid, con.execute(
        "INSERT INTO app.navio_viagens (navio_id, viagem, criado_por) VALUES (%s, %s, %s) RETURNING id", (nid, viagem, quem)
    ).fetchone()[0]


def _revisao(con, quem, viagem_id, numero=1, atual=True):
    return con.execute(
        "INSERT INTO app.navio_revisoes (viagem_id, numero, data_revisao, atual, cadastrada_por) "
        "VALUES (%s, %s, '2026-01-10', %s, %s) RETURNING id", (viagem_id, numero, atual, quem)
    ).fetchone()[0]


def _erro(con, sql, params=()):
    """True se o banco recusou (a transação do teste continua de pé, por causa do savepoint)."""
    try:
        with con.transaction():
            con.execute(sql, params)
    except psycopg.Error:
        return True
    return False


def test_so_uma_revisao_atual_por_viagem(conexao):
    quem = _pessoa(conexao)
    _, v = _viagem(conexao, quem)
    _revisao(conexao, quem, v, 1)
    assert _erro(conexao, "INSERT INTO app.navio_revisoes (viagem_id, numero, data_revisao, atual, cadastrada_por) "
                          "VALUES (%s, 2, '2026-01-11', true, %s)", (v, quem))
    conexao.execute("UPDATE app.navio_revisoes SET atual = false WHERE viagem_id = %s", (v,))
    _revisao(conexao, quem, v, 2)  # trocar a atual funciona


def test_viagem_unica_por_navio_e_nome_unico(conexao):
    quem = _pessoa(conexao)
    nid, _ = _viagem(conexao, quem)
    assert _erro(conexao, "INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '190')", (nid,))
    assert _erro(conexao, "INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO EXEMPLO')")
    assert _erro(conexao, "INSERT INTO app.navios_nossos (nome) VALUES ('<script>')")  # minúscula e símbolos recusados


def test_amostra_sem_codigo_e_identificada_por_viagem_tanque_analise(conexao):
    quem = _pessoa(conexao)
    _, v = _viagem(conexao, quem)
    r = _revisao(conexao, quem, v)
    cols = {c[0] for c in conexao.execute(
        "SELECT column_name FROM information_schema.columns WHERE table_schema='app' AND table_name='navio_amostras'")}
    assert "codigo" not in cols
    ins = "INSERT INTO app.navio_amostras (viagem_id, tq_navio, tipo, revisao_id) VALUES (%s, '1C', %s, %s)"
    conexao.execute(ins, (v, "Normal", r))
    conexao.execute(ins, (v, "Stress", r))
    assert _erro(conexao, ins, (v, "Normal", r))
    assert _erro(conexao, ins, (v, "Outro", r))


def test_ligar_antigas_por_nome_e_viagem(conexao):
    quem = _pessoa(conexao)
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '0190') RETURNING id").fetchone()[0]
    outra = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '191') RETURNING id").fetchone()[0]
    c1 = conexao.execute("INSERT INTO coletas (origem, navio_id, tanque, data_coleta) VALUES ('navio', %s, '1C', '2026-01-01') RETURNING id", (nav,)).fetchone()[0]
    c2 = conexao.execute("INSERT INTO coletas (origem, navio_id, tanque, data_coleta) VALUES ('navio', %s, '1C', '2026-01-02') RETURNING id", (outra,)).fetchone()[0]
    _, v = _viagem(conexao, quem, viagem="190")
    n = conexao.execute("SELECT app.navio_ligar_antigas(%s)", (v,)).fetchone()[0]
    assert n == 1
    assert conexao.execute("SELECT navio_viagem_id FROM coletas WHERE id = %s", (c1,)).fetchone()[0] == v
    assert conexao.execute("SELECT navio_viagem_id FROM coletas WHERE id = %s", (c2,)).fetchone()[0] is None  # viagem diferente: fica nula


def test_ligar_antigas_por_nome_antigo(conexao):
    quem = _pessoa(conexao)
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO ANTIGO', '5') RETURNING id").fetchone()[0]
    c1 = conexao.execute("INSERT INTO coletas (origem, navio_id, tanque, data_coleta) VALUES ('navio', %s, '2P', '2026-01-01') RETURNING id", (nav,)).fetchone()[0]
    nid, v = _viagem(conexao, quem, viagem="5")
    conexao.execute("INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO ANTIGO', '2025-12-31')", (nid,))
    conexao.execute("SELECT app.navio_ligar_antigas(%s)", (v,))
    assert conexao.execute("SELECT navio_viagem_id FROM coletas WHERE id = %s", (c1,)).fetchone()[0] == v


def test_tanque_terra_previa_definitivo(conexao):
    quem = _pessoa(conexao)
    _, v = _viagem(conexao, quem)
    # coleta antiga: sem tipo
    antiga = conexao.execute("INSERT INTO coletas (origem, tanque, data_coleta) VALUES ('terra', '36', '2026-01-01') RETURNING id").fetchone()[0]
    assert conexao.execute("SELECT tipo_tt FROM coletas WHERE id = %s", (antiga,)).fetchone()[0] is None
    # prévia não tem destino; definitiva exige destino; coleta de navio não tem tipo
    assert _erro(conexao, "INSERT INTO coletas (origem, tanque, data_coleta, tipo_tt, navio_viagem_id) VALUES ('terra', '37', '2026-01-01', 'previa', %s)", (v,))
    assert _erro(conexao, "INSERT INTO coletas (origem, tanque, data_coleta, tipo_tt) VALUES ('terra', '38', '2026-01-01', 'definitivo')")
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '190') RETURNING id").fetchone()[0]
    assert _erro(conexao, "INSERT INTO coletas (origem, navio_id, tanque, data_coleta, tipo_tt) VALUES ('navio', %s, '1C', '2026-01-01', 'previa')", (nav,))
    prev = conexao.execute("INSERT INTO coletas (origem, tanque, data_coleta, tipo_tt) VALUES ('terra', '39', '2026-01-01', 'previa') RETURNING id").fetchone()[0]
    # prévia -> definitiva: grava quem e quando
    conexao.execute("UPDATE coletas SET tipo_tt = 'definitivo', navio_viagem_id = %s, virou_definitiva_por = %s WHERE id = %s", (v, quem, prev))
    por, em = conexao.execute("SELECT virou_definitiva_por, virou_definitiva_em FROM coletas WHERE id = %s", (prev,)).fetchone()
    assert por == quem and em is not None
    # não volta sozinha
    assert _erro(conexao, "UPDATE coletas SET tipo_tt = 'previa', navio_viagem_id = NULL, virou_definitiva_em = NULL, virou_definitiva_por = NULL WHERE id = %s", (prev,))


def test_tt_ligacao_e_rls(conexao):
    quem = _pessoa(conexao)
    _, v = _viagem(conexao, quem)
    r = _revisao(conexao, quem, v)
    t = conexao.execute("INSERT INTO app.navio_revisao_tanques (revisao_id, tq_navio, loads, tt) VALUES (%s, '2P', '{90001}', 'TT-01') RETURNING id", (r,)).fetchone()[0]
    col = conexao.execute("INSERT INTO coletas (origem, tanque, data_coleta) VALUES ('terra', '36', '2026-01-01') RETURNING id").fetchone()[0]
    conexao.execute("INSERT INTO app.navio_tt_ligacoes (revisao_tanque_id, coleta_id, ligado_por) VALUES (%s, %s, %s)", (t, col, quem))
    assert _erro(conexao, "INSERT INTO app.navio_tt_ligacoes (revisao_tanque_id, coleta_id, ligado_por) VALUES (%s, %s, %s)", (t, col, quem))
    assert _erro(conexao, "INSERT INTO app.navio_revisao_tanques (revisao_id, tq_navio, loads) VALUES (%s, '3P', '{1,2,3,4}')", (r,))  # no máximo 3 loads (migration 134)
    # RLS ligada e sem política aberta
    for tabela in ("navios_nossos", "navio_nomes", "navio_viagens", "navio_revisoes", "navio_revisao_tanques", "navio_amostras", "navio_tt_ligacoes"):
        assert conexao.execute("SELECT relrowsecurity FROM pg_class WHERE oid = ('app.' || %s)::regclass", (tabela,)).fetchone()[0], tabela
        quals = [q[0] for q in conexao.execute("SELECT qual FROM pg_policies WHERE schemaname = 'app' AND tablename = %s", (tabela,))]
        assert quals and "true" not in quals, tabela


def test_mesmo_nome_antigo_nao_fica_em_dois_navios(conexao):
    quem = _pessoa(conexao)
    a, _ = _viagem(conexao, quem, "NAVIO A", "1")
    b, _ = _viagem(conexao, quem, "NAVIO B", "1")
    conexao.execute("INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO VELHO', '2026-01-01')", (a,))
    assert _erro(conexao, "INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO VELHO', '2026-01-01')", (b,))
    assert _erro(conexao, "INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO B', '2026-01-01')", (a,))  # nome atual de outro
    assert _erro(conexao, "UPDATE app.navios_nossos SET nome = 'NAVIO VELHO' WHERE id = %s", (b,))  # nome antigo de outro


def test_ligar_antigas_para_com_erro_se_o_nome_bate_com_dois_navios(conexao):
    quem = _pessoa(conexao)
    a, va = _viagem(conexao, quem, "NAVIO A", "7")
    b, _ = _viagem(conexao, quem, "NAVIO B", "7")
    # força o conflito sem passar pelas travas de nome (dono do banco): B passa a ter, como antigo, o nome atual de A
    conexao.execute("ALTER TABLE app.navio_nomes DISABLE TRIGGER USER")
    conexao.execute("INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO A', '2026-01-01')", (b,))
    nav = conexao.execute("INSERT INTO navios (nome, viagem) VALUES ('NAVIO A', '7') RETURNING id").fetchone()[0]
    c = conexao.execute("INSERT INTO coletas (origem, navio_id, tanque, data_coleta) VALUES ('navio', %s, '1C', '2026-01-01') RETURNING id", (nav,)).fetchone()[0]
    assert _erro(conexao, "SELECT app.navio_ligar_antigas(%s)", (va,))
    assert conexao.execute("SELECT navio_viagem_id FROM coletas WHERE id = %s", (c,)).fetchone()[0] is None


def test_app_so_atualiza_as_colunas_permitidas(conexao):
    quem = _pessoa(conexao)
    nid, v = _viagem(conexao, quem)
    r = _revisao(conexao, quem, v)
    conexao.execute("SET LOCAL ROLE labflow_app_web")
    try:
        conexao.execute("UPDATE app.navios_nossos SET ativo = false WHERE id = %s", (nid,))
        conexao.execute("UPDATE app.navio_revisoes SET atual = false WHERE id = %s", (r,))
        assert _erro(conexao, "UPDATE app.navios_nossos SET criado_por = NULL WHERE id = %s", (nid,))
        assert _erro(conexao, "UPDATE app.navios_nossos SET criado_em = now() WHERE id = %s", (nid,))
        assert _erro(conexao, "UPDATE app.navio_viagens SET criado_por = NULL WHERE id = %s", (v,))
        assert _erro(conexao, "UPDATE app.navio_viagens SET navio_id = navio_id WHERE id = %s", (v,))
        assert _erro(conexao, "UPDATE app.navio_revisoes SET cadastrada_por = NULL WHERE id = %s", (r,))
        assert _erro(conexao, "UPDATE app.navio_amostras SET tq_navio = '9Z'")
        assert _erro(conexao, "DELETE FROM app.navio_nomes")
    finally:
        conexao.execute("RESET ROLE")
