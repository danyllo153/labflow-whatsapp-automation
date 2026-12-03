"""Tanquinhos de FCOJ (Bomba 0 a 5, com Swab) e o laudo deles (pedidos P18 e P19, migration 124).

Os limites daqui são FICTÍCIOS e entram só nos testes (a tabela real nasce vazia; o Admin digita os valores no app).
"""

import io
from datetime import date, datetime
from decimal import Decimal

import psycopg
import pytest
from pypdf import PdfReader

from labflow_api import rotas_turno
from labflow_api.rotas_fcoj_micro import classificar, limite_em, resumo
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"
D = Decimal


@pytest.fixture(autouse=True)
def hoje(monkeypatch):
    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2026, 12, 2, 10, 0, tzinfo=FUSO))


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


@pytest.fixture
def limites(conexao):
    """Põe limites fictícios de uma análise: {(parametro, nivel): valor} a partir de uma vigência."""

    def _por(analise, valores, vigencia="2026-01-01"):
        for (parametro, nivel), valor in valores.items():
            conexao.execute(
                "INSERT INTO app.limites_fcoj_micro (analise, parametro, nivel, valor, vigencia) VALUES (%s, %s, %s, %s, %s)",
                (analise, parametro, nivel, valor, vigencia),
            )

    return _por


# --- regra pura (não precisa de banco) ---------------------------------------------------------------------------------


def test_classificar_abaixo_do_alerta_entre_alerta_e_acao_e_acima():
    assert classificar(D(5), D(7), D(13)) == "ok"
    assert classificar(D(7), D(7), D(13)) == "ok"  # igual não passa
    assert classificar(D(11), D(7), D(13)) == "alerta"
    assert classificar(D(13), D(7), D(13)) == "alerta"
    assert classificar(D("13.01"), D(7), D(13)) == "acao"


def test_sem_limite_nao_pinta_e_sem_resultado_fica_pendente():
    assert classificar(D(999), None, None) == "sem_limite"
    assert classificar(None, D(7), D(13)) == "pendente"
    assert classificar(D(11), None, D(13)) == "ok"  # só a ação cadastrada
    assert classificar(D(21), None, D(13)) == "acao"


def test_resumo_da_linha_e_o_pior_dos_parametros():
    assert resumo(["ok", "acao"]) == "acao"
    assert resumo(["pendente", "alerta"]) == "alerta"
    assert resumo(["sem_limite", "ok"]) == "ok"
    assert resumo(["pendente", "pendente"]) == "pendente"


def test_limite_vale_da_vigencia_em_diante_e_o_antigo_fica_no_historico():
    hist = {("ct", "alerta"): [(date(2026, 1, 1), D(7)), (date(2026, 6, 1), D(47))]}
    assert limite_em(hist, "ct", "alerta", date(2025, 12, 31)) is None
    assert limite_em(hist, "ct", "alerta", date(2026, 5, 31)) == D(7)
    assert limite_em(hist, "ct", "alerta", date(2026, 6, 1)) == D(47)
    assert limite_em(hist, "bl", "alerta", date(2026, 6, 1)) is None


# --- rotas -------------------------------------------------------------------------------------------------------------


def _coleta(cliente, bombas=((0, False), (1, True), (2, False)), previa=False, dia="2026-12-01"):
    corpo = {"coletado_em": dia, "bombas": [{"bomba": b, "swab": s} for b, s in bombas], "previa": previa}
    return cliente.post("/fcoj-micro/tanquinhos", json=corpo)


def _resultados(cliente, bomba_id, **campos):
    return cliente.put(f"/fcoj-micro/tanquinhos/bombas/{bomba_id}", json=campos)


def test_registra_as_bombas_marcadas_com_swab_e_a_previa_nao_grava(cliente, logado):
    logado()
    previa = _coleta(cliente, previa=True).json()
    assert previa["id"] is None and [b["nome"] for b in previa["bombas"]] == ["Bomba 0", "Bomba 1", "Bomba 2"]
    assert cliente.get("/fcoj-micro/tanquinhos").json()["coletas"] == []
    c = _coleta(cliente).json()
    assert [(b["nome"], b["lote"], b["swab"]) for b in c["bombas"]] == [("Bomba 0", "B Ø", False), ("Bomba 1", "B I", True), ("Bomba 2", "B II", False)]
    lista = cliente.get("/fcoj-micro/tanquinhos").json()
    assert lista["pode_lancar"] and len(lista["coletas"]) == 1 and lista["coletas"][0]["bombas"][1]["swab"] is True


