"""Teste do atalho com ICONE e NOME da marca (tudo fictício: ícone desenhado aqui, nome "Empresa Teste").
Uso: python -m pytest app/lite/test_atalho_marca.py
Os testes do atalho de verdade (.lnk) só rodam no Windows e escrevem numa "área de trabalho" temporária (LABFLOW_DESKTOP)."""
import json
import os
import subprocess
import sys
from pathlib import Path

import pytest
from PIL import Image

sys.path.insert(0, str(Path(__file__).resolve().parent))
import lite  # noqa: E402

windows = pytest.mark.skipif(not lite.EH_WINDOWS, reason="atalho .lnk só no Windows")


def _ico(caminho: Path, cor=(200, 30, 30, 255)) -> bytes:
    Image.new("RGBA", (64, 64), cor).save(caminho, format="ICO", sizes=[(16, 16), (32, 32), (48, 48)])
    return caminho.read_bytes()


@pytest.mark.parametrize("texto,esperado", [
    ("Empresa Teste", "Empresa Teste"), ("  Lab Teste  ", "Lab Teste"), ("Ação Ñ 1", "Ação Ñ 1"), ("a" * 60, "a" * 60),
    ("", None), ("   ", None), ("a" * 61, None), ("a/b", None), ("a\\b", None), ("a:b", None), ("a*b", None), ("a?b", None),
    ('a"b', None), ("a<b", None), ("a>b", None), ("a|b", None), ("..", None), ("a..b", None), ("nome.", None),
    ("CON", None), ("a‮b", None), ("a​b", None), ("a b", None), ("ab", None), ("nul", None), ("COM1", None), (None, None), ("a\x01b", None),
])
def test_validacao_do_nome(texto, esperado):
    assert lite.nome_valido_de_atalho(texto) == esperado


def test_nome_le_so_a_primeira_linha_e_cai_no_padrao(tmp_path):
    arq = tmp_path / lite.NOME_ATALHO_ARQUIVO
    assert lite.nome_do_atalho(tmp_path) == "LabFlow"  # sem arquivo
    arq.write_bytes("﻿Empresa Teste\nsegunda linha\n".encode("utf-8"))
    assert lite.nome_do_atalho(tmp_path) == "Empresa Teste"
    for ruim in ("a/b", "", "..", "x" * 90):
        arq.write_text(ruim, encoding="utf-8")
        assert lite.nome_do_atalho(tmp_path) == "LabFlow"
    arq.write_bytes(b"\xff\xfe\xfa")  # não é UTF-8
    assert lite.nome_do_atalho(tmp_path) == "LabFlow"


def test_icone_e_copiado_para_o_pc_e_valida_cabecalho(tmp_path):
    marca, local = tmp_path / "dados" / "marca", tmp_path / "local"
    marca.mkdir(parents=True), local.mkdir()
    assert lite.copiar_icone_do_atalho(marca, local) is None
    dados = _ico(marca / "icone.ico")
    copia = lite.copiar_icone_do_atalho(marca, local)
    assert copia == local / "atalho" / "icone.ico" and copia.read_bytes() == dados
    (marca / "icone.ico").write_bytes(b"isto nao e um icone")  # arquivo ruim: cai no padrão e apaga a cópia
    assert lite.copiar_icone_do_atalho(marca, local) is None and not copia.exists()


def test_icone_da_empresa_nao_e_sobrescrito_nem_apagado_pelo_gerador(tmp_path):
    Image.new("RGBA", (100, 100), (0, 0, 255, 255)).save(tmp_path / "logo.png")
    meu = _ico(tmp_path / "icone.ico")  # sem selo: é da empresa
    assert lite.icone_do_usuario(tmp_path)
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.ico").read_bytes() == meu and (tmp_path / "icone.png").exists()
    (tmp_path / "logo.png").unlink()  # sem logo: os PNG saem do maior quadro do .ico da empresa, que fica intacto
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.ico").read_bytes() == meu and (tmp_path / "icone.png").exists()


def test_icone_gerado_pelo_programa_continua_sendo_regerado(tmp_path):
    Image.new("RGBA", (100, 100), (0, 0, 255, 255)).save(tmp_path / "logo.png")
    assert lite.gerar_icone_da_logo(tmp_path)
    assert not lite.icone_do_usuario(tmp_path)  # tem o selo: é do programa
    Image.new("RGBA", (100, 100), (255, 0, 0, 255)).save(tmp_path / "logo.png")
    antes = (tmp_path / "icone.ico").read_bytes()
    assert lite.gerar_icone_da_logo(tmp_path)
    assert (tmp_path / "icone.ico").read_bytes() != antes


