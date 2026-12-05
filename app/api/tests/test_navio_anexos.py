"""N14 (migration 132): aba Anexos da viagem do navio. Dados fictícios (NAVIO EXEMPLO, DESTINO A/B), nenhum arquivo em disco."""

import io

import pytest
from pypdf import PdfWriter

from labflow_api import rotas_navio_anexos as anexos

SENHA = "Senha-de-teste-1"


@pytest.fixture
def logado(cliente, criar_pessoa):
    def _logar(cargo="Analista"):
        usuario = f"{cargo.lower()}.teste"
        criar_pessoa(usuario=usuario, cargo=cargo)
        cliente.cookies.clear()
        assert cliente.post("/login", json={"usuario": usuario, "senha": SENHA}).status_code == 200

    return _logar


def _pdf(extra: bytes = b"") -> bytes:
    w = PdfWriter()
    w.add_blank_page(width=200, height=200)
    saida = io.BytesIO()
    w.write(saida)
    return saida.getvalue() + extra


def _viagem(cliente, viagem="999") -> int:
    assert cliente.post("/navios/destinos", json={"nome": "DESTINO A", "cor": "#2e9e5b"}).status_code in (201, 409)
    nid = cliente.post("/navios", json={"nome": "NAVIO EXEMPLO " + viagem.translate(str.maketrans("0123456789", "ABCDEFGHIJ"))}).json()["id"]
    tanques = [{"tq_navio": "2P", "ton": 1200, "item": "129", "tts": [], "destino": "DESTINO A"}]
    corpo = {"navio_id": nid, "viagem": viagem, "destino": "DESTINO A", "numero": 1, "data": "2027-01-05", "tanques": tanques}
    r = cliente.post("/navios/viagens", json=corpo)
    assert r.status_code in (200, 201), r.text
    return r.json()["viagem_id"]


def _coleta(conexao, vid, tanque="2P"):
    nid = conexao.execute("INSERT INTO public.navios (nome, viagem) VALUES ('NAVIO EXEMPLO', %s) RETURNING id", (f"v{vid}",)).fetchone()[0]
    cid = conexao.execute(
        "INSERT INTO public.coletas (origem, navio_id, tanque, data_coleta, navio_viagem_id) VALUES ('navio', %s, %s, '2027-01-06', %s) RETURNING id",
        (nid, tanque, vid),
    ).fetchone()[0]
    conexao.execute("UPDATE app.navio_amostras SET coleta_id = %s WHERE viagem_id = %s AND tq_navio = %s", (cid, vid, tanque))
    return cid


def _desvio(conexao, coleta_id) -> int:
    aid = conexao.execute(
        """INSERT INTO public.analises (coleta_id, frasco, sub_analise, metodo, data_analise, pre_leitura_prevista, leitura_final_prevista, status)
           VALUES (%s, 'Normal', 'CT', 'Profundidade', '2027-01-06', NULL, '2027-01-08', 'Aguardando Leitura Final') RETURNING id""",
        (coleta_id,),
    ).fetchone()[0]
    return conexao.execute(
        "INSERT INTO public.desvios_tanque (analise_id, etapa, data_abertura) VALUES (%s, 'final', '2027-01-08') RETURNING id", (aid,)
    ).fetchone()[0] + 1000000


def _pagina(conexao, laudo="nfc-tanques", ref=None) -> int:
    pid = conexao.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (laudo,)).fetchone()[0]
    if ref is not None:
        conexao.execute("INSERT INTO app.laudo_linhas (laudo, ref, chave, pagina_id, dia) VALUES (%s, %s, 'x', %s, '2027-01-06')", (laudo, str(ref), pid))
    return pid


def _url(vid, resto=""):
    return f"/navios/viagens/{vid}/anexos{resto}"


def _enviar(cliente, vid, conteudo, nome="relatorio.pdf"):
    return cliente.post(_url(vid, "/arquivo"), params={"nome": nome}, content=conteudo, headers={"Content-Type": "application/pdf"})


