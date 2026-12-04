"""Relatório diário de leituras em Excel (pedido do Danyllo, 29/11/2026): a planilha do laboratório, uma aba por dia ("dd.mm.aa").

O molde da empresa (aba "modelo", sem dado) NÃO vai para o Git: vem no pacote em dados\\modelos\\relatorio-diario.xlsx (a Lite aponta
LABFLOW_MODELOS_DIR para essa pasta). Com o molde, cada dia é uma cópia da aba (mesclas, larguras, bordas e cores da empresa); sem
ele, a API monta o mesmo layout por código, sem as cores. Os dados vêm das mesmas consultas do "relatório do dia" (leituras
lançadas no dia) e a regra de limite é a que o app já usa (alarme = fora do limite / positivo).

Layout (colunas C = análise, D = itens, E:F mescladas = situação):
  FCOJ recebimento (linhas 4-8), FCOJ embarque (12-17), NFC tank farm normal (21-25), stress (28-32), drops e TAB (35-38),
  NFC navio normal (43-47), stress (50-54) e drops (57-59).
"""

import logging
import os
from copy import copy
from datetime import date
from io import BytesIO
from pathlib import Path
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Border, Font, Side
from openpyxl.worksheet.worksheet import Worksheet

from labflow_api.excel import proteger_celula

registro = logging.getLogger("labflow.relatorio_diario")
NOME_DO_MOLDE = "relatorio-diario.xlsx"
ABA_DO_MOLDE = "modelo"

# onde cada linha de análise fica na aba (o mesmo do molde da empresa)
LINHAS_FCOJ_REC = {"C.T 48h": 4, "B.L 72h": 5, "B.L 120h": 6, "TAB": 7, "Coliformes": 8}
LINHAS_FCOJ_EMB = {"C.T 48h": 12, "B.L 72h": 13, "B.L 120h": 14, "Coliformes": 15, "Howard": 16, "TAB": 17}
ANALISES_NFC = ["C.T 48h", "B.L 72h", "B.L 120h", "Psicrotróficos 120h", "Psicrotróficos 240h"]
LINHAS_NFC = {  # (bloco, amostra) -> primeira linha das 5 análises (ou dos drops)
    ("Tank farm", "Normal"): 21, ("Tank farm", "Stress"): 28, ("Tank farm", "Drops"): 35,
    ("Navio", "Normal"): 43, ("Navio", "Stress"): 50, ("Navio", "Drops"): 57,
}
DROPS = ["Drop 5", "Drop 10", "Drop 15"]
LINHA_TAB_TANK_FARM = 38

# o layout do molde (para montar por código quando o molde não está no pacote)
MESCLAS = (
    "A2:A8 B2:B8 C2:F2 E3:F3 E4:F4 E5:F5 E6:F6 E7:F7 E8:F8 B10:B17 C10:F10 E11:F11 E12:F12 E13:F13 E14:F14 E15:F15 E16:F16 E17:F17 "
    "B19:B38 C19:F19 E20:F20 E21:F21 E22:F22 E23:F23 E24:F24 E25:F25 C26:F26 E27:F27 E28:F28 E29:F29 E30:F30 E31:F31 E32:F32 "
    "C33:F33 E34:F34 E35:F35 E36:F36 E37:F37 E38:F38 B40:B59 C40:F40 C41:F41 E42:F42 E43:F43 E44:F44 E45:F45 E46:F46 E47:F47 "
    "C48:F48 E49:F49 E50:F50 E51:F51 E52:F52 E53:F53 E54:F54 C55:F55 E56:F56 E57:F57 E58:F58 E59:F59"
).split()
LARGURAS = {"A": 1.43, "B": 4.71, "C": 18.14, "D": 61.0, "E": 8.71, "F": 34.71, "G": 35.29}


def pasta_dos_modelos() -> Path | None:
    pasta = os.environ.get("LABFLOW_MODELOS_DIR", "").strip()
    return Path(pasta) if pasta else None


