"""APP-036: meios de cultura e lotes (lote em uso com período, histórico por CSV e o laudo LAB/090). Lotes fictícios."""

import io
from datetime import date, datetime

import pytest
from pypdf import PdfReader

from labflow_api import rotas_meios
from labflow_api.rotas_turno import FUSO

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.teste"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


def _meio(corpo, meio):
    return next(m for m in corpo["meios"] if m["meio"] == meio)


def test_cadastrar_e_escolher_o_lote_em_uso_inclusive_voltar_a_um_antigo(cliente, logado, conexao):
    logado()
    r = cliente.post("/meios", json={"meio": "PDA", "lote": " 1000001 ", "recebido_em": "2025-10-27", "usar": True})
    assert r.status_code == 201, r.text
    cliente.post("/meios", json={"meio": "PDA", "lote": "1000002", "recebido_em": "2026-10-13"})  # chegou, mas fica guardado
    pda = _meio(cliente.get("/meios").json(), "PDA")
    assert [l["lote"] for l in pda["lotes"]] == ["1000002", "1000001"]  # o mais novo primeiro
    assert pda["em_uso"]["lote"] == "1000001"  # em uso não é sempre o mais novo
    novo, antigo = pda["lotes"][0]["id"], pda["lotes"][1]["id"]
    cliente.post(f"/meios/{novo}/usar")
    pda = _meio(cliente.post(f"/meios/{antigo}/usar").json(), "PDA")  # voltou a usar o antigo
    assert pda["em_uso"]["lote"] == "1000001"
    assert len(pda["lotes"][1]["usos"]) == 2 and pda["lotes"][1]["usos"][0]["ate"] is None
    assert conexao.execute("SELECT count(*) FROM app.uso_lote_meio WHERE meio = 'PDA' AND ate IS NULL").fetchone()[0] == 1


def test_lote_em_uso_no_dia(cliente, logado, conexao):
    uid = logado()
    a = rotas_meios._inserir(conexao, uid, "OSA", "2000001", date(2026, 1, 1), "OK", "OK", None)
    b = rotas_meios._inserir(conexao, uid, "OSA", "2000002", date(2026, 3, 1), "OK", "OK", None)
    conexao.execute(
        "INSERT INTO app.uso_lote_meio (meio, lote_meio_id, desde, ate, marcado_por) VALUES ('OSA', %s, %s, %s, %s), ('OSA', %s, %s, NULL, %s)",
        (a, datetime(2026, 1, 2, 8, tzinfo=FUSO), datetime(2026, 3, 5, 10, tzinfo=FUSO), uid, b, datetime(2026, 3, 5, 10, tzinfo=FUSO), uid),
    )
    assert rotas_meios.lote_em_uso(conexao, "OSA", date(2026, 2, 1)) == "2000001"
    assert rotas_meios.lote_em_uso(conexao, "OSA", date(2026, 3, 5)) == "2000002"  # trocou no dia: vale o que entrou
    assert rotas_meios.lote_em_uso(conexao, "OSA", date(2025, 12, 1)) is None


def test_regras_do_cadastro(cliente, logado):
    logado()
    assert cliente.post("/meios", json={"meio": "Ágar", "lote": "1", "recebido_em": "2026-01-01"}).status_code == 422
    assert cliente.post("/meios", json={"meio": "PCA", "lote": "  ", "recebido_em": "2026-01-01"}).status_code == 422
    assert cliente.post("/meios", json={"meio": "PCA", "lote": "1", "recebido_em": "2099-01-01"}).status_code == 422
    assert cliente.post("/meios", json={"meio": "PCA", "lote": "3000001", "recebido_em": "2026-01-01"}).status_code == 201
    assert cliente.post("/meios", json={"meio": "PCA", "lote": "3000001", "recebido_em": "2026-01-01"}).status_code == 409


