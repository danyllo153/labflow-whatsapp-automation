"""Previsao de analise de uma viagem de navio (funcao pura, sem banco, so leitura).

Entradas vindas da revisao atual:
- n = amostras FCOJ: soma, por tanque FCOJ (item diferente de 129, nao vazio), da quantidade de amostras
  (`quantidade_nao_nfc`: toneladas / 200 para cima, no maximo 5), a mesma regra que monta as amostras do navio;
- t = tanques NFC (item 129, nao vazio).
Formulas da planilha do laboratorio. Agua de diluicao: 1 frasco de 90 ml por amostra FCOJ. BAT: b = amostras FCOJ com destino TAB individual; Caldo BAT = b frascos de 90 ml; Meio BAT = b placas (25 ml cada).
"""

from math import ceil
from typing import Any, Optional

from labflow_api.destinos_analises import COLIFORMES, HOWARD, TAB_INDIVIDUAL, RegraDestino, analises_extras
from labflow_api.montagem_navio import eh_nfc, quantidade_nao_nfc


def _linha(chave: str, rotulo: str, unidade: str, valor: Optional[int], detalhe: Optional[str] = None) -> dict:
    return {"chave": chave, "rotulo": rotulo, "unidade": unidade, "valor": valor, "detalhe": detalhe}


def _caldo_bat(b: int) -> dict:
    """b frascos de 90 ml."""
    return _linha("caldo_bat", "Caldo BAT", "frascos", b, f"{b * 90} ml")


def _meio_bat(b: int) -> dict:
    """b placas; 1 litro de meio faz 40 placas, ou seja 25 ml por placa."""
    return _linha("meio_bat", "Meio BAT", "placas", b, f"{b * 25} ml")


def _para_cima_de_cinco(n: int) -> int:
    return ceil(n / 5)


def calcular_previsao(tanques: Optional[list[dict[str, Any]]]) -> dict:
    """`tanques`: dicts com codigo, item, toneladas, vazio, grupo (do destino) e tab_individual (do destino).
    `None` (viagem sem revisao) devolve `{"tem_revisao": False}`."""
    if tanques is None:
        return {"tem_revisao": False}
    n = 0
    t = 0
    b = 0  # amostras FCOJ de destino com TAB individual (TAB amostra por amostra)
    por_analise: dict[str, list[str]] = {"Coliforme": [], "Howard": [], "TAB": []}
    for tq in tanques:
        if tq.get("vazio"):
            continue
        if eh_nfc(tq.get("item")):
            t += 1
            continue
        qtd = quantidade_nao_nfc(tq.get("toneladas"))
        n += qtd
        regra = RegraDestino(grupo=tq.get("grupo"), tab_individual=bool(tq.get("tab_individual"))) if tq.get("tem_destino") else None
        extras = analises_extras(regra, tq.get("item"))
        codigo = str(tq["codigo"])
        if COLIFORMES in extras:
            por_analise["Coliforme"].append(codigo)
        if HOWARD in extras:
            por_analise["Howard"].append(codigo)
        if TAB_INDIVIDUAL in extras:
            por_analise["TAB"].append(codigo)
            b += qtd

    fcoj = (
        [
            _linha("osa", "OSA", "ml", 5 * n),
            _linha("pda", "PDA", "ml", 5 * n),
            _linha("pca", "PCA", "ml", 5),
            _linha("agua", "Água de diluição", "frascos", n, f"{n * 90} ml"),
            _linha("upeb", "UPEB", "frascos", _para_cima_de_cinco(n)),
            _linha("chr_es", "Chr. ES", "placas", _para_cima_de_cinco(n)),
            _caldo_bat(b),
            _meio_bat(b),
        ]
        if n > 0
        else []
    )
    nfc = (
        [
            _linha("osa", "OSA", "ml", 200 * t),
            _linha("pda", "PDA", "ml", 200 * t),
            _linha("wort", "WORT", "ml", 200 * t),
            _linha("wort_sp", "WORT SP", "placas", 6 * t),
            _linha("yegca", "YEGCA", "placas", 3 * t),
        ]
        if t > 0
        else []
    )
    f = {x["chave"]: x["valor"] for x in fcoj}
    g = {x["chave"]: x["valor"] for x in nfc}

    def soma(chave: str) -> int:
        return (f.get(chave) or 0) + (g.get(chave) or 0)

    total = [
        _linha("osa", "OSA", "ml", soma("osa")),
        _linha("pda", "PDA", "ml", soma("pda")),
        _linha("pca", "PCA", "ml", soma("pca")),
        _linha("wort", "WORT", "ml", soma("wort")),
        _linha("wort_sp", "WORT SP", "placas", soma("wort_sp")),
        _linha("yegca", "YEGCA", "placas", soma("yegca")),
        _linha("agua", "Água de diluição", "frascos", soma("agua"), f"{soma('agua') * 90} ml"),
        _linha("upeb", "UPEB", "frascos", soma("upeb")),
        _linha("chr_es", "Chr. ES", "placas", soma("chr_es")),
        _caldo_bat(soma("caldo_bat")),
        _meio_bat(soma("meio_bat")),
    ]
    return {
        "tem_revisao": True,
        "n_fcoj": n,
        "b_tab": b,
        "t_nfc": t,
        "marcas": {
            "FCOJ": n > 0,
            "NFC": t > 0,
            "Coliforme": bool(por_analise["Coliforme"]),
            "Howard": bool(por_analise["Howard"]),
            "TAB": bool(por_analise["TAB"]),
        },
        "fcoj": fcoj,
        "nfc": nfc,
        "total": total,
        "tanques_por_analise": por_analise,
    }
