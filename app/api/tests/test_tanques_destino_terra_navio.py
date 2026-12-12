"""Tanques › Resultados: de onde vem e para onde vai cada tanque (coluna Navio em Terra; coluna Terra em Navio). Dados fictícios.

O Navio do tanque terra: coleta -> viagem cadastrada (ou navio digitado, sem revisão) + o tanque da revisão ligado a ela.
O Terra do tanque do navio: o espelho, pela mesma ligação (app.navio_tt_ligacoes).
"""

from datetime import date

import pytest

SENHA = "Senha-de-teste-1"
DIA = date(2031, 5, 20)


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.destino", cargo="Analista")
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "analista.destino", "senha": SENHA}).status_code == 200


def _analise(con, coleta, frasco="Normal", sub="CT"):
    con.execute(
        """INSERT INTO analises (coleta_id, frasco, sub_analise, metodo, data_analise, pre_leitura_prevista, leitura_final_prevista, status)
           VALUES (%s, %s, %s, 'Profundidade', %s, NULL, %s, 'Aguardando Leitura Final')""",
        (coleta, frasco, sub, DIA, DIA),
    )


def _coleta(con, origem, tanque, tipo_tt=None, viagem=None, destino=None):
    if origem == "navio":
        nid = con.execute(
            "INSERT INTO navios (nome, viagem) VALUES ('NAVIO TESTE DEST', %s) ON CONFLICT (nome, viagem) DO UPDATE SET nome = EXCLUDED.nome RETURNING id",
            (f"v{viagem}",),
        ).fetchone()[0]
        return con.execute(
            "INSERT INTO coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id) VALUES ('navio', %s, %s, %s, %s) RETURNING id",
            (nid, tanque, DIA, viagem),
        ).fetchone()[0]
    if destino:  # navio + viagem digitada, sem revisão
        return con.execute(
            "INSERT INTO coletas (origem, tanque, data_coleta, tipo_tt, destino_navio_id, destino_viagem_texto) VALUES ('terra', %s, %s, 'definitivo', %s, '77') RETURNING id",
            (tanque, DIA, destino),
        ).fetchone()[0]
    return con.execute(
        "INSERT INTO coletas (origem, tanque, data_coleta, tipo_tt, navio_viagem_id) VALUES ('terra', %s, %s, %s, %s) RETURNING id",
        (tanque, DIA, tipo_tt, viagem),
    ).fetchone()[0]


@pytest.fixture
def cenario(conexao):
    quem = conexao.execute("INSERT INTO usuarios (telefone, nome, cargo) VALUES ('5500000009901', 'Fulano (teste)', 'Analista') RETURNING id").fetchone()[0]
    n1 = conexao.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO TESTE DEST') RETURNING id").fetchone()[0]
    n2 = conexao.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO TESTE SEM REV') RETURNING id").fetchone()[0]
    viagem = conexao.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, '501') RETURNING id", (n1,)).fetchone()[0]
    # duas revisões: a mais nova (2) tem o tanque 1C; a antiga (1) também, ligada a outro terra (não pode aparecer)
    rev = {}
    for numero in (1, 2):
        rid = conexao.execute(
            "INSERT INTO app.navio_revisoes (viagem_id, numero, data_revisao, atual, cadastrada_por) VALUES (%s, %s, current_date, %s, %s) RETURNING id",
            (viagem, numero, numero == 2, quem),
        ).fetchone()[0]
        rev[numero] = rid
        if numero == 1:
            conexao.execute("UPDATE app.navio_revisoes SET atual = false WHERE id = %s", (rid,))
    tq = {}
    for numero in (1, 2):
        for nome in ("1C", "2C"):
            tq[(numero, nome)] = conexao.execute(
                "INSERT INTO app.navio_revisao_tanques (revisao_id, tq_navio) VALUES (%s, %s) RETURNING id", (rev[numero], nome)
            ).fetchone()[0]
    # terra ligado a navio com revisão (tanque 1C) e mais um terra no mesmo 1C; outro terra só no 2C
    ta, tb, tc = (_coleta(conexao, "terra", t, "definitivo", viagem) for t in ("TA1", "TB1", "TC1"))
    t_sem_rev = _coleta(conexao, "terra", "TD1", destino=n2)
    t_sem_lig = _coleta(conexao, "terra", "TE1", "previa")
    t_antigo = _coleta(conexao, "terra", "TF1", "definitivo", viagem)
    lig = lambda rt, col: conexao.execute("INSERT INTO app.navio_tt_ligacoes (revisao_tanque_id, coleta_id, ligado_por) VALUES (%s, %s, %s)", (rt, col, quem))
    lig(tq[(2, "1C")], ta)
    lig(tq[(2, "1C")], tb)           # dois terra no mesmo tanque do navio
    lig(tq[(2, "2C")], tc)
    lig(tq[(1, "1C")], t_antigo)     # ligação da revisão velha: não vale
    # o tanque terra TA1 também ligado ao 2C: duas ligações para a mesma coleta, sem duplicar a linha
    lig(tq[(2, "2C")], ta)
    navio_1c = _coleta(conexao, "navio", "1C", viagem=viagem)
    navio_2c = _coleta(conexao, "navio", "2C", viagem=viagem)
    navio_3c = _coleta(conexao, "navio", "3C", viagem=viagem)  # sem ligação
    todas = [ta, tb, tc, t_sem_rev, t_sem_lig, t_antigo, navio_1c, navio_2c, navio_3c]
    for c in todas:
        _analise(conexao, c)
        _analise(conexao, c, "Stress")
    return dict(ta=ta, tb=tb, tc=tc, sem_rev=t_sem_rev, sem_lig=t_sem_lig, antigo=t_antigo, n1c=navio_1c, n2c=navio_2c, n3c=navio_3c)


