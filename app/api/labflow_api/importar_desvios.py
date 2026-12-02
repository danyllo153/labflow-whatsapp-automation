"""Importar o histórico de desvios da planilha do laboratório (migration 126, pedido P22).

A planilha tem duas abas que o app reconhece pelo nome e pelos títulos das colunas:
  * "Desvio geral": Data | Navio | Viagem | Recebimento (Load/batch) | TQ terra | Produto | Origem | TQ navio embarcado |
    TQ terra armazenado | Destino | Informado | Ocorrência | (Descarte: é conta da planilha, o app não lê).
  * "Visão geral": Ocorrência | Data | Produto | Navio/TK farm recebimento | Tanque terra | Tanque navio | Load | Item | Origem |
    Ação corretiva | Situação.
O "*" e o "-" da planilha querem dizer "não se aplica": viram vazio.

Mesma segurança do importar resultados (importar_resultados.conferir_arquivo: só .xlsx de verdade, sem macro, sem vínculo externo,
com limite de tamanho). O app lê o VALOR guardado de cada célula (data_only): nunca executa nem recalcula fórmula. Texto que começa
com "=" é recusado (não vira fórmula numa exportação para Excel).

A coluna "Origem" é a fábrica: só vale nome do cadastro. O que não bate com o cadastro (sigla, grafia diferente) vai para a prévia com
a fábrica mais parecida sugerida; a pessoa confirma ou escolhe "sem fábrica" (mesma regra do NFC recebimento). Sem escolha, a linha
entra sem fábrica. Este módulo nunca grava no banco.
"""

import hashlib
import io
import re
from dataclasses import dataclass, field
from datetime import date
from difflib import SequenceMatcher
from typing import Any

from openpyxl import load_workbook

from labflow_api.importar_resultados import (
    LIMITE_LINHAS,
    ArquivoRecusado,
    _data,
    _texto,
    conferir_arquivo,
    normalizar,
)

MAX_COLUNAS = 40  # só lê até a coluna 40 (xlsx forjado com dimensão enorme não estoura a memória)
LIMITE_LINHAS_LIDAS = 200_000
ABA_GERAL = "Desvio geral"
ABA_VISAO = "Visão geral"
VAZIOS = {"", "*", "-", "--", "N/A", "NA", "—"}  # "não se aplica" na planilha
MAX_FABRICA = 40
MAX_OCORRENCIA = 500
MAX_ACAO = 1000


@dataclass
class LinhaDesvio:
    numero: int
    aba: str
    fonte: str
    data_ocorrencia: date
    ocorrencia: str
    navio: str | None = None
    viagem: str | None = None
    load: str | None = None
    tanque_terra: str | None = None
    produto: str | None = None
    origem_veio: str | None = None  # a "Origem" como veio (maiúsculas): vira fabrica se bater com o cadastro
    fabrica: str | None = None
    fabrica_veio: str | None = None  # só quando a fábrica NÃO bate com o cadastro e ninguém escolheu ainda
    tanque_navio: str | None = None
    tanque_armazenado: str | None = None
    destino: str | None = None
    item: str | None = None
    informado: bool | None = None
    acao_corretiva: str | None = None
    situacao: str | None = None
    chave: str = ""


@dataclass
class LidoDesvios:
    validas: list[LinhaDesvio] = field(default_factory=list)
    erros: list[tuple[str, int, str]] = field(default_factory=list)  # (aba, linha, motivo)
    lidas: int = 0  # linhas com conteúdo
    abas_lidas: list[str] = field(default_factory=list)
    abas_ignoradas: list[str] = field(default_factory=list)
    lidas_total: int = 0


# ---------------------------------------------------------------- utilidades
def _chave_texto(valor: Any) -> str:
    """Só letras e números, sem acento, em maiúsculas: serve para achar o título de uma coluna."""
    return re.sub(r"[^A-Z0-9]", "", normalizar(valor))


def _vazio(valor: Any) -> bool:
    return valor is None or (isinstance(valor, str) and not valor.strip())


def _campo(valor: Any, nome: str, limite: int) -> str | None:
    """Texto da célula (None se vazio ou "*"/"-"). Recusa fórmula, caractere de controle e texto grande demais."""
    if isinstance(valor, bool):
        raise ValueError(f'A coluna "{nome}" tem um valor inesperado.')
    if isinstance(valor, float) and valor.is_integer():
        t = str(int(valor))
    elif isinstance(valor, (int, float)):
        t = str(valor)
    else:
        t = re.sub(r"[ \t]+", " ", str(valor or "").replace("\r", "\n")).strip()
    if t.upper() in VAZIOS:
        return None
    if t.startswith("="):
        raise ValueError(f'A coluna "{nome}" começa com "=": o app não aceita fórmulas.')
    if any(ord(c) < 32 and c != "\n" for c in t):
        raise ValueError(f'A coluna "{nome}" tem caractere de controle.')
    t = re.sub(r"\s*\n\s*", " ", t)
    if len(t) > limite:
        raise ValueError(f'A coluna "{nome}" passa de {limite} caracteres.')
    return t