def test_atualizar_so_refaz_quando_nome_ou_icone_mudam(tmp_path, monkeypatch):
    raiz, local, programa = tmp_path / "rede", tmp_path / "local", tmp_path / "local" / "p-abc1234"
    (raiz / "dados" / "marca").mkdir(parents=True), programa.mkdir(parents=True)
    chamadas = []
    monkeypatch.setattr(lite, "criar_atalho", lambda *a, **k: chamadas.append(a) or True)
    monkeypatch.setattr(lite, "log", lambda *a, **k: None)
    assert lite.atualizar_atalho(programa, raiz, local) and len(chamadas) == 1  # primeira vez
    assert not lite.atualizar_atalho(programa, raiz, local) and len(chamadas) == 1  # nada mudou
    (raiz / "dados" / "marca" / lite.NOME_ATALHO_ARQUIVO).write_text("Empresa Teste", encoding="utf-8")
    assert lite.atualizar_atalho(programa, raiz, local) and len(chamadas) == 2
    assert chamadas[-1][2] == "Empresa Teste" and "LabFlow" in chamadas[-1][4]  # o antigo "LabFlow" sai
    _ico(raiz / "dados" / "marca" / "icone.ico")
    assert lite.atualizar_atalho(programa, raiz, local) and len(chamadas) == 3
    assert chamadas[-1][3] == local / "atalho" / "icone.ico"
    assert lite.atualizar_atalho(programa, raiz, local, forcar=True) and len(chamadas) == 4


def test_falha_ao_criar_nao_grava_estado(tmp_path, monkeypatch):
    raiz, local, programa = tmp_path / "rede", tmp_path / "local", tmp_path / "local" / "p-abc1234"
    (raiz / "dados").mkdir(parents=True), programa.mkdir(parents=True)
    monkeypatch.setattr(lite, "criar_atalho", lambda *a, **k: False)
    assert not lite.atualizar_atalho(programa, raiz, local)
    assert not (local / lite.ESTADO_ATALHO).exists()  # tenta de novo na próxima abertura


# ---- atalho .lnk de verdade, numa área de trabalho temporária ------------------------------------------------------
def _ps(cmd: str, **env) -> str:
    r = subprocess.run(["powershell.exe", "-NoProfile", "-NonInteractive", "-Command", cmd], capture_output=True, text=True,
                       env=dict(os.environ, **env), timeout=60, creationflags=lite.SEM_JANELA, check=True)
    return r.stdout


def _ler_lnk(lnk: Path) -> dict:
    return json.loads(_ps("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LF_LNK);"
                          "ConvertTo-Json @{t=$s.TargetPath;i=$s.IconLocation;a=$s.Arguments;d=$s.Description}", LF_LNK=str(lnk)))


@pytest.fixture
def cenario(tmp_path, monkeypatch):
    area = tmp_path / "area"
    raiz, local = tmp_path / "rede", tmp_path / "local"
    programa = local / "p-abc1234"
    (programa / "python").mkdir(parents=True), (programa / "lite").mkdir(), area.mkdir()
    (raiz / "dados" / "marca").mkdir(parents=True)
    (programa / "python" / "pythonw.exe").write_bytes(b"MZ")
    monkeypatch.setenv("LABFLOW_DESKTOP", str(area))
    monkeypatch.setattr(lite, "log", lambda *a, **k: None)
    return area, raiz, local, programa


@windows
def test_atalho_com_nome_e_icone_da_marca_e_remove_o_antigo(cenario):
    area, raiz, local, programa = cenario
    assert lite.atualizar_atalho(programa, raiz, local, forcar=True)
    assert _ler_lnk(area / "LabFlow.lnk")["d"] == "LabFlow"
    marca = raiz / "dados" / "marca"
    _ico(marca / "icone.ico")
    (marca / lite.NOME_ATALHO_ARQUIVO).write_text("Empresa Teste", encoding="utf-8")
    assert lite.atualizar_atalho(programa, raiz, local)
    info = _ler_lnk(area / "Empresa Teste.lnk")
    assert info["i"].lower().startswith(str(local / "atalho" / "icone.ico").lower())  # ícone copiado para o PC, não da rede
    assert info["t"].lower() == str(programa / "python" / "pythonw.exe").lower() and "lite.py" in info["a"]
    assert not (area / "LabFlow.lnk").exists()  # o antigo, que era nosso, saiu
    (marca / "icone.ico").unlink()  # tirou o ícone e o nome: volta ao padrão, e o "Empresa Teste" sai
    (marca / lite.NOME_ATALHO_ARQUIVO).unlink()
    assert lite.atualizar_atalho(programa, raiz, local)
    assert (area / "LabFlow.lnk").exists() and not (area / "Empresa Teste.lnk").exists()


