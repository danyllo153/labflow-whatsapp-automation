"""Aba Desvios: histórico importado da planilha (migration 126, P22) e laudo "Desvio em análise" (P21).

As planilhas são FICTÍCIAS, geradas aqui com a mesma estrutura das reais (aba "Desvio geral" com título e cabeçalho mais abaixo, aba
"Visão geral" com dois níveis de título): nenhuma planilha, nome de arquivo, navio, fábrica ou pessoa de verdade entra no teste.
"""

import io
from datetime import date, datetime, timedelta
from zoneinfo import ZoneInfo

import pytest
from openpyxl import Workbook

from labflow_api import importar_desvios as imp
from labflow_api import laudo_desvio

SENHA = "Senha-de-teste-1"
BASE = "/paginas/desvios-historico"
HOJE = datetime.now(ZoneInfo("America/Sao_Paulo")).date()
D1 = datetime(2023, 3, 10)
D2 = datetime(2023, 5, 2)
CADASTRO = {"FAB A": "FAB A", "FAB B": "FAB B"}


@pytest.fixture(autouse=True)
def _sem_laudo_automatico_do_app(monkeypatch):
    """Estes testes contam linhas do Histórico e dos laudos: a geração automática dos desvios da demonstração (153) fica para
    tests/test_desvios_do_app.py."""
    from labflow_api import desvios_do_app

    monkeypatch.setattr(desvios_do_app, "sincronizar", lambda con: 0)


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista", usuario=None):
        usuario = usuario or f"{cargo.lower()}.desv"
        uid = criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200
        return uid

    return _logar


@pytest.fixture(autouse=True)
def fabricas_ficticias(conexao):
    for nome in CADASTRO.values():
        conexao.execute("INSERT INTO fabricas (nome) VALUES (%s) ON CONFLICT DO NOTHING", (nome,))


def salvar(livro: Workbook) -> bytes:
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


CAB_GERAL = [None, "Data", "Navio", "Viagem", "Recebimento (Load/batch)", "TQ terra ", "Produto", "Origem ", "TQ navio embarcado",
             "TQ terra armazenado", "Destino", "Informado", "Ocorrência", "DESCARTE"]


def linha_geral(data=D1, navio="Navio Teste", viagem=101, load="*", tq="12", produto="NFC", origem="FAB A", tq_navio="3S", armazenado="34",
                destino="XYZ", informado="SIM", ocorrencia="Levedura nos drops fictícios", descarte=111):
    return [None, data, navio, viagem, load, tq, produto, origem, tq_navio, armazenado, destino, informado, ocorrencia, descarte]


CAB_VISAO = [None, "OCORRÊNCIA", "DATA", "PRODUTO", "NAVIO/TK FARM\nRECEBIMENTO", "TANQUE TERRA", "TANQUE NAVIO ", "LOAD ", "ITEM", "ORIGEM",
             "AÇÃO CORRETIVA", "SITUAÇÃO "]


def planilha(geral=None, visao=None, com_visao=True) -> bytes:
    livro = Workbook()
    ws = livro.active
    ws.title = "DESVIO GERAL"
    ws.append(["DESVIO GERAL"])
    ws.append([])
    ws.append([])
    ws.append([])
    ws.append(CAB_GERAL)
    for l in geral if geral is not None else [linha_geral(), linha_geral(data=D2, navio="Recebimento", viagem="*", load=90001, tq="*",
                                                                          produto="FCOJ", origem="FAB B", ocorrencia="Colônia na CT do lote")]:
        ws.append(l)
    if com_visao:
        v = livro.create_sheet("VISÃO GERAL")
        v.append([])
        v.append([None, "DESVIO GERAL "])
        v.append([None, None, None, None, None, "NAVIO EMBARCADO", None, "RECEBIMENTO"])
        v.append(CAB_VISAO)
        for l in visao if visao is not None else [[None, "Crescimento em drop fictício", datetime(2022, 1, 10), "NFC", "Navio Teste 64", "37", "5P", "-", "-", "-",
                                                    "Foi repetida a análise", "ok"]]:
            v.append(l)
    return salvar(livro)


