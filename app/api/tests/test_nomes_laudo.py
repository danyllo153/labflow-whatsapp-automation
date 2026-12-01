"""Quem vai no laudo (086, 27/11): escolher por data (fluxo laminar) e pela folha inteira (recebimento). Dados fictícios.

Sem ninguém marcado o NOME sai com quem registrou (Lite e Completa). Campo de nome único = uma pessoa só. O Visto nunca é escrito."""

import io
from datetime import date

import pytest

from pypdf import PdfReader

from labflow_api import laudos, nomes_laudo

SENHA = "Senha-de-teste-1"
DIA = date(2026, 10, 20)


@pytest.fixture
def logado(cliente, criar_pessoa):
    ana = criar_pessoa(usuario="ana.teste", cargo="Analista")
    assert cliente.post("/login", json={"usuario": "ana.teste", "senha": SENHA}).status_code == 200
    return ana


@pytest.fixture
def folha_do_fluxo(conexao, logado):
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('fluxo-laminar') RETURNING id").fetchone()[0]
    conexao.execute(
        "INSERT INTO app.fluxo_laminar (dia, preenchido_por, pagina_id) VALUES (%s, %s, %s)", (DIA, logado, pagina)
    )
    return pagina


def test_sem_escolha_vem_cada_dia_da_folha_vazio(cliente, folha_do_fluxo):
    r = cliente.get(f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}")
    assert r.status_code == 200
    corpo = r.json()
    assert corpo["por"] == "dia" and corpo["pode_mudar"] is True
    assert corpo["escolhas"] == [{"dia": "2026-10-20", "pessoas": [], "sugeridas": []}]
    assert "ana.teste (teste)" in [p["nome"] for p in corpo["pessoas"]]


def test_campo_unico_aceita_uma_pessoa_e_recusa_duas(cliente, conexao, criar_pessoa, folha_do_fluxo, logado):
    bruno = criar_pessoa(usuario="bruno.teste")
    url = f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}"
    assert cliente.get(url).json()["unica"] is True
    assert cliente.put(url, json={"dia": "2026-10-20", "pessoas": [bruno, logado]}).status_code == 422
    r = cliente.put(url, json={"dia": "2026-10-20", "pessoas": [bruno]})
    assert r.status_code == 200 and r.json()["escolhas"][0]["pessoas"] == [bruno]
    assert nomes_laudo.escolhidos(conexao, "fluxo-laminar", folha_do_fluxo, DIA) == ["bruno.teste"]
    assert nomes_laudo.no_pdf(conexao, "fluxo-laminar", folha_do_fluxo, DIA, ["Outro"]) == "bruno.teste"


def test_campo_largo_aceita_varias_pessoas(cliente, conexao, criar_pessoa, logado):
    bruno = criar_pessoa(usuario="bruno.teste")
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('embarque-fcoj') RETURNING id").fetchone()[0]
    url = f"/laudos-nomes/embarque-fcoj/{pagina}"
    assert cliente.get(url).json()["unica"] is False
    assert cliente.put(url, json={"pessoas": [bruno, logado]}).status_code == 200
    assert nomes_laudo.no_pdf(conexao, "embarque-fcoj", pagina, None, ["Outro"]) == "bruno.teste, ana.teste"


def test_sem_escolha_sai_quem_registrou_e_so_o_primeiro_no_campo_unico(cliente, conexao, folha_do_fluxo, logado, monkeypatch):
    url = f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}"
    cliente.put(url, json={"dia": "2026-10-20", "pessoas": [logado]})
    assert cliente.put(url, json={"dia": "2026-10-20", "pessoas": []}).json()["escolhas"][0]["pessoas"] == []
    assert nomes_laudo.escolhidos(conexao, "fluxo-laminar", folha_do_fluxo, DIA) is None
    for lite in ("0", "1"):  # a Lite deixou de sair em branco: igual à Completa
        monkeypatch.setenv("LABFLOW_LITE", lite)
        assert nomes_laudo.no_pdf(conexao, "fluxo-laminar", folha_do_fluxo, DIA, ["Ana", "Bia"]) == "Ana"
        assert nomes_laudo.no_pdf(conexao, "recebimento-fcoj", 1, None, ["Ana", "Bia"]) == "Ana, Bia"


