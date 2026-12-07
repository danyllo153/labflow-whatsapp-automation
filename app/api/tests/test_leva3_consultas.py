"""Leva 3 de desempenho: as consultas reescritas dão o MESMO resultado das originais, em dados de vários anos.

Cada teste semeia (na transação do teste, desfeita no fim) um histórico fictício com lido e não lido, atrasado, de hoje, de
amanhã e do passado distante, e compara a versão nova com uma cópia congelada da versão antiga (ou a mesma consulta sem a poda).
"""

from datetime import date, timedelta

import pytest

from labflow_api import rotas_leituras, rotas_paginas
from labflow_api.rotas_paginas import Pagina, ResumoItem, _Filtro, _com_busca, _ordem_situacao, _paginar
from labflow_api.rotas_pendencias import CONTAGENS_PENDENTES_SQL, PENDENCIAS_SQL, montar_pendencias_sql

DESLOCAMENTOS = [-2900, -400, -30, -9, -7, -6, -5, -4, -3, -2, -1, 0, 1, 2]  # dias em relação a hoje (o passado distante também)


@pytest.fixture
def historico(conexao):
    """Recebimento, embarque, coletas de terra e de navio, drops e testes fictícios, espalhados por vários anos."""
    c = conexao
    item = c.execute("INSERT INTO itens (codigo) VALUES ('L3-9001') RETURNING id").fetchone()[0]
    fab = c.execute("INSERT INTO fabricas (nome) VALUES ('L3FAB') RETURNING id").fetchone()[0]
    load = c.execute("INSERT INTO loads (numero, item_id, fabrica_id) VALUES ('L3-LOAD', %s, %s) RETURNING id", (item, fab)).fetchone()[0]
    # recebimento: um lote por deslocamento; lidos conforme o "i" (alguns lidos só em parte, o passado distante com uma pendência)
    for i, d in enumerate(DESLOCAMENTOS, start=1):
        lote = c.execute(
            "INSERT INTO recebimento_lotes (load_id, lote, data_recebimento) VALUES (%s, %s, CURRENT_DATE + %s) RETURNING id", (load, i, d)
        ).fetchone()[0]
        for k, analise in enumerate(("CT", "BL72", "BL120")):
            if (i + k) % 3 != 0 and not (d == -2900 and analise == "BL120"):
                c.execute("INSERT INTO contagens (analise, recebimento_lote_id, valor, lido_em) VALUES (%s, %s, %s, now())", (analise, lote, 10 + i * 20))
    # embarque
    navio = c.execute("INSERT INTO navios (nome, viagem) VALUES ('L3 NAVIO', '7') RETURNING id").fetchone()[0]
    for linha in (1, 2):
        emb = c.execute("INSERT INTO embarques (navio_id, linha, fase) VALUES (%s, %s, 1) RETURNING id", (navio, linha)).fetchone()[0]
        for i, d in enumerate(DESLOCAMENTOS, start=1):
            am = c.execute(
                "INSERT INTO embarque_amostras (embarque_id, load_id, numero, data_embarque) VALUES (%s, %s, %s, CURRENT_DATE + %s) RETURNING id",
                (emb, load, i, d - linha),
            ).fetchone()[0]
            for k, analise in enumerate(("CT", "BL72", "BL120")):
                if (i + k + linha) % 3 != 0:
                    c.execute("INSERT INTO contagens (analise, embarque_amostra_id, valor, lido_em) VALUES (%s, %s, %s, now())", (analise, am, 5 + i))
    # coletas de terra (tanques fictícios), análises NFC, drops, TAB e um desvio de drop
    for i, d in enumerate(DESLOCAMENTOS, start=1):
        coleta = c.execute(
            "INSERT INTO coletas (origem, tanque, data_coleta) VALUES ('terra', %s, CURRENT_DATE + %s) RETURNING id", (f"L3T{i}", d)
        ).fetchone()[0]
        for frasco in ("Normal", "Stress"):
            for sub, dias in (("CT", 2), ("BL", 5)):
                status = "Concluído" if d + dias < 0 and i % 2 else ("Aguardando Pré-Leitura" if sub == "BL" and d + 3 >= -1 else "Aguardando Leitura Final")
                c.execute(
                    "INSERT INTO analises (coleta_id, frasco, sub_analise, metodo, data_analise, pre_leitura_prevista, leitura_final_prevista, status) "
                    "VALUES (%s, %s, %s, 'Profundidade', CURRENT_DATE + %s, CASE WHEN %s::text = 'CT' THEN NULL ELSE CURRENT_DATE + %s + 3 END, CURRENT_DATE + %s + %s, %s)",
                    (coleta, frasco, sub, d, sub, d, d, dias, status),
                )
        drops = []
        for dia in (5, 10, 15):
            ja = d + dia < 0 and (i + dia) % 2 == 0
            drops.append(c.execute(
                "INSERT INTO drops (coleta_id, dia, data_prevista, status) VALUES (%s, %s, CURRENT_DATE + %s, %s) RETURNING id",
                (coleta, dia, d + dia, "Concluído" if ja else "Pendente"),
            ).fetchone()[0])
        status_teste, resultado = ("Concluída", "Negativo") if d < -5 else (("Estriada", None) if i % 3 == 0 else ("No caldo", None))
        c.execute(
            "INSERT INTO testes (tipo, coleta_id, status, resultado, resultado_em, data_feito, espalhar_prevista, leitura_prevista) "
            "VALUES ('TAB', %s, %s, %s, CASE WHEN %s::text IS NULL THEN NULL ELSE now() END, CURRENT_DATE + %s, CURRENT_DATE + %s, CURRENT_DATE + %s)",
            (coleta, status_teste, resultado, resultado, d, d + 1, d + 3),
        )
        if i % 4 == 0:
            c.execute(
                "INSERT INTO desvios_drop (drop_id, data_abertura, leitura_prevista) VALUES (%s, CURRENT_DATE + %s, CURRENT_DATE + %s)",
                (drops[0], d - 5, d),
            )
    return c