def test_excluir_so_lote_que_nunca_foi_usado(cliente, logado):
    logado()
    corpo = cliente.post("/meios", json={"meio": "Wort", "lote": "4000001", "recebido_em": "2026-01-01", "usar": True}).json()
    usado = _meio(corpo, "Wort")["lotes"][0]["id"]
    assert cliente.post(f"/meios/{usado}/excluir", json={"motivo": "digitei errado"}).status_code == 422
    errado = _meio(cliente.post("/meios", json={"meio": "Wort", "lote": "4000009", "recebido_em": "2026-01-02"}).json(), "Wort")["lotes"][0]["id"]
    assert cliente.post(f"/meios/{errado}/excluir", json={"motivo": "x"}).status_code == 422
    r = cliente.post(f"/meios/{errado}/excluir", json={"motivo": "digitei errado"})
    assert [l["lote"] for l in _meio(r.json(), "Wort")["lotes"]] == ["4000001"]


def test_importar_o_historico_por_csv(cliente, logado):
    logado("Analista")
    csv = "meio;lote;recebido_em;conservacao;ph;observacao;em_uso\nOSA;5000001;01.11.2021;OK;OK;-;\nOSA;5000002;02.03.2026;OK;OK;-;sim\n"
    assert cliente.put("/meios/importar", content=csv.encode()).status_code == 403  # só o Admin
    logado("Admin")
    assert cliente.put("/meios/importar", content=b"meio;lote;recebido_em\nXYZ;1;01.01.2026\n").json()["erros"] == ["linha 1: meio desconhecido: XYZ"]
    r = cliente.put("/meios/importar", content=csv.encode())
    assert r.json() == {"importados": 2, "ja_existiam": 0, "erros": []}
    assert cliente.put("/meios/importar", content=csv.encode()).json()["ja_existiam"] == 2  # de novo: nada repete
    osa = _meio(cliente.get("/meios").json(), "OSA")
    assert osa["em_uso"]["lote"] == "5000002" and [l["recebido_em"] for l in osa["lotes"]] == ["2026-03-02", "2021-11-01"]


def test_laudo_tem_uma_folha_por_meio_com_33_linhas(cliente, logado):
    logado()
    cliente.post("/meios", json={"meio": "PCA", "lote": "6000001", "recebido_em": "2026-01-21"})
    cliente.post("/meios", json={"meio": "OSA", "lote": "6000002", "recebido_em": "2026-03-02"})
    pca = cliente.get("/laudos/meios-PCA").json()
    assert [(p["linhas"], p["capacidade"]) for p in pca["paginas"]] == [(1, 33)]
    texto = PdfReader(io.BytesIO(cliente.get(f"/laudos/meios-PCA/{pca['paginas'][0]['id']}/pdf").content)).pages[0].extract_text()
    assert "6000001" in texto and "21.01.2026" in texto and "6000002" not in texto  # o OSA vai na folha dele
    assert cliente.get("/laudos/nao-existe").status_code == 404