def test_recusa_dia_fora_da_folha_pessoa_de_fora_e_folha_finalizada(cliente, conexao, folha_do_fluxo, logado):
    url = f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}"
    assert cliente.put(url, json={"dia": "2026-10-21", "pessoas": [logado]}).status_code == 422
    assert cliente.put(url, json={"dia": "2026-10-20", "pessoas": [999999999]}).status_code == 422
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now(), impresso_por = %s WHERE id = %s", (logado, folha_do_fluxo))
    assert cliente.put(url, json={"dia": "2026-10-20", "pessoas": [logado]}).status_code == 409
    assert cliente.get(url).json()["pode_mudar"] is False


def test_recebimento_e_pela_folha_inteira(cliente, conexao, logado):
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('recebimento-fcoj') RETURNING id").fetchone()[0]
    url = f"/laudos-nomes/recebimento-fcoj/{pagina}"
    corpo = cliente.get(url).json()
    assert corpo["por"] == "folha" and corpo["escolhas"][0]["dia"] is None
    assert cliente.put(url, json={"dia": "2026-10-20", "pessoas": [logado]}).status_code == 422
    assert cliente.put(url, json={"pessoas": [logado]}).status_code == 200
    assert nomes_laudo.no_pdf(conexao, "recebimento-fcoj", pagina, None, []) == "ana.teste"


def test_laudo_sem_nome_e_folha_de_outro_laudo_dao_404(cliente, conexao, folha_do_fluxo):
    assert cliente.get(f"/laudos-nomes/coliformes/{folha_do_fluxo}").status_code == 404
    assert cliente.get(f"/laudos-nomes/incubacao/{folha_do_fluxo}").status_code == 404  # a folha é do fluxo laminar
    assert cliente.get(f"/laudos-nomes/material-asseptico/{folha_do_fluxo}").status_code == 404


def test_sugere_quem_marcou_entrada_no_turno_do_dia(cliente, conexao, folha_do_fluxo, logado):
    turno = conexao.execute("SELECT id FROM app.turnos ORDER BY id LIMIT 1").fetchone()
    if turno is None:
        pytest.skip("banco de teste sem turnos")
    conexao.execute(
        "INSERT INTO app.entradas_turno (dia, turno_id, usuario_id, entrada, saida) VALUES (%s, %s, %s, now() - interval '1 hour', now())",
        (DIA, turno[0], logado),
    )
    assert cliente.get(f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}").json()["escolhas"][0]["sugeridas"] == [logado]


def test_sem_login_nao_entra(cliente):
    assert cliente.get("/laudos-nomes/fluxo-laminar/1").status_code == 401


def _texto(pdf: bytes) -> str:
    return "".join(p.extract_text() for p in PdfReader(io.BytesIO(pdf)).pages)


@pytest.mark.parametrize("laudo", ["incubacao", "meios-OSA", "recebimento-fcoj", "recebimento-nfc", "embarque-fcoj"])
def test_laudos_de_folha_inteira_o_nome_sai_no_pdf_e_sem_marcar_fica_em_branco(cliente, conexao, logado, laudo, monkeypatch):
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (laudo,)).fetchone()[0]
    url = f"/laudos-nomes/{laudo}/{pagina}"
    assert cliente.get(url).json()["por"] == "folha"
    assert cliente.put(url, json={"pessoas": [logado]}).status_code == 200
    monkeypatch.setenv("LABFLOW_LITE", "1")  # daqui em diante só o PDF (a API da Completa foi usada acima)
    assert nomes_laudo.no_pdf(conexao, laudo, pagina, None, []) == "ana.teste"
    assert "ana.teste" in _texto(laudos.LAUDOS[laudo].gerar(conexao, pagina, None))
    # sem ninguém marcado, o campo sai com quem registrou (aqui ninguém registrou nada: em branco)
    monkeypatch.delenv("LABFLOW_LITE")
    assert cliente.put(url, json={"pessoas": []}).status_code == 200
    monkeypatch.setenv("LABFLOW_LITE", "1")
    assert "ana.teste" not in _texto(laudos.LAUDOS[laudo].gerar(conexao, pagina, None))


