"""Teste do icone gerado da logo (imagem FICTICIA: circulo em cima e um retangulo como texto embaixo; nunca a logo real).
Uso: python -m pytest app/lite/test_icone_marca.py"""
import sys
from pathlib import Path

from PIL import Image, ImageDraw

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lite  # noqa: E402


def _logo(pasta: Path, tam=(300, 424), fundo=(0, 0, 0, 0)) -> None:
    im = Image.new("RGBA", tam, fundo)
    d = ImageDraw.Draw(im)
    d.ellipse((20, 10, tam[0] - 20, tam[0]), fill=(240, 160, 30, 255))
    d.rectangle((10, tam[0] + 30, tam[0] - 10, tam[1] - 10), fill=(30, 40, 80, 255))
    im.save(pasta / "logo.png")


def test_so_o_simbolo_quadrado_e_centralizado(tmp_path):
    _logo(tmp_path)  # circulo de 260 px no topo; retangulo (o "nome") a partir de y=330
    assert lite.gerar_icone_da_logo(tmp_path)
    ico = Image.open(tmp_path / "icone.ico")
    assert sorted(ico.info["sizes"]) == [(16, 16), (32, 32), (48, 48), (256, 256)]
    png = Image.open(tmp_path / "icone.png")
    assert png.size == (512, 512)
    assert png.getpixel((256, 256))[3] > 0 and png.getpixel((2, 2))[3] == 0
    cor_nome = (30, 40, 80, 255)
    assert all(png.getpixel((256, y)) != cor_nome for y in range(0, 512, 8)), "o nome nao pode aparecer no icone"


def test_fundo_branco_tambem_recorta(tmp_path):
    _logo(tmp_path, (300, 424), (255, 255, 255, 255))
    assert lite.gerar_icone_da_logo(tmp_path)
    png = Image.open(tmp_path / "icone-512.png")
    assert all(png.getpixel((256, y)) != (30, 40, 80, 255) for y in range(0, 512, 8))


def test_sem_separacao_usa_a_logo_inteira(tmp_path):
    im = Image.new("RGBA", (200, 300), (0, 0, 0, 0))
    ImageDraw.Draw(im).rectangle((10, 10, 190, 290), fill=(30, 40, 80, 255))
    im.save(tmp_path / "logo.png")
    assert lite.gerar_icone_da_logo(tmp_path)
    png = Image.open(tmp_path / "icone.png")
    assert png.getpixel((256, 256)) == (30, 40, 80, 255)


def test_sem_logo_ou_com_erro_apaga_e_devolve_falso(tmp_path):
    import hashlib

    (tmp_path / "icone.ico").write_bytes(b"velho")
    (tmp_path / lite.SELO_ICONE_GERADO).write_text(hashlib.sha256(b"velho").hexdigest())  # gerado pelo programa: pode apagar
    assert not lite.gerar_icone_da_logo(tmp_path)
    assert not (tmp_path / "icone.ico").exists()
    (tmp_path / "logo.png").write_bytes(b"nao e imagem")
    assert not lite.gerar_icone_da_logo(tmp_path)


def test_logo_enorme_cai_no_neutro(tmp_path):
    Image.new("RGBA", (4500, 20), (255, 0, 0, 255)).save(tmp_path / "logo.png")  # acima de 4000 px de lado, mas leve
    assert not lite.gerar_icone_da_logo(tmp_path)
    assert not (tmp_path / "icone.ico").exists()


def test_arquivo_acima_de_2_mb_cai_no_neutro(tmp_path):
    _logo(tmp_path)
    with open(tmp_path / "logo.png", "ab") as f:
        f.write(b"0" * (2 * 1024 * 1024 + 1))
    assert not lite.gerar_icone_da_logo(tmp_path)


def _ico_da_empresa(pasta: Path) -> bytes:
    """icone.ico FICTICIO da empresa (sem o selo do programa): 16, 48 e 128 px."""
    im = Image.new("RGBA", (128, 128), (0, 0, 0, 0))
    ImageDraw.Draw(im).ellipse((8, 8, 120, 120), fill=(200, 30, 30, 255))
    im.save(pasta / "icone.ico", format="ICO", sizes=[(16, 16), (48, 48), (128, 128)])
    return (pasta / "icone.ico").read_bytes()