def test_corrigir_desde_quando_o_lote_esta_em_uso(cliente, logado, monkeypatch):
    """O lote marcado hoje já era usado antes (ex.: carga do histórico): a data volta, e os dias antigos ganham o lote."""
    from labflow_api import rotas_turno

    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 5, 20, 10, tzinfo=FUSO))
    logado()
    cliente.post("/meios", json={"meio": "OSA", "lote": "9000001", "recebido_em": "2026-01-02", "usar": True})
    lotes = _meio(cliente.get("/meios").json(), "OSA")["lotes"]
    cliente.post("/meios", json={"meio": "OSA", "lote": "9000002", "recebido_em": "2026-01-03"})
    novo = next(l["id"] for l in _meio(cliente.get("/meios").json(), "OSA")["lotes"] if l["lote"] == "9000002")
    cliente.post(f"/meios/{novo}/usar")
    assert cliente.put("/meios/OSA/em-uso-desde", json={"desde": "2031-05-21"}).status_code == 422  # depois de hoje
    r = cliente.put("/meios/OSA/em-uso-desde", json={"desde": "2031-05-10"})
    assert r.status_code == 200, r.text
    assert _meio(r.json(), "OSA")["em_uso"]["desde"].startswith("10/05/2031")
    assert lotes  # o primeiro lote continua no histórico
    # voltar para antes do lote anterior: a marcação dele, que ficou no meio, é anulada (sai do histórico de uso)
    r = cliente.put("/meios/OSA/em-uso-desde", json={"desde": "2020-01-01"})
    assert r.status_code == 200, r.text
    lotes = _meio(r.json(), "OSA")["lotes"]
    assert next(l for l in lotes if l["lote"] == "9000001")["usos"] == []
    assert next(l for l in lotes if l["lote"] == "9000002")["usos"] == [{"desde": "01/01/2020", "ate": None}]
    assert cliente.put("/meios/PCA/em-uso-desde", json={"desde": "2031-05-10"}).status_code == 404  # sem lote em uso


def test_lote_em_uso_do_dia_depois_da_correcao(cliente, logado, conexao, monkeypatch):
    from labflow_api import rotas_turno

    monkeypatch.setattr(rotas_turno, "_agora", lambda con: datetime(2031, 5, 20, 10, tzinfo=FUSO))
    logado()
    cliente.post("/meios", json={"meio": "Wort", "lote": "WRT-1", "recebido_em": "2026-01-02", "usar": True})
    cliente.put("/meios/Wort/em-uso-desde", json={"desde": "2031-05-01"})
    assert rotas_meios.lote_em_uso(conexao, "Wort", date(2031, 5, 3)) == "WRT-1"
    assert rotas_meios.lote_em_uso(conexao, "Wort", date(2025, 12, 31)) is None  # nenhum lote recebido até o dia


def test_sem_marcacao_no_dia_vale_o_ultimo_lote_recebido_ate_ele(cliente, logado, conexao):
    """Antes da marcação (carga do histórico), o laudo usa o último lote recebido até aquele dia; depois, o marcado."""
    logado()
    for lote, recebido in (("PCA-1", "2026-03-01"), ("PCA-2", "2026-08-01"), ("PCA-3", "2026-09-15")):
        cliente.post("/meios", json={"meio": "PCA", "lote": lote, "recebido_em": recebido})
    p2 = next(l["id"] for l in _meio(cliente.get("/meios").json(), "PCA")["lotes"] if l["lote"] == "PCA-2")
    cliente.post(f"/meios/{p2}/usar")  # marcado agora: o PCA-3 chegou, mas o em uso continua o PCA-2
    assert rotas_meios.lote_em_uso(conexao, "PCA", date(2026, 5, 10)) == "PCA-1"
    assert rotas_meios.lote_em_uso(conexao, "PCA", date(2026, 8, 20)) == "PCA-2"
    assert rotas_meios.lote_em_uso(conexao, "PCA", date(2026, 9, 20)) == "PCA-3"  # sem marcação: o último recebido
    hoje = datetime.now(FUSO).date()
    assert rotas_meios.lote_em_uso(conexao, "PCA", hoje) == "PCA-2"  # com marcação: o marcado


