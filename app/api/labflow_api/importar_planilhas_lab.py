"""Importar resultados direto das planilhas que o laboratório já usa (migration 118), sem passar pelo nosso modelo.

Três formatos, reconhecidos sozinhos (o app olha o nome das abas e os títulos das colunas):
  * TAB: "Análise de TAB - RECEBIMENTO": uma aba por load ("Load 12345"), título "Análise de TAB", linha "Item: ... FAB: ...",
    cabeçalho "Data da análise | Composta (lotes) | Resultado" com subcolunas "TAB | Guaiacol", depois uma linha por composta.
    Abas que não seguem isso (resumos, safra, "LIMÃO"...) são puladas e listadas no aviso.
  * Coliformes: aba "Base Análise" (Mês | Data | Fábrica | Load | Lote(s) | Item | Coliformes | E. coli | Situação | Origem).
    As abas dos meses são a mesma informação vista de outro jeito: ignoradas.
  * NFC recebimento: aba "Geral" (DATA DA COLETA | LOAD | FÁBRICA | TIPO DE SUCO | LOTE | C.T. 48h | B.L 120h | ...). As abas por
    fábrica são subconjuntos: ignoradas. Os LOG CT / LOG BL são contas da planilha: o app não os lê.

Mesma segurança do modelo (importar_resultados.conferir_arquivo: só .xlsx de verdade, sem macro, sem vínculo externo, com limite de
tamanho). Aqui o app lê o VALOR guardado de cada célula (data_only): nunca executa nem recalcula fórmula.
"""

import io
import re
from dataclasses import dataclass, field
from datetime import date, datetime, timedelta
from decimal import Decimal, InvalidOperation
from difflib import SequenceMatcher
from typing import Any

from openpyxl import load_workbook

from labflow_api.importar_resultados import (
    LIMITE_LINHAS,
    ArquivoRecusado,
    Linha,
    Lido,
    _data,
    _texto,
    conferir_arquivo,
    normalizar,
)

LIMITE_ABAS = 3000  # a de TAB do laboratório tem ~1.100
LIMITE_LINHAS_LIDAS = 200_000  # o que se lê da planilha (antes do filtro de data); acima disso o arquivo é recusado
MAX_COLUNAS = 40  # só lê até a coluna 40: um xlsx forjado com dimensão A1:XFD1048576 faria cada linha ter 16 mil células
DIAS_PADRAO = 365  # "importar a partir de": o último ano

NFC = "NFC recebimento"
FORMATO_MODELO = "Modelo do app"
FORMATO_LAB = {"TAB": "Planilha de Análise de TAB do laboratório", "Coliformes": "Planilha de Coliformes do laboratório", NFC: "Planilha de Controle de Log NFC do laboratório"}


@dataclass
class LinhaNfc:
    numero: int
    data_coleta: date
    load: str
    fabrica: str | None
    lote: int
    amostra: str  # Fresh | Pasteurizado
    ct_sinal: str | None
    ct: Decimal | None
    bl_sinal: str | None
    bl: Decimal | None
    aba: str = ""
    chave: str = ""
    fabrica_veio: str | None = None  # o texto da fábrica que NÃO está no cadastro (espera a confirmação)

    @property
    def resultado(self) -> str:  # para a prévia
        partes = []
        if self.ct is not None:
            partes.append(f"C.T 48h {_txt(self.ct_sinal, self.ct)}")
        if self.bl is not None:
            partes.append(f"B.L 120h {_txt(self.bl_sinal, self.bl)}")
        return " · ".join(partes)

    @property
    def alvo(self) -> str:
        return f"Lote {self.lote} {self.amostra}"

    @property
    def navio_fase(self) -> None:
        return None

    @property
    def origem(self) -> str:
        return "Recebimento"

    @property
    def referencia(self) -> str:
        return self.load


def _txt(sinal: str | None, valor: Decimal) -> str:
    v = format(valor.normalize(), "f")
    return v if sinal in (None, "=") else f"{sinal}{v}"


@dataclass
class LidoLab(Lido):
    formato: str = FORMATO_MODELO
    abas_lidas: int = 0
    abas_puladas: list[str] = field(default_factory=list)
    fora_do_periodo: int = 0
    a_partir_de: date | None = None
    lidas_total: int = 0  # linhas percorridas na planilha (limite de leitura), com ou sem conteúdo útil
    erros_aba: dict[int, str] = field(default_factory=dict)  # índice do erro -> nome da aba (só TAB)
    ajustadas: dict[str, tuple[str, int]] = field(default_factory=dict)  # fábrica como veio -> (a do cadastro, linhas): ajuste certo, automático


