"""Sobrescrever e excluir revisão de navio (migration 141). Só NAVIO TESTE / DESTINO A (repositório público).

Regra central: coleta nunca é apagada. Sobrescrever mantém as amostras coletadas (as que perdem o tanque ficam 'fora da revisão
atual'); excluir a revisão atual com coleta é recusado; revisão antiga sai sem afetar a atual.
"""

import pytest

from .test_navios_revisao import _coleta_navio, _navio, _pedido_criar, _tanque, destinos, logado  # noqa: F401

BASE = [
    _tanque("1C", 300, "2001", ["50"], "DESTINO A"),
    _tanque("2P", 1200, "129", ["36"], "DESTINO A"),
    _tanque("2S", 1200, "129", ["36"], "DESTINO A"),
]
NOVA = [
    _tanque("1C", 300, "2001", ["50"], "DESTINO A"),
    _tanque("2P", 1200, "129", ["36"], "DESTINO A"),
    _tanque("3P", 1200, "129", ["37"], "DESTINO A"),  # 2S sai, 3P entra
]


def _viagem(cliente, nome="NAVIO TESTE", numero=1, tanques=None):
    nid = _navio(cliente, nome)
    return _pedido_criar(cliente, nid, numero=numero, tanques=tanques if tanques is not None else BASE).json()["viagem_id"]


def _enviar(cliente, vid, numero, tanques, **extra):
    return cliente.post(f"/navios/viagens/{vid}/revisoes", json={"numero": numero, "data": "2027-01-09", "tanques": tanques, **extra})