def caminho_do_molde() -> Path | None:
    pasta = pasta_dos_modelos()
    arquivo = pasta / NOME_DO_MOLDE if pasta else None
    if arquivo and arquivo.is_file() and not arquivo.is_symlink():
        return arquivo
    registro.warning("Molde %s não encontrado em %s: o Excel sai no layout montado por código (sem as cores da empresa).", NOME_DO_MOLDE, pasta)
    return None


# --- texto de cada célula -----------------------------------------------------------------------------------------------------


def faixas(numeros: list[int] | None, prefixo: str = "") -> str:
    """[16..22] -> "16-22"; [13,14,16..20] -> "13,14,16-20" (só uma sequência de 3 ou mais vira faixa); com prefixo: "A1-A5"."""
    ns = sorted({int(n) for n in numeros or []})
    partes, i = [], 0
    while i < len(ns):
        j = i
        while j + 1 < len(ns) and ns[j + 1] == ns[j] + 1:
            j += 1
        if j - i >= 2:
            partes.append(f"{prefixo}{ns[i]}-{prefixo}{ns[j]}")
        else:
            partes += [f"{prefixo}{n}" for n in ns[i:j + 1]]
        i = j + 1
    return ",".join(partes)


def _navio(onde: str) -> str:
    """"Navio Teste 001 linha 1 fase 2" -> "Navio Teste 001"."""
    return (onde or "").split(" linha ")[0].strip()


def _por_load(linhas: list[dict]) -> dict[tuple[str, str], list[dict]]:
    grupos: dict[tuple[str, str], list[dict]] = {}
    for r in linhas:
        grupos.setdefault((_navio(r["onde"]) if r["bloco"] == "Embarque" else "", str(r["load"])), []).append(r)
    return grupos


def _com_navio(textos: list[tuple[str, str]]) -> str:
    """[(navio, "load (lotes)")...] -> "Navio Teste 001 - 90004 (A1-A5); 90005 (A1-A5)"; sem navio (recebimento): só os loads."""
    saida, atual = [], None
    for navio, texto in textos:
        if navio and navio != atual:
            saida.append(f"{navio} - {texto}")
            atual = navio
        else:
            saida.append(texto)
    return "; ".join(saida)


def _resultado_teste(linha: str, r: dict) -> str:
    return {"TAB": "TAB+", "Coliformes": "Coliformes totais +"}.get(linha) or f"Howard {r['resultado']}"


def celulas_fcoj(linha: str, lista: list[dict], bloco: str) -> tuple[str, str]:
    """(D, E) de uma linha do FCOJ: só o que teve a leitura lançada no dia (lido)."""
    lista = [r for r in lista if r["lido"]]
    if not lista:
        return "-", "-"
    prefixo = "A" if bloco == "Embarque" else ""
    itens, fora = [], []
    if linha in ("C.T 48h", "B.L 72h", "B.L 120h"):
        for (navio, load), rs in _por_load(lista).items():
            itens.append((navio, f"{load} ({faixas([r['numero'] for r in rs], prefixo)})"))
            por_valor: dict[str, list[int]] = {}
            for r in rs:
                if r["alarme"]:
                    por_valor.setdefault(str(r["resultado"]).replace(".", ","), []).append(r["numero"])
            fora += [(navio, f"{load} ({faixas(ns, prefixo)}) = {valor}") for valor, ns in por_valor.items()]
    else:  # TAB, Coliformes, Howard: uma composta por parêntese, "90003 (9,13)(14-18)"
        for (navio, load), rs in _por_load(lista).items():
            par = "".join(f"({faixas(r['lotes'], prefixo)})" for r in rs)
            itens.append((navio, f"{load} {par}"))
            ruins = [r for r in rs if r["alarme"]]
            if ruins:
                par_ruim = "".join("(" + faixas(r["lotes"], prefixo) + ")" for r in ruins)
                fora.append((navio, f"{load} {par_ruim} = {_resultado_teste(linha, ruins[0])}"))
    return _com_navio(itens), (_com_navio(fora) if fora else "ok")


def _rotulo_tanque(r: dict) -> str:
    return f"{r['tanque']} (repetição)" if r.get("repeticao") else str(r["tanque"])