def test_sem_limite_cadastrado_nao_pinta_nem_de_verde_nem_de_vermelho(cliente, logado):
    logado()
    c = _coleta(cliente, [(0, False)]).json()
    lista = _resultados(cliente, c["bombas"][0]["id"], ct48=999999, bl72=999999).json()
    bomba = lista["coletas"][0]["bombas"][0]
    assert bomba["situacao"] == "sem_limite" and bomba["texto"] == "Sem limite cadastrado"
    assert lista["tem_limites"] is False


def test_tanquinho_abaixo_do_alerta_entre_alerta_e_acao_e_acima(cliente, logado, limites):
    limites("tanquinho", {("ct", "alerta"): 47, ("ct", "acao"): 91, ("bl", "alerta"): 7, ("bl", "acao"): 13})
    logado()
    ids = [b["id"] for b in _coleta(cliente, [(0, False), (1, False), (2, False)]).json()["bombas"]]
    _resultados(cliente, ids[0], ct48=40, bl72=5)
    _resultados(cliente, ids[1], ct48=60, bl72=5)
    lista = _resultados(cliente, ids[2], ct48=60, bl72=5, bl120=21).json()
    b = {x["bomba"]: x for x in lista["coletas"][0]["bombas"]}
    assert b[0]["situacao"] == "ok"
    assert b[1]["situacao"] == "alerta" and b[1]["ct_situacao"] == "alerta" and b[1]["bl72_situacao"] == "ok"
    assert b[2]["situacao"] == "acao" and b[2]["bl120_situacao"] == "acao" and b[2]["texto"] == "Passou da ação"


def test_com_swab_marcado_valem_os_limites_do_swab_srk(cliente, logado, limites):
    limites("tanquinho", {("ct", "alerta"): 47, ("ct", "acao"): 91})
    limites("swab_srk", {("ct", "alerta"): 7, ("ct", "acao"): 13})
    logado()
    ids = [b["id"] for b in _coleta(cliente, [(0, False), (1, True)]).json()["bombas"]]
    _resultados(cliente, ids[0], ct48=21)
    lista = _resultados(cliente, ids[1], ct48=21).json()
    b = {x["bomba"]: x for x in lista["coletas"][0]["bombas"]}
    assert b[0]["situacao"] == "ok"  # 21 está abaixo do alerta do tanquinho
    assert b[1]["situacao"] == "acao" and b[1]["texto"] == "Passou do limite"  # e acima do limite do Swab SRK


def test_a_vigencia_vale_pela_data_da_coleta(cliente, logado, limites):
    limites("tanquinho", {("ct", "alerta"): 47, ("ct", "acao"): 91}, "2026-01-01")
    limites("tanquinho", {("ct", "alerta"): 371, ("ct", "acao"): 733}, "2026-11-15")
    logado()
    velha = _coleta(cliente, [(0, False)], dia="2026-11-01").json()["bombas"][0]["id"]
    nova = _coleta(cliente, [(0, False)], dia="2026-11-20").json()["bombas"][0]["id"]
    _resultados(cliente, velha, ct48=301)
    lista = _resultados(cliente, nova, ct48=301).json()
    por_dia = {c["coletado_em"]: c["bombas"][0]["situacao"] for c in lista["coletas"]}
    assert por_dia == {"2026-11-01": "acao", "2026-11-20": "ok"}


@pytest.mark.parametrize(
    "corpo",
    [{"bombas": []}, {"bombas": [{"bomba": 6}]}, {"bombas": [{"bomba": -1}]}, {"bombas": [{"bomba": 1}, {"bomba": 1}]},
     {"coletado_em": "2026-12-03"}, {"coletado_em": "2020-01-01"}],
)
def test_coleta_invalida_e_recusada(cliente, logado, corpo):
    logado()
    base = {"coletado_em": "2026-12-01", "bombas": [{"bomba": 0}], "previa": False}
    assert cliente.post("/fcoj-micro/tanquinhos", json={**base, **corpo}).status_code == 422
    assert cliente.get("/fcoj-micro/tanquinhos").json()["coletas"] == []