def _linhas(cliente, origem, ids):
    r = cliente.get("/paginas/tanques", params={"origem": origem, "por_pagina": 200, "data_de": str(DIA), "data_ate": str(DIA)})
    assert r.status_code == 200, r.text
    corpo = r.json()
    return corpo["linhas"], {i: [l for l in corpo["linhas"] if l["coleta_id"] == i] for i in ids}


def test_tanques_terra_navio_e_tanque_de_destino(cliente, logado, cenario):
    linhas, por = _linhas(cliente, "Terra", [cenario["ta"], cenario["tb"], cenario["tc"], cenario["sem_rev"], cenario["sem_lig"]])
    # TA1 tem duas ligações (1C e 2C): as linhas não se multiplicam (uma por análise x frasco)
    assert len(por[cenario["ta"]]) == 2
    assert len(linhas) == len({(l["coleta_id"], l["frasco"], l["analise"], l["etapa"]) for l in linhas})
    ta = por[cenario["ta"]][0]
    assert ta["destino_navio"] == "NAVIO TESTE DEST" and ta["destino_tanque"] in ("1C", "2C") and not ta["destino_sem_revisao"]
    assert por[cenario["tb"]][0]["destino_tanque"] == "1C"
    assert por[cenario["tc"]][0]["destino_tanque"] == "2C"
    sr = por[cenario["sem_rev"]][0]
    assert sr["destino_navio"] == "NAVIO TESTE SEM REV" and sr["destino_tanque"] is None and sr["destino_sem_revisao"] is True
    sl = por[cenario["sem_lig"]][0]
    assert sl["destino_navio"] is None and sl["destino_tanque"] is None and sl["destino_sem_revisao"] is False


def test_tanques_navio_mostra_o_terra_que_encheu(cliente, logado, cenario):
    linhas, por = _linhas(cliente, "Navio", [cenario["n1c"], cenario["n2c"], cenario["n3c"]])
    assert all(l["origem"] == "Navio" for l in linhas)
    assert len(por[cenario["n1c"]]) == 2 and len(por[cenario["n2c"]]) == 2  # sem duplicar por causa das ligações
    assert por[cenario["n1c"]][0]["origem_terra"] == "TA1, TB1"            # dois terra, separados por vírgula; a revisão velha (TF1) não entra
    assert por[cenario["n2c"]][0]["origem_terra"] == "TA1, TC1"
    assert por[cenario["n3c"]][0]["origem_terra"] is None                  # sem ligação: a tela mostra "—"
    assert por[cenario["n1c"]][0]["navio"].startswith("NAVIO TESTE DEST")  # o navio do registro continua identificado


def test_tanques_navio_segue_igual_e_terra_nao_tem_origem_terra(cliente, logado, cenario, conexao):
    # as linhas do Tanques navio são as mesmas da view, sem perder nem ganhar nenhuma
    esperado = conexao.execute(
        "SELECT count(*) FROM bi.leituras_nfc WHERE origem = 'Navio' AND data_coleta = %s", (DIA,)
    ).fetchone()[0]
    linhas, _ = _linhas(cliente, "Navio", [])
    assert len(linhas) == esperado == 6
    terra = conexao.execute("SELECT count(*) FROM bi.leituras_nfc WHERE origem = 'Terra' AND data_coleta = %s", (DIA,)).fetchone()[0]
    assert len(_linhas(cliente, "Terra", [])[0]) == terra == 12
    assert all(l["origem_terra"] is None for l in _linhas(cliente, "Terra", [])[0])
    assert all(l["destino_navio"] is None for l in linhas)