def _data_do_desvio(valor: Any, hoje: date) -> date:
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


def _sim_nao(valor: Any) -> bool | None:
    t = normalizar(_texto(valor))
    if t in VAZIOS or t == "":
        return None
    if t in ("SIM", "S"):
        return True
    if t in ("NAO", "N"):
        return False
    raise ValueError('"Informado" não reconhecido (esperado "Sim" ou "Não").')


def _achar_cabecalho(linhas, procurados: dict[str, tuple[str, ...]], max_linhas: int = 25):
    """Acha a linha de títulos. Devolve (posições, número da linha, linhas seguintes) ou None.

    Os nomes que começam com "?" são opcionais."""
    for n, linha in enumerate(linhas, start=1):
        achados: dict[str, int] = {}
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


def _chave_da_linha(l: LinhaDesvio) -> str:
    base = "|".join(
        [l.fonte, l.data_ocorrencia.isoformat()]
        + [normalizar(x) for x in (l.navio, l.viagem, l.load, l.tanque_terra, l.produto, l.origem_veio, l.tanque_navio,
                                    l.tanque_armazenado, l.destino, l.item, l.ocorrencia, l.acao_corretiva, l.situacao)]
    )
    return hashlib.sha256(base.encode("utf-8")).hexdigest()


# ---------------------------------------------------------------- fábrica
def sugerir_fabrica(veio: str, cadastro: dict[str, str]) -> str | None:
    """A fábrica do cadastro mais parecida com o texto que veio, ou None se não houver uma parecida de forma clara.

    `cadastro`: normalizado -> nome. Vale quando o texto é parte do nome (ou o contrário) de uma só fábrica, ou quando a semelhança
    é alta e bem à frente da segunda colocada. A pessoa sempre confirma na prévia."""
    n = normalizar(veio)
    if not n or not cadastro:
        return None
    parecidas = [c for c in cadastro if len(n) >= 2 and (n in c or (len(c) >= 2 and c in n))]
    if len(parecidas) == 1:
        return cadastro[parecidas[0]]
    notas = sorted(((SequenceMatcher(None, n, c).ratio(), c) for c in cadastro), reverse=True)
    if notas and notas[0][0] >= 0.7 and (len(notas) == 1 or notas[0][0] - notas[1][0] >= 0.1):
        return cadastro[notas[0][1]]
    return None


def resolver_fabricas(lido: LidoDesvios, cadastro: dict[str, str], ajustes: dict[str, str | None] | None = None) -> None:
    """Põe a fábrica do cadastro em cada linha. `ajustes`: texto normalizado como veio -> nome do cadastro ou None (sem fábrica)."""
    escolhas = ajustes or {}
    for l in lido.validas:
        veio = l.origem_veio
        if not veio:
            continue
        n = normalizar(veio)
        if n in cadastro:
            l.fabrica, l.fabrica_veio = cadastro[n], None
        elif n in escolhas:
            destino = escolhas[n]
            l.fabrica = destino if destino in cadastro.values() else None
            l.fabrica_veio = None
        else:
            l.fabrica, l.fabrica_veio = None, veio


# ---------------------------------------------------------------- leitura das abas
def _ler_desvio_geral(folha, lido: LidoDesvios, hoje: date) -> bool:
    achou = _achar_cabecalho(folha.iter_rows(max_col=MAX_COLUNAS, values_only=True), {
        "data": ("DATA",), "ocorrencia": ("OCORRENCIA",), "?navio": ("NAVIO",), "?viagem": ("VIAGEM",),
        "?load": ("RECEBIMENTOLOADBATCH", "RECEBIMENTO", "LOADBATCH", "LOAD"), "?tq_terra": ("TQTERRA",),
        "?produto": ("PRODUTO",), "?origem": ("ORIGEM",), "?tq_navio": ("TQNAVIOEMBARCADO", "TQNAVIO"),
        "?tq_armazenado": ("TQTERRAARMAZENADO",), "?destino": ("DESTINO",), "?informado": ("INFORMADO",),
    })
    if achou is None:
        return False
    col, n_cab, linhas = achou
    lido.abas_lidas.append(ABA_GERAL)
    _ler_linhas(lido, ABA_GERAL, col, n_cab, linhas, hoje, geral=True)
    return True