def test_ico_da_empresa_sem_logo_gera_os_png_e_nao_mexe_no_ico(tmp_path):
    antes = _ico_da_empresa(tmp_path)
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.ico").read_bytes() == antes and not (tmp_path / lite.SELO_ICONE_GERADO).exists()
    for nome, lado in (("icone.png", 512), ("icone-512.png", 512), ("icone-180.png", 180), ("icone-192.png", 192)):
        png = Image.open(tmp_path / nome)
        assert png.size == (lado, lado) and png.getpixel((lado // 2, lado // 2)) == (200, 30, 30, 255)


def test_ico_da_empresa_com_logo_ruim_tambem_usa_o_ico(tmp_path):
    antes = _ico_da_empresa(tmp_path)
    (tmp_path / "logo.png").write_bytes(b"nao e imagem")
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.ico").read_bytes() == antes and (tmp_path / "icone.png").is_file()


def test_servido_com_ico_da_empresa_nao_e_o_neutro(tmp_path, monkeypatch):
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
    from labflow_api.main import app

    web, marca = tmp_path / "web", tmp_path / "marca"
    web.mkdir(), marca.mkdir()
    (web / "index.html").write_text("<!doctype html><title>LabFlow</title>", encoding="utf-8")
    (web / "icone.svg").write_text("<svg>neutro</svg>", encoding="utf-8")
    (web / "favicon.ico").write_bytes(b"neutro")
    ico = _ico_da_empresa(marca)
    assert lite.gerar_icone_da_logo(marca)
    monkeypatch.setenv("LABFLOW_WEB_DIR", str(web))
    monkeypatch.setenv("LABFLOW_MARCA_DIR", str(marca))
    c = TestClient(app)
    assert c.get("/app/favicon.ico").content == ico
    svg = c.get("/app/icone.svg")
    assert "data:image/png;base64" in svg.text and "neutro" not in svg.text
    assert c.get("/app/icone-192.png").status_code == 200


def test_indice_da_lite_aponta_o_icone_para_o_png_da_marca_com_versao(tmp_path, monkeypatch):
    """O navegador guarda o favicon por endereço: com marca, o endereço muda (?v=hash) e deixa de ser o /app/icone.svg neutro."""
    from fastapi.testclient import TestClient

    sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "api"))
    monkeypatch.setenv("LABFLOW_BIND_HOST", "127.0.0.1")
    monkeypatch.setenv("LABFLOW_LITE", "1")
    from labflow_api.main import app

    web, marca = tmp_path / "web", tmp_path / "marca"
    web.mkdir(), marca.mkdir()
    (web / "index.html").write_text('<!doctype html><title>LabFlow</title>\n<link rel="icon" href="/app/icone.svg" type="image/svg+xml" />\n', encoding="utf-8")
    monkeypatch.setenv("LABFLOW_WEB_DIR", str(web))
    monkeypatch.setenv("LABFLOW_MARCA_DIR", str(marca))
    async def com_ip(scope, receive, send):  # o IP de quem chama em loopback (starlette 0.41 não tem TestClient(client=...))
        if scope["type"] in ("http", "websocket"):
            scope = {**scope, "client": ("127.0.0.1", 5)}
        await app(scope, receive, send)

    c = TestClient(com_ip, base_url="http://127.0.0.1:8765")
    assert "/app/icone.svg" in c.get("/app/").text  # sem marca: o neutro de sempre
    _ico_da_empresa(marca)
    assert lite.gerar_icone_da_logo(marca)
    html = c.get("/app/").text
    assert "/app/icone.svg" not in html and "/app/icone-192.png?v=" in html
    assert c.get("/app/icone-192.png?v=x").status_code == 200


def _ico_com_png(caminho: Path, lado: int) -> None:
    """ICO com um quadro PNG cujo diretório diz 256 mas o PNG de dentro tem `lado` (imagem fictícia)."""
    import io
    import struct

    buf = io.BytesIO()
    Image.new("RGBA", (lado, lado), (10, 20, 30, 255)).save(buf, "PNG")
    png = buf.getvalue()
    caminho.write_bytes(struct.pack("<HHH", 0, 1, 1) + struct.pack("<BBBBHHII", 0, 0, 0, 0, 1, 32, len(png), 22) + png)


def test_icone_ico_com_quadro_maior_que_1024_e_recusado(tmp_path):
    import pytest

    grande = tmp_path / "grande.ico"
    _ico_com_png(grande, 1500)
    with pytest.raises(OSError):
        lite._maior_quadro_do_ico(grande)
    normal = tmp_path / "normal.ico"
    _ico_com_png(normal, 64)
    assert lite._maior_quadro_do_ico(normal).size[0] in (64, 256)
