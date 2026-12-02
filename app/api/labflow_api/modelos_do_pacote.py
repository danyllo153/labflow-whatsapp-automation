"""Modelos de laudo (PDF em branco da empresa) que vêm junto com o pacote da LabFlow Lite.

A empresa põe os PDFs em `dados/modelos/<nome-do-modelo>.pdf` (ex.: `laudo-esterilizacao.pdf`, `nfc-tanques.pdf`). Ao iniciar a
API na Lite, cada arquivo vira a linha de `app.modelos_documento` do seu nome, com a mesma conferência do envio pela tela
(`so_a_primeira_folha` + o `aceitar_modelo` do laudo dono do modelo), SÓ se ainda não houver modelo com esse nome: nunca
substitui um modelo já enviado. Arquivo inválido, grande ou com nome fora da lista conhecida é ignorado (vai para o log) e
não impede a API de abrir. Fora da Lite (LABFLOW_LITE diferente de 1) não faz nada. Os PDFs nunca vão para o Git.
"""

import logging
import os
from collections.abc import Callable
from pathlib import Path

import psycopg

from labflow_api import banco, laudo_asseptico, laudo_desvio, laudo_esterilizacao, laudos

registro = logging.getLogger("labflow.modelos_do_pacote")

MAXIMO_DO_MODELO = laudos.MAXIMO_DO_MODELO  # 8 MB: teto de todo envio de modelo (tela e pacote)
ROTULO = "pacote"  # origem registrada no log; app.modelos_documento.enviado_por exige um usuário (o Admin da instalação)


def modelos_conhecidos() -> dict[str, Callable[[bytes], None]]:
    """Lista fixa: nome do modelo -> conferência do laudo dono dele (a mesma do PUT .../modelo)."""
    from labflow_api import (  # noqa: F401  (cada módulo registra os seus laudos em laudos.LAUDOS ao ser importado)
        laudos_analises, rotas_agua_consumo, rotas_aguas, rotas_analise_recebimento, rotas_fluxo_laminar, rotas_incubacao, rotas_meios,
    )

    conhecidos = {laudo_esterilizacao.NOME_DO_MODELO: laudo_esterilizacao.modelo_valido}
    conhecidos[laudo_asseptico.NOME_DO_MODELO] = laudo_esterilizacao.modelo_valido
    conhecidos[laudo_desvio.NOME_DO_MODELO] = laudo_desvio.modelo_valido  # laudo do desvio (P21): formulário de uma folha
    for item in laudos.LAUDOS.values():
        conhecidos.setdefault(item.modelo, item.aceitar_modelo)
    return conhecidos


def _ler(arquivo: Path) -> bytes:
    if arquivo.is_symlink() or not arquivo.is_file():
        raise ValueError("não é um arquivo comum")
    if arquivo.stat().st_size > MAXIMO_DO_MODELO:
        raise ValueError("passa do teto de 8 MB")
    with arquivo.open("rb") as f:
        pdf = f.read(MAXIMO_DO_MODELO + 1)
    if len(pdf) > MAXIMO_DO_MODELO:
        raise ValueError("passa do teto de 8 MB")
    return pdf


def conferir(nome: str, pdf: bytes) -> bytes:
    """O mesmo que o envio pela tela: devolve o PDF pronto para guardar ou levanta ValueError."""
    aceitar = modelos_conhecidos()[nome]
    pdf = laudo_esterilizacao.so_a_primeira_folha(pdf)
    aceitar(pdf)
    return pdf


def carregar(con: psycopg.Connection, pasta: Path) -> list[str]:
    """Grava os modelos da pasta que ainda não existem no banco. Devolve os nomes gravados."""
    gravados: list[str] = []
    if not pasta.is_dir():
        return gravados
    dono = con.execute("SELECT id FROM usuarios WHERE cargo = 'Admin' ORDER BY id LIMIT 1").fetchone()
    for arquivo in sorted(pasta.iterdir()):
        if arquivo.name == "relatorio-diario.xlsx":
            continue  # o molde do relatório diário (Excel) é lido na hora, direto da pasta (relatorio_diario.py)
        nome = arquivo.stem if arquivo.suffix.lower() == ".pdf" else None
        if nome not in modelos_conhecidos() or arquivo.name != f"{nome}.pdf":
            registro.warning("Modelo do pacote ignorado (nome fora da lista): %s", arquivo.name[:80])
            continue
        try:
            if con.execute("SELECT 1 FROM app.modelos_documento WHERE nome = %s", (nome,)).fetchone():
                continue  # já enviado (pela tela ou por um pacote anterior): nunca substitui
            if dono is None:
                registro.warning("Modelo do pacote %s adiado: ainda não há administrador no banco.", nome)
                continue
            pdf = conferir(nome, _ler(arquivo))
            with con.transaction():
                con.execute(
                    "INSERT INTO app.modelos_documento (nome, pdf, enviado_por, enviado_em) VALUES (%s, %s, %s, clock_timestamp()) "
                    "ON CONFLICT (nome) DO NOTHING",
                    (nome, pdf, dono[0]),
                )
            gravados.append(nome)
        except (ValueError, OSError, psycopg.Error) as e:
            registro.warning("Modelo do pacote %s ignorado: %s", nome, e)
    if gravados:
        registro.info("Modelos carregados do pacote (%s): %s", ROTULO, ", ".join(gravados))
    return gravados


def ao_iniciar() -> None:
    """Chamada na subida da API. Só na Lite e só com LABFLOW_MODELOS_DIR (a Lite aponta para dados/modelos)."""
    pasta = os.environ.get("LABFLOW_MODELOS_DIR", "").strip()
    if os.environ.get("LABFLOW_LITE", "0") != "1" or not pasta:
        return
    try:
        with banco.conectar() as con:
            carregar(con, Path(pasta))
    except Exception as e:  # nada daqui impede o app de abrir
        registro.warning("Modelos do pacote não carregados: %s", e)
