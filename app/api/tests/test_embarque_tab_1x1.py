"""149: no Embarque FCOJ a mesma amostra pode estar em compostas de análises diferentes (TAB 1x1 + Coliformes/Howard em grupos de 5).
Só dados fictícios."""

import pytest

from tests.test_apps_analise import _confirmar, hoje, logado  # noqa: F401  (fixtures e ajuda da tela)
from tests.test_embarque_sugestao_revisao import _destino, _tanque

NAVIO = "NAVIO TESTE A 190"
COMPOSTAS = "/analises/embarque/compostas"
SUGERIDAS = "/analises/embarque/compostas-sugeridas"
SUGESTAO = "/analises/embarque/sugestao-analises"


def _registrar(cliente, hoje, amostras="1-12", navio=NAVIO, linha=2, fase=2):
    r = cliente.post("/analises/embarque/registrar", json={"navio": navio, "linha": linha, "fase": fase, "load": "98801", "item": "99902",
                                                              "amostras": amostras, "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text


def _base(linha=2, fase=2, navio=NAVIO):
    return {"navio": navio, "linha": linha, "fase": fase}


def _revisao_tab_individual(conexao, com_revisao):
    vid = com_revisao("NAVIO TESTE A", "190")
    _tanque(conexao, vid, "1C", "2548", _destino(conexao, "DESTINO EUROPA", tab=True), 2, "2")
    _tanque(conexao, vid, "2C", "2549", _destino(conexao, "DESTINO EUA", grupo="EUA"), 2, "2")
    return vid


def test_tab_1x1_e_coliformes_de_5_nas_mesmas_amostras(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, hoje, "1-6")
    previa, feito = _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-5)(6)", "coliformes": True, "tab_1x1": "1-6"})
    assert feito["dados"]["criadas"] == 8 and len(feito["dados"]["conjuntos"]) == 2
    assert "Vão esperar: Coliformes." in feito["texto"] and "Vão esperar: TAB." in feito["texto"]
    recentes = [c for c in cliente.get("/analises/embarque/compostas-recentes").json() if "NAVIO TESTE A 190" in c["alvo"]]
    assert sorted((c["tab"], c["coliformes"]) for c in recentes) == [(False, True)] * 2 + [(True, False)] * 6
    amostras = cliente.get("/analises/embarque/amostras", params={"busca": NAVIO}).json()
    assert all(len(a["compostas"]) == 2 and a["composta"] == a["compostas"][0] for a in amostras) and len(amostras) == 6
    # cada composta de TAB tem 1 amostra; as de Coliformes, 5 e 1
    tamanhos = conexao.execute("SELECT count(*) FROM composta_lotes WHERE composta_id = ANY(%s) GROUP BY composta_id ORDER BY 1", (feito["dados"]["ids"],)).fetchall()
    assert sorted(t for (t,) in tamanhos) == [1] * 7 + [5]


def test_duas_compostas_de_tab_na_mesma_amostra_sao_recusadas(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, hoje, "1-3")
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1-3"})
    r = cliente.post(COMPOSTAS, json={**_base(), "grupos": "(1-3)", "tab": True, "coliformes": False, "previa": False})
    assert r.status_code == 422 and "A1" in r.json()["detail"] and "TAB" in r.json()["detail"], r.text
    r = cliente.post(COMPOSTAS, json={**_base(), "tab_1x1": "2", "previa": False})
    assert r.status_code == 422, r.text
    assert conexao.execute("SELECT count(*) FROM composta_lotes cl JOIN embarque_amostras ea ON ea.id = cl.embarque_amostra_id "
                           "JOIN embarques e ON e.id = ea.embarque_id JOIN navios n ON n.id = e.navio_id WHERE n.nome = 'NAVIO TESTE A'").fetchone()[0] == 3
    # na mesma gravação: amostra em TAB nos grupos e na lista 1x1
    r = cliente.post(COMPOSTAS, json={**_base(linha=3), "grupos": "(1-2)", "tab": True, "tab_1x1": "1", "previa": True})
    assert r.status_code == 422


def test_coliformes_duas_vezes_na_mesma_amostra_tambem_e_recusado(cliente, logado, hoje):
    logado()
    _registrar(cliente, hoje, "1-4")
    _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-2)"})
    r = cliente.post(COMPOSTAS, json={**_base(), "grupos": "(2-4)", "previa": False})
    assert r.status_code == 422 and "A2" in r.json()["detail"] and "Coliformes" in r.json()["detail"], r.text
    # nenhuma composta ficou para trás (tudo ou nada)
    assert cliente.get(SUGERIDAS, params={**_base(), "analise": "COLIFORMES"}).json()["grupos"] == ["3-4"]