def test_laudo_e_desvio_da_viagem_aparecem_sozinhos(cliente, logado, conexao):
    logado()
    vid = _viagem(cliente)
    assert cliente.get(_url(vid)).json()["itens"] == []
    cid = _coleta(conexao, vid)
    desvio = _desvio(conexao, cid)
    pagina = _pagina(conexao, ref=cid)
    outra = _pagina(conexao, ref=cid + 99999)  # folha de outra coleta: não entra
    itens = cliente.get(_url(vid)).json()["itens"]
    chaves = {i["chave"]: i for i in itens}
    assert set(chaves) == {f"desvio-{desvio}", f"laudo-{pagina}"} and f"laudo-{outra}" not in chaves
    assert all(i["origem"] == "automatico" and i["anexo_id"] is None for i in itens)
    assert chaves[f"laudo-{pagina}"]["detalhe"] == "06/01/2027"
    assert chaves[f"laudo-{pagina}"]["link"] == f"/laudos/nfc-tanques/{pagina}/pdf"
    assert chaves[f"desvio-{desvio}"]["link"] == f"/paginas/desvios-historico/laudo/tanque/{desvio - 1000000}"
    # o que já aparece sozinho não liga de novo
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "laudo", "ref_id": pagina}).status_code == 409


def test_ligar_a_mao_listar_candidatos_e_desligar_nao_apaga(cliente, logado, conexao):
    logado()
    vid = _viagem(cliente)
    outra_viagem = _viagem(cliente, "888")
    cid = _coleta(conexao, outra_viagem)
    desvio = _desvio(conexao, cid)
    pagina = _pagina(conexao, "tab")
    assert cliente.get(_url(vid)).json()["itens"] == []
    cand = cliente.get(_url(vid, "/candidatos"), params={"tipo": "desvio"}).json()
    assert desvio in [c["ref_id"] for c in cand]
    assert pagina in [c["ref_id"] for c in cliente.get(_url(vid, "/candidatos"), params={"tipo": "laudo"}).json()]
    a = cliente.post(_url(vid, "/ligar"), json={"tipo": "desvio", "ref_id": desvio})
    b = cliente.post(_url(vid, "/ligar"), json={"tipo": "laudo", "ref_id": pagina})
    assert a.status_code == 201 and b.status_code == 201
    itens = cliente.get(_url(vid)).json()["itens"]
    assert {(i["tipo"], i["origem"]) for i in itens} == {("desvio", "manual"), ("laudo", "manual")}
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "desvio", "ref_id": desvio}).status_code == 409
    assert desvio not in [c["ref_id"] for c in cliente.get(_url(vid, "/candidatos"), params={"tipo": "desvio"}).json()]
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "desvio", "ref_id": 987654321}).status_code == 404
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "laudo", "ref_id": 987654321}).status_code == 404
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "arquivo", "ref_id": 1}).status_code == 422
    assert cliente.delete(_url(vid, f"/{a.json()['id']}")).status_code == 204
    assert cliente.delete(_url(vid, f"/{a.json()['id']}")).status_code == 404  # já desligado
    assert [i["tipo"] for i in cliente.get(_url(vid)).json()["itens"]] == ["laudo"]
    # desligar não apaga o desvio nem o laudo
    assert conexao.execute("SELECT count(*) FROM public.desvios_tanque WHERE id = %s", (desvio - 1000000,)).fetchone()[0] == 1
    assert conexao.execute("SELECT count(*) FROM app.paginas_laudo WHERE id = %s", (pagina,)).fetchone()[0] == 1
    # e pode ligar de novo depois de desligado
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "desvio", "ref_id": desvio}).status_code == 201


def test_enviar_baixar_e_desligar_pdf(cliente, logado, conexao):
    logado()
    vid = _viagem(cliente)
    pdf = _pdf()
    r = _enviar(cliente, vid, pdf, "Relatório do navio.pdf")
    assert r.status_code == 201
    aid = r.json()["id"]
    [item] = cliente.get(_url(vid)).json()["itens"]
    assert item["tipo"] == "arquivo" and item["titulo"] == "Relatório do navio.pdf" and item["baixavel"] is True and item["anexo_id"] == aid
    baixado = cliente.get(_url(vid, f"/{aid}/arquivo"))
    assert baixado.status_code == 200 and baixado.content == pdf and baixado.headers["content-type"] == "application/pdf"
    assert baixado.headers["x-content-type-options"] == "nosniff"
    assert cliente.delete(_url(vid, f"/{aid}")).status_code == 204
    assert cliente.get(_url(vid, f"/{aid}/arquivo")).status_code == 404
    assert cliente.get(_url(vid)).json()["itens"] == []
    # o PDF desligado continua guardado
    assert conexao.execute("SELECT count(*) FROM app.navio_anexos WHERE id = %s AND desligado_em IS NOT NULL", (aid,)).fetchone()[0] == 1