def test_depois_do_rotulo_acha_o_nome_no_rodape_do_modelo():
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.setFont("Times-Roman", 10)
    c.drawString(40, A4[1] - 100, "Nome da tabela")  # acima da tabela: não conta
    c.drawString(40, A4[1] - 700, "Nome:")
    c.drawString(400, A4[1] - 700, "Visto:")
    c.save()
    cel = laudos.depois_do_rotulo(saida.getvalue(), ("Nome",), "Ana", (0, 1, 2, 3), abaixo_de=650)
    assert cel is not None and 60 < cel.x0 < 75 and cel.x1 < 400 and 690 < cel.topo < 700
    assert laudos.depois_do_rotulo(None, ("Nome",), "Ana", (10, 200, 660, 675)).x0 == 10
    assert laudos.depois_do_rotulo(None, ("Nome",), "", (10, 200, 660, 675)) is None


def test_nome_no_lugar_certo_do_modelo_fictício_da_incubacao(conexao, logado, monkeypatch):
    """O Nome vai logo depois do rótulo "Nome:" do modelo enviado (aqui, um modelo inventado só para o teste)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    monkeypatch.setenv("LABFLOW_LITE", "1")
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.setFont("Times-Roman", 10)
    c.drawString(40, A4[1] - 700, "Nome:")
    c.drawString(400, A4[1] - 700, "Visto:")
    c.save()
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('incubacao') RETURNING id").fetchone()[0]
    conexao.execute(
        "INSERT INTO app.nomes_no_laudo (laudo, pagina_id, dia, pessoas, escolhido_por) VALUES ('incubacao', %s, NULL, %s, %s)",
        (pagina, [logado], logado),
    )
    pdf = laudos.LAUDOS["incubacao"].gerar(conexao, pagina, saida.getvalue())
    pecas: list[tuple[str, float, float]] = []
    for pagina_pdf in PdfReader(io.BytesIO(pdf)).pages:
        pagina_pdf.extract_text(visitor_text=lambda t, cm, tm, fd, fs: pecas.append((t.strip(), tm[4], tm[5])) if t.strip() else None)
    x = {t: (px, py) for t, px, py in pecas}
    assert "ana.teste" in x, pecas
    (nx, ny), (ax, ay), (vx, vy) = x["Nome:"], x["ana.teste"], x["Visto:"]
    assert nx < ax < vx and abs(ay - ny) < 6  # na mesma linha do rótulo, entre o Nome: e o Visto:


def test_so_quem_lanca_escolhe_os_nomes_403(cliente, conexao, criar_pessoa, folha_do_fluxo):
    criar_pessoa(usuario="cris.teste", cargo="Consultor")
    cliente.cookies.clear()
    assert cliente.post("/login", json={"usuario": "cris.teste", "senha": SENHA}).status_code == 200
    assert cliente.get(f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}").status_code == 403
    assert cliente.put(f"/laudos-nomes/fluxo-laminar/{folha_do_fluxo}", json={"dia": "2026-10-20", "pessoas": []}).status_code == 403


@pytest.mark.parametrize("meio", ["OSA", "PDA", "PCA", "Wort"])
def test_meios_o_nome_vai_na_caixa_nome_do_analista_e_nao_ao_lado_do_titulo_analista(conexao, logado, monkeypatch, meio):
    """30/11 (bug do Danyllo): no modelo dos meios o título "Analista" fica uma linha ACIMA de "Nome:"; o nome saía ao lado do título.
    Modelo FICTÍCIO com a mesma disposição: título "Analista" / "Resp.pela Correta Aplicação" e, abaixo, Nome: Visto: Nome: Visto:."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    monkeypatch.setenv("LABFLOW_LITE", "1")
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.setFont("Times-Roman", 12)
    c.drawString(165, A4[1] - 674, "Analista")
    c.drawString(379, A4[1] - 674, "Resp.pela Correta Aplicação")
    for x, t in ((45, "Nome:"), (186, "Visto:"), (314, "Nome:"), (449, "Visto:")):
        c.drawString(x, A4[1] - 688, t)
    c.save()
    laudo = f"meios-{meio}"
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (laudo,)).fetchone()[0]
    conexao.execute(
        "INSERT INTO app.nomes_no_laudo (laudo, pagina_id, dia, pessoas, escolhido_por) VALUES (%s, %s, NULL, %s, %s)",
        (laudo, pagina, [logado], logado),
    )
    pdf = laudos.LAUDOS[laudo].gerar(conexao, pagina, saida.getvalue())
    pecas: list[tuple[str, float, float]] = []
    tamanhos: dict[str, float] = {}
    for p in PdfReader(io.BytesIO(pdf)).pages:
        p.extract_text(visitor_text=lambda t, cm, tm, fd, fs: (pecas.append((t.strip(), tm[4], tm[5])), tamanhos.update({t.strip(): fs * abs(tm[0])})) if t.strip() else None)
    assert abs(tamanhos["ana.teste"] - tamanhos["Nome:"]) < 0.3, tamanhos  # 01/12: o nome sai do tamanho da letra do rótulo "Nome:"
    nome = [(x, y) for t, x, y in pecas if t == "ana.teste"]
    assert len(nome) == 1, pecas
    (nx, ny), = nome
    assert 45 + 25 < nx < 186  # depois do "Nome:" da caixa do Analista e antes do "Visto:"
    assert abs(ny - (A4[1] - 688)) < 4  # na linha do "Nome:", não na do título "Analista" (14 pt acima)


