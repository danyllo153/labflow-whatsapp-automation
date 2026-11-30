"""Teste da montagem do .exe (montar-exe.ps1) com pacote e produto FICTICIOS e minusculos.
So roda no Windows com WinRAR instalado. Falha se o .exe nao listar o pacote ou se o comentario do SFX citar LabFlow com produto.
Uso: python -m pytest app/lite/test_montar_exe.py"""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest

RAR = next((Path(p) / "WinRAR" / "Rar.exe" for p in (os.environ.get("ProgramFiles", ""), os.environ.get("ProgramFiles(x86)", ""))
            if p and (Path(p) / "WinRAR" / "Rar.exe").exists()), None)
pytestmark = pytest.mark.skipif(sys.platform != "win32" or RAR is None, reason="precisa do Windows com WinRAR")
SCRIPT = Path(__file__).resolve().parent / "montar-exe.ps1"
RCEDIT = Path(os.environ.get("LOCALAPPDATA", "")) / "ferramentas" / "rcedit" / "rcedit-x64.exe"


def _pacote(base: Path) -> Path:
    pac = base / "pac"
    for sub in ("lite", "python"):
        (pac / "instalacao" / sub).mkdir(parents=True)
    (pac / "instalacao" / "VERSAO.txt").write_text("v-teste", encoding="utf-8")
    (pac / "instalacao" / "lite" / "lite.py").write_text("print('x')", encoding="utf-8")
    (pac / "instalacao" / "python" / "pythonw.exe").write_text("x", encoding="utf-8")
    return pac


def _montar(base: Path, *extra: str) -> subprocess.CompletedProcess:
    pac = _pacote(base)
    return subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Pacote", str(pac),
                           "-Saida", str(base / "saida.exe"), "-Rar", str(RAR), *extra], capture_output=True, text=True)


def _listar(exe: Path) -> subprocess.CompletedProcess:
    return subprocess.run([str(RAR), "l", str(exe)], capture_output=True, text=True, encoding="cp850", errors="replace")


def test_exe_com_produto_lista_o_pacote_e_o_comentario_nao_cita_labflow(tmp_path):
    prod = tmp_path / "produto.json"
    prod.write_text(json.dumps({"nome_exibicao": "Empresa X Lab", "nome_pasta": "Empresa X Lab", "nome_exe": "Abrir Empresa X Lab.exe",
                                "versao_texto": "1.0 (28/11/2026)"}), encoding="utf-8")
    extra = ["-Produto", str(prod)] + (["-Rcedit", str(RCEDIT)] if RCEDIT.exists() else [])
    r = _montar(tmp_path, *extra)
    assert r.returncode == 0, r.stdout + r.stderr
    lista = _listar(tmp_path / "saida.exe")
    assert lista.returncode == 0 and "lite.py" in lista.stdout  # o RAR anexado sobreviveu (nao e so o modulo de ~450 KB)
    assert "labflow" not in lista.stdout.casefold()
    assert "Title=Empresa X Lab" in lista.stdout
    assert not [x for x in lista.stdout.splitlines() if x.startswith(";")]  # sem linhas de comentario no texto do SFX


def test_exe_sem_produto_continua_como_labflow(tmp_path):
    r = _montar(tmp_path)
    assert r.returncode == 0, r.stdout + r.stderr
    lista = _listar(tmp_path / "saida.exe")
    assert lista.returncode == 0 and "lite.py" in lista.stdout and "Title=LabFlow" in lista.stdout


def test_exe_que_nao_lista_o_pacote_faz_a_montagem_falhar(tmp_path):
    # Rar falso que "monta" um .exe sem pacote: a conferencia final tem que dar throw
    falso = tmp_path / "bin"
    falso.mkdir()
    (falso / "Default.SFX").write_bytes((RAR.parent / "Default.SFX").read_bytes())
    (falso / "Rar.exe").write_bytes(b"MZ-nao-e-rar")
    pac = _pacote(tmp_path)
    r = subprocess.run(["powershell", "-NoProfile", "-ExecutionPolicy", "Bypass", "-File", str(SCRIPT), "-Pacote", str(pac),
                        "-Saida", str(tmp_path / "saida.exe"), "-Rar", str(falso / "Rar.exe")], capture_output=True, text=True)
    assert r.returncode != 0