def test_sem_confirmar_numero_repetido_continua_409(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    r = _enviar(cliente, vid, 1, NOVA)
    assert r.status_code == 409 and "já existe" in r.json()["detail"]


def test_previa_sem_coleta_diz_que_existe_e_nao_grava(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    antes = conexao.execute("SELECT count(*) FROM app.navio_revisao_tanques").fetchone()[0]
    p = cliente.post(f"/navios/viagens/{vid}/revisoes/1/sobrescrever-previa", json={"tanques": NOVA}).json()
    assert p == {"existe": True, "numero": 1, "atual": True, "coletas": 0, "sem_tanque": []}
    assert cliente.post(f"/navios/viagens/{vid}/revisoes/5/sobrescrever-previa", json={"tanques": NOVA}).json()["existe"] is False
    assert conexao.execute("SELECT count(*) FROM app.navio_revisao_tanques").fetchone()[0] == antes


def test_sobrescrever_sem_coletas_troca_tanques_e_amostras(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    r = _enviar(cliente, vid, 1, NOVA, sobrescrever=True)
    assert r.status_code == 201, r.text
    assert r.json()["sobrescrita"] is True
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert len(revs) == 1 and revs[0]["numero"] == 1 and revs[0]["atual"] and revs[0]["data_revisao"] == "2027-01-09"
    assert [t["codigo"] for t in revs[0]["tanques"]] == ["1C", "2P", "3P"]
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    assert not any(a["tanque"] == "2S" for a in am)  # nunca coletada: sai junto
    assert {a["analise"] for a in am if a["tanque"] == "3P"} == {"Normal", "Stress"}
    assert conexao.execute("SELECT count(*) FROM app.navio_revisao_tanques WHERE tq_navio = '2S'").fetchone()[0] == 0


def test_sobrescrever_com_coletas_mantem_e_avisa_quem_fica_sem_tanque(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    cid_2p = _coleta_navio(conexao, vid, "2P")
    cid_2s = _coleta_navio(conexao, vid, "2S", hora="15")
    p = cliente.post(f"/navios/viagens/{vid}/revisoes/1/sobrescrever-previa", json={"tanques": NOVA}).json()
    assert p["existe"] and p["atual"] and p["coletas"] == 4 and p["sem_tanque"] == ["2S"]
    coletas_antes = conexao.execute("SELECT count(*) FROM public.coletas").fetchone()[0]
    r = _enviar(cliente, vid, 1, NOVA, sobrescrever=True)
    assert r.status_code == 201, r.text
    assert conexao.execute("SELECT count(*) FROM public.coletas").fetchone()[0] == coletas_antes
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    p2 = [a for a in am if a["tanque"] == "2P"]
    s2 = [a for a in am if a["tanque"] == "2S"]
    assert p2 and all(a["coleta_id"] == cid_2p and not a["fora_da_revisao_atual"] for a in p2)  # casou: segue valendo
    assert s2 and all(a["coleta_id"] == cid_2s and a["situacao"] == "Fora da revisão atual" for a in s2)  # guardada na viagem
    assert [t["codigo"] for t in cliente.get(f"/navios/viagens/{vid}/revisoes").json()[0]["tanques"]] == ["1C", "2P", "3P"]


def test_sobrescrever_falha_no_meio_nao_grava_nada(cliente, logado, destinos, conexao, monkeypatch):
    from labflow_api import rotas_navios_revisao as rnr

    vid = _viagem(cliente)

    def quebra(*a, **k):
        raise RuntimeError("falha de teste")

    monkeypatch.setattr(rnr, "_sincronizar_amostras", quebra)
    with pytest.raises(RuntimeError):
        _enviar(cliente, vid, 1, NOVA, sobrescrever=True)
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert [t["codigo"] for t in revs[0]["tanques"]] == ["1C", "2P", "2S"] and revs[0]["data_revisao"] == "2027-01-05"


def test_sobrescrever_numero_novo_cria_normal(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    r = _enviar(cliente, vid, 2, NOVA, sobrescrever=True)
    assert r.status_code == 201 and r.json()["sobrescrita"] is False
    assert [(x["numero"], x["atual"]) for x in cliente.get(f"/navios/viagens/{vid}/revisoes").json()] == [(2, True), (1, False)]


def test_excluir_atual_sem_coletas_promove_a_anterior(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    assert _enviar(cliente, vid, 2, NOVA).status_code == 201
    r = cliente.delete(f"/navios/viagens/{vid}/revisoes/2")
    assert r.status_code == 200 and r.json()["atual_agora"] == 1
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert [(x["numero"], x["atual"]) for x in revs] == [(1, True)]
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    assert {a["tanque"] for a in am} == {"1C", "2P", "2S"}


def test_excluir_atual_com_coletas_recusa_e_nada_muda(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    assert _enviar(cliente, vid, 2, NOVA).status_code == 201
    _coleta_navio(conexao, vid, "2P")
    antes = [conexao.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("app.navio_revisoes", "app.navio_amostras", "public.coletas")]
    r = cliente.delete(f"/navios/viagens/{vid}/revisoes/2")
    assert r.status_code == 409 and "já tem 2 amostras coletadas: não pode ser excluída" in r.json()["detail"]
    assert antes == [conexao.execute(f"SELECT count(*) FROM {t}").fetchone()[0] for t in ("app.navio_revisoes", "app.navio_amostras", "public.coletas")]
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert revs[0]["numero"] == 2 and revs[0]["coletas"] == 2 and revs[0]["pode_excluir"] is False and revs[1]["pode_excluir"] is True


def test_excluir_antiga_nao_afeta_a_atual_nem_as_coletas(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    cid = _coleta_navio(conexao, vid, "2S")  # coletada ainda na revisão 1
    assert _enviar(cliente, vid, 2, NOVA).status_code == 201
    r = cliente.delete(f"/navios/viagens/{vid}/revisoes/1")
    assert r.status_code == 200 and r.json()["atual_agora"] is None
    revs = cliente.get(f"/navios/viagens/{vid}/revisoes").json()
    assert [(x["numero"], x["atual"]) for x in revs] == [(2, True)]
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    assert [a["coleta_id"] for a in am if a["tanque"] == "2S"] == [cid] * len([a for a in am if a["tanque"] == "2S"])
    assert conexao.execute("SELECT count(*) FROM app.navio_amostras WHERE revisao_id NOT IN (SELECT id FROM app.navio_revisoes)").fetchone()[0] == 0


def test_excluir_unica_inexistente_e_sem_login(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    assert cliente.delete(f"/navios/viagens/{vid}/revisoes/1").status_code == 409  # única
    assert cliente.delete(f"/navios/viagens/{vid}/revisoes/9").status_code == 404
    assert cliente.delete("/navios/viagens/999999/revisoes/1").status_code == 404
    cliente.cookies.clear()
    assert cliente.delete(f"/navios/viagens/{vid}/revisoes/1").status_code == 401
    assert cliente.post(f"/navios/viagens/{vid}/revisoes/1/sobrescrever-previa", json={"tanques": NOVA}).status_code == 401


def test_banco_nao_deixa_o_papel_do_app_apagar_amostra_coletada(cliente, logado, destinos, conexao):
    vid = _viagem(cliente)
    _coleta_navio(conexao, vid, "2P")
    conexao.execute("SET ROLE labflow_app_web")
    try:
        # coletada: a política RESTRICTIVE esconde a linha do DELETE (0 linhas apagadas, sem erro)
        r = conexao.execute("DELETE FROM app.navio_amostras WHERE viagem_id = %s AND tq_navio = '2P'", (vid,))
        assert r.rowcount == 0
        # sem coleta: passa
        r = conexao.execute("DELETE FROM app.navio_amostras WHERE viagem_id = %s AND tq_navio = '2S'", (vid,))
        assert r.rowcount == 2
    finally:
        conexao.execute("RESET ROLE")
    assert conexao.execute("SELECT count(*) FROM app.navio_amostras WHERE viagem_id = %s AND tq_navio = '2P'", (vid,)).fetchone()[0] == 2