# ---------------------------------------------------------------- leitura (sem banco)
def test_le_as_duas_abas_e_trata_asterisco_como_vazio():
    lido = imp.ler(planilha(), CADASTRO, HOJE)
    assert lido.abas_lidas == ["Desvio geral", "Visão geral"] and lido.erros == [] and lido.lidas == 3
    geral = [l for l in lido.validas if l.fonte == "Desvio geral"]
    assert geral[0].navio == "Navio Teste" and geral[0].viagem == "101" and geral[0].load is None and geral[0].informado is True
    assert geral[1].load == "90001" and geral[1].viagem is None and geral[1].tanque_terra is None  # "*" = não se aplica
    assert geral[0].fabrica == "FAB A" and geral[1].fabrica == "FAB B"
    visao = next(l for l in lido.validas if l.fonte == "Visão geral")
    assert visao.acao_corretiva == "Foi repetida a análise" and visao.situacao == "ok" and visao.load is None and visao.fabrica is None
    assert len({l.chave for l in lido.validas}) == 3 and all(len(l.chave) == 64 for l in lido.validas)


def test_descarte_e_conta_da_planilha_e_nao_conta_como_linha():
    # linha só com o "Descarte" (valor calculado pela planilha) não é desvio
    lido = imp.ler(planilha(geral=[[None] * 13 + [1597], linha_geral()], com_visao=False), CADASTRO, HOJE)
    assert lido.lidas == 1 and len(lido.validas) == 1


def test_erros_por_linha_sem_derrubar_o_resto():
    geral = [
        linha_geral(ocorrencia=None),  # falta a ocorrência
        linha_geral(data=datetime.combine(HOJE + timedelta(days=3), datetime.min.time())),  # futuro
        linha_geral(data=datetime(1999, 1, 1)),
        linha_geral(data="sem data"),
        linha_geral(informado="talvez"),
        linha_geral(ocorrencia="x" * 501),
        linha_geral(ocorrencia="boa"),
    ]
    lido = imp.ler(planilha(geral=geral, com_visao=False), CADASTRO, HOJE)
    assert len(lido.validas) == 1 and lido.validas[0].ocorrencia == "boa"
    motivos = " | ".join(m for _, _, m in lido.erros)
    for parte in ("Falta a ocorrência", "no futuro", "antes de 2000", "Data inválida", "Informado", "passa de 500"):
        assert parte in motivos, parte
    assert all(aba == "Desvio geral" for aba, _, _ in lido.erros)


def test_texto_que_comeca_com_igual_e_recusado():
    # (uma fórmula de verdade chega como valor guardado, nunca é recalculada; o texto "=..." é que não entra)
    with pytest.raises(ValueError, match="fórmulas"):
        imp._campo("=1+1", "Ocorrência", 500)
    with pytest.raises(ValueError, match="controle"):
        imp._campo("ab", "Ocorrência", 500)
    assert imp._campo(" * ", "Origem", 40) is None
    assert imp._campo("linha 1\nlinha 2", "Ocorrência", 500) == "linha 1 linha 2"


def test_repetida_no_arquivo_tem_a_mesma_chave():
    lido = imp.ler(planilha(geral=[linha_geral(), linha_geral()], com_visao=False), CADASTRO, HOJE)
    assert len(lido.validas) == 2 and lido.validas[0].chave == lido.validas[1].chave


@pytest.mark.parametrize(
    "conteudo,trecho",
    [
        (b"", "vazio"),
        (b"isto nao e uma planilha", "não é um .xlsx"),
        (salvar(Workbook()), "Não reconheci a planilha de desvios"),
    ],
)
def test_arquivo_recusado(conteudo, trecho):
    with pytest.raises(imp.ArquivoRecusado, match=trecho):
        imp.ler(conteudo, CADASTRO, HOJE)


def test_aba_com_o_nome_certo_mas_sem_titulos_e_ignorada():
    livro = Workbook()
    livro.active.title = "Desvio geral"
    livro.active.append(["nada", "do formato"])
    with pytest.raises(imp.ArquivoRecusado):
        imp.ler(salvar(livro), CADASTRO, HOJE)