def _linhas(con, sql, valores=()):
    return sorted(con.execute(sql, list(valores)).fetchall(), key=repr)


# --- /pendencias-hoje ---------------------------------------------------------------------------------------------------------


def test_pendencias_com_poda_dao_exatamente_as_mesmas_linhas_da_consulta_original(historico):
    sem_poda = _linhas(historico, montar_pendencias_sql(com_poda=False))
    com_poda = _linhas(historico, montar_pendencias_sql(com_poda=True))
    assert PENDENCIAS_SQL == montar_pendencias_sql(True)  # a rota usa a consulta com poda
    assert com_poda == sem_poda
    blocos = {l[0] for l in com_poda}
    assert {"FCOJ Recebimento", "FCOJ Embarque", "NFC Tank farm", "Desvios"} <= blocos  # a semente exercita as origens
    assert {l[5] for l in com_poda} == {"Vence hoje", "Atrasado"}
    assert len(com_poda) > 40


def test_contagens_pendentes_sem_o_ou_da_view_sao_as_nao_lidas_da_view_bi_contagens(historico):
    """A consulta que troca o LEFT JOIN com OU da view por NOT EXISTS devolve as mesmas linhas não lidas (até hoje + 1)."""
    colunas = "origem, load, navio, linha, fase, lote_amostra, analise, prevista, situacao"
    da_view = _linhas(historico, f"SELECT {colunas} FROM bi.contagens WHERE NOT lido AND prevista <= CURRENT_DATE + 1")
    nova = _linhas(historico, f"SELECT {colunas} FROM ({CONTAGENS_PENDENTES_SQL}) c")
    assert nova == da_view
    assert {l[0] for l in nova} == {"Recebimento", "Embarque"} and len(nova) > 20
    assert any(l[3] is not None and l[2] == "L3 NAVIO 7" for l in nova)  # o embarque traz navio, linha e fase


@pytest.mark.parametrize("filtro", [" AND bloco = 'FCOJ Recebimento'", " AND situacao = 'Vence hoje'", " AND bloco = 'NFC Tank farm' AND situacao = 'Atrasado'"])
def test_pendencias_com_filtro_de_bloco_e_situacao_tambem_batem(historico, filtro):
    assert _linhas(historico, montar_pendencias_sql(True) + filtro) == _linhas(historico, montar_pendencias_sql(False) + filtro)


