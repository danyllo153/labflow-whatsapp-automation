"""Laudo do Recebimento FCOJ: "Editar" os campos de uma linha (14/12/2026; migration 158). Dados fictícios (navio/load de teste)."""

import io
from datetime import timedelta

import pytest
from pypdf import PdfReader

SENHA = "Senha-de-teste-1"
LAUDO = "recebimento-fcoj"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.campos"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def hoje(conexao):
    return conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]


def _registrar(cliente, load, dia, lotes="1", item="99903", fabrica="CON"):
    r = cliente.post("/analises/recebimento-fcoj/registrar", json={"load": load, "item": item, "fabrica": fabrica, "lotes": lotes, "data": str(dia), "previa": False, "compostas": ""})
    assert r.status_code == 200, r.text


def _lancar(cliente, lote_id, analise, resultado):
    r = cliente.post("/analises/recebimento-fcoj/lancar", json={"analise": analise, "itens": [{"recebimento_lote_id": lote_id, "resultado": resultado}], "previa": False})
    assert r.status_code == 200, r.text


def _linhas(cliente, pagina):
    r = cliente.get(f"/laudos/{LAUDO}/{pagina}/linhas")
    assert r.status_code == 200, r.text
    return r.json()


def _pagina_com(cliente, load):
    for p in cliente.get(f"/laudos/{LAUDO}").json()["paginas"]:
        if not p["impresso"] and any(l["textos"][0] == load for l in _linhas(cliente, p["id"])["linhas"]):
            return p["id"]
    raise AssertionError(f"nenhuma folha aberta com o load {load}")


def _linha(cliente, pagina, load, lote="1"):
    return next(l for l in _linhas(cliente, pagina)["linhas"] if l["textos"][0] == load and l["textos"][3] == lote)


def _texto_pdf(cliente, pagina):
    return PdfReader(io.BytesIO(cliente.get(f"/laudos/{LAUDO}/{pagina}/pdf").content)).pages[0].extract_text()


def _url(pagina, linha):
    return f"/laudos/{LAUDO}/{pagina}/linhas/{linha}"


def test_a_lista_diz_quais_campos_o_editar_abre(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98801", hoje - timedelta(days=2))
    corpo = _linhas(cliente, _pagina_com(cliente, "98801"))
    assert [(c["chave"], c["coluna"]) for c in corpo["campos"]] == [("numero", 0), ("fabrica", 1), ("item", 2), ("lote", 3), ("CT", 5), ("BL72", 6), ("BL120", 7)]
    assert cliente.get("/laudos/fluxo-laminar").json()["editar_linhas"] is False


def test_editar_load_lote_e_resultado_muda_o_registro_e_o_pdf(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98802", hoje - timedelta(days=2), lotes="1-2")
    pagina = _pagina_com(cliente, "98802")
    linha = _linha(cliente, pagina, "98802", "2")
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"numero": "98809", "lote": "7", "CT": "40", "BL72": "<10", "BL120": "0"}, "motivo": "digitei errado"})
    assert r.status_code == 200, r.text
    # o laudo mostra o que foi corrigido (o load vale para o load inteiro, como na tela Recebimento)
    novas = {(l["textos"][0], l["textos"][3]): l for l in r.json()["linhas"]}
    editada = novas[("98809", "7")]
    assert editada["textos"][5:8] == ["40", "<10", "<10"]  # 0 vira "<10" como no lançamento; "<10" imprime igual
    assert ("98802", "1") in novas or ("98809", "1") in novas
    assert conexao.execute("SELECT l.numero, r.lote FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id WHERE r.id = %s", (linha["id"],)).fetchone() == ("98809", 7)
    assert [tuple(x) for x in conexao.execute(
        "SELECT analise, sinal, valor FROM contagens WHERE recebimento_lote_id = %s ORDER BY analise", (linha["id"],)).fetchall()] == [("BL120", "<", 10), ("BL72", "<", 10), ("CT", "=", 40)]
    texto = _texto_pdf(cliente, pagina)
    assert "98809" in texto and "<10" in texto and "40" in texto
    # histórico: quem, quando, de/para (load, lote e uma linha por resultado)
    historico = conexao.execute(
        "SELECT tabela, motivo, quem, antes, depois FROM historico_alteracoes WHERE (tabela = 'recebimento_lotes' AND registro_id = %s) OR tabela = 'loads' OR (tabela = 'contagens' AND registro_id IN "
        "(SELECT id FROM contagens WHERE recebimento_lote_id = %s)) ORDER BY id", (linha["id"], linha["id"])).fetchall()
    assert {h[0] for h in historico} == {"loads", "recebimento_lotes", "contagens"} and len(historico) == 5
    assert all(h[1] == "digitei errado" and h[2] is not None for h in historico)
    lote_h = next(h for h in historico if h[0] == "recebimento_lotes")
    assert lote_h[3] == {"lote": 2} and lote_h[4] == {"lote": 7}


