"""Tanque do navio de item diferente de 129 não é coletado por nós: "Falta analisar" e, com o resultado lançado no Embarque FCOJ, "Analisado".

Só "NAVIO EXEMPLO" (repositório público). Sem migration nova: usa embarques, embarque_loads e contagens que já existem (008, 009, 102, 131).
"""

import pytest

from labflow_api import embarque_do_navio
from tests.test_navios_revisao import _coleta_navio, _navio, _pedido_criar, destinos, logado  # noqa: F401


def _embarque(conexao, vid, linha, fase, load, item, n_amostras=5, ligado=True):
    """Embarque de 9C/8C do exemplo: load e item iguais ao do tanque, linha e fase iguais."""
    nav = conexao.execute("INSERT INTO public.navios (nome, viagem) VALUES ('NAVIO EXEMPLO', '999') ON CONFLICT DO NOTHING RETURNING id").fetchone()
    nav = nav[0] if nav else conexao.execute("SELECT id FROM public.navios WHERE nome = 'NAVIO EXEMPLO' AND viagem = '999'").fetchone()[0]
    emb = conexao.execute(
        "INSERT INTO public.embarques (navio_id, linha, fase, navio_viagem_id) VALUES (%s, %s, %s, %s) RETURNING id",
        (nav, linha, fase, vid if ligado else None),
    ).fetchone()[0]
    item_id = conexao.execute("INSERT INTO public.itens (codigo) VALUES (%s) ON CONFLICT (codigo) DO UPDATE SET codigo = EXCLUDED.codigo RETURNING id", (item,)).fetchone()[0]
    load_id = conexao.execute(
        "INSERT INTO public.loads (numero, item_id) VALUES (%s, %s) ON CONFLICT (numero, item_id) DO UPDATE SET numero = EXCLUDED.numero RETURNING id",
        (load, item_id),
    ).fetchone()[0]
    conexao.execute("INSERT INTO public.embarque_loads (embarque_id, load_id, principal) VALUES (%s, %s, true)", (emb, load_id))
    ids = [
        conexao.execute(
            "INSERT INTO public.embarque_amostras (embarque_id, load_id, numero, data_embarque) VALUES (%s, %s, %s, '2027-01-06') RETURNING id",
            (emb, load_id, n),
        ).fetchone()[0]
        for n in range(1, n_amostras + 1)
    ]
    return ids


def _lancar(conexao, amostra_ids, analise="CT"):
    for i in amostra_ids:
        conexao.execute("INSERT INTO public.contagens (analise, embarque_amostra_id, valor) VALUES (%s, %s, 10)", (analise, i))


def _situacoes(cliente, vid, tanque):
    am = cliente.get(f"/navios/viagens/{vid}/amostras").json()["amostras"]
    return {a["situacao"] for a in am if a["tanque"] == tanque}


def _planta(cliente, vid, tanque):
    caixa = next(c for c in cliente.get(f"/navios/viagens/{vid}/planta").json()["tanques"] if c["codigo"] == tanque)
    return [(a["analise"], a["situacao"]) for a in caixa["analises"]]


@pytest.fixture
def viagem(cliente, logado, destinos):  # noqa: F811
    return _pedido_criar(cliente, _navio(cliente)).json()["viagem_id"]


def test_item_129_sem_coleta_continua_falta_coletar(cliente, viagem):
    assert _situacoes(cliente, viagem, "2S") == {"Falta coletar"}
    assert _planta(cliente, viagem, "2S")[0] == ("Normal", "Falta coletar")


def test_item_diferente_de_129_sem_resultado_mostra_falta_analisar(cliente, viagem):
    assert _situacoes(cliente, viagem, "9C") == {"Falta analisar"}
    planta = _planta(cliente, viagem, "9C")
    assert [s for _, s in planta if s != "Prevista"] == ["Falta analisar"] * 5
    assert "Falta coletar" not in {s for _, s in planta}


