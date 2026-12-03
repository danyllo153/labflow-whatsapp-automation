"""N04: leitor da revisão do navio. Tudo com dados fictícios."""
import io
import zipfile
from pathlib import Path
from xml.sax.saxutils import escape

import pytest
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from labflow_api import revisao_navio as rn

FIXTURE = Path(__file__).parent / "fixtures" / "revisao_navio_exemplo.txt"


def _texto() -> str:
    return FIXTURE.read_text(encoding="utf-8")


def _pdf(texto: str) -> bytes:
    buf = io.BytesIO()
    c = canvas.Canvas(buf, pagesize=A4)
    y = 800
    for linha in texto.splitlines():
        c.drawString(40, y, linha)
        y -= 14
    c.save()
    return buf.getvalue()


def _docx(texto: str, extras: dict | None = None, document_xml: bytes | None = None) -> bytes:
    paras = "".join(f"<w:p><w:r><w:t xml:space=\"preserve\">{escape(l)}</w:t></w:r></w:p>" for l in texto.splitlines())
    xml = document_xml or (
        '<?xml version="1.0" encoding="UTF-8"?>'
        '<w:document xmlns:w="http://schemas.openxmlformats.org/wordprocessingml/2006/main">'
        f"<w:body>{paras}</w:body></w:document>"
    ).encode()
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w", zipfile.ZIP_DEFLATED) as z:
        z.writestr("word/document.xml", xml)
        for nome, dados in (extras or {}).items():
            z.writestr(nome, dados)
    return buf.getvalue()


def _resumo(r: rn.Revisao):
    return (r.navio, r.viagem, r.data, r.numero, [vars(t) for t in r.tanques], r.avisos)


def test_texto_colado_le_cabecalho_e_tanques():
    r = rn.ler_texto(_texto())
    assert (r.navio, r.viagem, r.data, r.numero) == ("NAVIO EXEMPLO", "999", "2027-01-05", 2)
    assert [t.tq_navio for t in r.tanques] == ["9C", "8C", "2P", "2S", "3P", "3S", "1C"]
    assert r.avisos == []


def test_nfc_sem_linha_e_nao_nfc_com_linha_e_origem():
    t = {x.tq_navio: x for x in rn.ler_texto(_texto()).tanques}
    assert t["2P"].nfc and t["2P"].linha is None and t["2P"].origem is None
    assert not t["9C"].nfc
    assert (t["9C"].linha, t["9C"].origem, t["9C"].ton, t["9C"].item) == ("L08", "ORI", 900, "2001")


def test_load_duplo_e_milhar_com_ponto():
    t = {x.tq_navio: x for x in rn.ler_texto(_texto()).tanques}
    assert t["8C"].loads == ["90.002", "90.003"]
    assert t["8C"].ton == 2000
    assert t["1C"].ton == 2400


def test_colunas_p_s_intercaladas():
    t = {x.tq_navio: x for x in rn.ler_texto(_texto()).tanques}
    assert t["2P"].loads == ["90.011"] and t["2S"].loads == ["90.012"]
    assert t["2P"].tt == t["2S"].tt == "36"
    assert (t["2P"].destino, t["2P"].fase) == ("DESTINO-A", 1)
    assert (t["2S"].destino, t["2S"].fase) == ("DESTINO-A", 2)
    assert (t["3P"].fase, t["3S"].fase) == (3, 4)


def test_pdf_docx_e_texto_dao_o_mesmo_resultado():
    base = _resumo(rn.ler_texto(_texto()))
    assert _resumo(rn.ler_arquivo(_pdf(_texto()))) == base
    assert _resumo(rn.ler_arquivo(_docx(_texto()))) == base


def test_linha_estragada_vira_aviso_sem_descartar():
    txt = _texto().replace("Load: 90.031         item: 129", "Load: ???         item: 129")
    r = rn.ler_texto(txt)
    um_c = [t for t in r.tanques if t.tq_navio == "1C"][0]
    assert um_c.loads == []
    assert any("1C" in a and "Load" in a for a in r.avisos)
    assert len(r.tanques) == 7


def test_nao_nfc_sem_origem_avisa():
    r = rn.ler_texto(_texto().replace("Origem: ORI     TT: 11", "TT: 11"))
    assert any("9C" in a and "origem" in a for a in r.avisos)