def test_corrigir_resultado_existente_guarda_de_para(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98803", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98803")
    linha = _linha(cliente, pagina, "98803")
    _lancar(cliente, linha["id"], "CT", "<10")
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": ">300"}})
    assert r.status_code == 200, r.text
    assert next(l for l in r.json()["linhas"] if l["id"] == linha["id"])["textos"][5] == ">300"
    antes, depois, motivo = conexao.execute("SELECT antes, depois, motivo FROM historico_alteracoes WHERE tabela = 'contagens' ORDER BY id DESC LIMIT 1").fetchone()
    assert antes == {"analise": "CT", "sinal": "<", "valor": 10} and depois == {"analise": "CT", "sinal": ">", "valor": 300}
    assert motivo == "Editar linhas do laudo"


def test_resultado_vazio_continua_vazio_e_nunca_vira_zero(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98804", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98804")
    linha = _linha(cliente, pagina, "98804")
    _lancar(cliente, linha["id"], "BL72", "12")
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": "", "BL72": "", "numero": "98804"}})
    assert r.status_code == 200, r.text  # CT já vazio: nada a fazer; BL72 limpo
    assert next(l for l in r.json()["linhas"] if l["id"] == linha["id"])["textos"][5:8] == ["", "", ""]
    assert conexao.execute("SELECT count(*) FROM contagens WHERE recebimento_lote_id = %s", (linha["id"],)).fetchone()[0] == 0
    # tudo igual ao que está: nada mudou
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": ""}})
    assert r.status_code == 422 and "Nada mudou" in r.json()["detail"]


def test_resultado_invalido_e_campo_vazio_ou_estranho_sao_recusados(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98805", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98805")
    linha = _linha(cliente, pagina, "98805")
    url = _url(pagina, linha["id"])
    assert cliente.put(url, json={"campos": {"CT": "abc"}}).status_code == 422
    assert cliente.put(url, json={"campos": {"numero": "  "}}).status_code == 422
    assert cliente.put(url, json={"campos": {"data": "2026-01-01"}}).status_code == 422  # a data tem o "Mudar data"
    assert cliente.put(url, json={"campos": {"fabrica": "XYZ"}}).status_code == 422  # a regra do Recebimento: seis fábricas
    assert cliente.put(url, json={"campos": {"lote": "0"}}).status_code == 422
    assert cliente.put(url, json={"campos": {}}).status_code == 422


def test_load_que_ja_existe_e_lote_repetido_sao_recusados(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98806", hoje - timedelta(days=2), lotes="1-2")
    _registrar(cliente, "98807", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98806")
    linha = _linha(cliente, pagina, "98806", "1")
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"numero": "98807"}})
    assert r.status_code == 422 and "existe o load 98807" in r.json()["detail"]
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"lote": "2"}})
    assert r.status_code == 422 and "já tem o lote 2" in r.json()["detail"]
    # tudo ou nada: a recusa não deixa meia edição (o resultado do mesmo pedido não grava)
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": "5", "lote": "2"}})
    assert r.status_code == 422
    assert _linha(cliente, pagina, "98806", "1")["textos"][5] == ""