def test_pdf_grande_falso_com_macro_e_nome_ruim_sao_recusados(cliente, logado):
    logado()
    vid = _viagem(cliente)
    # passa de 10 MB: recusado pelo Content-Length, sem ler o corpo
    assert _enviar(cliente, vid, b"%PDF-" + b"0" * (10 * 1024 * 1024)).status_code == 413

    # sem Content-Length (corpo em pedaços): para de ler ao passar de 10 MB
    def pedacos():
        for _ in range(12):
            yield b"%PDF-" + b"0" * (1024 * 1024)

    assert cliente.post(_url(vid, "/arquivo"), params={"nome": "a.pdf"}, content=pedacos()).status_code == 413
    # .exe renomeado para .pdf (o tipo vem da assinatura, não do nome nem do Content-Type)
    assert _enviar(cliente, vid, b"MZ\x90\x00 programa", "inofensivo.pdf").status_code == 422
    assert _enviar(cliente, vid, b"", "vazio.pdf").status_code == 422
    # PDF de verdade com macro: JavaScript, abrir ao iniciar, nome escrito com escape #xx
    assert _enviar(cliente, vid, _pdf(b"\n1 0 obj << /S /JavaScript /JS (app.alert(1)) >> endobj\n")).status_code == 422
    assert _enviar(cliente, vid, _pdf(b"\n/OpenAction << /S /Launch >>\n")).status_code == 422
    assert _enviar(cliente, vid, _pdf(b"\n/J#61vaScript\n")).status_code == 422
    assert _enviar(cliente, vid, b"%PDF-1.4 quebrado sem estrutura").status_code == 422
    # nome com pasta ou controle
    for nome in ("..\\segredo.pdf", "../x.pdf", "pasta/x.pdf", "C:\\x\\y.pdf", "a<b>.pdf", "x\ny.pdf", "", "..", ".oculto.pdf", "a" * 121 + ".pdf"):
        assert _enviar(cliente, vid, _pdf(), nome).status_code == 422, nome
    assert cliente.get(_url(vid)).json()["itens"] == []
    assert _enviar(cliente, vid, _pdf(), "a" * 116 + ".pdf").status_code == 201


def test_anexo_de_outra_viagem_e_404(cliente, logado):
    logado()
    v1, v2 = _viagem(cliente), _viagem(cliente, "888")
    aid = _enviar(cliente, v1, _pdf()).json()["id"]
    assert cliente.get(_url(v1, f"/{aid}/arquivo")).status_code == 200
    assert cliente.get(_url(v2, f"/{aid}/arquivo")).status_code == 404  # IDOR: o id é de outra viagem
    assert cliente.delete(_url(v2, f"/{aid}")).status_code == 404
    assert cliente.get(_url(v1, f"/{aid}/arquivo")).status_code == 200  # nada mudou
    assert cliente.get(_url(v2)).json()["itens"] == []
    assert cliente.get(_url(999999)).status_code == 404
    assert cliente.get(_url(999999, "/candidatos"), params={"tipo": "laudo"}).status_code == 404
    assert cliente.post(_url(999999, "/ligar"), json={"tipo": "laudo", "ref_id": 1}).status_code == 404
    assert _enviar(cliente, 999999, _pdf()).status_code == 404


def test_permissoes(cliente, logado):
    logado("Analista")
    vid = _viagem(cliente)
    aid = _enviar(cliente, vid, _pdf()).json()["id"]
    logado("Consultor")  # ler todos; escrever só quem registra coleta
    assert cliente.get(_url(vid)).status_code == 200
    assert cliente.get(_url(vid, f"/{aid}/arquivo")).status_code == 200
    assert cliente.get(_url(vid, "/candidatos"), params={"tipo": "desvio"}).status_code == 200
    assert _enviar(cliente, vid, _pdf()).status_code == 403
    assert cliente.post(_url(vid, "/ligar"), json={"tipo": "laudo", "ref_id": 1}).status_code == 403
    assert cliente.delete(_url(vid, f"/{aid}")).status_code == 403
    logado("Coletor")
    assert _enviar(cliente, vid, _pdf(), "do-coletor.pdf").status_code == 201
    cliente.cookies.clear()
    assert cliente.get(_url(vid)).status_code == 401
    assert _enviar(cliente, vid, _pdf()).status_code == 401
    assert cliente.get(_url(vid, f"/{aid}/arquivo")).status_code == 401