def test_marcar_tab_numa_composta_que_repete_tab_da_amostra_da_409(cliente, logado, hoje):
    logado()
    _registrar(cliente, hoje, "1-2")
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1-2"})
    _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-2)"})
    grande = [c for c in cliente.get("/analises/embarque/compostas-recentes").json() if "(1-2)" in c["alvo"]][0]
    r = cliente.put(f"/analises/compostas/{grande['composta_id']}/testes", json={"tab": True, "coliformes": True, "howard": False})
    assert r.status_code == 409 and "TAB" in r.json()["detail"], r.text
    # e a marca antiga continua valendo
    r = cliente.put(f"/analises/compostas/{grande['composta_id']}/testes", json={"tab": False, "coliformes": True, "howard": True})
    assert r.status_code == 200


def test_sugeridas_por_analise_tab_um_por_amostra_e_coliformes_de_5(cliente, logado, hoje):
    logado()
    _registrar(cliente, hoje, "1-12")
    padrao = cliente.get(SUGERIDAS, params=_base()).json()
    assert padrao["grupos"] == ["1-5", "6-10", "11-12"] and padrao["analise"] == "COLIFORMES" and not padrao["individual"]
    tab = cliente.get(SUGERIDAS, params={**_base(), "analise": "TAB"}).json()
    assert tab["grupos"] == [str(n) for n in range(1, 13)] and tab["individual"] and tab["texto"].startswith("(1)(2)(3)")
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1-4"})  # TAB 1x1 das 4 primeiras: não tira nada do Coliformes
    assert cliente.get(SUGERIDAS, params=_base()).json()["grupos"] == ["1-5", "6-10", "11-12"]
    assert cliente.get(SUGERIDAS, params={**_base(), "analise": "TAB"}).json()["grupos"] == [str(n) for n in range(5, 13)]
    assert cliente.get(SUGERIDAS, params={**_base(), "analise": "XIS"}).status_code == 422


def test_sugestao_do_destino_tab_individual_devolve_os_dois_conjuntos(cliente, logado, hoje, conexao, com_revisao):
    logado()
    _revisao_tab_individual(conexao, com_revisao)
    _registrar(cliente, hoje, "1-7")
    r = cliente.get(SUGESTAO, params={"navio": NAVIO, "linha": 2, "fase": 2}).json()
    assert r["tab"] and r["tab_1x1"] == ["1", "2", "3", "4", "5", "6", "7"] and r["texto_tab_1x1"] == "(1)(2)(3)(4)(5)(6)(7)"
    assert r["grupos_coliformes_howard"] == ["1-5", "6-7"] and r["texto_grupos"] == "(1-5)(6-7)"
    # a pessoa cria os dois conjuntos de uma vez com o que a sugestão devolveu
    _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": r["texto_grupos"], "howard": True, "tab_1x1": ",".join(r["tab_1x1"])})
    r = cliente.get(SUGESTAO, params={"navio": NAVIO, "linha": 2, "fase": 2}).json()
    assert r["tab_1x1"] == [] and r["grupos_coliformes_howard"] == [] and r["registradas"] == 7


def test_destino_sem_tab_individual_continua_como_antes(cliente, logado, hoje, conexao, com_revisao):
    logado()
    vid = com_revisao("NAVIO TESTE A", "190")
    _tanque(conexao, vid, "1C", "2548", _destino(conexao, "DESTINO LISO"), 2, "2")
    _registrar(cliente, hoje, "1-6")
    r = cliente.get(SUGESTAO, params={"navio": NAVIO, "linha": 2, "fase": 2}).json()
    assert r["encontrada"] and not r["tab"] and r["tab_1x1"] == [] and r["grupos_coliformes_howard"] == [] and r["texto_grupos"] == ""
    _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-5)(6)"})
    assert cliente.get(SUGERIDAS, params=_base()).json()["grupos"] == []
    assert cliente.post(COMPOSTAS, json={**_base(), "grupos": "(1)", "previa": False}).status_code == 422  # a regra de antes: Coliformes 1x
    assert cliente.post(COMPOSTAS, json={**_base()}).status_code == 422  # nem grupos nem tab_1x1