def _ler_visao_geral(folha, lido: LidoDesvios, hoje: date) -> bool:
    achou = _achar_cabecalho(folha.iter_rows(max_col=MAX_COLUNAS, values_only=True), {
        "data": ("DATA",), "ocorrencia": ("OCORRENCIA",), "?produto": ("PRODUTO",),
        "?navio": ("NAVIOTKFARMRECEBIMENTO", "NAVIOTKFARM"), "?tq_terra": ("TANQUETERRA",), "?tq_navio": ("TANQUENAVIO",),
        "?load": ("LOAD",), "?item": ("ITEM",), "?origem": ("ORIGEM",), "?acao": ("ACAOCORRETIVA",), "?situacao": ("SITUACAO",),
    })
    if achou is None:
        return False
    col, n_cab, linhas = achou
    lido.abas_lidas.append(ABA_VISAO)
    _ler_linhas(lido, ABA_VISAO, col, n_cab, linhas, hoje, geral=False)
    return True


def _ler_linhas(lido: LidoDesvios, aba: str, col: dict[str, int], n_cab: int, linhas, hoje: date, geral: bool) -> None:
    def pegar(v: list[Any], nome: str) -> Any:
        i = col.get(nome)
        return v[i] if i is not None else None

    for n, linha in enumerate(linhas, start=n_cab + 1):
        v = list(linha) + [None] * MAX_COLUNAS
        lido.lidas_total += 1
        if lido.lidas_total > LIMITE_LINHAS_LIDAS:
            raise ArquivoRecusado("A planilha tem linhas demais. Divida em partes menores.")
        # linha com conteúdo = alguma das colunas lidas preenchida (o "Descarte" é conta da planilha e não conta)
        if all(_vazio(v[i]) for i in col.values()):
            continue
        lido.lidas += 1
        fonte = aba
        try:
            dia = _data_do_desvio(v[col["data"]], hoje)
            ocorrencia = _campo(v[col["ocorrencia"]], "Ocorrência", MAX_OCORRENCIA)
            if ocorrencia is None:
                raise ValueError("Falta a ocorrência.")
            origem = _campo(pegar(v, "?origem"), "Origem", MAX_FABRICA)
            nova = LinhaDesvio(
                numero=n, aba=aba, fonte=fonte, data_ocorrencia=dia, ocorrencia=ocorrencia,
                navio=_campo(pegar(v, "?navio"), "Navio", 60),
                viagem=_campo(pegar(v, "?viagem"), "Viagem", 20) if geral else None,
                load=_campo(pegar(v, "?load"), "Load / batch", 60),
                tanque_terra=_campo(pegar(v, "?tq_terra"), "Tanque terra", 40),
                produto=_campo(pegar(v, "?produto"), "Produto", 40),
                origem_veio=origem.upper() if origem else None,
                tanque_navio=_campo(pegar(v, "?tq_navio"), "Tanque navio", 60),
                tanque_armazenado=_campo(pegar(v, "?tq_armazenado"), "Tanque terra armazenado", 60) if geral else None,
                destino=_campo(pegar(v, "?destino"), "Destino", 40) if geral else None,
                item=_campo(pegar(v, "?item"), "Item", 20) if not geral else None,
                informado=_sim_nao(pegar(v, "?informado")) if geral else None,
                acao_corretiva=_campo(pegar(v, "?acao"), "Ação corretiva", MAX_ACAO) if not geral else None,
                situacao=_campo(pegar(v, "?situacao"), "Situação", 40) if not geral else None,
            )
        except ValueError as e:
            lido.erros.append((aba, n, str(e)))
            continue
        nova.chave = _chave_da_linha(nova)
        lido.validas.append(nova)


def ler(conteudo: bytes, cadastro: dict[str, str], hoje: date, ajustes: dict[str, str | None] | None = None) -> LidoDesvios:
    """Confere o arquivo, lê as abas reconhecidas e valida cada linha. Nunca grava."""
    conferir_arquivo(conteudo)
    lido = LidoDesvios()
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=True, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha. Confira se é um .xlsx do Excel.") from None
    try:
        for nome in livro.sheetnames:
            k = _chave_texto(nome)
            if k == "DESVIOGERAL":
                ok = _ler_desvio_geral(livro[nome], lido, hoje)
            elif k == "VISAOGERAL":
                ok = _ler_visao_geral(livro[nome], lido, hoje)
            else:
                lido.abas_ignoradas.append(nome)
                continue
            if not ok:
                lido.abas_ignoradas.append(nome)
        if not lido.abas_lidas:
            raise ArquivoRecusado('Não reconheci a planilha de desvios. Ela precisa ter a aba "Desvio geral" (Data, Navio, Ocorrência...) ou "Visão geral".')
    finally:
        livro.close()
    if len(lido.validas) + len(lido.erros) > LIMITE_LINHAS:
        raise ArquivoRecusado(f"A planilha tem mais de {LIMITE_LINHAS:,} linhas. Divida em partes menores.".replace(",", "."))
    resolver_fabricas(lido, cadastro, ajustes)
    return lido