def test_b_l_72h_vence_hoje_um_dia_antes_da_prevista_tambem_com_poda(historico):
    """A regra da migration 135: o B.L 72h entra 1 dia antes (a poda usa prevista <= hoje + 1 para não perder este caso)."""
    amanha = historico.execute(
        "SELECT count(*) FROM bi.contagens WHERE analise = 'B.L 72h' AND NOT lido AND prevista = CURRENT_DATE + 1 AND situacao = 'Vence hoje'"
    ).fetchone()[0]
    assert amanha > 0
    ref = [l for l in _linhas(historico, montar_pendencias_sql(True)) if l[1] == "C.T/B.L" and l[3] == "B.L 72h" and l[4] == date.today() + timedelta(days=1)]
    assert ref and all(l[5] == "Vence hoje" for l in ref)


# --- /leituras/pendentes ------------------------------------------------------------------------------------------------------


def _leituras_pendentes_antiga(con: "psycopg.Connection", hoje: date):  # noqa: F821
    """Cópia congelada de rotas_leituras.leituras_pendentes ANTES da leva 3 (uma consulta por navio, sem poda)."""
    from labflow_api.rotas_leituras import (  # noqa: PLC0415
        EM_DIA, ORDEM_TANQUE, PENDENCIAS_AGUAS_SQL, PLACAS_POR_LEITURA_DE_TANQUE, Grupo, _codigo, _rotulo_tanque, _somar,
    )

    grupos = []
    for origem, nome, aba in (("Recebimento", "Recebimento concentrado", "recebimento"), ("Embarque", "Embarque FCOJ", "embarque")):
        linhas = con.execute(
            f"SELECT analise, count(*), count(*) FILTER (WHERE situacao = 'Atrasado') FROM bi.contagens"
            f" WHERE origem = %s AND NOT lido AND situacao IN {EM_DIA} GROUP BY analise",
            (origem,),
        ).fetchall()
        if linhas:
            grupos.append(Grupo(grupo=nome, itens=_somar(linhas, "placas", lambda r, a=aba: f"/leituras?aba={a}&analise={_codigo(r)}", ["C.T 48h", "B.L 72h", "B.L 120h"])))
    linhas = con.execute(
        f"SELECT analise, count(*), count(*) FILTER (WHERE situacao = 'Atrasado') FROM bi.recebimento_nfc WHERE situacao IN {EM_DIA} GROUP BY analise"
    ).fetchall()
    if linhas:
        grupos.append(Grupo(grupo="Recebimento NFC", itens=_somar(linhas, "placas", lambda r: "/leituras?aba=recebimento-nfc", ["C.T 48h", "B.L 72h", "B.L 120h"])))
    tanques = con.execute(
        f"""
        SELECT origem, coalesce(navio, ''), analise, etapa, count(*), count(*) FILTER (WHERE situacao = 'Atrasado'),
               count(DISTINCT tanque)
        FROM bi.leituras_nfc WHERE NOT lida AND situacao IN {EM_DIA}
        GROUP BY 1, 2, 3, 4
        """
    ).fetchall()
    terra = [(_rotulo_tanque(a, e), n, at) for o, _, a, e, n, at, _ in tanques if o == "Terra"]
    if terra:
        grupos.append(Grupo(grupo="Tanques terra", itens=_somar(terra, "placas", lambda r: f"/leituras?aba=tanques-terra&leitura={r}", ORDEM_TANQUE, PLACAS_POR_LEITURA_DE_TANQUE)))
    for navio in sorted({nv for o, nv, *_ in tanques if o == "Navio"}):
        doNavio = [(_rotulo_tanque(a, e), n, at) for o, nv, a, e, n, at, _ in tanques if o == "Navio" and nv == navio]
        qtd = con.execute(
            f"SELECT count(DISTINCT tanque) FROM bi.leituras_nfc WHERE origem = 'Navio' AND navio = %s AND NOT lida AND situacao IN {EM_DIA}",
            (navio,),
        ).fetchone()[0]
        grupos.append(Grupo(
            grupo=navio, detalhe=f"{qtd} {'tanque' if qtd == 1 else 'tanques'}",
            itens=_somar(doNavio, "placas", lambda r, nv=navio: f"/leituras?aba=tanques-navio&navio={nv}&leitura={r}", ORDEM_TANQUE, PLACAS_POR_LEITURA_DE_TANQUE),
        ))
    testes = con.execute(
        f"""
        SELECT teste, CASE WHEN position('confirma' in status) > 0 THEN 'confirmar no PCA' ELSE 'para ler' END,
               count(*), count(*) FILTER (WHERE situacao = 'Atrasado')
        FROM bi.testes
        WHERE situacao IN {EM_DIA} AND teste IN ('TAB', 'Coliformes')
          AND (status IN ('Incubado', 'Estriado') OR position('confirma' in status) > 0)
        GROUP BY 1, 2
        """
    ).fetchall()
    for teste, aba in (("TAB", "tab"), ("Coliformes", "coliformes")):
        doTeste = [(r, n, at) for t, r, n, at in testes if t == teste]
        if doTeste:
            grupos.append(Grupo(grupo=teste, itens=_somar(doTeste, "compostas", lambda r, a=aba: f"/leituras?aba={a}")))
    return grupos


