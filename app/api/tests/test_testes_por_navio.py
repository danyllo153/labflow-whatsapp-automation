"""N12 (P15): filtros navio e viagem nas páginas TAB e Coliformes. Só dado fictício; cada teste desfaz o que gravou.

O resultado traz as amostras da viagem ligadas por `navio_viagem_id` (131), as antigas sem ligação que batem por nome + viagem
(nome atual, nome antigo ou apelido) e as importadas por planilha; outra viagem do mesmo navio e outro navio não entram.
"""

from datetime import date
from io import BytesIO

import pytest
from openpyxl import load_workbook

SENHA = "Senha-de-teste-1"
DIA = date(2026, 6, 1)


@pytest.fixture
def logado(cliente, criar_pessoa):
    criar_pessoa(usuario="analista.teste", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "analista.teste", "senha": SENHA}).status_code == 200


@pytest.fixture
def cenario(conexao):
    """Dois navios, viagens 190 e 191 do primeiro e 190 do segundo; testes ligados, antigos e importados de cada um."""
    c = conexao
    quem = c.execute("INSERT INTO usuarios (telefone, nome, cargo) VALUES ('55000000009912', 'Ana Teste', 'Admin') RETURNING id").fetchone()[0]
    nav = c.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO EXEMPLO') RETURNING id").fetchone()[0]
    outro = c.execute("INSERT INTO app.navios_nossos (nome) VALUES ('NAVIO VIZINHO') RETURNING id").fetchone()[0]
    c.execute("INSERT INTO app.navio_nomes (navio_id, nome, ate) VALUES (%s, 'NAVIO ANTIGO', '2026-01-01')", (nav,))
    c.execute("INSERT INTO navio_apelidos (apelido, nome) VALUES ('EXEMPLO', 'NAVIO EXEMPLO')")

    def viag(n, v):
        return c.execute("INSERT INTO app.navio_viagens (navio_id, viagem) VALUES (%s, %s) RETURNING id", (n, v)).fetchone()[0]

    v190, v191, vz190 = viag(nav, "190"), viag(nav, "191"), viag(outro, "190")

    def embarque(nome, viagem, vid=None):
        n = c.execute("INSERT INTO navios (nome, viagem) VALUES (%s, %s) RETURNING id", (nome, viagem)).fetchone()[0]
        e = c.execute("INSERT INTO embarques (navio_id, linha, fase, navio_viagem_id) VALUES (%s, 1, 1, %s) RETURNING id", (n, vid)).fetchone()[0]
        return e, n

    def teste_embarque(emb):
        comp = c.execute("INSERT INTO compostas (embarque_id) VALUES (%s) RETURNING id", (emb,)).fetchone()[0]
        return c.execute(
            "INSERT INTO testes (tipo, composta_id, status, resultado, data_feito, feito_por) "
            "VALUES ('TAB', %s, 'Concluída', 'Negativo', %s, %s) RETURNING id",
            (comp, DIA, quem),
        ).fetchone()[0]

    def teste_coleta(nid, vid, tanque):
        col = c.execute(
            "INSERT INTO coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id) VALUES ('navio', %s, %s, %s, %s) RETURNING id",
            (nid, tanque, DIA, vid),
        ).fetchone()[0]
        return c.execute(
            "INSERT INTO testes (tipo, coleta_id, status, resultado, data_feito, feito_por) "
            "VALUES ('TAB', %s, 'Concluída', 'Negativo', %s, %s) RETURNING id",
            (col, DIA, quem),
        ).fetchone()[0]

    def importado(navio_fase, ref):
        imp = c.execute(
            "INSERT INTO app.importacoes_resultados (teste, linhas, importado_por) VALUES ('TAB', 1, %s) RETURNING id", (quem,)
        ).fetchone()[0]
        rid = c.execute(
            "INSERT INTO app.resultados_importados (importacao_id, teste, chave, linha, data_coleta, origem, referencia, navio_fase, alvo, resultado) "
            "VALUES (%s, 'TAB', %s, 2, %s, 'Embarque', %s, %s, 'Composta', 'Negativo') RETURNING id",
            (imp, f"chave {ref}", DIA, navio_fase, navio_fase),
        ).fetchone()[0]
        return -rid

    e1, n1 = embarque("NAVIO EXEMPLO", "190", v190)
    e2, _ = embarque("NAVIO EXEMPLO", "191", v191)
    e3, n3 = embarque("NAVIO EXEMPLO", "0190")  # antigo, sem ligação, zero à esquerda
    e4, _ = embarque("NAVIO ANTIGO", "190")  # antigo, sem ligação, pelo nome antigo
    e5, _ = embarque("NAVIO VIZINHO", "190", vz190)
    e6, _ = embarque("NAVIO VIZINHO", "191")  # outro navio, outra viagem
    e7, _ = embarque("NAVIO EXEMPLO", "192", v191)  # ligado à 191: nunca entra na 190
    # o texto diz 190, mas já está ligado à 191: não entra na 190 pelo nome
    e8 = c.execute("INSERT INTO embarques (navio_id, linha, fase, navio_viagem_id) VALUES (%s, 2, 1, %s) RETURNING id", (n1, v191)).fetchone()[0]
    return {
        "navio": nav, "outro": outro, "v190": v190, "v191": v191, "vz190": vz190,
        "ligado": teste_embarque(e1), "outra_viagem": teste_embarque(e2), "antigo_zero": teste_embarque(e3),
        "antigo_nome": teste_embarque(e4), "outro_navio": teste_embarque(e5), "outro_navio_191": teste_embarque(e6),
        "ligado_outra": teste_embarque(e7), "ligado_outra_190": teste_embarque(e8),
        "coleta_ligada": teste_coleta(n1, v190, "1C"), "coleta_antiga": teste_coleta(n1, None, "2C"),
        "coleta_outra": teste_coleta(n3, v191, "3C"),
        "imp_nome": importado("NAVIO EXEMPLO 190 L1 F1", "a"), "imp_apelido": importado("EXEMPLO 0190 L2 F1", "b"),
        "imp_outra": importado("NAVIO EXEMPLO 191 L1 F1", "c"), "imp_outro_navio": importado("NAVIO VIZINHO 190 L1 F1", "d"),
    }