# ---------------------------------------------------------------- reconhecer o formato
def _nomes_das_abas(conteudo: bytes) -> list[str]:
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha. Confira se é um .xlsx do Excel.") from None
    try:
        return list(livro.sheetnames)
    finally:
        livro.close()


def reconhecer(nomes: list[str], teste: str) -> str:
    """"modelo" (o nosso), "lab" (a do laboratório) ou levanta ArquivoRecusado dizendo o que faltou."""
    n = {normalizar(x) for x in nomes}
    if f"RESULTADOS {normalizar(teste)}" in n:
        return "modelo"
    if teste == "TAB" and any(normalizar(x).startswith("LOAD") for x in nomes):
        return "lab"
    if teste == "Coliformes" and "BASE ANALISE" in n:
        return "lab"
    if teste == NFC and "GERAL" in n:
        return "lab"
    # a planilha é de outro teste? dá a dica
    outro_modelo = next((o for o in ("TAB", "Coliformes") if o != teste and f"RESULTADOS {normalizar(o)}" in n), None)
    if outro_modelo:
        raise ArquivoRecusado(f'Não achei a aba "Resultados {teste}". Esta parece ser a planilha do {outro_modelo}: importe pela tela do {outro_modelo}.')
    if teste != "TAB" and any(normalizar(x).startswith("LOAD") for x in nomes):
        dica = " Esta parece ser a planilha de Análise de TAB: importe pela tela do TAB."
    elif teste != "Coliformes" and "BASE ANALISE" in n:
        dica = " Esta parece ser a planilha de Coliformes: importe pela tela de Coliformes."
    elif teste != NFC and "GERAL" in n:
        dica = " Esta parece ser a planilha de Controle de Log NFC: importe pela tela de Recebimento NFC."
    else:
        dica = ""
    if teste == NFC:
        raise ArquivoRecusado('Não achei a aba "Geral" da planilha de Controle de Log NFC.' + dica)
    if teste == "TAB":
        raise ArquivoRecusado('Não reconheci a planilha. Use a planilha de Análise de TAB do laboratório (uma aba por load) ou o modelo do app.' + dica)
    raise ArquivoRecusado('Não reconheci a planilha. Use a planilha de Coliformes do laboratório (aba "Base Análise") ou o modelo do app.' + dica)


# ---------------------------------------------------------------- utilidades de leitura
def _livro(conteudo: bytes):
    try:
        return load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha. Confira se é um .xlsx do Excel.") from None


def _chave_texto(valor: Any) -> str:
    """Só letras e números, sem acento e em maiúsculas: serve para achar o título de uma coluna ("C.T. 48h" -> "CT48H")."""
    return re.sub(r"[^A-Z0-9]", "", normalizar(valor))


def _inteiro_texto(valor: Any) -> str:
    t = _texto(valor)
    return t[:-2] if re.fullmatch(r"\d+\.0", t) else t


def fabrica_como_veio(valor: Any, cadastro: dict[str, str]) -> str | None:
    """A fábrica como veio (sigla ou nome), em maiúsculas e sem espaço dobrado. Se bate com o cadastro, usa o nome do cadastro."""
    t = re.sub(r"\s+", " ", str(valor or "")).strip().upper()
    if not t or t in ("-", "--", "N/A", "NA"):
        return None
    achada = cadastro.get(normalizar(t))
    if achada:
        return achada
    if len(t) > 40:
        raise ValueError("Fábrica com texto grande demais (até 40 caracteres).")
    return t


# Erros de digitação que o Excel/ a planilha repetem sempre: valem sozinhos, sem perguntar (só se a fábrica certa existir no cadastro).
ALIAS_FABRICA = {"COM": "CON"}