def celulas_nfc(bloco: str, lista: list[dict], nao_ok) -> tuple[str, str]:
    """(D, E) de uma linha do NFC: tank farm = tanques separados por vírgula; navio = "Navio (amostras)"."""
    lista = [r for r in lista if r["lido"]]
    if not lista:
        return "-", "-"
    if bloco == "Tank farm":
        d = ", ".join(_rotulo_tanque(r) for r in lista)
        fora = [f"{_rotulo_tanque(r)} = {r['contagem'] or 'acima do limite'}" for r in lista if nao_ok(r)]
        return d, ("; ".join(fora) if fora else "ok")
    por_navio: dict[str, list[dict]] = {}
    for r in lista:
        por_navio.setdefault(r["navio"] or "sem navio", []).append(r)
    d = "; ".join(f"{navio} ({','.join(_rotulo_tanque(r) for r in rs)})" for navio, rs in por_navio.items())
    fora = [f"{navio} ({','.join(_rotulo_tanque(r) for r in rs if nao_ok(r))}) = " + "; ".join(sorted({str(r['contagem'] or 'acima do limite') for r in rs if nao_ok(r)}))
            for navio, rs in por_navio.items() if any(nao_ok(r) for r in rs)]
    return d, ("; ".join(fora) if fora else "ok")


# --- a aba de um dia ----------------------------------------------------------------------------------------------------------


def preencher_aba(aba: Worksheet, conc: list[dict], nfc: list[dict], fin: dict[str, Any], pendencias: list[dict] | None = None) -> None:
    drops_nao_ok = {(d["bloco"], d["linha"], d["tanque"], d["navio"] or "") for d in (fin.get("desvios") or []) if d["drop_hoje"]}

    def nao_ok(r: dict) -> bool:
        return bool(r["nao_ok"]) or (r["bloco"], r["linha"], r["tanque"], r["navio"] or "") in drops_nao_ok

    def escrever(linha: int, d: str, e: str) -> None:
        aba[f"D{linha}"] = d
        aba[f"E{linha}"] = e
        for col in ("D", "E"):
            c = aba[f"{col}{linha}"]
            proteger_celula(c)
            a = copy(c.alignment)
            c.alignment = Alignment(horizontal=a.horizontal, vertical=a.vertical or "center", wrap_text=True)

    for bloco, mapa in (("Recebimento", LINHAS_FCOJ_REC), ("Embarque", LINHAS_FCOJ_EMB)):
        for linha, n in mapa.items():
            d, e = celulas_fcoj(linha, [r for r in conc if r["bloco"] == bloco and r["linha"] == linha], bloco)
            escrever(n, d, e)
    for (bloco, amostra), inicio in LINHAS_NFC.items():
        nomes = DROPS if amostra == "Drops" else ANALISES_NFC
        for i, linha in enumerate(nomes):
            d, e = celulas_nfc(bloco, [r for r in nfc if r["bloco"] == bloco and r["amostra"] == amostra and r["linha"] == linha], nao_ok)
            escrever(inicio + i, d, e)
    # o TAB dos tanques de terra fecha os drops do tank farm
    d, e = celulas_nfc("Tank farm", [{**r, "nao_ok": r["alarme"], "contagem": "TAB+", "repeticao": False, "navio": ""} for r in conc if r["bloco"] == "Tank farm" and r["linha"] == "TAB"], lambda r: bool(r["nao_ok"]))
    escrever(LINHA_TAB_TANK_FARM, d, e)
    if pendencias:
        escrever_pendencias(aba, pendencias)


LINHA_PENDENCIAS = 61  # logo abaixo do molde (que termina na linha 59)


def escrever_pendencias(aba: Worksheet, pendencias: list[dict]) -> None:
    """Bloco "Pendências para o próximo turno" no fim da aba: o que foi passado ou resolvido no dia, com quem e quando."""
    negrito = Font(bold=True)
    aba[f"C{LINHA_PENDENCIAS}"] = "Pendências para o próximo turno"
    aba[f"C{LINHA_PENDENCIAS}"].font = negrito
    for col, titulo in zip("CDEF", ("Turno", "Pendência", "Situação", "Quem e quando")):
        aba[f"{col}{LINHA_PENDENCIAS + 1}"] = titulo
        aba[f"{col}{LINHA_PENDENCIAS + 1}"].font = negrito
    for n, p in enumerate(pendencias, start=LINHA_PENDENCIAS + 2):
        for col, chave in zip("CDEF", ("turno", "texto", "situacao", "rastro")):
            aba[f"{col}{n}"] = p[chave]
            proteger_celula(aba[f"{col}{n}"])
            aba[f"{col}{n}"].alignment = Alignment(vertical="center", wrap_text=True)