def test_fabrica_fora_do_cadastro_espera_escolha_e_o_ajuste_vale():
    geral = [linha_geral(origem="Fab. A"), linha_geral(ocorrencia="outra", origem="ZZZ"), linha_geral(ocorrencia="terceira", origem="-")]
    sem = imp.ler(planilha(geral=geral, com_visao=False), CADASTRO, HOJE)
    assert [l.fabrica for l in sem.validas] == [None, None, None]
    assert [l.fabrica_veio for l in sem.validas] == ["FAB. A", "ZZZ", None]
    com = imp.ler(planilha(geral=geral, com_visao=False), CADASTRO, HOJE, {"FAB. A": "FAB A", "ZZZ": None})
    assert [l.fabrica for l in com.validas] == ["FAB A", None, None] and all(l.fabrica_veio is None for l in com.validas)


def test_sugerir_fabrica_so_quando_ha_uma_parecida_clara():
    cad = {"AQA": "AQA", "COL": "COL", "UCH": "UCH"}
    assert imp.sugerir_fabrica("Aqa.", cad) == "AQA"
    assert imp.sugerir_fabrica("COL-1", cad) == "COL"
    assert imp.sugerir_fabrica("TMG", cad) is None
    assert imp.sugerir_fabrica("X", {}) is None


# ---------------------------------------------------------------- a API
def enviar(cliente, conteudo, caminho, **params):
    return cliente.post(f"{BASE}/{caminho}", content=conteudo, params=params, headers={"Content-Type": "application/octet-stream"})


def test_previa_nao_grava_e_gravar_nao_duplica(cliente, logado, conexao):
    logado()
    arquivo = planilha()
    p = enviar(cliente, arquivo, "previa")
    assert p.status_code == 200, p.text
    j = p.json()
    assert (j["lidas"], j["novas"], j["ja_existem"], j["com_erro"]) == (3, 3, 0, 0)
    assert j["abas_lidas"] == ["Desvio geral", "Visão geral"] and j["periodo_de"] == "2022-01-10" and j["periodo_ate"] == "2023-05-02"
    assert j["fabricas_a_conferir"] == [] and j["sem_fabrica"] == 1  # a aba "Visão geral" do exemplo não tem origem
    assert conexao.execute("SELECT count(*) FROM app.desvios_importados").fetchone()[0] == 0

    g = enviar(cliente, arquivo, "gravar", arquivo="desvios.xlsx")
    assert g.status_code == 201 and g.json()["importadas"] == 3 and g.json()["importacao_id"]
    assert conexao.execute("SELECT count(*) FROM app.desvios_importados").fetchone()[0] == 3

    p2 = enviar(cliente, arquivo, "previa").json()
    assert (p2["novas"], p2["ja_importadas"], p2["ja_existem"]) == (0, 3, 3)
    g2 = enviar(cliente, arquivo, "gravar").json()
    assert g2["importacao_id"] is None and g2["importadas"] == 0 and "Nada novo" in g2["texto"]
    assert conexao.execute("SELECT count(*) FROM app.importacoes_desvios").fetchone()[0] == 1


def test_repetida_no_arquivo_entra_uma_vez(cliente, logado):
    logado()
    j = enviar(cliente, planilha(geral=[linha_geral(), linha_geral()], com_visao=False), "previa").json()
    assert (j["novas"], j["repetidas_no_arquivo"], j["ja_existem"]) == (1, 1, 1)


def test_reimportar_com_linha_nova_so_entra_a_nova(cliente, logado):
    logado()
    assert enviar(cliente, planilha(), "gravar").json()["importadas"] == 3
    mais = planilha(geral=[linha_geral(), linha_geral(data=D2, navio="Recebimento", viagem="*", load=90001, tq="*", produto="FCOJ", origem="FAB B",
                                                       ocorrencia="Colônia na CT do lote"), linha_geral(ocorrencia="desvio novo")])
    j = enviar(cliente, mais, "previa").json()
    assert (j["novas"], j["ja_importadas"]) == (1, 3)  # as 2 de "Desvio geral" e a 1 de "Visão geral" já estavam
    assert j["exemplos"][0]["ocorrencia"] == "desvio novo"
    assert enviar(cliente, mais, "gravar").json()["importadas"] == 1