def test_nome_seguro_e_banco_repete_as_regras(conexao, cliente, logado):
    assert anexos.nome_seguro("  ok.pdf ") == "ok.pdf"
    logado()
    vid = _viagem(cliente)
    uid = conexao.execute("SELECT id FROM usuarios LIMIT 1").fetchone()[0]
    for nome, pdf in (("a/b.pdf", b"%PDF-1"), ("a\\b.pdf", b"%PDF-1"), ("..x.pdf", b"%PDF-1"), ("a\nb.pdf", b"%PDF-1"),("ok.pdf", b"MZxxxx"), ("ok.pdf", b"%PDF")):
        with pytest.raises(Exception):  # noqa: B017  (CHECK do banco)
            with conexao.transaction():
                conexao.execute(
                    "INSERT INTO app.navio_anexos (viagem_id, tipo, nome_arquivo, pdf, criado_por) VALUES (%s, 'arquivo', %s, %s, %s)",
                    (vid, nome, pdf, uid),
                )
    # sem DELETE para o app, e o PDF não muda depois de gravado
    conexao.execute("SET ROLE labflow_app_web")
    try:
        for sql in ("DELETE FROM app.navio_anexos", "UPDATE app.navio_anexos SET pdf = NULL"):
            with pytest.raises(Exception):  # noqa: B017
                with conexao.transaction():
                    conexao.execute(sql)
    finally:
        conexao.execute("RESET ROLE")


def _pdf_com_js_em_objstm() -> bytes:
    """PDF 1.5 com a anotação (/A /JavaScript) dentro de um /ObjStm comprimido: a busca nos bytes não enxerga."""
    import zlib

    corpo = b"<< /Type /Annot /Subtype /Link /Rect [0 0 10 10] /A << /S /JavaScript /JS (app.alert(1)) >> >>"
    cab = b"4 0 "
    flate = zlib.compress(cab + corpo)
    pecas = [
        b"%PDF-1.5\n",
        b"1 0 obj << /Type /Catalog /Pages 2 0 R >> endobj\n",
        b"2 0 obj << /Type /Pages /Kids [3 0 R] /Count 1 >> endobj\n",
        b"3 0 obj << /Type /Page /Parent 2 0 R /MediaBox [0 0 200 200] /Annots [4 0 R] >> endobj\n",
    ]
    offs, pos = {}, 0
    for n, peca in enumerate(pecas):
        if n:
            offs[n] = pos
        pos += len(peca)
    obj5 = b"5 0 obj << /Type /ObjStm /N 1 /First %d /Filter /FlateDecode /Length %d >> stream\n" % (len(cab), len(flate)) + flate + b"\nendstream endobj\n"
    offs[5] = pos
    pos += len(obj5)
    offs[6] = pos
    linhas = [(0, 0, 255), (1, offs[1], 0), (1, offs[2], 0), (1, offs[3], 0), (2, 5, 0), (1, offs[5], 0), (1, offs[6], 0)]
    xref = b"".join(bytes([t]) + a.to_bytes(2, "big") + bytes([b]) for t, a, b in linhas)
    obj6 = b"6 0 obj << /Type /XRef /Size 7 /W [1 2 1] /Root 1 0 R /Length %d >> stream\n" % len(xref) + xref + b"\nendstream endobj\n"
    return b"".join(pecas) + obj5 + obj6 + b"startxref\n%d\n%%%%EOF\n" % offs[6]


def test_js_em_anotacao_dentro_de_objstm_e_recusado(cliente, logado):
    logado()
    vid = _viagem(cliente)
    pdf = _pdf_com_js_em_objstm()
    assert b"JavaScript" not in pdf  # a busca nos bytes não vê: quem acha é a varredura dos objetos
    r = _enviar(cliente, vid, pdf)
    assert r.status_code == 422 and "script" in r.json()["detail"]
    assert cliente.get(_url(vid)).json()["itens"] == []