def ids(cliente, **filtros):
    r = cliente.get("/paginas/testes", params={"teste": "TAB", "por_pagina": 200, **filtros})
    assert r.status_code == 200, r.text
    return {linha["teste_id"] for linha in r.json()["linhas"]}


def test_viagem_traz_ligadas_antigas_e_importadas(cliente, logado, cenario):
    c = cenario
    esperado = {c[k] for k in ("ligado", "antigo_zero", "antigo_nome", "coleta_ligada", "coleta_antiga", "imp_nome", "imp_apelido")}
    assert ids(cliente, viagem_id=c["v190"]) == esperado


def test_outra_viagem_do_mesmo_navio_nao_entra(cliente, logado, cenario):
    c = cenario
    achados = ids(cliente, viagem_id=c["v190"])
    for k in ("outra_viagem", "ligado_outra", "ligado_outra_190", "coleta_outra", "imp_outra", "outro_navio", "outro_navio_191", "imp_outro_navio"):
        assert c[k] not in achados, k
    assert ids(cliente, viagem_id=c["v191"]) == {c["outra_viagem"], c["ligado_outra"], c["ligado_outra_190"], c["coleta_outra"], c["imp_outra"]}


def test_so_o_navio_traz_todas_as_viagens_dele(cliente, logado, cenario):
    c = cenario
    todas = ids(cliente, navio_id=c["navio"])
    assert todas == ids(cliente, viagem_id=c["v190"]) | ids(cliente, viagem_id=c["v191"])
    assert c["outro_navio"] not in todas and c["imp_outro_navio"] not in todas
    assert ids(cliente, navio_id=c["outro"]) == {c["outro_navio"], c["imp_outro_navio"]}


def test_navio_e_viagem_juntos_e_navio_que_nao_e_da_viagem(cliente, logado, cenario):
    c = cenario
    assert ids(cliente, navio_id=c["navio"], viagem_id=c["v190"]) == ids(cliente, viagem_id=c["v190"])
    assert ids(cliente, navio_id=c["outro"], viagem_id=c["v190"]) == set()  # a viagem 190 é do outro navio cadastrado, não do vizinho


def test_sem_filtro_nada_muda_e_junta_com_os_outros_filtros(cliente, logado, cenario):
    c = cenario
    tudo = ids(cliente)
    assert c["ligado"] in tudo and c["outro_navio"] in tudo
    # a coleta do navio aparece como "Navio" (a view diz "Tank farm", o rótulo é corrigido na API)
    assert ids(cliente, viagem_id=c["v190"], origem="Navio") == {c["coleta_ligada"], c["coleta_antiga"]}
    assert ids(cliente, viagem_id=c["v190"], origem="Tank farm") == set()
    assert ids(cliente, viagem_id=c["v190"], resultado="Positivo") == set()
    assert ids(cliente, viagem_id=c["v190"], resultado="Negativo") == ids(cliente, viagem_id=c["v190"]) != set()
    assert ids(cliente, viagem_id=999999) == set()


def test_coliformes_nao_traz_tab_do_navio(cliente, logado, cenario):
    c = cenario
    r = cliente.get("/paginas/testes", params={"teste": "Coliformes", "viagem_id": c["v190"]})
    assert r.status_code == 200 and r.json()["total"] == 0


def test_parametro_invalido_e_recusado(cliente, logado):
    assert cliente.get("/paginas/testes", params={"viagem_id": "1; DROP TABLE testes"}).status_code == 422
    assert cliente.get("/paginas/testes", params={"navio_id": 0}).status_code == 422


def test_excel_respeita_o_filtro_e_diz_qual_navio(cliente, logado, cenario):
    c = cenario
    r = cliente.get("/paginas/testes/excel", params={"teste": "TAB", "viagem_id": c["v190"]})
    assert r.status_code == 200
    folha = load_workbook(BytesIO(r.content)).active
    texto = " ".join(str(cel.value) for linha in folha.iter_rows() for cel in linha if cel.value is not None)
    assert "NAVIO EXEMPLO" in texto and "190" in texto
    assert "NAVIO VIZINHO" not in texto