def sugerir_fabrica(veio: str, cadastro: dict[str, str], apelidos: dict[str, str] | None = None) -> str | None:
    """A fábrica do cadastro para o texto que veio: primeiro o apelido aprendido no banco (140), depois o alias fixo, depois a sigla no início do nome, depois a mais
    parecida (nomes de 4+ letras). None se não houver uma de forma clara (a pessoa escolhe)."""
    n = normalizar(veio)
    if not n or not cadastro:
        return None
    apelido = (apelidos or {}).get(n)
    if apelido in cadastro.values():
        return apelido
    alias = ALIAS_FABRICA.get(n)
    if alias in cadastro:
        return cadastro[alias]
    # o nome da planilha começa pela sigla de UMA fábrica do cadastro (sigla de 3+ letras): sugere essa (só pelos nomes do banco)
    comeca = [c for c in cadastro if len(c) >= 3 and n.startswith(c)]
    if len(comeca) == 1:
        return cadastro[comeca[0]]
    # parecido de verdade: só com nomes de 4+ letras (siglas de 3 letras casavam por engano, ex.: um nome qualquer com "CO" virava CON)
    notas = sorted(((SequenceMatcher(None, n, c).ratio(), c) for c in cadastro if len(c) >= 4), reverse=True)
    if notas:
        melhor, segunda = notas[0], (notas[1][0] if len(notas) > 1 else 0.0)
        if melhor[0] >= 0.6 and melhor[0] - segunda >= 0.1:
            return cadastro[melhor[1]]
    return None


def resolver_fabricas(
    lido: "LidoLab", cadastro: dict[str, str], ajustes: dict[str, str | None] | None = None, apelidos: dict[str, str] | None = None
) -> None:
    """Só valem as fábricas do cadastro (nenhuma é criada). O que veio fora do cadastro:
      * escolha da pessoa nesta importação (`ajustes`) vale mais que tudo;
      * apelido aprendido no banco (`apelidos`, normalizado -> fábrica do cadastro): vira a fábrica sozinho e fica em `lido.ajustadas`;
      * alias certo (ex.: "Com" estragado pelo Excel = CON): vira a do cadastro sozinho e fica contado em `lido.ajustadas`;
      * escolha da pessoa (`ajustes`, texto como veio -> fábrica do cadastro ou None = sem fábrica), já feita na prévia;
      * sem escolha: a linha fica sem fábrica e o texto em `fabrica_veio` (a prévia lista para a pessoa decidir)."""
    escolhas = {normalizar(k): v for k, v in (ajustes or {}).items()}
    for linha in lido.validas:
        veio = linha.fabrica
        if veio is None or normalizar(veio) in cadastro and cadastro[normalizar(veio)] == veio:
            continue
        n = normalizar(veio)
        alvo = ALIAS_FABRICA.get(n)
        aprendido = (apelidos or {}).get(n)
        if n in escolhas:
            linha.fabrica = escolhas[n]
            linha.fabrica_veio = None
        elif aprendido in cadastro.values():
            linha.fabrica = aprendido
            antes = lido.ajustadas.get(veio, (aprendido, 0))[1]
            lido.ajustadas[veio] = (aprendido, antes + 1)
        elif alvo is not None and alvo in cadastro:
            linha.fabrica = cadastro[alvo]
            antes = lido.ajustadas.get(veio, (linha.fabrica, 0))[1]
            lido.ajustadas[veio] = (linha.fabrica, antes + 1)
        else:
            linha.fabrica, linha.fabrica_veio = None, veio


def _conferir_texto(t: str, nome: str, limite: int) -> None:
    if t.startswith("="):
        raise ValueError(f'A coluna "{nome}" começa com "=": o app não aceita fórmulas.')
    if len(t) > limite:
        raise ValueError(f'A coluna "{nome}" passa de {limite} caracteres.')
    if any(ord(c) < 32 for c in t):
        raise ValueError(f'A coluna "{nome}" tem caractere de controle.')


def _data_da_coleta(valor: Any, hoje: date) -> date:
    try:
        d = _data(valor)
    except ValueError:
        raise ValueError("Data inválida (use dd/mm/aaaa).") from None
    if d is None:
        raise ValueError("Falta a data.")
    if d < date(2000, 1, 1):
        raise ValueError("Data antes de 2000: confira o ano.")
    if d > hoje:
        raise ValueError("Data no futuro: confira o dia.")
    return d


def _alvo_composta(lotes: Any) -> str:
    """"Composta, lotes 1-3,5": o texto dos lotes como veio (sem a palavra "Lotes" na frente, que o rótulo já diz)."""
    t = _texto(lotes)
    t = re.sub(r"^lotes?\b\s*:?\s*", "", t, flags=re.IGNORECASE).strip()
    if not t:
        return "Composta"
    _conferir_texto(t, "Composta (lotes)", 60)
    return f"Composta, lotes {t}"