def test_fabrica_a_conferir_com_sugestao_e_ajuste_no_gravar(cliente, logado, conexao):
    logado()
    arquivo = planilha(geral=[linha_geral(origem="fab b."), linha_geral(ocorrencia="outro", origem="ZZZ QUALQUER")], com_visao=False)
    j = enviar(cliente, arquivo, "previa").json()
    por_veio = {f["como_veio"]: f for f in j["fabricas_a_conferir"]}
    assert por_veio["FAB B."]["sugestao"] == "FAB B" and por_veio["ZZZ QUALQUER"]["sugestao"] is None
    assert j["sem_fabrica"] == 2 and "FAB A" in j["fabricas_cadastro"]

    import json

    ajustes = json.dumps({por_veio["FAB B."]["chave"]: "FAB B", por_veio["ZZZ QUALQUER"]["chave"]: None})
    j2 = enviar(cliente, arquivo, "previa", ajustes_fabricas=ajustes).json()
    assert j2["fabricas_a_conferir"] == [] and j2["sem_fabrica"] == 1
    assert enviar(cliente, arquivo, "gravar", ajustes_fabricas=ajustes).json()["importadas"] == 2
    fabricas = [f for (f,) in conexao.execute("SELECT fabrica FROM app.desvios_importados ORDER BY ocorrencia").fetchall()]
    assert sorted(fabricas, key=str) == ["FAB B", None]  # só entra fábrica do cadastro


def test_ajuste_de_fabrica_fora_do_cadastro_e_recusado(cliente, logado):
    logado()
    r = enviar(cliente, planilha(), "previa", ajustes_fabricas='{"TMG": "NAO EXISTE"}')
    assert r.status_code == 422 and "fora do cadastro" in r.json()["detail"]
    assert enviar(cliente, planilha(), "previa", ajustes_fabricas="{isto nao e json").status_code == 422


def test_planilha_ruim_volta_422_sem_detalhe_tecnico(cliente, logado):
    logado()
    r = enviar(cliente, b"nao e xlsx", "previa")
    assert r.status_code == 422 and "xlsx" in r.json()["detail"] and "Traceback" not in r.text


def test_arquivo_grande_demais_e_recusado(cliente, logado):
    logado()
    r = enviar(cliente, b"PK\x03\x04" + b"0" * (6 * 1024 * 1024), "previa")
    assert r.status_code == 422 and "MB" in r.json()["detail"]


def test_permissoes(cliente, logado):
    assert enviar(cliente, planilha(), "previa").status_code == 401  # sem login
    logado("Coletor")
    assert enviar(cliente, planilha(), "previa").status_code == 403
    assert enviar(cliente, planilha(), "gravar").status_code == 403
    assert cliente.get(f"{BASE}/importacoes").status_code == 403
    assert cliente.get(f"{BASE}/laudo/historico/1").status_code == 403
    assert cliente.put(f"{BASE}/laudo/modelo", content=b"%PDF").status_code == 403


def test_historico_lista_busca_e_escapa_curinga(cliente, logado):
    logado()
    enviar(cliente, planilha(geral=[linha_geral(ocorrencia="Crescimento 100% estranho"), linha_geral(ocorrencia="Outra coisa", navio="Outro")],
                             com_visao=False), "gravar")
    todos = cliente.get(BASE).json()
    assert todos["total"] == 2 and todos["mostrando"] == 2
    assert [i["ocorrencia"] for i in cliente.get(BASE, params={"busca": "outro"}).json()["itens"]] == ["Outra coisa"]
    assert cliente.get(BASE, params={"busca": "100%"}).json()["total"] == 1
    assert cliente.get(BASE, params={"busca": "%"}).json()["total"] == 1  # o % vale como letra, não como curinga
    assert cliente.get(BASE, params={"busca": "_"}).json()["total"] == 0
    assert cliente.get(BASE, params={"busca": "x" * 41}).status_code == 422


def test_texto_com_html_volta_como_texto(cliente, logado):
    logado()
    enviar(cliente, planilha(geral=[linha_geral(ocorrencia="<img src=x onerror=alert(1)>")], com_visao=False), "gravar")
    item = cliente.get(BASE).json()["itens"][0]
    assert item["ocorrencia"] == "<img src=x onerror=alert(1)>"  # a tela mostra como texto (React/textContent)


