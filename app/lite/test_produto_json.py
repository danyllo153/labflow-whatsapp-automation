"""Com produto.json no pacote (em instalacao), o lite.py precisa importar e usar o nome do produto. Tudo fictício."""
import json
import shutil
import subprocess
import sys
from pathlib import Path

LITE = Path(__file__).resolve().parent / "lite.py"


def _pacote(tmp_path: Path, produto: dict | str) -> Path:
    inst = tmp_path / "instalacao"
    (inst / "lite").mkdir(parents=True)
    shutil.copy(LITE, inst / "lite" / "lite.py")
    texto = produto if isinstance(produto, str) else json.dumps(produto)
    (inst / "produto.json").write_text(texto, encoding="utf-8")
    return inst


def _importar(inst: Path) -> dict:
    codigo = "import sys, json; sys.path.insert(0, sys.argv[1]); import lite; print(json.dumps([lite.NOME, lite.PREFIXO_DADOS, lite.PRODUTO]))"
    r = subprocess.run([sys.executable, "-c", codigo, str(inst / "lite")], capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stderr
    nome, prefixo, produto = json.loads(r.stdout.strip().splitlines()[-1])
    return {"nome": nome, "prefixo": prefixo, "produto": produto}


def test_lite_importa_com_produto_json(tmp_path):
    inst = _pacote(tmp_path, {"nome_exibicao": "Produto Y", "nome_pasta": "ProdutoY", "nome_exe": "Abrir Produto Y.exe", "versao_texto": "1.2.3"})
    r = _importar(inst)
    assert r["nome"] == "Produto Y"
    assert r["prefixo"] == "produtoy"
    assert r["produto"]["nome_exe"] == "Abrir Produto Y.exe" and r["produto"]["versao_texto"] == "1.2.3"


def test_lite_importa_com_produto_json_ruim_e_cai_no_padrao(tmp_path):
    assert _importar(_pacote(tmp_path / "a", "não é json"))["nome"] == "LabFlow"
    r = _importar(_pacote(tmp_path / "b", {"nome_exibicao": "a/b", "nome_exe": "CON.exe", "nome_pasta": ".."}))
    assert r["nome"] == "LabFlow" and r["produto"] == {}