# --- o molde por código (sem o da empresa) --------------------------------------------------------------------------------------


def _molde_por_codigo() -> Worksheet:
    livro = Workbook()
    aba = livro.active
    aba.title = ABA_DO_MOLDE
    fino = Side(style="thin")
    borda = Border(left=fino, right=fino, top=fino, bottom=fino)
    negrito = Font(bold=True)
    titulos = {
        "B2": "FCOJ", "C2": "RECEBIMENTO - FCOJ", "B10": "FCOJ", "C10": "EMBARQUE - NAVIO - FCOJ", "B19": "NFC", "C19": "TANK FARM - AMOSTRA NORMAL ",
        "C26": "TANK FARM - AMOSTRA STRESS", "B40": "NFC", "C40": "NAVIO", "C41": "NFC - AMOSTRA NORMAL ", "C48": "NFC - AMOSTRA STRESS",
    }
    cabecalhos = {3: "Load/Lote", 11: "Navio/Amostra", 20: "Número do Tanque", 27: "Número do Tanque", 34: "Número do Tanque",
                  42: "Nome do navio / TQ", 49: "Nome do navio / TQ", 56: "Nome do navio / TQ"}
    for linha, nome in cabecalhos.items():
        aba[f"C{linha}"], aba[f"D{linha}"], aba[f"E{linha}"] = "Análise", nome, "Situação"
    for linha, mapa in ((4, LINHAS_FCOJ_REC), (12, LINHAS_FCOJ_EMB)):
        for i, nome in enumerate(mapa):
            aba[f"C{linha + i}"] = nome
    for (_, amostra), inicio in LINHAS_NFC.items():
        for i, nome in enumerate(DROPS if amostra == "Drops" else ANALISES_NFC):
            aba[f"C{inicio + i}"] = nome
    aba[f"C{LINHA_TAB_TANK_FARM}"] = "TAB"
    for celula, texto in titulos.items():
        aba[celula] = texto
    for intervalo in MESCLAS:
        aba.merge_cells(intervalo)
    for linha in aba.iter_rows(min_row=2, max_row=59, min_col=2, max_col=6):
        for c in linha:
            c.border = borda
    for coluna, largura in LARGURAS.items():
        aba.column_dimensions[coluna].width = largura
    for celula in ("B2", "C2", "B10", "C10", "B19", "C19", "C26", "B40", "C40", "C41", "C48"):
        aba[celula].font = negrito
        aba[celula].alignment = Alignment(horizontal="center", vertical="center", text_rotation=90 if celula.startswith("B") else 0)
    return aba


def nome_da_aba(dia: date) -> str:
    return f"{dia:%d.%m.%y}"


def montar_livro(dias: list[tuple], molde: Path | None = None, marca: str | None = None) -> bytes:
    """Uma aba por dia, na ordem dada (a mais nova primeiro). `dias`: (dia, conc, nfc, fin) e, opcional, a lista de pendências do dia."""
    if molde is not None:
        livro = load_workbook(molde)
        base = livro[ABA_DO_MOLDE] if ABA_DO_MOLDE in livro.sheetnames else livro.worksheets[0]
    else:
        base = _molde_por_codigo()
        livro = base.parent
    for dia, conc, nfc, fin, *resto in dias:
        aba = livro.copy_worksheet(base)
        aba.title = nome_da_aba(dia)
        preencher_aba(aba, conc, nfc, fin, resto[0] if resto else None)
    del livro[base.title]
    if marca:
        livro.properties.creator = livro.properties.lastModifiedBy = marca
    saida = BytesIO()
    livro.save(saida)
    return saida.getvalue()