def test_lixeira_desfaz_a_importacao_e_restaura(cliente, logado, conexao):
    logado()
    lote = enviar(cliente, planilha(), "gravar").json()["importacao_id"]
    assert [i["id"] for i in cliente.get(f"{BASE}/importacoes").json()] == [lote]
    r = cliente.post("/lixeira/excluir", json={"tipo": "importacoes_desvios", "id": lote})
    assert r.status_code == 201, r.text
    assert r.json()["itens"] == 4  # o lote e os 3 desvios
    assert cliente.get(BASE).json()["total"] == 0 and cliente.get(f"{BASE}/importacoes").json() == []
    # com o lote na Lixeira, importar o mesmo arquivo de novo entra (não "já existe")
    assert enviar(cliente, planilha(), "previa").json()["novas"] == 3
    cliente.post(f"/lixeira/{r.json()['lixeira_id']}/restaurar")
    assert cliente.get(BASE).json()["total"] == 3


# ---------------------------------------------------------------- o laudo
def pdf_com_texto(conteudo: bytes) -> str:
    from pypdf import PdfReader

    return PdfReader(io.BytesIO(conteudo)).pages[0].extract_text() or ""


def modelo_ficticio() -> bytes:
    """Um PDF A4 com os títulos do modelo (faz as vezes do PDF oficial, que nunca entra no Git)."""
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.drawString(200, 800, "DESVIO EM ANALISE")
    c.drawString(30, 330, "Planejamento:")
    c.save()
    return saida.getvalue()


def test_laudo_do_historico_sai_em_pdf_com_os_campos(cliente, logado, conexao):
    logado()
    enviar(cliente, planilha(), "gravar")
    id_ = conexao.execute("SELECT id FROM app.desvios_importados WHERE fonte = 'Visão geral'").fetchone()[0]
    r = cliente.get(f"{BASE}/laudo/historico/{id_}")
    assert r.status_code == 200 and r.headers["content-type"] == "application/pdf" and r.content.startswith(b"%PDF")
    texto = pdf_com_texto(r.content)
    assert "Navio Teste 64" in texto and "Crescimento em drop fictício" in texto and "Foi repetida a análise" in texto and "10/01/2022" in texto
    assert cliente.get(f"{BASE}/laudo/historico/999999").status_code == 404
    assert cliente.get(f"{BASE}/laudo/outro/1").status_code == 404


def test_laudo_do_desvio_de_tanque(cliente, logado, conexao):
    logado()
    hoje = conexao.execute("SELECT (now() AT TIME ZONE 'America/Sao_Paulo')::date").fetchone()[0]
    coleta = {"origem": "terra", "tipo_tt": "previa", "tanques": "9904", "data": str(hoje - timedelta(days=11))}
    assert cliente.post("/analises/tanques/coleta", json={**coleta, "previa": False}).status_code == 200
    assert cliente.post("/analises/tanques/analise", json={**coleta, "frasco": "Normal", "previa": False}).status_code == 200
    ct = next(l for l in cliente.get("/analises/tanques/leituras", params={"busca": "9904"}).json() if l["analise"] == "C.T 48h")
    itens = {"itens": [{"analise_id": ct["analise_id"], "etapa": ct["etapa"], "placas": ">300, 2, 2"}], "previa": False}
    assert cliente.post("/analises/tanques/placas", json=itens).status_code == 200
    assert cliente.post("/analises/desvios/abrir", json={"analise_id": ct["analise_id"], "etapa": ct["etapa"]}).status_code == 200
    aberto = next(d for d in cliente.get("/analises/desvios", params={"busca": "9904"}).json()["abertos"] if d["tanque"] == "9904")
    r = cliente.get(f"{BASE}/laudo/tanque/{aberto['desvio_id']}")
    assert r.status_code == 200 and r.content.startswith(b"%PDF")
    texto = pdf_com_texto(r.content)
    assert "9904" in texto and "C.T 48h" in texto and "frasco de arquivo" in texto
    assert cliente.get(f"{BASE}/laudo/tanque/999999").status_code == 404