def _com_navio_nas_leituras(con):
    """Coleta de NAVIO com análises pendentes: exercita o grupo por navio (a consulta única no lugar da de cada navio)."""
    navio = con.execute("SELECT id FROM navios WHERE nome = 'L3 NAVIO'").fetchone()[0]
    outro = con.execute("INSERT INTO navios (nome, viagem) VALUES ('L3 OUTRO', '2') RETURNING id").fetchone()[0]
    for nid, tanques in ((navio, ("L3N1", "L3N2", "L3N3")), (outro, ("L3N1",))):
        for t in tanques:
            col = con.execute(
                "INSERT INTO coletas (origem, navio_id, tanque, data_coleta) VALUES ('navio', %s, %s, CURRENT_DATE - 6) RETURNING id", (nid, t)
            ).fetchone()[0]
            for sub, dias in (("CT", 2), ("BL", 5)):
                con.execute(
                    "INSERT INTO analises (coleta_id, frasco, sub_analise, metodo, data_analise, pre_leitura_prevista, leitura_final_prevista, status) "
                    "VALUES (%s, 'Normal', %s, 'Profundidade', CURRENT_DATE - 6, CASE WHEN %s::text = 'CT' THEN NULL ELSE CURRENT_DATE - 3 END, CURRENT_DATE - 6 + %s, "
                    "CASE WHEN %s::text = 'CT' THEN 'Aguardando Leitura Final' ELSE 'Aguardando Pré-Leitura' END)",
                    (col, sub, sub, dias, sub),
                )


def test_leituras_pendentes_da_consulta_unica_por_navio_igual_a_de_uma_consulta_por_navio(historico):
    _com_navio_nas_leituras(historico)
    hoje = historico.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]
    antiga = _leituras_pendentes_antiga(historico, hoje)
    nova = rotas_leituras.leituras_pendentes(historico, hoje)
    # as pendências de águas, drops e água de consumo não mudaram: comparo só os grupos que a leva reescreveu
    reescritos = lambda gs: [g.model_dump() for g in gs if g.grupo in ("Recebimento concentrado", "Embarque FCOJ", "Recebimento NFC", "Tanques terra", "TAB", "Coliformes") or g.grupo.startswith("L3 ")]
    assert reescritos(nova) == reescritos(antiga)
    navios = [g for g in nova if g.grupo.startswith("L3 ")]
    assert {g.grupo: g.detalhe for g in navios} == {"L3 NAVIO 7": "3 tanques", "L3 OUTRO 2": "1 tanque"}


# --- _paginar: a página, o total e o resumo ------------------------------------------------------------------------------------


