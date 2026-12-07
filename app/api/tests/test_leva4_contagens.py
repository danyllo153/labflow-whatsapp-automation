"""Leva 4 de desempenho: bi.contagens sem o "OU" no join (migration 151) dá EXATAMENTE as mesmas linhas da definição da 135.

A definição antiga é lida do arquivo da 135 e criada como view temporária (na transação do teste, desfeita no fim);
a comparação é nos dois sentidos (EXCEPT ALL vazio) e também por contagem total.
"""

import re
from pathlib import Path

import pytest

from tests.test_leva3_consultas import historico  # noqa: F401  (fixture: histórico fictício de vários anos)

MIGRATIONS = Path(__file__).resolve().parents[3] / "db" / "migrations"


def _definicao(arquivo: str) -> str:
    """O SELECT da view bi.contagens, tirado de uma migration (sem o CREATE OR REPLACE VIEW)."""
    texto = (MIGRATIONS / arquivo).read_text(encoding="utf-8")
    m = re.search(r"CREATE OR REPLACE VIEW bi\.contagens AS\s*(.*?);\s*(?:\n\s*(?:GRANT|CREATE|COMMIT)|\Z)", texto, re.S)
    assert m, arquivo
    return m.group(1)


@pytest.fixture
def com_antiga(historico):  # noqa: F811
    c = historico
    # casos extras: load sem fábrica, B.L 72h que vence amanhã e hoje, lote lido sem nenhuma outra leitura
    item = c.execute("SELECT id FROM itens WHERE codigo = 'L3-9001'").fetchone()[0]
    load = c.execute("INSERT INTO loads (numero, item_id) VALUES ('L4-SEM-FAB', %s) RETURNING id", (item,)).fetchone()[0]
    for d in (-3, -2, -1):
        c.execute("INSERT INTO recebimento_lotes (load_id, lote, data_recebimento) VALUES (%s, %s, CURRENT_DATE + %s)", (load, 100 + abs(d), d))
    c.execute(f"CREATE VIEW bi.contagens_135_teste AS {_definicao('135_app_bl72_com_48h.sql')}")
    return c


def test_view_nova_igual_a_135_nos_dois_sentidos(com_antiga):
    c = com_antiga
    assert c.execute("SELECT count(*) FROM (SELECT * FROM bi.contagens EXCEPT ALL SELECT * FROM bi.contagens_135_teste) x").fetchone()[0] == 0
    assert c.execute("SELECT count(*) FROM (SELECT * FROM bi.contagens_135_teste EXCEPT ALL SELECT * FROM bi.contagens) x").fetchone()[0] == 0
    novo = c.execute("SELECT count(*) FROM bi.contagens").fetchone()[0]
    assert novo == c.execute("SELECT count(*) FROM bi.contagens_135_teste").fetchone()[0]
    assert novo == c.execute("SELECT count(*) FROM vw_contagens_previstas WHERE load_id IS NOT NULL").fetchone()[0]  # nenhuma linha perdida


def test_view_nova_cobre_recebimento_embarque_lidas_nao_lidas_e_bl72_de_amanha(com_antiga):
    c = com_antiga
    assert {r[0] for r in c.execute("SELECT DISTINCT origem FROM bi.contagens")} == {"Recebimento", "Embarque"}
    assert {r[0] for r in c.execute("SELECT DISTINCT lido FROM bi.contagens")} == {True, False}
    assert c.execute(
        "SELECT count(*) FROM bi.contagens WHERE analise = 'B.L 72h' AND NOT lido AND prevista = CURRENT_DATE + 1 AND situacao = 'Vence hoje'"
    ).fetchone()[0] > 0
    assert c.execute("SELECT count(*) FROM bi.contagens WHERE prevista < CURRENT_DATE - 2000").fetchone()[0] > 0  # vários anos atrás
    assert c.execute("SELECT count(*) FROM bi.contagens WHERE fabrica IS NULL AND load = 'L4-SEM-FAB'").fetchone()[0] == 9


def test_view_nova_tem_as_mesmas_colunas_e_tipos_da_135(com_antiga):
    c = com_antiga
    sql = ("SELECT a.attname, format_type(a.atttypid, a.atttypmod) FROM pg_attribute a WHERE a.attrelid = %s::regclass AND a.attnum > 0 "
           "AND NOT a.attisdropped ORDER BY a.attnum")
    assert c.execute(sql, ("bi.contagens",)).fetchall() == c.execute(sql, ("bi.contagens_135_teste",)).fetchall()


def test_leitura_e_app_web_continuam_podendo_ler_a_view(com_antiga):
    c = com_antiga
    for papel in ("labflow_app_web", "labflow_leitura"):
        assert c.execute("SELECT has_table_privilege(%s, 'bi.contagens', 'SELECT')", (papel,)).fetchone()[0], papel


def test_consulta_da_view_nova_nao_usa_o_ou_no_join(com_antiga):
    plano = "\n".join(r[0] for r in com_antiga.execute("EXPLAIN SELECT * FROM bi.contagens"))
    assert " OR " not in plano