# --- o nome que sai quando ninguém escolheu: quem registrou (Lite) -------------------------------------------------------


def _esterilizacao(conexao, laudo_id, ciclo, quem, quando):
    conexao.execute(
        "INSERT INTO app.esterilizacoes (tipo, ciclo, turno_id, dia, feita_por, feita_em, laudo_id) VALUES ('Ponteira', %s, 1, %s, %s, %s, %s)",
        (ciclo, DIA, quem, quando, laudo_id),
    )


def test_esterilizacao_sai_quem_registrou_cada_ciclo_sem_o_nome_do_dia(cliente, conexao, criar_pessoa, logado, monkeypatch):
    from datetime import datetime, timezone

    from labflow_api import laudo_esterilizacao

    monkeypatch.setenv("LABFLOW_LITE", "1")
    bruno = criar_pessoa(usuario="bruno.teste")
    laudo_id = conexao.execute("INSERT INTO app.laudos_esterilizacao DEFAULT VALUES RETURNING id").fetchone()[0]
    t = datetime(2026, 10, 20, 12, 0, tzinfo=timezone.utc)
    _esterilizacao(conexao, laudo_id, "100/26", logado, t)
    _esterilizacao(conexao, laudo_id, "101/26", bruno, t.replace(hour=13))
    _esterilizacao(conexao, laudo_id, "101/26", logado, t.replace(hour=14))  # o mesmo ciclo, outra pessoa: sai só o primeiro
    # um nome escolhido para o dia (086) não vale mais aqui
    conexao.execute(
        "INSERT INTO app.nomes_no_laudo (laudo, pagina_id, dia, pessoas, escolhido_por) VALUES ('esterilizacao', %s, %s, %s, %s)",
        (laudo_id, DIA, [logado], logado),
    )
    linhas = laudo_esterilizacao.linhas_da_pagina(conexao, laudo_id)
    assert [(l["ciclo"], l["analista"]) for l in linhas] == [("100/26", "ana.teste"), ("101/26", "bruno.teste")]
    monkeypatch.delenv("LABFLOW_LITE")  # a API da Completa para chamar a rota
    assert cliente.get(f"/laudos-nomes/esterilizacao/{laudo_id}").status_code == 404  # sem escolha de nomes na esterilização