def _paginar_antigo(con, base, filtro, ordem, pagina, por_pagina, busca=""):
    """Cópia congelada de _paginar ANTES da leva 3 (três consultas: contar, a página e o resumo)."""
    filtro = _com_busca(filtro, busca)
    total = con.execute(f"SELECT count(*) FROM ({base}) t{filtro.sql()}", filtro.valores).fetchone()[0]
    cur = con.execute(f"SELECT * FROM ({base}) t{filtro.sql()} ORDER BY {ordem} LIMIT %s OFFSET %s", [*filtro.valores, por_pagina, (pagina - 1) * por_pagina])
    nomes = [d.name for d in cur.description]
    linhas = [dict(zip(nomes, l)) for l in cur.fetchall()]
    coluna = next((c for c in ("situacao", "status") if c in nomes), None)
    resumo = None
    if coluna:
        contados = con.execute(f"SELECT {coluna}, count(*) FROM ({base}) t{filtro.sql()} GROUP BY 1", filtro.valores).fetchall()
        resumo = [ResumoItem(rotulo=r, total=n) for r, n in sorted(((r or "Sem situação", n) for r, n in contados), key=_ordem_situacao)]
    return Pagina(total=total, pagina=pagina, por_pagina=por_pagina, linhas=linhas, resumo=resumo, resumo_coluna=coluna)


def _filtros_recebimento(**kw):
    from labflow_api.rotas_paginas import FiltrosRecebimento

    base = dict(data_de=None, data_ate=None, load=None, lote=None, fabrica=None, analise=None, situacao=None, quem=None, resultado=None)
    return FiltrosRecebimento(**{**base, **kw})


def _filtros_embarque(**kw):
    from labflow_api.rotas_paginas_mais import FiltrosEmbarque

    base = dict(data_de=None, data_ate=None, navio=None, linha=None, fase=None, load=None, fabrica=None, analise=None, situacao=None, quem=None, resultado=None)
    return FiltrosEmbarque(**{**base, **kw})


def _periodos(h):
    hoje = date.today()
    return [
        {}, {"data_de": hoje - timedelta(days=9)}, {"data_ate": hoje - timedelta(days=4)}, {"data_de": hoje - timedelta(days=7), "data_ate": hoje + timedelta(days=1)},
        {"data_de": hoje - timedelta(days=3000), "data_ate": hoje - timedelta(days=2000)}, {"data_de": hoje + timedelta(days=1)}, {"data_de": hoje - timedelta(days=5), "data_ate": hoje - timedelta(days=5)},
        {"data_de": hoje - timedelta(days=7), "analise": "B.L 72h"}, {"data_ate": hoje, "situacao": "Atrasado"}, {"data_de": hoje - timedelta(days=40), "situacao": "Ok", "analise": "C.T 48h"},
        {"data_de": hoje - timedelta(days=9), "resultado": "10"}, {"data_de": hoje - timedelta(days=9), "fabrica": "L3FAB"},
    ]


@pytest.mark.parametrize("pagina,por_pagina", [(1, 5), (2, 5), (3, 5), (1, 50), (9, 5)])
def test_paginar_novo_igual_ao_antigo_no_recebimento_e_no_embarque(historico, pagina, por_pagina):
    from labflow_api.rotas_paginas import ORDEM_RECEBIMENTO, RECEBIMENTO_POR_LOTE
    from labflow_api.rotas_paginas_mais import EMBARQUE_POR_AMOSTRA, ORDEM_EMBARQUE

    for kw in _periodos(historico):
        # Recebimento: o filtro do embarque tem navio/linha/fase; "fabrica" e "resultado" valem nos dois
        for base, ordem, montar in (
            (RECEBIMENTO_POR_LOTE, ORDEM_RECEBIMENTO, lambda: _filtros_recebimento(**kw).montar_tabela()),
            (EMBARQUE_POR_AMOSTRA, ORDEM_EMBARQUE, lambda: _filtros_embarque(**kw).montar_tabela()),
        ):
            novo = _paginar(historico, base, montar(), ordem, pagina, por_pagina, "", False, True)
            antigo_filtro = montar()
            antigo_filtro.pre_partes, antigo_filtro.pre_valores = [], []  # a referência não poda: agrupa tudo e filtra depois
            antigo = _paginar_antigo(historico, base, antigo_filtro, ordem, pagina, por_pagina)
            assert novo.model_dump(exclude={"cortado"}) == antigo.model_dump(exclude={"cortado"}), kw