@pytest.mark.parametrize("campos", [{"ct48": -1}, {"bl72": -0.5}, {"bl120": "abc"}, {}])
def test_resultado_invalido_e_recusado(cliente, logado, campos):
    logado()
    bid = _coleta(cliente, [(0, False)]).json()["bombas"][0]["id"]
    assert _resultados(cliente, bid, **campos).status_code == 422


@pytest.mark.parametrize("digitado,sinal,valor", [("<10", "<", 10), ("< 10", "<", 10), (">300", ">", 300), ("10", "=", 10), ("1,5", "=", 1.5)])
def test_aceita_menor_que_e_maior_que_e_guarda_o_sinal(cliente, logado, digitado, sinal, valor):
    logado()
    bid = _coleta(cliente, [(0, False)]).json()["bombas"][0]["id"]
    r = _resultados(cliente, bid, ct48=digitado)
    assert r.status_code == 200
    b = r.json()["coletas"][0]["bombas"][0]
    assert b["ct48"] == valor
    assert b["ct48_sinal"] == (None if sinal == "=" else sinal)
    assert _resultados(cliente, bid, ct48="<1").status_code == 409  # não troca o que já está gravado


@pytest.mark.parametrize("campos", [{"ct48": "abc"}, {"bl72": "<"}, {"bl120": "<-5"}, {"ct48": "<<10"}])
def test_sinal_mal_escrito_e_recusado(cliente, logado, campos):
    logado()
    bid = _coleta(cliente, [(0, False)]).json()["bombas"][0]["id"]
    assert _resultados(cliente, bid, **campos).status_code == 422


def test_menor_que_nunca_passa_de_limite_e_maior_que_passa():
    from decimal import Decimal as D
    assert classificar(D(10), D(5), D(8), "<") == "ok"
    assert classificar(D(300), D(100), D(300), ">") == "acao"
    assert classificar(D(300), D(100), D(300), None) == "alerta"


def test_completar_so_preenche_o_que_esta_vazio(cliente, logado):
    logado()
    bid = _coleta(cliente, [(0, False)]).json()["bombas"][0]["id"]
    _resultados(cliente, bid, ct48=7)
    r = _resultados(cliente, bid, bl72=9)
    assert r.status_code == 200
    b = r.json()["coletas"][0]["bombas"][0]
    assert (b["ct48"], b["bl72"], b["bl120"]) == (7, 9, None)
    assert _resultados(cliente, bid, ct48=1).status_code == 409  # não troca o que já está gravado
    assert _resultados(cliente, 99999999, ct48=1).status_code == 404


def test_quem_pode_registrar_e_quem_pode_ver(cliente, logado):
    logado("Consultor")
    assert cliente.get("/fcoj-micro/tanquinhos").status_code == 200
    assert _coleta(cliente).status_code == 403
    logado("Coletor")
    assert cliente.get("/fcoj-micro/tanquinhos").status_code == 403
    assert _coleta(cliente).status_code == 403
    cliente.cookies.clear()
    assert cliente.get("/fcoj-micro/tanquinhos").status_code == 401


def test_o_app_nao_apaga_coleta_nem_limite(conexao):
    for tabela in ("tanquinhos_fcoj", "tanquinhos_bombas", "limites_fcoj_micro"):
        conexao.execute("SET ROLE labflow_app_web")
        with pytest.raises(psycopg.errors.InsufficientPrivilege) as e:  # SQLSTATE 42501, não depende do idioma do Postgres
            conexao.execute(f"DELETE FROM app.{tabela}")
        assert e.value.sqlstate == "42501"
        conexao.rollback()


# --- laudo (o modelo do Recebimento FCOJ) ------------------------------------------------------------------------------