def test_fabrica_vale_para_o_load_inteiro(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98808", hoje - timedelta(days=2), lotes="1-2")
    pagina = _pagina_com(cliente, "98808")
    linha = _linha(cliente, pagina, "98808", "1")
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"fabrica": "aqa", "item": "99904"}})
    assert r.status_code == 200, r.text
    assert {tuple(l["textos"][1:3]) for l in r.json()["linhas"] if l["textos"][0] == "98808"} == {("AQA", "99904")}


def test_folha_finalizada_da_409_e_o_banco_tambem_recusa(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98810", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98810")
    linha = _linha(cliente, pagina, "98810")
    assert cliente.post(f"/laudos/{LAUDO}/{pagina}/finalizar").status_code == 200
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": "5"}})
    assert r.status_code == 409
    # sem passar pela API: a função do banco também recusa
    uid = conexao.execute("SELECT usuario_id FROM app.credenciais WHERE usuario = 'analista.campos'").fetchone()[0]
    import psycopg
    with pytest.raises(psycopg.errors.RaiseException, match="finalizada"):
        with conexao.transaction():
            conexao.execute("SELECT app.laudo_editar_linha(%s, 'recebimento_lotes', %s, '{\"CT\": {\"sinal\": \"=\", \"valor\": 5}}'::jsonb)", (uid, linha["id"]))


def test_load_com_outro_lote_em_folha_finalizada_nao_muda(cliente, logado, hoje, conexao):
    logado()
    _registrar(cliente, "98811", hoje - timedelta(days=3))
    pagina = _pagina_com(cliente, "98811")
    assert cliente.post(f"/laudos/{LAUDO}/{pagina}/finalizar").status_code == 200
    _registrar(cliente, "98811", hoje - timedelta(days=2), lotes="2", item="99903")  # lote novo do mesmo load, em folha aberta
    aberta = _pagina_com(cliente, "98811")
    assert aberta != pagina
    linha = _linha(cliente, aberta, "98811", "2")
    r = cliente.put(_url(aberta, linha["id"]), json={"campos": {"numero": "98812"}})
    assert r.status_code == 422 and "Recebimento FCOJ" in r.json()["detail"] and "finalizado" in r.json()["detail"]
    assert cliente.put(_url(aberta, linha["id"]), json={"campos": {"CT": "3"}}).status_code == 200  # só o resultado desta linha pode


def test_consultor_da_403_e_linha_de_outra_folha_ou_laudo_da_404(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98813", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98813")
    linha = _linha(cliente, pagina, "98813")
    corpo = {"campos": {"CT": "5"}}
    assert cliente.put(_url(pagina, 999999), json=corpo).status_code == 404  # id que não é da folha (IDOR)
    assert cliente.put(_url(pagina + 999, linha["id"]), json=corpo).status_code == 404
    assert cliente.put(f"/laudos/recebimento-nfc/{pagina}/linhas/{linha['id']}", json=corpo).status_code == 404  # laudo errado
    assert cliente.put(f"/laudos/fluxo-laminar/1/linhas/{linha['id']}", json=corpo).status_code == 404  # laudo sem edição
    logado("Consultor")
    assert cliente.put(_url(pagina, linha["id"]), json=corpo).status_code == 403
    assert cliente.put(_url(pagina, linha["id"]), json=corpo).status_code != 200