def test_texto_sem_tanque_avisa():
    r = rn.ler_texto("qualquer coisa")
    assert r.tanques == [] and any("Nenhum tanque" in a for a in r.avisos)


def test_texto_colado_acima_de_100kb_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_texto("a" * (100 * 1024 + 1))


def test_arquivo_acima_de_5mb_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(b"%PDF-" + b"0" * (5 * 1024 * 1024))


def test_exe_renomeado_para_pdf_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(b"MZ\x90\x00" + b"\x00" * 200)


def test_pdf_malformado_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(b"%PDF-1.4 lixo sem estrutura")


def test_zip_bomba_recusada(monkeypatch):
    dados = _docx("x" * 1000, document_xml=b"<a>" + b"0" * (30 * 1024 * 1024) + b"</a>")
    assert len(dados) < rn.LIMITE_ARQUIVO  # comprime muito: passa no limite do arquivo
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(dados)


def test_docx_com_macro_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(_docx(_texto(), extras={"word/vbaProject.bin": b"x"}))


def test_docx_com_entidade_recusado():
    xml = b'<?xml version="1.0"?><!DOCTYPE a [<!ENTITY x "y">]><a>&x;</a>'
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(_docx("", document_xml=xml))


def test_zip_sem_documento_word_recusado():
    buf = io.BytesIO()
    with zipfile.ZipFile(buf, "w") as z:
        z.writestr("qualquer.txt", "oi")
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(buf.getvalue())


def test_doc_antigo_recusado():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_arquivo(b"\xd0\xcf\x11\xe0" + b"\x00" * 100)


def test_linha_longa_de_espacos_nao_trava():
    import time
    t0 = time.perf_counter()
    rn.ler_texto("a" + " " * 20000 + "x\nDATA: 05/01/2027")
    assert time.perf_counter() - t0 < 0.1


def test_tonelada_gigante_vira_aviso_sem_erro():
    r = rn.ler_texto("NAVIO EXEMPLO 999\n2P " + "9" * 400 + " ton\nLoad: 90.011 item: 129\nTT: 36\nDestino: DESTINO-A FASE 1")
    assert r.tanques[0].ton is None
    assert any("toneladas" in a for a in r.avisos)


def test_variacoes_da_revisao_impressa():
    txt = (FIXTURE.parent / "revisao_navio_variacoes.txt").read_text(encoding="utf-8")
    r = rn.ler_texto(txt)
    assert r.avisos == [] and (r.navio, r.viagem) == ("NAVIO EXEMPLO", "998")
    t = {x.tq_navio: x for x in r.tanques}
    a, b, c = t["10C"], t["11C"], t["2P"]
    assert a.loads == ["91.001", "91.002", "91.003"]
    assert (a.itens, a.sufixos, a.item) == (["2001", "2002"], ["SCL", "SCL"], "2001")
    assert (a.tts, a.tt) == (["15", "16"], "15")
    assert (a.origens, a.origem, a.linha) == (["AAA", "BBB"], "AAA", "L07")
    assert (b.itens, b.sufixos, b.tts, b.linha) == (["2000"], ["SCL"], ["12", "11"], "L08")
    assert c.nfc and c.itens == ["129"] and c.sufixos == [None] and c.tts == ["36"] and c.origens == []
    assert not a.nfc


def test_quinta_revisao_letras_f_a_dois_pontos_e_data_com_pontos():
    txt = (FIXTURE.parent / "revisao_navio_variacoes2.txt").read_text(encoding="utf-8")
    r = rn.ler_texto(txt)
    assert r.avisos == []
    assert (r.navio, r.viagem, r.data, r.numero) == ("NAVIO EXEMPLO", "997", "2025-01-23", 1)
    assert [t.tq_navio for t in r.tanques] == ["1F", "1A", "2P", "2S", "8C"]
    t = {x.tq_navio: x for x in r.tanques}
    assert t["1F"].loads == ["92.001"] and t["1A"].loads == ["92.002"] and t["1A"].fase == 2
    assert (t["2P"].loads, t["2S"].loads, t["2S"].fase) == (["92.011"], ["92.012"], 2)
    assert t["8C"].loads == ["92.021", "92.022", "92.023"]
    assert (t["8C"].itens, t["8C"].sufixos, t["8C"].tts, t["8C"].origens, t["8C"].linha) == (
        ["2001", "2002"], ["SCL", "SCL"], ["15", "16"], ["AAA", "BBB"], "L07")