def test_poda_do_periodo_so_acontece_quando_ha_datas_e_so_nas_bases_por_lote(historico):
    from labflow_api.rotas_paginas import RECEBIMENTO_BASE, RECEBIMENTO_POR_LOTE

    f = _filtros_recebimento().montar_tabela()
    assert f.com_pre(RECEBIMENTO_POR_LOTE)[1] == []  # sem data, nada a podar
    f = _filtros_recebimento(data_de=date(2026, 1, 1)).montar_tabela()
    sql, valores = f.com_pre(RECEBIMENTO_POR_LOTE)
    assert "WHERE ((analise = %s" in sql and len(valores) == 9
    assert f.com_pre(RECEBIMENTO_BASE) == (RECEBIMENTO_BASE, [])  # base sem a marca: nada muda (o filtro de fora basta)


def test_resumo_falso_nao_recalcula_e_tudo_traz_as_linhas_sem_resumo(historico):
    from labflow_api.rotas_paginas import ORDEM_RECEBIMENTO, RECEBIMENTO_POR_LOTE

    f = lambda: _filtros_recebimento(load="L3-LOAD").montar_tabela()  # só o que esta semente criou
    cheio = _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 1, 4)
    assert cheio.resumo and cheio.total == len(DESLOCAMENTOS)
    sem = _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 2, 4, "", False, False)
    assert sem.resumo is None and sem.total == cheio.total and sem.linhas == _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 2, 4).linhas
    todas = _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 1, 2000, "", True, True)
    assert todas.resumo is None and todas.cortado is False and len(todas.linhas) == len(DESLOCAMENTOS) == todas.total
    assert [l["lote"] for l in todas.linhas] == [l["lote"] for p in (1, 2, 3, 4) for l in _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, p, 4).linhas]
    cortada = _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 1, 5, "", True, True)
    assert cortada.cortado is True and len(cortada.linhas) == 5 and cortada.total == len(DESLOCAMENTOS)  # o total real, contado só no corte
    with pytest.raises(Exception) as erro:
        _paginar(historico, RECEBIMENTO_POR_LOTE, f(), ORDEM_RECEBIMENTO, 1, 201, "", False, True)
    assert getattr(erro.value, "status_code", None) == 422


# --- pela API: a validação do limite e o que o Coletor não vê -----------------------------------------------------------------


SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        criar_pessoa(usuario=f"{cargo.lower()}.leva3", cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": f"{cargo.lower()}.leva3", "senha": SENHA}).status_code == 200

    return _logar


@pytest.mark.parametrize("caminho", ["/paginas/coletas", "/paginas/recebimento", "/paginas/embarque", "/paginas/drops", "/paginas/testes", "/paginas/tanques-terra", "/paginas/navios"])
def test_api_limite_de_200_so_sobe_com_tudo_e_vai_ate_2000(cliente, logado, historico, caminho):
    logado()
    assert cliente.get(caminho, params={"por_pagina": 200}).status_code == 200
    r = cliente.get(caminho, params={"por_pagina": 201})
    assert r.status_code == 422, caminho
    assert cliente.get(caminho, params={"por_pagina": 2001, "tudo": True}).status_code == 422  # o teto é de 2000
    tudo = cliente.get(caminho, params={"por_pagina": 2000, "tudo": True})
    assert tudo.status_code == 200
    corpo = tudo.json()
    assert corpo["resumo"] is None and corpo["cortado"] is False and corpo["total"] == len(corpo["linhas"])
    normal = cliente.get(caminho, params={"por_pagina": 200}).json()
    assert corpo["linhas"][: len(normal["linhas"])] == normal["linhas"] and normal["cortado"] is None


def test_api_resumo_falso_e_o_total_da_pagina_continuam_certos(cliente, logado, historico):
    logado()
    p1 = cliente.get("/paginas/recebimento", params={"por_pagina": 4}).json()
    p2 = cliente.get("/paginas/recebimento", params={"por_pagina": 4, "pagina": 2, "resumo": False}).json()
    assert p1["resumo"] and p2["resumo"] is None and p1["total"] == p2["total"] and p2["pagina"] == 2
    assert cliente.get("/paginas/recebimento", params={"por_pagina": 4, "pagina": 99}).json()["total"] == p1["total"]  # além do fim


def test_api_coletor_continua_barrado_nas_paginas_do_laboratorio_mesmo_com_tudo(cliente, logado, historico):
    logado("Coletor")
    for caminho in ("/paginas/recebimento", "/paginas/embarque"):
        assert cliente.get(caminho, params={"por_pagina": 2000, "tudo": True}).status_code == 403