def test_item_diferente_de_129_com_resultado_do_embarque_mostra_analisado(cliente, viagem, conexao):
    ids = _embarque(conexao, viagem, 8, 1, "90001", "2001")
    assert _situacoes(cliente, viagem, "9C") == {"Falta analisar"}  # embarque sem nenhum resultado ainda
    _lancar(conexao, ids[:4])
    assert _situacoes(cliente, viagem, "9C") == {"Falta analisar"}  # falta uma amostra
    _lancar(conexao, ids[4:])
    assert _situacoes(cliente, viagem, "9C") == {"Analisado"}
    assert [s for _, s in _planta(cliente, viagem, "9C") if s != "Prevista"] == ["Analisado"] * 5
    assert _situacoes(cliente, viagem, "8C") == {"Falta analisar"}  # outro tanque, outro load: não é afetado
    assert _situacoes(cliente, viagem, "2S") == {"Falta coletar"}


@pytest.mark.parametrize("linha,fase,load,item", [(7, 1, "90001", "2001"), (8, 2, "90001", "2001"), (8, 1, "99999", "2001"), (8, 1, "90001", "2002")])
def test_embarque_de_outra_linha_fase_load_ou_item_nao_liga(cliente, viagem, conexao, linha, fase, load, item):
    _lancar(conexao, _embarque(conexao, viagem, linha, fase, load, item))
    assert _situacoes(cliente, viagem, "9C") == {"Falta analisar"}


def test_embarque_antigo_sem_ligacao_entra_pelo_nome_e_viagem(cliente, viagem, conexao):
    _lancar(conexao, _embarque(conexao, viagem, 8, 1, "90001", "2001", ligado=False))
    assert _situacoes(cliente, viagem, "9C") == {"Analisado"}


def test_embarque_de_outra_viagem_nao_liga(cliente, viagem, conexao):
    nav = conexao.execute("INSERT INTO public.navios (nome, viagem) VALUES ('OUTRO NAVIO', '1') RETURNING id").fetchone()[0]
    emb = conexao.execute("INSERT INTO public.embarques (navio_id, linha, fase) VALUES (%s, 8, 1) RETURNING id", (nav,)).fetchone()[0]
    assert emb and _situacoes(cliente, viagem, "9C") == {"Falta analisar"}


def test_cartao_e_cabecalho_nao_pedem_coleta_do_que_nao_e_129(cliente, viagem, conexao):
    cab = cliente.get(f"/navios/viagens/{viagem}").json()
    am = cliente.get(f"/navios/viagens/{viagem}/amostras").json()["amostras"]
    sem_129 = [a for a in am if a["tanque"] in ("9C", "8C")]
    assert cab["coletadas"] == len(sem_129) and cab["analisadas"] == 0
    # coletar os tanques 129 e lançar o resultado dos outros no Embarque: tudo coletado e só falta o que não tem resultado
    ids = _embarque(conexao, viagem, 8, 1, "90001", "2001")
    _lancar(conexao, ids)
    cab = cliente.get(f"/navios/viagens/{viagem}").json()
    cinco_de_9c = len([a for a in sem_129 if a["tanque"] == "9C"])
    assert cab["analisadas"] == cinco_de_9c
    cartao = next(v for v in cliente.get("/navios/viagens").json() if v["id"] == viagem)
    assert cartao["coletadas"] == cab["coletadas"] and "coleta" in cartao["proxima_acao"]  # as dos tanques 129 ainda faltam


def test_tanque_129_coletado_e_analisado_continua_como_antes(cliente, viagem, conexao):
    _coleta_navio(conexao, viagem, "2P")
    assert _situacoes(cliente, viagem, "2P") == {"Coletada"}
    conexao.execute(
        """INSERT INTO public.analises (coleta_id, frasco, sub_analise, metodo, data_analise, leitura_final_prevista, status)
           SELECT coleta_id, tipo, 'CT', 'Profundidade', '2027-01-06', '2027-01-08', 'Concluído' FROM app.navio_amostras
           WHERE viagem_id = %s AND tq_navio = '2P'""",
        (viagem,),
    )
    assert _situacoes(cliente, viagem, "2P") == {"Analisada"}


def test_regra_do_item_vem_da_constante_unica():
    assert embarque_do_navio.coletado_no_navio("129") and embarque_do_navio.coletado_no_navio(129)
    assert not embarque_do_navio.coletado_no_navio("2001") and not embarque_do_navio.coletado_no_navio(None)
    assert embarque_do_navio.situacao_do_tanque("2001", analisada_na_coleta=False, coletada=True, analisado_no_embarque=False) == "Coletada"