def _juntar(lido: LidoLab, linha: Linha | LinhaNfc, vistos: dict, mesma_coisa) -> None:
    """Põe a linha nas válidas, ou nos erros se a mesma coleta já apareceu com outro resultado (o resto a prévia separa)."""
    antes = vistos.get(linha.chave)
    if antes is not None and not mesma_coisa(antes, linha):
        lido.erros.append((linha.numero, f"Mesma coleta da linha {antes.numero}, mas com resultado diferente. Confira qual vale."))
        if linha.aba:
            lido.erros_aba[len(lido.erros) - 1] = linha.aba
        return
    if antes is None:
        vistos[linha.chave] = linha
    lido.validas.append(linha)


def _erro(lido: LidoLab, n: int, motivo: str, aba: str = "") -> None:
    lido.erros.append((n, motivo))
    if aba:
        lido.erros_aba[len(lido.erros) - 1] = aba


# ---------------------------------------------------------------- TAB: uma aba por load
def _ler_aba_tab(folha, aba: str, lido: LidoLab, vistos: dict, cadastro: dict[str, str], hoje: date, a_partir_de: date) -> bool:
    """Lê uma aba "Load NNNNN". Devolve False se ela não segue o formato (vai para a lista de abas puladas)."""
    m = re.match(r"\s*load\s*(\d+)", aba, flags=re.IGNORECASE)
    if not m:
        return False
    load = m.group(1)
    suf = re.search(r"-\s*([A-Za-zÀ-ÿ]{2,20})\s*$", aba)
    topo: list[tuple[int, list[Any]]] = []
    cab = None
    corpo = folha.iter_rows(max_col=MAX_COLUNAS, values_only=True)
    for n, linha in enumerate(corpo, start=1):
        valores = list(linha)
        if any(normalizar(v) == "DATA DA ANALISE" for v in valores if v is not None):
            cab = (n, valores)
            break
        topo.append((n, valores))
        if n >= 14:
            break
    if cab is None:
        return False
    c_data = next(i for i, v in enumerate(cab[1]) if v is not None and normalizar(v) == "DATA DA ANALISE")
    c_comp, c_tab, c_gua = c_data + 1, c_data + 2, c_data + 3
    sub = next(corpo, None)  # a linha "TAB | Guaiacol"
    n_atual = cab[0] + 1
    if sub is not None:
        for i, v in enumerate(sub):
            if v is not None and _chave_texto(v) == "TAB":
                c_tab, c_gua = i, i + 1
    fab_txt = item = None
    for _, valores in topo:
        for i, v in enumerate(valores):
            rot = normalizar(v) if v is not None else ""
            seguinte = valores[i + 1] if i + 1 < len(valores) else None
            if rot.startswith("FAB") and fab_txt is None:
                fab_txt = seguinte
            elif rot.startswith("ITEM") and item is None:
                item = seguinte
    if not _texto(fab_txt) and suf:
        fab_txt = suf.group(1)
    try:
        fabrica = fabrica_como_veio(fab_txt, cadastro)
    except ValueError:
        fabrica = None
    item_t = _texto(item)
    item_t = "" if item_t in ("-", "") or len(item_t) > 20 else item_t

    for linha in corpo:
        n_atual += 1
        lido.lidas_total += 1
        if lido.lidas_total > LIMITE_LINHAS_LIDAS:
            raise ArquivoRecusado("A planilha tem linhas demais. Divida em partes menores.")
        v = list(linha) + [None] * 6
        data_c, comp, res, gua = v[c_data], v[c_comp], v[c_tab], v[c_gua]
        if all(x is None or (isinstance(x, str) and not x.strip()) for x in (data_c, comp, res)):
            continue
        try:
            dia = _data_da_coleta(data_c, hoje)
        except ValueError as e:
            if data_c is None and comp is None:
                continue  # linha só com resultado solto (anotação): não é uma composta
            lido.lidas += 1
            _erro(lido, n_atual, f"Data da análise: {e}", aba)
            continue
        if dia < a_partir_de:
            lido.fora_do_periodo += 1
            continue
        lido.lidas += 1
        try:
            if not _texto(comp):
                raise ValueError("Falta o texto da composta (lotes).")
            alvo = _alvo_composta(comp)
            sinal = _texto(res)
            if not sinal:
                raise ValueError("Sem resultado de TAB (ainda em branco).")
            if sinal not in ("+", "-"):
                raise ValueError('Resultado de TAB não reconhecido (esperado "+" ou "-").')
            g = _texto(gua)
            partes = [f"Item {item_t}"] if item_t else []
            if g:
                partes.append(f"Guaiacol {g}")
            obs = "; ".join(partes) or None
            if obs:
                _conferir_texto(obs, "Observação", 300)
            if len(load) > 60:
                raise ValueError("Número do load grande demais.")
            novo = Linha(
                numero=n_atual, data_coleta=dia, data_resultado=None, origem="Recebimento", referencia=load, navio_fase=None, fabrica=fabrica,
                lote=None, alvo=alvo, resultado="Positivo" if sinal == "+" else "Negativo", valor=None, feito_por=None, observacao=obs,
            )
        except ValueError as e:
            _erro(lido, n_atual, str(e), aba)
            continue
        novo.aba = aba
        novo.chave = "|".join(["TAB", "RECEBIMENTO", normalizar(load), "", normalizar(alvo), dia.isoformat()])
        _juntar(lido, novo, vistos, lambda a, b: a.resultado == b.resultado)
    return True