@windows
def test_nao_apaga_atalho_que_nao_e_nosso(cenario):
    area, raiz, local, programa = cenario
    outro = area / "LabFlow.lnk"  # um "LabFlow.lnk" qualquer, apontando para outro programa
    _ps("$s=(New-Object -ComObject WScript.Shell).CreateShortcut($env:LF_LNK);$s.TargetPath=$env:SystemRoot+'\\notepad.exe';$s.Save()",
        LF_LNK=str(outro))
    (raiz / "dados" / "marca" / lite.NOME_ATALHO_ARQUIVO).write_text("Empresa Teste", encoding="utf-8")
    assert lite.atualizar_atalho(programa, raiz, local, forcar=True)
    assert (area / "Empresa Teste.lnk").exists() and outro.exists()


def test_icone_enorme_e_da_empresa_sem_ler_e_nao_vira_atalho(tmp_path):
    marca, local = tmp_path / "marca", tmp_path / "local"
    marca.mkdir(), local.mkdir()
    with open(marca / "icone.ico", "wb") as f:
        f.write(b"\x00\x00\x01\x00" + b"0" * (2 * 1024 * 1024 + 1))
    assert lite.icone_do_usuario(marca)
    assert lite.copiar_icone_do_atalho(marca, local) is None


def test_preparar_marca_nao_copia_txt_acima_de_4_kb(tmp_path, monkeypatch):
    monkeypatch.setattr(lite, "atualizar_atalho", lambda *a, **k: False)
    monkeypatch.setattr(lite, "log", lambda *a, **k: None)
    marca = tmp_path / "rede" / "dados" / "marca"
    marca.mkdir(parents=True)
    (marca / "nome-exportacao.txt").write_text("Empresa X" + " " * 5000, encoding="utf-8")
    (marca / "nome-atalho.txt").write_text("Empresa X", encoding="utf-8")
    srv = lite.Servidor.__new__(lite.Servidor)
    srv.dados = type("D", (), {"dir": tmp_path / "rede" / "dados"})()
    srv.local = tmp_path / "local"
    destino = srv.preparar_marca()
    assert not (destino / "nome-exportacao.txt").exists()


def test_nome_da_janela_da_dica_do_icone(tmp_path):
    assert lite.nome_da_janela(tmp_path) == "LabFlow"
    (tmp_path / "nome-janela.txt").write_text("Empresa X Lab", encoding="utf-8")
    assert lite.nome_da_janela(tmp_path) == "Empresa X Lab"
    (tmp_path / "nome-janela.txt").write_text("a/b", encoding="utf-8")
    assert lite.nome_da_janela(tmp_path) == "LabFlow"


# ---- produto da montagem (produto.json, fora do Git), troca de nome nos textos e migração da pasta ----------------------
def test_produto_json_valida_cada_campo(tmp_path):
    assert lite.carregar_produto(tmp_path) == {}
    (tmp_path / "produto.json").write_text(
        '{"nome_exibicao":"Produto Y","nome_pasta":"ProdutoY","nome_exe":"Abrir Produto Y.exe","versao_texto":"1.2"}', encoding="utf-8")
    assert lite.carregar_produto(tmp_path) == {"nome_exibicao": "Produto Y", "nome_pasta": "ProdutoY", "nome_exe": "Abrir Produto Y.exe",
                                               "versao_texto": "1.2"}
    (tmp_path / "produto.json").write_text('{"nome_exibicao":"a/b","nome_pasta":"..\\x","nome_exe":"sem-extensao","versao_texto":5}',
                                           encoding="utf-8")
    assert lite.carregar_produto(tmp_path) == {}  # tudo inválido: ignorado, vale o padrão
    (tmp_path / "produto.json").write_text("[1]", encoding="utf-8")
    assert lite.carregar_produto(tmp_path) == {}


def test_m_troca_o_nome_so_com_produto_ou_marca(monkeypatch):
    assert lite.m("Abrir o LabFlow") == "Abrir o LabFlow"
    monkeypatch.setattr(lite, "NOME", "Empresa X Lab")
    assert lite.m("Encerrar o LabFlow? O LabFlow fecha.") == "Encerrar Empresa X Lab? Empresa X Lab fecha."
    assert lite.m("Abrir o LabFlow") == "Abrir Empresa X Lab"
    assert lite.m("o ícone do LabFlow, no LabFlow") == "o ícone de Empresa X Lab, em Empresa X Lab".replace("o ícone", "o ícone")
    assert lite.m("Do LabFlow") == "De Empresa X Lab"
    assert "LabFlow" not in lite.m("Atualizando LabFlow... O LabFlow, pelo LabFlow e ao LabFlow")