def test_modelo_do_laudo_so_o_admin_envia_e_o_pdf_passa_a_usa_lo(cliente, logado, conexao):
    logado("Analista")
    assert cliente.put(f"{BASE}/laudo/modelo", content=modelo_ficticio()).status_code == 403
    assert cliente.get(f"{BASE}/laudo/modelo").json() == {"modelo_enviado": False, "modelo_enviado_em": None, "pode_enviar_modelo": False}
    logado("Admin", usuario="admin.desv")
    assert cliente.put(f"{BASE}/laudo/modelo", content=b"isto nao e pdf").status_code == 422
    sem_titulos = io.BytesIO()
    from reportlab.lib.pagesizes import A4
    from reportlab.pdfgen import canvas

    c = canvas.Canvas(sem_titulos, pagesize=A4)
    c.drawString(50, 700, "outro documento")
    c.save()
    r = cliente.put(f"{BASE}/laudo/modelo", content=sem_titulos.getvalue())
    assert r.status_code == 422 and "não parece o laudo" in r.json()["detail"]
    r = cliente.put(f"{BASE}/laudo/modelo", content=modelo_ficticio())
    assert r.status_code == 200 and r.json()["modelo_enviado"] and r.json()["pode_enviar_modelo"]
    enviar(cliente, planilha(), "gravar")
    id_ = conexao.execute("SELECT id FROM app.desvios_importados LIMIT 1").fetchone()[0]
    texto = pdf_com_texto(cliente.get(f"{BASE}/laudo/historico/{id_}").content)
    assert "DESVIO EM ANALISE" in texto  # o título veio do modelo enviado


# ---------------------------------------------------------------- o PDF (sem banco)
def test_gerar_pdf_quebra_texto_comprido_e_corta_no_fim():
    longo = "palavra " * 400
    pdf = laudo_desvio.gerar_pdf(laudo_desvio.CamposDoDesvio(ocorrencia=longo, planejamento=longo, conclusao=longo, local="x" * 400), None)
    assert pdf.startswith(b"%PDF")
    assert "…" in pdf_com_texto(pdf)  # não cabe nas linhas pautadas: corta com reticências, nunca passa para fora da caixa


def test_modelo_valido_recusa_pdf_de_varias_paginas():
    from pypdf import PdfWriter

    escritor = PdfWriter()
    escritor.add_blank_page(595, 842)
    escritor.add_blank_page(595, 842)
    saida = io.BytesIO()
    escritor.write(saida)
    with pytest.raises(ValueError):
        laudo_desvio.modelo_valido(saida.getvalue())


def test_o_modelo_do_pacote_conhece_o_laudo_de_desvio():
    from labflow_api import modelos_do_pacote

    assert "laudo-desvio" in modelos_do_pacote.modelos_conhecidos()


def test_historico_filtra_por_navio_e_periodo(cliente, logado, conexao):
    uid = logado()
    imp_id = conexao.execute("INSERT INTO app.importacoes_desvios (arquivo, linhas, importado_por) VALUES ('teste', 2, %s) RETURNING id", (uid,)).fetchone()[0]
    for chave, dia, navio, tq in (("a" * 64, "2026-10-05", "NAVIO ALFA", None), ("b" * 64, "2026-12-02", "LOCAL X", "2P")):
        conexao.execute(
            "INSERT INTO app.desvios_importados (importacao_id, chave, fonte, linha, data_ocorrencia, navio, tanque_navio, ocorrencia) "
            "VALUES (%s, %s, 'Desvio geral', 1, %s, %s, %s, 'texto')",
            (imp_id, chave, dia, navio, tq),
        )
    achados = lambda **p: sorted(i["data_ocorrencia"] for i in cliente.get(BASE, params=p).json()["itens"])  # noqa: E731
    assert achados(navio="alfa") == ["2026-10-05"] and achados(navio="2p") == ["2026-12-02"]
    assert achados(de="2026-11-01") == ["2026-12-02"] and achados(ate="2026-11-01") == ["2026-10-05"]
    assert achados(navio="%") == []
    assert cliente.get(BASE, params={"ate": "xx"}).status_code == 422