# ---------------------------------------------------------------- tabela única (Coliformes "Base Análise" e NFC "Geral")
def _achar_cabecalho(folha, procurados: dict[str, tuple[str, ...]], max_linhas: int = 20):
    """Acha a linha de títulos e a posição de cada coluna. Devolve (posições, linhas_seguintes) ou None."""
    linhas = folha.iter_rows(max_col=MAX_COLUNAS, values_only=True)
    for n, linha in enumerate(linhas, start=1):
        achados = {}
        for i, v in enumerate(linha):
            if v is None:
                continue
            k = _chave_texto(v)
            for nome, opcoes in procurados.items():
                if k in opcoes and nome not in achados:
                    achados[nome] = i
        if all(nome in achados for nome in procurados if not nome.startswith("?")):
            return achados, n, linhas
        if n >= max_linhas:
            break
    return None


def _resultado_coliformes(v: Any) -> str | None:
    t = normalizar(_texto(v)).rstrip(".")
    if t in ("NEG", "NEGATIVO", "-", "AUSENTE"):
        return "Negativo"
    if t in ("POS", "POSITIVO", "+", "PRESENTE"):
        return "Positivo"
    return None


def ler_coliformes_lab(conteudo: bytes, cadastro: dict[str, str], hoje: date, a_partir_de: date) -> LidoLab:
    lido = LidoLab(formato=FORMATO_LAB["Coliformes"], a_partir_de=a_partir_de)
    livro = _livro(conteudo)
    try:
        nome = next(n for n in livro.sheetnames if normalizar(n) == "BASE ANALISE")
        achou = _achar_cabecalho(livro[nome], {
            "data": ("DATA",), "fabrica": ("FABRICA",), "load": ("LOAD",), "lotes": ("LOTES", "LOTE"), "coliformes": ("COLIFORMES",),
            "?item": ("ITEM",), "?ecoli": ("ECOLI",),
        })
        if achou is None:
            raise ArquivoRecusado('A aba "Base Análise" não tem os títulos esperados (Data, Fábrica, Load, Lote(s), Coliformes).')
        col, n_cab, linhas = achou
        lido.abas_lidas = 1
        vistos: dict = {}
        for n, linha in enumerate(linhas, start=n_cab + 1):
            v = list(linha) + [None] * 20
            lido.lidas_total += 1
            if lido.lidas_total > LIMITE_LINHAS_LIDAS:
                raise ArquivoRecusado("A planilha tem linhas demais. Divida em partes menores.")
            if all(x is None or (isinstance(x, str) and not x.strip()) for x in (v[col["data"]], v[col["load"]], v[col["coliformes"]])):
                continue
            try:
                dia = _data_da_coleta(v[col["data"]], hoje)
            except ValueError as e:
                lido.lidas += 1
                _erro(lido, n, f"Data: {e}")
                continue
            if dia < a_partir_de:
                lido.fora_do_periodo += 1
                continue
            lido.lidas += 1
            try:
                load = _inteiro_texto(v[col["load"]])
                if not load:
                    raise ValueError("Falta o load.")
                _conferir_texto(load, "Load", 60)
                res = _resultado_coliformes(v[col["coliformes"]])
                if res is None:
                    raise ValueError('Resultado de Coliformes não reconhecido (esperado "neg" ou "Pos.").' if _texto(v[col["coliformes"]]) else "Sem resultado de Coliformes.")
                alvo = _alvo_composta(v[col["lotes"]])
                fabrica = fabrica_como_veio(v[col["fabrica"]], cadastro)
                partes = []
                if "?item" in col and _texto(v[col["?item"]]):
                    partes.append(f"Item {_inteiro_texto(v[col['?item']])}")
                if "?ecoli" in col and _texto(v[col["?ecoli"]]):
                    partes.append(f"E. coli {_texto(v[col['?ecoli']])}")
                obs = "; ".join(partes) or None
                if obs:
                    _conferir_texto(obs, "Observação", 300)
                novo = Linha(numero=n, data_coleta=dia, data_resultado=None, origem="Recebimento", referencia=load, navio_fase=None, fabrica=fabrica,
                             lote=None, alvo=alvo, resultado=res, valor=None, feito_por=None, observacao=obs)
            except ValueError as e:
                _erro(lido, n, str(e))
                continue
            novo.chave = "|".join(["Coliformes", "RECEBIMENTO", normalizar(load), "", normalizar(alvo), dia.isoformat()])
            _juntar(lido, novo, vistos, lambda a, b: a.resultado == b.resultado)
        return lido
    finally:
        livro.close()