def test_fluxo_sem_escolha_na_lite_leva_quem_registrou_e_com_escolha_a_escolha(conexao, logado, criar_pessoa, monkeypatch):
    monkeypatch.setenv("LABFLOW_LITE", "1")
    bruno = criar_pessoa(usuario="bruno.teste")
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('fluxo-laminar') RETURNING id").fetchone()[0]
    conexao.execute("INSERT INTO app.fluxo_laminar (dia, preenchido_por, pagina_id) VALUES (%s, %s, %s)", (DIA, logado, pagina))
    assert "ana.teste" in _texto(laudos.LAUDOS["fluxo-laminar"].gerar(conexao, pagina, None))
    conexao.execute(
        "INSERT INTO app.nomes_no_laudo (laudo, pagina_id, dia, pessoas, escolhido_por) VALUES ('fluxo-laminar', %s, %s, %s, %s)",
        (pagina, DIA, [bruno], logado),
    )
    texto = _texto(laudos.LAUDOS["fluxo-laminar"].gerar(conexao, pagina, None))
    assert "bruno.teste" in texto and "ana.teste" not in texto


def test_meios_e_incubacao_sem_escolha_levam_quem_lancou(conexao, logado, criar_pessoa, monkeypatch):
    monkeypatch.setenv("LABFLOW_LITE", "1")
    bruno = criar_pessoa(usuario="bruno.teste")
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES ('meios-OSA') RETURNING id").fetchone()[0]
    for lote, quem in (("L1", logado), ("L2", bruno), ("L3", logado)):
        conexao.execute(
            "INSERT INTO app.lotes_meio (meio, lote, recebido_em, cadastrado_por, pagina_id) VALUES ('OSA', %s, '2026-10-20', %s, %s)",
            (lote, quem, pagina),
        )
    texto = _texto(laudos.LAUDOS["meios-OSA"].gerar(conexao, pagina, None))
    assert "ana.teste" in texto and "bruno.teste" not in texto  # campo único: só o primeiro
    # com escolha, vale a escolha
    conexao.execute(
        "INSERT INTO app.nomes_no_laudo (laudo, pagina_id, dia, pessoas, escolhido_por) VALUES ('meios-OSA', %s, NULL, %s, %s)",
        (pagina, [bruno], logado),
    )
    texto = _texto(laudos.LAUDOS["meios-OSA"].gerar(conexao, pagina, None))
    assert "bruno.teste" in texto and "ana.teste" not in texto


@pytest.mark.parametrize("laudo", ["contra-embarque", "contra-recebimento"])
def test_contra_amostra_o_nome_e_de_quem_finalizou_a_folha(conexao, logado, laudo):
    """O "Nome:" do bloco Analista (o primeiro da linha) é de quem finalizou a folha; aberta, em branco. O Nome do bloco do
    Responsável (o segundo da linha) e os Vistos nunca são escritos. Modelo FICTÍCIO."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.setFont("Times-Roman", 10)
    for x, t in ((40, "Nome:"), (150, "Visto:"), (266, "Nome:"), (380, "Visto:")):
        c.drawString(x, A4[1] - 705, t)
    c.save()
    modelo = saida.getvalue()
    pagina = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (laudo,)).fetchone()[0]
    assert "ana.teste" not in _texto(laudos.LAUDOS[laudo].gerar(conexao, pagina, modelo))  # folha aberta
    conexao.execute("UPDATE app.paginas_laudo SET impresso_em = now(), impresso_por = %s WHERE id = %s", (logado, pagina))
    pdf = laudos.LAUDOS[laudo].gerar(conexao, pagina, modelo)
    pecas: list[tuple[str, float]] = []
    for p in PdfReader(io.BytesIO(pdf)).pages:
        p.extract_text(visitor_text=lambda t, cm, tm, fd, fs: pecas.append((t.strip(), tm[4])) if t.strip() else None)
    nome = [x for t, x in pecas if t == "ana.teste"]
    assert len(nome) == 1 and 40 < nome[0] < 150  # entre o primeiro "Nome:" e o primeiro "Visto:"