def _pdf_do_laudo(cliente):
    folhas = cliente.get("/laudos/tanquinhos-fcoj").json()["paginas"]
    assert len(folhas) == 1
    pdf = cliente.get(f"/laudos/tanquinhos-fcoj/{folhas[0]['id']}/pdf")
    assert pdf.status_code == 200 and pdf.content.startswith(b"%PDF")
    return folhas[0], PdfReader(io.BytesIO(pdf.content)).pages[0].extract_text()


def test_laudo_uma_linha_por_bomba_com_lote_data_resultados_e_swab(cliente, logado):
    logado()
    c = _coleta(cliente, [(0, False), (1, True), (5, False)]).json()
    _resultados(cliente, c["bombas"][0]["id"], ct48=12, bl72=3, bl120=4)
    _resultados(cliente, c["bombas"][1]["id"], ct48="1.5")
    folha, texto = _pdf_do_laudo(cliente)
    assert folha["linhas"] == 3 and folha["capacidade"] == 15
    celulas = texto.splitlines()
    celulas = celulas[celulas.index("B Ø"):]  # depois do cabeçalho do modelo: uma célula por linha do texto
    assert celulas[:9] == ["B Ø", "01.12.26", "12", "3", "4", "B I", "1,5", "SWAB", "B V"]  # a data só na 1ª linha; Load, Fábrica e Item vazios
    assert texto.count("SWAB") == 1  # só essa palavra, só na bomba marcada


def test_laudo_uma_data_por_folha_e_coleta_inteira_na_mesma_folha(cliente, logado):
    logado()
    _coleta(cliente, [(0, False), (1, False)], dia="2026-12-01")
    _coleta(cliente, [(0, False)], dia="2026-12-01")
    _coleta(cliente, [(0, False)], dia="2026-11-30")
    folhas = cliente.get("/laudos/tanquinhos-fcoj").json()["paginas"]
    assert sorted((f["linhas"], str(f["de"]), str(f["ate"])) for f in folhas) == [(1, "2026-11-30", "2026-11-30"), (3, "2026-12-01", "2026-12-01")]


def test_nao_ha_fator_de_diluicao_o_valor_digitado_e_o_do_laudo_e_o_comparado_ao_limite(cliente, logado, limites):
    limites("swab_srk", {("ct", "acao"): 7})
    limites("tanquinho", {("ct", "acao"): 47})
    logado()
    c = _coleta(cliente, [(0, False), (1, True)]).json()
    _resultados(cliente, c["bombas"][0]["id"], ct48=20, bl72=20, bl120=20)
    lista = _resultados(cliente, c["bombas"][1]["id"], ct48=2, bl72=2, bl120=2).json()
    b = {x["bomba"]: x for x in lista["coletas"][0]["bombas"]}
    assert (b[0]["ct48"], b[1]["ct48"]) == (20, 2)  # nada de ×10 ou outro fator
    assert (b[0]["ct_situacao"], b[1]["ct_situacao"]) == ("ok", "ok")  # abaixo do limite
    _, texto = _pdf_do_laudo(cliente)
    celulas = texto.splitlines()
    celulas = celulas[celulas.index("B Ø"):]
    assert celulas[:10] == ["B Ø", "01.12.26", "20", "20", "20", "B I", "2", "2", "2", "SWAB"]


def test_laudo_imprime_menor_que_como_digitado(cliente, logado):
    logado()
    c = _coleta(cliente, [(0, False)]).json()
    _resultados(cliente, c["bombas"][0]["id"], ct48="< 10", bl72=">300", bl120=4)
    _, texto = _pdf_do_laudo(cliente)
    celulas = texto.splitlines()
    celulas = celulas[celulas.index("B Ø"):]
    assert celulas[:5] == ["B Ø", "01.12.26", "<10", ">300", "4"]


def test_texto_enorme_e_booleano_sao_recusados_com_erro_curto(cliente, logado):
    logado()
    bid = _coleta(cliente, [(0, False)]).json()["bombas"][0]["id"]
    r = _resultados(cliente, bid, ct48="<" + "9" * 1000)
    assert r.status_code == 422 and "9" * 50 not in r.text
    assert _resultados(cliente, bid, bl72=True).status_code == 422
    assert _resultados(cliente, bid, bl120=False).status_code == 422
    assert _resultados(cliente, bid, ct48=7).status_code == 200  # número JSON continua valendo