def _contagem(v: Any, nome: str) -> tuple[str | None, Decimal | None]:
    """Número da contagem, com sinal se vier "<10" ou ">300". Em branco: (None, None)."""
    if v is None or (isinstance(v, str) and not v.strip()):
        return None, None
    if isinstance(v, bool):
        raise ValueError(f"{nome}: valor inválido.")
    sinal = "="
    if isinstance(v, (int, float, Decimal)):
        bruto = str(v)
    else:
        t = _texto(v).replace(" ", "")
        if t[:1] in "<>":
            sinal, t = t[0], t[1:]
        bruto = t.replace(",", ".")
    try:
        valor = Decimal(bruto)
    except InvalidOperation:
        raise ValueError(f"{nome}: valor inválido (esperado um número).") from None
    if not valor.is_finite() or valor < 0 or valor > Decimal("1e12"):
        raise ValueError(f"{nome}: valor fora do limite.")
    return sinal, valor


def ler_nfc_lab(conteudo: bytes, cadastro: dict[str, str], hoje: date, a_partir_de: date) -> LidoLab:
    lido = LidoLab(formato=FORMATO_LAB[NFC], a_partir_de=a_partir_de)
    livro = _livro(conteudo)
    try:
        nome = next(n for n in livro.sheetnames if normalizar(n) == "GERAL")
        achou = _achar_cabecalho(livro[nome], {
            "data": ("DATADACOLETA",), "load": ("LOAD",), "fabrica": ("FABRICA",), "tipo": ("TIPODESUCO",), "lote": ("LOTE",),
            "ct": ("CT48H",), "bl": ("BL120H",),
        })
        if achou is None:
            raise ArquivoRecusado('A aba "Geral" não tem os títulos esperados (Data da coleta, Load, Fábrica, Tipo de suco, Lote, C.T. 48h, B.L 120h).')
        col, n_cab, linhas = achou
        lido.abas_lidas = 1
        vistos: dict = {}
        for n, linha in enumerate(linhas, start=n_cab + 1):
            v = list(linha) + [None] * 20
            lido.lidas_total += 1
            if lido.lidas_total > LIMITE_LINHAS_LIDAS:
                raise ArquivoRecusado("A planilha tem linhas demais. Divida em partes menores.")
            if all(x is None or (isinstance(x, str) and not x.strip()) for x in (v[col["data"]], v[col["load"]], v[col["ct"]], v[col["bl"]])):
                continue
            try:
                dia = _data_da_coleta(v[col["data"]], hoje)
            except ValueError as e:
                lido.lidas += 1
                _erro(lido, n, f"Data da coleta: {e}")
                continue
            if dia < a_partir_de:
                lido.fora_do_periodo += 1
                continue
            lido.lidas += 1
            try:
                load = _inteiro_texto(v[col["load"]])
                if not load:
                    raise ValueError("Falta o load.")
                _conferir_texto(load, "Load", 60)
                tipo = normalizar(_texto(v[col["tipo"]]))
                amostra = {"FRESH": "Fresh", "PAST": "Pasteurizado", "PASTEURIZADO": "Pasteurizado", "PASTEURIZADA": "Pasteurizado"}.get(tipo)
                if amostra is None:
                    raise ValueError('Tipo de suco não reconhecido (esperado "Fresh" ou "Pasteurizado").')
                t_lote = _inteiro_texto(v[col["lote"]])
                if not re.fullmatch(r"\d{1,4}", t_lote) or int(t_lote) < 1:
                    raise ValueError("Lote inválido (esperado um número de 1 a 9999).")
                ct_s, ct = _contagem(v[col["ct"]], "C.T. 48h")
                bl_s, bl = _contagem(v[col["bl"]], "B.L 120h")
                if ct is None and bl is None:
                    raise ValueError("Sem contagem (C.T. 48h e B.L 120h em branco).")
                fabrica = fabrica_como_veio(v[col["fabrica"]], cadastro)
                novo = LinhaNfc(numero=n, data_coleta=dia, load=load, fabrica=fabrica, lote=int(t_lote), amostra=amostra, ct_sinal=ct_s, ct=ct,
                                bl_sinal=bl_s, bl=bl)
            except ValueError as e:
                _erro(lido, n, str(e))
                continue
            novo.chave = "|".join([NFC, normalizar(load), str(novo.lote), normalizar(amostra), dia.isoformat()])
            _juntar(lido, novo, vistos, lambda a, b: (a.ct, a.ct_sinal, a.bl, a.bl_sinal) == (b.ct, b.ct_sinal, b.bl, b.bl_sinal))
        return lido
    finally:
        livro.close()