def test_o_banco_nao_deixa_amostra_em_duas_compostas_com_a_mesma_analise(cliente, logado, hoje, conexao):
    """Vale para qualquer caminho (SQL direto, bot): a regra está no banco, não só na API."""
    logado()
    _registrar(cliente, hoje, "1-2")
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1"})
    am = conexao.execute("SELECT a.id FROM embarque_amostras a WHERE a.numero = 1 ORDER BY a.id DESC LIMIT 1").fetchone()[0]
    em = conexao.execute("SELECT embarque_id FROM embarque_amostras WHERE id = %s", (am,)).fetchone()[0]
    nova = conexao.execute("INSERT INTO compostas (embarque_id) VALUES (%s) RETURNING id", (em,)).fetchone()[0]
    conexao.execute("INSERT INTO app.compostas_testes (composta_id, tab, coliformes, howard) VALUES (%s, true, false, false)", (nova,))
    with pytest.raises(Exception, match="mesma análise"):
        conexao.execute("INSERT INTO composta_lotes (composta_id, embarque_amostra_id) VALUES (%s, %s)", (nova, am))
    conexao.rollback()


def test_tab_registrado_num_grupo_de_coliformes_que_repete_o_tab_da_amostra_e_recusado(cliente, logado, hoje, conexao):
    """Segurança: a regra também vale ao gravar em `testes` (as funções de TAB/Howard aceitam qualquer composta)."""
    logado()
    _registrar(cliente, hoje, "1-5")
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1-5"})
    _, feito = _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-5)"})
    grupo = feito["dados"]["ids"][0]
    r = cliente.post("/analises/testes/feito", json={"tipo": "TAB", "composta_ids": [grupo], "data": str(hoje), "previa": False})
    assert r.status_code == 422 and "também faz TAB" in r.json()["detail"], r.text
    assert conexao.execute("SELECT count(*) FROM testes WHERE composta_id = %s", (grupo,)).fetchone()[0] == 0
    # o TAB na composta 1x1 (que é a dele) segue valendo
    um_a_um = [c for c in cliente.get("/analises/testes/compostas", params={"tipo": "TAB"}).json() if "NAVIO TESTE A 190" in c["alvo"]]
    r = cliente.post("/analises/testes/feito", json={"tipo": "TAB", "composta_ids": [um_a_um[0]["composta_id"]], "data": str(hoje), "previa": False})
    assert r.status_code == 200, r.text


def _lixeira_cenario(cliente, hoje, conexao):
    _registrar(cliente, hoje, "1-3")
    _, tab = _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1"})
    _, col = _confirmar(cliente, COMPOSTAS, {**_base(), "grupos": "(1-3)"})
    quem = conexao.execute("SELECT min(id) FROM usuarios").fetchone()[0]
    return tab["dados"]["ids"][0], col["dados"]["ids"][0], quem


def test_lixeira_restaura_composta_de_tab_1x1_sem_conflito(cliente, logado, hoje, conexao):
    logado()
    tab, col, quem = _lixeira_cenario(cliente, hoje, conexao)
    lix = conexao.execute("SELECT app.lixeira_excluir('compostas', %s, %s)", (tab, quem)).fetchone()[0]
    assert conexao.execute("SELECT count(*) FROM compostas WHERE id = %s", (tab,)).fetchone()[0] == 0
    conexao.execute("SELECT app.lixeira_restaurar(%s, %s)", (lix, quem))
    assert conexao.execute("SELECT count(*) FROM composta_lotes WHERE composta_id = %s", (tab,)).fetchone()[0] == 1
    assert conexao.execute("SELECT tab, coliformes FROM app.compostas_testes WHERE composta_id = %s", (tab,)).fetchone() == (True, False)


def test_lixeira_recusa_restaurar_quando_ja_ha_outra_composta_com_a_mesma_analise(cliente, logado, hoje, conexao):
    logado()
    tab, col, quem = _lixeira_cenario(cliente, hoje, conexao)
    lix = conexao.execute("SELECT app.lixeira_excluir('compostas', %s, %s)", (tab, quem)).fetchone()[0]
    _confirmar(cliente, COMPOSTAS, {**_base(), "tab_1x1": "1"})  # alguém refez o TAB da A1 enquanto isso
    with pytest.raises(Exception, match="mesma análise|outra composta"):
        conexao.execute("SELECT app.lixeira_restaurar(%s, %s)", (lix, quem))
    conexao.rollback()