def test_marcacao_errada_no_meio_some_do_laudo(cliente, logado, conexao):
    """Caso do OSA (24/10): o 4115870 ficou marcado por engano; o certo é o 5217877 desde 02/03/2026."""
    logado()
    cliente.post("/meios", json={"meio": "OSA", "lote": "OSA-ANTIGO", "recebido_em": "2025-10-10"})
    cliente.post("/meios", json={"meio": "OSA", "lote": "OSA-NOVO", "recebido_em": "2026-03-02"})
    ids = {l["lote"]: l["id"] for l in _meio(cliente.get("/meios").json(), "OSA")["lotes"]}
    cliente.post(f"/meios/{ids['OSA-ANTIGO']}/usar")  # o toque errado
    hoje = datetime.now(FUSO).date()
    assert rotas_meios.lote_em_uso(conexao, "OSA", hoje) == "OSA-ANTIGO"
    cliente.post(f"/meios/{ids['OSA-NOVO']}/usar")
    assert cliente.put("/meios/OSA/em-uso-desde", json={"desde": "2026-03-02"}).status_code == 200
    for dia in (date(2026, 3, 2), date(2026, 10, 17), hoje):
        assert rotas_meios.lote_em_uso(conexao, "OSA", dia) == "OSA-NOVO"
    assert rotas_meios.lote_em_uso(conexao, "OSA", date(2026, 3, 1)) == "OSA-ANTIGO"  # antes: o último recebido


def test_importar_com_previa_nao_grava_antes_do_confirmar(cliente, logado, conexao):
    """S11: a prévia conta linhas boas, repetidas e com erro (linha e motivo) e não grava nada."""
    logado("Analista")
    csv = "meio;lote;recebido_em;conservacao;ph;observacao;em_uso\nOSA;7000001;01.11.2021;OK;OK;-;\nOSA;7000002;02.03.2026;OK;OK;-;sim\n"
    assert cliente.put("/meios/importar/previa", content=csv.encode()).status_code == 403  # só o Admin
    logado("Admin")
    antes = conexao.execute("SELECT count(*) FROM app.lotes_meio").fetchone()[0]
    r = cliente.put("/meios/importar/previa", content=csv.encode()).json()
    assert (r["total"], r["entram"], r["ja_existiam"], r["com_erro"], r["erros"]) == (2, 2, 0, 0, [])
    assert conexao.execute("SELECT count(*) FROM app.lotes_meio").fetchone()[0] == antes  # nada gravou
    assert conexao.execute("SELECT count(*) FROM app.uso_lote_meio").fetchone()[0] == 0
    # com erro: linha e motivo; as boas continuam contadas
    ruim = csv + "XYZ;1;01.01.2026\nOSA;;01.01.2026\nOSA;7000003;31/31/2026\n"
    p = cliente.put("/meios/importar/previa", content=ruim.encode()).json()
    assert (p["total"], p["entram"], p["com_erro"]) == (5, 2, 3)
    assert [(e["linha"], e["motivo"]) for e in p["erros"]] == [(3, "meio desconhecido: XYZ"), (4, "lote vazio"), (5, "data inválida: 31/31/2026")]
    # Confirmar (o PUT de sempre) grava; repetir a prévia agora mostra tudo como já cadastrado e não duplica
    assert cliente.put("/meios/importar", content=csv.encode()).json() == {"importados": 2, "ja_existiam": 0, "erros": []}
    depois = cliente.put("/meios/importar/previa", content=csv.encode()).json()
    assert (depois["entram"], depois["ja_existiam"]) == (0, 2)
    assert cliente.put("/meios/importar", content=csv.encode()).json()["importados"] == 0
    # com erro, o Confirmar também não grava nada
    n = conexao.execute("SELECT count(*) FROM app.lotes_meio").fetchone()[0]
    assert cliente.put("/meios/importar", content=ruim.encode()).json()["importados"] == 0
    assert conexao.execute("SELECT count(*) FROM app.lotes_meio").fetchone()[0] == n


def test_importar_previa_recusa_arquivo_grande_ou_que_nao_e_csv(cliente, logado):
    logado("Admin")
    assert cliente.put("/meios/importar/previa", content=b"OSA;1;01.01.2026\n" * 20_000).status_code == 422  # grande demais
    assert cliente.put("/meios/importar/previa", content=b"PK\x03\x04\x00\x00xlsx").status_code == 422  # planilha do Excel
    assert cliente.put("/meios/importar", content=b"PK\x03\x04\x00\x00xlsx").status_code == 422