def ler_tab_lab(conteudo: bytes, cadastro: dict[str, str], hoje: date, a_partir_de: date) -> LidoLab:
    lido = LidoLab(formato=FORMATO_LAB["TAB"], a_partir_de=a_partir_de)
    livro = _livro(conteudo)
    try:
        nomes = list(livro.sheetnames)
        if len(nomes) > LIMITE_ABAS:
            raise ArquivoRecusado(f"A planilha tem abas demais (mais de {LIMITE_ABAS}).")
        vistos: dict = {}
        for nome in nomes:
            if not _ler_aba_tab(livro[nome], nome, lido, vistos, cadastro, hoje, a_partir_de):
                lido.abas_puladas.append(nome)
            else:
                lido.abas_lidas += 1
        return lido
    finally:
        livro.close()


# ---------------------------------------------------------------- a porta de entrada
def ler_qualquer(conteudo: bytes, teste: str, fabricas: set[str], hoje: date, a_partir_de: date | None, ajustes: dict[str, str | None] | None = None,
                 apelidos: dict[str, str] | None = None) -> LidoLab:
    """Reconhece o formato (modelo do app ou planilha do laboratório), lê e valida. Nunca grava.

    `a_partir_de` só vale para a planilha do laboratório (padrão: um ano atrás); o modelo do app entra inteiro, como sempre.
    """
    from labflow_api import importar_resultados as base

    conferir_arquivo(conteudo)
    formato = reconhecer(_nomes_das_abas(conteudo), teste)
    if formato == "modelo":
        antigo = base.ler(conteudo, teste, fabricas, hoje)
        return LidoLab(validas=antigo.validas, erros=antigo.erros, lidas=antigo.lidas, formato=FORMATO_MODELO, abas_lidas=1)
    cadastro = {normalizar(f): f for f in fabricas}
    inicio = a_partir_de or (hoje - timedelta(days=DIAS_PADRAO))
    leitor = {"TAB": ler_tab_lab, "Coliformes": ler_coliformes_lab, NFC: ler_nfc_lab}[teste]
    lido = leitor(conteudo, cadastro, hoje, inicio)
    resolver_fabricas(lido, cadastro, ajustes, apelidos)
    if len(lido.validas) + len(lido.erros) > LIMITE_LINHAS:
        raise ArquivoRecusado(f"Há mais de {LIMITE_LINHAS:,} linhas desde {inicio:%d/%m/%Y}. Escolha uma data mais recente e importe em partes.".replace(",", "."))
    return lido