def test_nome_da_janela_cai_para_atalho_depois_produto(tmp_path, monkeypatch):
    monkeypatch.setattr(lite, "NOME_ATALHO_PADRAO", "Produto Y")
    assert lite.nome_da_janela(tmp_path) == "Produto Y"
    (tmp_path / "nome-atalho.txt").write_text("Empresa X", encoding="utf-8")
    assert lite.nome_da_janela(tmp_path) == "Empresa X"
    (tmp_path / "nome-janela.txt").write_text("Empresa X Lab", encoding="utf-8")
    assert lite.nome_da_janela(tmp_path) == "Empresa X Lab"
    lite.definir_nome(tmp_path)
    try:
        assert lite.NOME == "Empresa X Lab"
    finally:
        monkeypatch.setattr(lite, "NOME", "LabFlow")


def test_migracao_traz_o_banco_local_e_limpa_a_pasta_antiga(tmp_path, monkeypatch):
    monkeypatch.setattr(lite, "log", lambda *a, **k: None)
    monkeypatch.setattr(lite, "postgres_vivo_do_data", lambda d: None)
    monkeypatch.setattr(lite, "postgres_vivo_duvidoso", lambda d: False)
    antiga, nova = tmp_path / "LabFlowLite", tmp_path / "ProdutoY"  # LOCALAPPDATA temporário: o real nunca é tocado
    (antiga / "data").mkdir(parents=True), (antiga / "p-abc1234" / "python").mkdir(parents=True), (antiga / "marca").mkdir()
    (antiga / "data" / "PG_VERSION").write_text("17")
    (antiga / "estado.json").write_text("{}")
    (antiga / "instalado.json").write_text("{}")
    (antiga / "lite.log").write_text("x")
    nova.mkdir()
    assert lite.migrar_pasta_antiga(antiga, nova)
    assert (nova / "data" / "PG_VERSION").read_text() == "17" and (nova / "estado.json").exists() and (nova / "marca").is_dir()
    assert not (nova / "instalado.json").exists() and not (nova / "p-abc1234").exists()  # programa e registro antigos não vêm
    assert not lite.migrar_pasta_antiga(antiga, nova)  # já migrado: não repete
    lite.limpar_pasta_antiga(antiga)
    assert not antiga.exists()  # sobrou só o que era descartável: a pasta antiga sai
    assert (nova / "data").exists()


def test_migracao_nao_mexe_se_o_postgres_antigo_esta_vivo(tmp_path, monkeypatch):
    monkeypatch.setattr(lite, "log", lambda *a, **k: None)
    monkeypatch.setattr(lite, "postgres_vivo_do_data", lambda d: (123, tmp_path))
    antiga, nova = tmp_path / "LabFlowLite", tmp_path / "ProdutoY"
    (antiga / "data").mkdir(parents=True), nova.mkdir()
    assert not lite.migrar_pasta_antiga(antiga, nova)
    assert (antiga / "data").exists() and not (nova / "data").exists()


def test_limpeza_da_pasta_antiga_nao_apaga_dados_nem_pasta_nao_vazia(tmp_path):
    antiga = tmp_path / "LabFlowLite"
    (antiga / "data").mkdir(parents=True)  # banco ainda lá (migração não aconteceu): nada de apagar
    (antiga / "lite.log").write_text("x")
    lite.limpar_pasta_antiga(antiga)
    assert (antiga / "data").exists()


@pytest.fixture(autouse=True)
def _nome_global_limpo():
    antes = (lite.NOME, lite.NOME_ATALHO_PADRAO)
    yield
    lite.NOME, lite.NOME_ATALHO_PADRAO = antes


def test_prefixo_dos_arquivos_de_dados():
    assert lite.prefixo_de(None) == "labflow" and lite.prefixo_de("Produto Y") == "produto-y" and lite.prefixo_de("..") == "labflow"


def test_com_produto_so_os_backups_novos_mudam_de_nome(tmp_path, monkeypatch):
    monkeypatch.setattr(lite, "PREFIXO_DADOS", "produto-y")
    dados = tmp_path / "dados"
    dados.mkdir()
    (dados / "labflow.dump").write_bytes(b"d")
    d = lite.Dados(tmp_path)
    assert d.dump.name == "labflow.dump" and d.info.name == "labflow.info.json" and (dados / "labflow.dump").exists()  # nada é renomeado
    srv = lite.Servidor.__new__(lite.Servidor)
    srv.dados = d
    d.backup.mkdir()
    for n in ("labflow-2026-01-01.dump", "produto-y-2026-01-02.dump"):
        (d.backup / n).write_bytes(b"b")
    monkeypatch.setattr(lite, "MANTER_BACKUPS", 2)
    srv.backup_do_dia()
    nomes = sorted(p.name for p in d.backup.iterdir())
    assert len(nomes) == 2 and "labflow-2026-01-01.dump" not in nomes  # a limpeza lê os dois padrões; o mais velho (nome antigo) saiu
    assert any(n.startswith("produto-y-") for n in nomes)
