"""Nome dos arquivos exportados (Excel e PDF) na LabFlow Lite.

Na Lite, se existir `dados\\marca\\nome-exportacao.txt` (UTF-8, uma linha; o `lite.py` copia a pasta para o PC e a API a lê
por LABFLOW_MARCA_DIR), todo arquivo baixado se chama "<prefixo> - <Assunto>.<extensão>", por exemplo "Empresa X - Leituras.xlsx".
Sem o arquivo, com nome inválido ou fora da Lite (LABFLOW_LITE diferente de 1): o cabeçalho é exatamente o de sempre.
Validação do prefixo (a mesma do nome do atalho): sem espaços nas pontas, até 60 caracteres, sem \\ / : * ? " < > |, sem "..",
sem controle e sem nome reservado do Windows.
"""

from __future__ import annotations

import os
import re
import unicodedata
from pathlib import Path
from urllib.parse import quote

ARQUIVO = "nome-exportacao.txt"
_RESERVADOS = {"CON", "PRN", "AUX", "NUL", *(f"COM{i}" for i in range(1, 10)), *(f"LPT{i}" for i in range(1, 10))}


def nome_valido(texto: str | None) -> str | None:
    nome = (texto or "").lstrip("﻿").strip()
    if not nome or len(nome) > 60 or ".." in nome or nome.endswith("."):
        return None
    if any(c in nome for c in '\\/:*?"<>|') or any(ord(c) < 32 or ord(c) == 127 or unicodedata.category(c) in ("Cc", "Cf", "Zl", "Zp") for c in nome):
        return None
    if nome.split(".")[0].strip().upper() in _RESERVADOS:
        return None
    return nome


def prefixo_exportacao() -> str | None:
    """O prefixo da empresa, ou None (Completa, sem arquivo ou arquivo inválido)."""
    return _ler_nome(ARQUIVO) or nome_da_janela()  # sem nome-exportacao.txt, vale o nome da empresa


ARQUIVO_JANELA = "nome-janela.txt"


ARQUIVO_ATALHO = "nome-atalho.txt"


def nome_da_janela() -> str | None:
    """O nome da empresa para tudo o que o usuário lê: nome-janela.txt, senão nome-atalho.txt. None na Completa ou sem arquivo válido."""
    nome = _ler_nome(ARQUIVO_JANELA) or _ler_nome(ARQUIVO_ATALHO)
    if nome is None and os.environ.get("LABFLOW_LITE", "0") == "1":  # nome do produto da montagem (a Lite passa por LABFLOW_NOME_PRODUTO)
        nome = nome_valido(os.environ.get("LABFLOW_NOME_PRODUTO"))
        nome = None if nome == "LabFlow" else nome
    return nome


def com_marca(texto: str) -> str:
    """Troca "LabFlow" pelo nome da empresa nos textos que chegam ao usuário (Lite com nome-janela/nome-atalho); sem marca, igual."""
    nome = nome_da_janela()
    return texto.replace("LabFlow", nome) if nome else texto


def metadados_pdf(pdf: bytes) -> bytes:
    """Com marca na Lite, o PDF sai com Creator/Producer = nome da empresa (e não o da biblioteca). Sem marca: o PDF como veio."""
    nome = nome_da_janela()
    if not nome:
        return pdf
    try:
        import io

        from pypdf import PdfReader, PdfWriter

        escritor = PdfWriter(clone_from=PdfReader(io.BytesIO(pdf)))
        escritor.add_metadata({"/Creator": nome, "/Producer": nome})
        saida = io.BytesIO()
        escritor.write(saida)
        return saida.getvalue()
    except Exception:
        return pdf  # o metadado é conforto: nunca derruba o laudo


def _ler_nome(arquivo: str) -> str | None:
    if os.environ.get("LABFLOW_LITE", "0") != "1":
        return None
    pasta = os.environ.get("LABFLOW_MARCA_DIR", "").strip()
    if not pasta:
        return None
    try:
        arq = Path(pasta) / arquivo
        if not arq.is_file() or arq.stat().st_size > 4096:
            return None
        linhas = [arq.read_text(encoding="utf-8-sig").partition(chr(10))[0].rstrip(chr(13))]  # sem splitlines: U+2028 fica no nome e o recusa
        return nome_valido(linhas[0] if linhas else "")
    except (OSError, UnicodeDecodeError):
        return None


def _assunto(texto: str) -> str:
    """'tanques-terra' -> 'Tanques terra'; só letras, números e espaço."""
    limpo = re.sub(r"[^\w ]+", " ", texto.replace("-", " ").replace("_", " "))
    limpo = re.sub(r" +", " ", limpo).strip() or "Arquivo"
    return limpo[0].upper() + limpo[1:]


def disposicao(nome_de_sempre: str, assunto: str, extensao: str, tipo: str = "attachment") -> str:
    """Valor do Content-Disposition. `nome_de_sempre` (sem extensão) é o que a Completa e a Lite sem prefixo mandam, igual a antes."""
    prefixo = prefixo_exportacao()
    if prefixo is None:
        return f'{tipo}; filename="{nome_de_sempre}.{extensao}"'
    nome = f"{prefixo} - {_assunto(assunto)}.{extensao}"
    simples = unicodedata.normalize("NFKD", nome).encode("ascii", "ignore").decode("ascii").replace('"', "")
    return f"{tipo}; filename=\"{simples}\"; filename*=UTF-8''{quote(nome)}"