def test_linha_de_outra_folha_do_mesmo_laudo_da_404(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98814", hoje - timedelta(days=3))
    primeira = _pagina_com(cliente, "98814")
    assert cliente.post(f"/laudos/{LAUDO}/{primeira}/finalizar").status_code == 200
    _registrar(cliente, "98815", hoje - timedelta(days=2))
    outra = _pagina_com(cliente, "98815")
    linha_da_outra = _linha(cliente, outra, "98815")
    # pede a linha da folha B dentro da folha A (finalizada) e dentro de uma aberta que não a contém
    assert cliente.put(_url(primeira, linha_da_outra["id"]), json={"campos": {"CT": "5"}}).status_code in (404, 409)
    assert _linha(cliente, outra, "98815")["textos"][5] == ""


def _finalizada_com_teste(conexao, laudo, tipo, load_id, lote_id, hoje):
    """Uma folha FINALIZADA de outro laudo (TAB, Coliformes ou Howard) com um teste da composta do load (direto no banco)."""
    comp = conexao.execute("INSERT INTO compostas (load_id) VALUES (%s) RETURNING id", (load_id,)).fetchone()[0]
    conexao.execute("INSERT INTO composta_lotes (composta_id, recebimento_lote_id) VALUES (%s, %s)", (comp, lote_id))
    teste = conexao.execute(
        "INSERT INTO testes (tipo, composta_id, status, data_feito) VALUES (%s, %s, 'No caldo', %s) RETURNING id", (tipo, comp, hoje)).fetchone()[0]
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo, impresso_por, impresso_em) VALUES (%s, (SELECT min(id) FROM usuarios), now()) RETURNING id", (laudo,)).fetchone()[0]
    conexao.execute("INSERT INTO app.laudo_linhas (laudo, ref, pagina_id) VALUES (%s, %s, %s)", (laudo, str(teste), pagina))


@pytest.mark.parametrize("laudo,tipo,nome", [("tab", "TAB", "TAB"), ("coliformes", "COLIFORMES", "Coliformes"), ("howard", "HOWARD", "Howard")])
def test_folha_finalizada_de_tab_coliformes_howard_trava_load_lote_e_resultado(cliente, logado, hoje, conexao, laudo, tipo, nome):
    logado()
    _registrar(cliente, "98820", hoje - timedelta(days=2), lotes="1-2")
    pagina = _pagina_com(cliente, "98820")
    linha = _linha(cliente, pagina, "98820", "1")
    outra = _linha(cliente, pagina, "98820", "2")
    load_id = conexao.execute("SELECT load_id FROM recebimento_lotes WHERE id = %s", (linha["id"],)).fetchone()[0]
    _finalizada_com_teste(conexao, laudo, tipo, load_id, linha["id"], hoje)
    for campos in ({"numero": "98821"}, {"fabrica": "AQA"}, {"lote": "9"}, {"CT": "5"}):
        r = cliente.put(_url(pagina, linha["id"]), json={"campos": campos})
        assert r.status_code == 422 and nome in r.json()["detail"] and "finalizado" in r.json()["detail"], (campos, r.text)
    # o lote 2 não está em composta nenhuma: o resultado dele pode, mas load/item/fábrica (o load inteiro) não
    assert cliente.put(_url(pagina, outra["id"]), json={"campos": {"CT": "5"}}).status_code == 200
    assert cliente.put(_url(pagina, outra["id"]), json={"campos": {"fabrica": "AQA"}}).status_code == 422
    assert conexao.execute("SELECT count(*) FROM contagens WHERE recebimento_lote_id = %s", (linha["id"],)).fetchone()[0] == 0


def test_folha_de_incubacao_finalizada_do_dia_trava_o_resultado(cliente, logado, hoje, conexao):
    logado()
    dia = hoje - timedelta(days=2)
    _registrar(cliente, "98822", dia)
    pagina = _pagina_com(cliente, "98822")
    linha = _linha(cliente, pagina, "98822")
    inc = conexao.execute("INSERT INTO app.paginas_laudo (laudo, impresso_por, impresso_em) VALUES ('incubacao', (SELECT min(id) FROM usuarios), now()) RETURNING id").fetchone()[0]
    conexao.execute("INSERT INTO app.incubacao_dias (dia, pagina_id, bloco, blocos) VALUES (%s, %s, 0, 1)", (dia, inc))
    r = cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": "5"}})
    assert r.status_code == 422 and "Incubação" in r.json()["detail"]


def test_campo_longo_da_422(cliente, logado, hoje):
    logado()
    _registrar(cliente, "98823", hoje - timedelta(days=2))
    pagina = _pagina_com(cliente, "98823")
    linha = _linha(cliente, pagina, "98823")
    assert cliente.put(_url(pagina, linha["id"]), json={"campos": {"numero": "9" * 5000}}).status_code == 422
    assert cliente.put(_url(pagina, linha["id"]), json={"campos": {"CT": "1" * 21}}).status_code == 422