def test_letra_desconhecida_avisa_mas_le():
    r = rn.ler_texto("NAVIO EXEMPLO 1\nDATA: 01/01/2027\nREVISÃO: 1\n3 X 900 ton\nLoad: 1.1 item: 129\nTT: 1\nDestino: D FASE 1")
    assert [t.tq_navio for t in r.tanques] == ["3X"] and any("letra desconhecida" in a for a in r.avisos)


def test_tanque_com_muito_espaco_nao_trava():
    import time
    t0 = time.perf_counter()
    rn.ler_texto("NAVIO EXEMPLO 1\n1C" + " " * 100_000 + "x")
    assert time.perf_counter() - t0 < 1


def test_modelo_wave_combinados_empty_dois_caracteres():
    txt = (FIXTURE.parent / "revisao_navio_wave.txt").read_text(encoding="utf-8")
    r = rn.ler_texto(txt)
    assert r.avisos == [] and r.data == "2025-02-10"
    assert [t.tq_navio for t in r.tanques] == ["OC/OP/OS", "2PF/2PA", "1CF", "1SF/1SA"]
    vazio, comb, cf, sf = r.tanques
    assert vazio.vazio and vazio.nomes == ["OC", "OP", "OS"] and vazio.loads == []
    assert comb.nomes == ["2PF", "2PA"] and comb.ton == 1000 and comb.linha == "L02"
    assert comb.loads == ["93.001", "93.002", "93.003"]
    assert (comb.itens, comb.sufixos) == (["2001", "2002"], [None, None])
    assert (comb.origens, comb.tts) == (["AAA", "AAA", "BBB"], ["7"])
    assert cf.itens == ["2003", "2004"] and cf.ton == 500
    assert sf.nfc and sf.nomes == ["1SF", "1SA"]


def test_posicao_so_vem_do_pdf():
    txt = (FIXTURE.parent / "revisao_navio_wave.txt").read_text(encoding="utf-8")
    assert all(t.posicao is None for t in rn.ler_texto(txt).tanques)
    r = rn.ler_arquivo(_pdf(txt))
    assert len(r.paginas) == 1 and r.paginas[0][0] > 500
    pos = {t.tq_navio: t.posicao for t in r.tanques}
    assert all(p is not None for p in pos.values())
    # no PDF de teste as linhas descem de cima para baixo: y cai de um tanque para o seguinte
    ys = [pos[k]["y"] for k in ("OC/OP/OS", "2PF/2PA", "1CF", "1SF/1SA")]
    assert ys == sorted(ys, reverse=True) and abs(pos["1CF"]["x"] - 40) < 1
    assert pos["1CF"]["largura"] > 0 and pos["1CF"]["altura"] > 0
    assert all(t.posicao is None for t in rn.ler_arquivo(_docx(txt)).tanques)


@pytest.mark.parametrize("ruim", [
    "1C" + " " * 100_000 + "x",
    "OC" + " / OP" * 20_000,
    "1C" + " " * 50_000 + "Empty" + " " * 40_000,
    "Load: 1" + " //1" * 24_000,
    "item: 1 SCL" + " //1 SCL" * 12_000,
    "TT: 1" + " e 1" * 24_000,
    "Origem: A" + " /A" * 30_000,
    "L" + " " * 100_000,
    "1.000" + " -" * 40_000 + "ton",
], ids=[f"padrao{n}" for n in range(1, 10)])  # ids curtos: o texto de 100 KB como id estoura a variável de ambiente no Windows
def test_regex_linear_em_100kb(ruim):
    import time
    t0 = time.perf_counter()
    rn.ler_texto("NAVIO EXEMPLO 1\n" + ruim[:100_000])
    assert time.perf_counter() - t0 < 1


def test_tanques_demais_recusados():
    with pytest.raises(rn.RevisaoInvalida):
        rn.ler_texto("NAVIO EXEMPLO 1\n" + "1C 1 ton\n" * 201)


def test_posicao_linear_com_muitos_trechos():
    import time
    trechos = [(0, "1C 1 ton", 10.0, float(i), 10.0) for i in range(11_000)]
    rev = rn.Revisao(tanques=[rn.Tanque(tq_navio=f"{i}X", nomes=[f"{i}X"]) for i in range(200)])
    t0 = time.perf_counter()
    rn._posicionar(rev, trechos)
    assert time.perf_counter() - t0 < 1
