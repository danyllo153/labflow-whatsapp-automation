"""Recebimento FCOJ como um "app" de análise (Fase E, passo E2): painel, registrar, resultados e laudo numa página só.

Spec: rumo-do-app.md, "Fase E"; 07-app-pwa.md §5.2. Tarefa: APP-057. As gravações passam pelas funções do banco da 040 do
bot (PB11): `registrar_recebimento` e `lancar_contagem`, as mesmas que o bot chama, com a mesma prévia ("o que vai ser
criado", mostrada antes do Confirmar), as mesmas recusas e o mesmo alarme. Permissão de chamar: migration 068.
"""

import io
import re
from datetime import date, timedelta
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, model_validator
from pypdf import PdfReader
from reportlab.pdfgen import canvas

from labflow_api import laudo_esterilizacao, laudo_linhas, laudos, nomes_laudo, repeticoes_fcoj, rotas_turno
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_admin import _recusa_do_banco
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/analises/recebimento-fcoj", tags=["recebimento FCOJ (app)"])

ANALISES = {"CT": "C.T 48h", "BL72": "B.L 72h", "BL120": "B.L 120h"}
PRAZO = {"CT": 2, "BL72": 3, "BL120": 5}  # dias depois do recebimento (o plaqueamento é no dia em que chega): quando passa a ser atraso
# quando a leitura aparece em "O que falta ler" e aceita a digitação (P33, 02/12): o B.L 72h é lido junto com o C.T 48h,
# mas o nome continua B.L 72h e ele só fica atrasado depois dos 72h
LIBERA = {"CT": 2, "BL72": 2, "BL120": 5}
LIMITE = {"CT": 200, "BL72": 50, "BL120": 50}  # o mesmo alarme do bot (040); "<" nunca é alarme


def _hoje(con: psycopg.Connection) -> date:
    return rotas_turno._agora(con).astimezone(FUSO).date()


def _faixas(numeros: list[int]) -> str:
    """[1, 2, 3, 5] -> "1-3, 5"."""
    partes, inicio = [], None
    ordem = sorted(set(numeros))
    for i, n in enumerate(ordem):
        inicio = n if inicio is None else inicio
        if i == len(ordem) - 1 or ordem[i + 1] != n + 1:
            partes.append(str(n) if n == inicio else f"{inicio}-{n}")
            inicio = None
    return ", ".join(partes)


def _lotes(texto: str) -> list[int]:
    """"1-10, 12" -> [1..10, 12]. Recusa o que não for número ou faixa."""
    lotes: list[int] = []
    for parte in re.split(r"[,;\s]+", texto.strip()):
        if not parte:
            continue
        m = re.fullmatch(r"(\d{1,4})(?:\s*(?:-|a)\s*(\d{1,4}))?", parte)
        if not m:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'Lote "{parte}" não entendido. Use números e faixas, ex.: 1-10, 12.')
        de, ate = int(m.group(1)), int(m.group(2) or m.group(1))
        if ate < de or ate - de > 200:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'Faixa "{parte}" inválida.')
        lotes += range(de, ate + 1)
    if not lotes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Diga os lotes (ex.: 1-10, 12).")
    return lotes


def _resultado(texto: str) -> tuple[str, float]:
    """"<1" -> ("<", 1); "210" -> ("=", 210); "1,5" -> ("=", 1.5)."""
    m = re.fullmatch(r"([<>=]?)\s*(\d+(?:[.,]\d+)?)", texto.strip())
    if not m:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'Resultado "{texto.strip()}" inválido. Use <1, um número ou >300.')
    return m.group(1) or "=", float(m.group(2).replace(",", "."))


def _resultado_ufc(texto: str, swab: bool = False, nfc: bool = False) -> tuple[str, float]:
    """Resultado de CONTAGEM em UFC (C.T 48h, B.L 72h, B.L 120h): digitar 0 grava "<10" (com SWAB, "<1"). Pedido do cliente, 04/12/2026.
    Só 0 muda: "<10", "<1", 5, 12 e ">300" ficam como foram digitados. Não vale para presença/ausência (coliformes, TAB), temperatura,
    pH, Brix nem quantidade: esses não chamam esta função. O que já está gravado como 0 não é mexido.
    NFC (`nfc=True`): o valor digitado é o LIDO na placa e o banco grava lido x 10^diluição (a diluição é do lote, em recebimento_nfc).
    Então 0 vira "<1" lido, e o banco entrega "<1" (10^0), "<10" (10^1), "<100" (10^2)... sempre pela diluição usada."""
    sinal, valor = _resultado(texto)
    if sinal == "=" and valor == 0:
        return "<", (1.0 if (swab or nfc) else 10.0)
    return sinal, valor


def _chamar(con: psycopg.Connection, sql: str, valores: tuple) -> dict:
    try:
        with con.transaction():
            return con.execute(sql, valores).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        raise _recusa_do_banco(erro) from None


# --- painel ----------------------------------------------------------------------------------------------------------


class GrupoDeHoje(BaseModel):
    analise: str  # "C.T 48h"
    situacao: Literal["Atrasado", "Para hoje"]
    n: int
    loads: str  # "L 43669 (7-11), L 43747 (16)"


class FabricaNaoOk(BaseModel):
    fabrica: str
    nao_ok: int
    lidos: int


class LoadComPulo(BaseModel):
    load: str
    item: str
    fabrica: str | None
    faltam: str  # "3-4": lotes que pularam (já chegou lote depois deles), "* 3, 4" no laudo


class Painel(BaseModel):
    atrasados: int
    para_hoje: int
    nao_ok_semana: int
    hoje: list[GrupoDeHoje]
    fabricas: list[FabricaNaoOk]
    pulados: list[LoadComPulo]  # pedido de 24/10: avisar a amostra pulada até ela chegar
    pode_registrar: bool


PENDENTES_SQL = """
SELECT r.id, l.numero, r.lote, a.cod, r.data_recebimento + a.dias AS prevista, false AS repeticao
FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id
CROSS JOIN (VALUES ('CT', 2, 2), ('BL72', 3, 2), ('BL120', 5, 5)) AS a(cod, dias, libera)  -- libera: P33, B.L 72h com o C.T
WHERE i.codigo <> '129' AND r.data_recebimento + a.libera <= %(hoje)s  -- sem janela: a mesma conta do Início
  AND NOT EXISTS (SELECT 1 FROM contagens c WHERE c.recebimento_lote_id = r.id AND c.analise = a.cod)
UNION ALL  -- a Repetição FQ (160) conta como uma amostra normal: mesmo prazo, a partir da data da análise dela
SELECT q.id, l.numero, r.lote, a.cod, q.data_analise + a.dias, true
FROM app.repeticoes_fcoj q JOIN recebimento_lotes r ON r.id = q.recebimento_lote_id
JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id
CROSS JOIN (VALUES ('CT', 2, 2), ('BL72', 3, 2), ('BL120', 5, 5)) AS a(cod, dias, libera)
WHERE i.codigo <> '129' AND q.data_analise + a.libera <= %(hoje)s AND NOT (q.resultados ? a.cod)
"""


@roteador.get("/painel", response_model=Painel)
def painel(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)) -> Painel:
    """O essencial: o que está atrasado e o que vence hoje (por análise, com os loads e lotes) e o não ok por fábrica."""
    hoje = _hoje(con)
    grupos: dict[tuple[str, str], dict[str, list[int]]] = {}
    reps: dict[tuple[str, str], dict[str, list[int]]] = {}  # as Repetições FQ: contam como amostra e aparecem à parte no texto
    for _, load, lote, cod, prevista, repeticao in con.execute(PENDENTES_SQL, {"hoje": hoje}):
        situacao = "Atrasado" if prevista < hoje else "Para hoje"
        grupos.setdefault((cod, situacao), {})
        (reps if repeticao else grupos).setdefault((cod, situacao), {}).setdefault(load, []).append(lote)
    for chave, loads in reps.items():
        for load in loads:
            grupos[chave].setdefault(load, [])

    def _texto_do_load(chave: tuple[str, str], load: str, lotes: list[int]) -> str:
        r = reps.get(chave, {}).get(load)
        partes = [p for p in (_faixas(lotes), f"repetição FQ do {_faixas(r)}" if r else "") if p]
        return f"L {load} ({'; '.join(partes)})"

    hoje_lista = [
        GrupoDeHoje(
            analise=ANALISES[cod], situacao=situacao,
            n=sum(len(v) for v in loads.values()) + sum(len(v) for v in reps.get((cod, situacao), {}).values()),
            loads=", ".join(_texto_do_load((cod, situacao), load, lotes) for load, lotes in sorted(loads.items())),
        )
        for (cod, situacao), loads in sorted(grupos.items(), key=lambda g: (g[0][1] != "Atrasado", list(ANALISES).index(g[0][0])))
    ]
    fabricas = [
        FabricaNaoOk(fabrica=f, nao_ok=n, lidos=t)
        for f, n, t in con.execute(
            """
            SELECT coalesce(f.nome, '?'),
                   count(*) FILTER (WHERE c.sinal <> '<' AND c.valor >= CASE c.analise WHEN 'CT' THEN 200 ELSE 50 END), count(*)
            FROM contagens c JOIN recebimento_lotes r ON r.id = c.recebimento_lote_id JOIN loads l ON l.id = r.load_id
            LEFT JOIN fabricas f ON f.id = l.fabrica_id
            WHERE (c.lido_em AT TIME ZONE 'America/Sao_Paulo')::date >= %s
            GROUP BY 1 ORDER BY 2 DESC, 3 DESC
            """,
            (hoje - timedelta(days=30),),
        )
    ]
    nao_ok_semana = con.execute(
        """
        SELECT count(*) FROM contagens c WHERE c.recebimento_lote_id IS NOT NULL
          AND c.sinal <> '<' AND c.valor >= CASE c.analise WHEN 'CT' THEN 200 ELSE 50 END
          AND (c.lido_em AT TIME ZONE 'America/Sao_Paulo')::date >= %s
        """,
        (hoje - timedelta(days=7),),
    ).fetchone()[0]
    return Painel(
        atrasados=sum(g.n for g in hoje_lista if g.situacao == "Atrasado"),
        para_hoje=sum(g.n for g in hoje_lista if g.situacao == "Para hoje"),
        nao_ok_semana=nao_ok_semana, hoje=hoje_lista, fabricas=fabricas, pulados=loads_com_pulo(con, hoje),
        pode_registrar=pessoa.cargo in ("Admin", "Analista"),
    )


def loads_com_pulo(con: psycopg.Connection, hoje: date) -> list[LoadComPulo]:
    """Loads dos últimos 60 dias com lote pulado: chegou o 10, mas o 3 e o 4 não. Sai da lista quando o lote chega ou
    quando alguém dispensa o aviso (app.pulos_dispensados)."""
    pulos = []
    for load, item, fab, lotes, dispensados in con.execute(
        """
        SELECT l.numero, i.codigo, f.nome, array_agg(r.lote),
               (SELECT array_agg(d.lote) FROM app.pulos_dispensados d WHERE d.load_id = l.id) FROM loads l JOIN itens i ON i.id = l.item_id
        LEFT JOIN fabricas f ON f.id = l.fabrica_id JOIN recebimento_lotes r ON r.load_id = l.id
        WHERE i.codigo <> '129' GROUP BY l.id, l.numero, i.codigo, f.nome HAVING max(r.data_recebimento) >= %s
        ORDER BY max(r.data_recebimento) DESC, l.numero
        """,
        (hoje - timedelta(days=60),),
    ):
        faltam = [n for n in lotes_que_faltam(lotes) if n not in (dispensados or [])]
        if faltam:
            pulos.append(LoadComPulo(load=load, item=item, fabrica=fab, faltam=_faixas(faltam)))
    return pulos


# --- resultados ------------------------------------------------------------------------------------------------------


class Leitura(BaseModel):
    resultado: str | None  # "<1", "210"; nulo = ainda não lido
    nao_ok: bool
    prevista: date  # o prazo: depois dele a leitura está atrasada
    liberada: date  # o dia em que ela aparece e aceita a digitação (o B.L 72h, com o C.T 48h)


class LoteDoRecebimento(BaseModel):
    id: int  # recebimento_lote_id
    load: str
    item: str
    fabrica: str | None
    lote: int
    recebido_em: date
    ct: Leitura
    bl72: Leitura
    bl120: Leitura
    situacao: Literal["Não ok", "Atrasado", "Para hoje", "No prazo", "Ok"]
    repeticao: int = 0  # 0 = o lote; 1, 2... = a repetição FQ (160); nela `recebido_em` é a data da análise da repetição
    repeticao_id: int | None = None  # app.repeticoes_fcoj.id (lançar o resultado da repetição usa este, não o `id`)


class Resultados(BaseModel):
    lotes: list[LoteDoRecebimento]
    total: int


RESULTADOS_SQL = """
SELECT r.id, l.numero, i.codigo, f.nome, r.lote, r.data_recebimento,
       (SELECT jsonb_object_agg(c.analise, jsonb_build_object('sinal', c.sinal, 'valor', c.valor))
        FROM contagens c WHERE c.recebimento_lote_id = r.id)
FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
WHERE i.codigo <> '129' AND r.data_recebimento >= %(desde)s
  AND (%(busca)s = '' OR l.numero ILIKE %(parecido)s OR f.nome ILIKE %(parecido)s OR i.codigo = %(busca)s)
  AND (%(fabrica)s = '' OR f.nome = ANY(string_to_array(%(fabrica)s, ',')))  -- uma ou várias ("AQA,COL"), 27/10
ORDER BY r.data_recebimento DESC, l.numero, r.lote
LIMIT 400
"""


def _texto(c: dict | None) -> str | None:
    if not c:
        return None
    valor = float(c["valor"])
    numero = str(int(valor)) if valor == int(valor) else str(valor).replace(".", ",")
    return ("" if c["sinal"] == "=" else c["sinal"]) + numero


def _lote_da_linha(
    hoje: date, id_: int, load: str, item: str, fab: str | None, lote: int, recebido: date, contagens: dict | None,
    repeticao_id: int | None = None, repeticao: int = 0,
) -> LoteDoRecebimento:
    contagens = contagens or {}
    leituras = {}
    for cod in ANALISES:
        c = contagens.get(cod)
        nao_ok = bool(c) and c["sinal"] != "<" and float(c["valor"]) >= LIMITE[cod]
        leituras[cod] = Leitura(resultado=_texto(c), nao_ok=nao_ok, prevista=recebido + timedelta(days=PRAZO[cod]),
                                liberada=recebido + timedelta(days=LIBERA[cod]))
    pendentes = [l for l in leituras.values() if l.resultado is None]
    if any(l.nao_ok for l in leituras.values()):
        situacao = "Não ok"
    elif any(l.prevista < hoje for l in pendentes):
        situacao = "Atrasado"
    elif any(l.liberada <= hoje for l in pendentes):
        situacao = "Para hoje"
    elif pendentes:
        situacao = "No prazo"
    else:
        situacao = "Ok"
    return LoteDoRecebimento(
        id=id_, load=load, item=item, fabrica=fab, lote=lote, recebido_em=recebido,
        ct=leituras["CT"], bl72=leituras["BL72"], bl120=leituras["BL120"], situacao=situacao,
        repeticao=repeticao, repeticao_id=repeticao_id,
    )


@roteador.get("/resultados", response_model=Resultados)
def resultados(
    busca: str = Query(default="", max_length=30),
    fabrica: str = Query(default="", max_length=60),  # uma ou várias, separadas por vírgula
    so_pendentes: bool = Query(default=False),
    dias: int = Query(default=30, ge=1, le=365),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Resultados:
    """Um lote por linha, com o C.T 48h e o B.L 72h e 120h; a busca acha load, fábrica ou item (ex.: "43669", "AQA")."""
    hoje = _hoje(con)
    termo = busca.strip()
    lotes = []
    for id_, load, item, fab, lote, recebido, contagens in con.execute(
        RESULTADOS_SQL,
        {"desde": hoje - timedelta(days=dias), "busca": termo, "parecido": f"%{termo}%", "fabrica": ",".join(f.strip() for f in fabrica.upper().split(",") if f.strip())},
    ):
        linha = _lote_da_linha(hoje, id_, load, item, fab, lote, recebido, contagens)
        if so_pendentes and linha.situacao in ("Ok", "No prazo"):
            continue
        lotes.append(linha)
    return Resultados(lotes=lotes, total=len(lotes))


REPETICOES_SQL = """
SELECT r.id, l.numero, i.codigo, f.nome, r.lote, q.data_analise, q.resultados, q.id, q.numero
FROM app.repeticoes_fcoj q JOIN recebimento_lotes r ON r.id = q.recebimento_lote_id
JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
WHERE i.codigo <> '129' AND q.data_analise >= %(desde)s
  AND (%(busca)s = '' OR l.numero ILIKE %(parecido)s OR f.nome ILIKE %(parecido)s OR i.codigo = %(busca)s)
  AND (%(fabrica)s = '' OR f.nome = ANY(string_to_array(%(fabrica)s, ',')))
ORDER BY q.data_analise DESC, l.numero, r.lote, q.numero
LIMIT 400
"""


@roteador.get("/repeticoes", response_model=list[LoteDoRecebimento])
def repeticoes(
    busca: str = Query(default="", max_length=30),
    fabrica: str = Query(default="", max_length=60),
    so_pendentes: bool = Query(default=False),
    dias: int = Query(default=30, ge=1, le=365),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[LoteDoRecebimento]:
    """As repetições FQ (160) no mesmo formato do lote, para a tela de lançar resultado. Fica à parte de /resultados: o resto
    do app (painel, listas de hoje) não conta repetição."""
    hoje = _hoje(con)
    termo = busca.strip()
    saida = []
    for id_, load, item, fab, lote, data, resultados_, rep_id, numero in con.execute(
        REPETICOES_SQL,
        {"desde": hoje - timedelta(days=dias), "busca": termo, "parecido": f"%{termo}%", "fabrica": ",".join(f.strip() for f in fabrica.upper().split(",") if f.strip())},
    ):
        linha = _lote_da_linha(hoje, id_, load, item, fab, lote, data, resultados_, rep_id, numero)
        if so_pendentes and linha.situacao in ("Ok", "No prazo"):
            continue
        saida.append(linha)
    return saida


# --- registrar e lançar (as funções da 040) ---------------------------------------------------------------------------


class Registro(BaseModel):
    load: str = Field(max_length=10)
    item: str = Field(max_length=10)
    fabrica: str = Field(max_length=10)
    lotes: str = Field(max_length=200)  # "1-10, 12"
    data: date
    previa: bool = True  # primeiro a prévia ("o que vai ser criado"); depois o Confirmar manda previa = false
    # As compostas entram no próprio registro (25/10): None = as recomendadas (~5 lotes por composta), "" = nenhuma agora,
    # ou o que o analista escreveu, ex.: "(1-5)(6-10)". Elas se criam no mesmo Confirmar, pela criar_compostas da 043.
    compostas: str | None = Field(default=None, max_length=300)
    # A caixa do ARQUIVO de contra-amostra de recebimento (121 a 153): os lotes deste registro entram nela, no mesmo Confirmar,
    # pela arquivo_arquivar_recebimento da 105 (a mesma do Arquivo). None = sem caixa, nada muda.
    caixa: int | None = Field(default=None, ge=1, le=9999)


class Resposta(BaseModel):
    ok: bool
    previa: bool
    texto: str  # o texto pronto da função, o mesmo que o bot mostra antes do "sim"
    novos: list[int] = []
    repetidos: list[int] = []
    gravados: int = 0
    alarmes: int = 0
    pulados: list[int] = []  # no registrar: os lotes do load que ficam para trás, sem chegar, com este registro
    compostas: str = ""  # no registrar: as compostas usadas ("(1-5)(6-10)"), já com o que o analista mudou
    texto_compostas: str = ""  # o texto da criar_compostas (prévia ou o que foi criado)
    texto_caixa: str = ""  # o texto do arquivamento na caixa (prévia ou o que foi arquivado)


def _arquivar_na_caixa(con: psycopg.Connection, quem: int, pedido: Registro, args: tuple) -> str:
    """Põe os lotes deste registro na caixa do arquivo de contra-amostra de recebimento (a função do Arquivo, a mesma da tela
    /arquivo): a caixa tem de existir (121 a 153) e o lote não pode já estar em outra caixa; senão recusa tudo com a mensagem do
    Arquivo e o registro não é gravado. Na prévia, grava e desfaz (savepoint) só para ler o texto."""
    sql = "SELECT arquivo_arquivar_recebimento(%s, %s, %s, %s, %s, NULL, %s)"
    valores = (quem, pedido.load, pedido.item, _lotes(pedido.lotes), pedido.caixa)
    try:
        if pedido.previa:
            with con.transaction(force_rollback=True):
                con.execute("SELECT registrar_recebimento(%s, %s, %s, %s, %s, %s, false, false)", args)
                return con.execute(sql, (*valores, True)).fetchone()[0]["texto"]
        return con.execute(sql, (*valores, False)).fetchone()[0]["texto"]
    except psycopg.errors.RaiseException as erro:
        raise _recusa_do_banco(erro) from None


@roteador.post("/registrar", response_model=Resposta)
def registrar(
    pedido: Registro, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Resposta:
    with con.transaction():  # tudo ou nada: a caixa recusada desfaz o registro dos lotes, das compostas e do arquivamento
        return _registrar(pedido, pessoa, con)


def _registrar(pedido: Registro, pessoa: PessoaLogada, con: psycopg.Connection) -> Resposta:
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data do recebimento não pode ser depois de hoje.")
    args = (pessoa.usuario_id, pedido.load, pedido.item, pedido.fabrica, _lotes(pedido.lotes), pedido.data)
    r = _chamar(con, "SELECT registrar_recebimento(%s, %s, %s, %s, %s, %s, false, %s)", (*args, pedido.previa))
    grupos = recomendar_compostas(r.get("novos", [])) if pedido.compostas is None else _grupos(pedido.compostas) if pedido.compostas.strip() else []
    texto_compostas = ""
    if grupos:
        sql = "SELECT criar_compostas(%s, %s, %s, %s, %s)"
        if pedido.previa:
            # a prévia das compostas precisa dos lotes gravados: grava e desfaz tudo (savepoint), só para ler o texto
            try:
                with con.transaction(force_rollback=True):
                    con.execute("SELECT registrar_recebimento(%s, %s, %s, %s, %s, %s, false, false)", args)
                    texto_compostas = con.execute(sql, (pessoa.usuario_id, pedido.load, pedido.item, Jsonb(grupos), True)).fetchone()[0]["texto"]
            except psycopg.errors.RaiseException as erro:
                raise _recusa_do_banco(erro) from None
        else:
            texto_compostas = _chamar(con, sql, (pessoa.usuario_id, pedido.load, pedido.item, Jsonb(grupos), False))["texto"]
    texto_caixa = ""
    if pedido.caixa is not None:
        texto_caixa = _arquivar_na_caixa(con, pessoa.usuario_id, pedido, args)
    ja, dispensados = con.execute(
        """
        SELECT array_agg(r.lote), (SELECT array_agg(d.lote) FROM app.pulos_dispensados d WHERE d.load_id = l.id)
        FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id
        WHERE l.numero = %s AND i.codigo = %s GROUP BY l.id
        """,
        (pedido.load.strip(), pedido.item.strip()),
    ).fetchone() or (None, None)
    return Resposta(ok=r["ok"], previa=r["previa"], texto=r["texto"], novos=r.get("novos", []), repetidos=r.get("repetidos", []),
                    gravados=len(r.get("novos", [])) if not r["previa"] else 0,
                    pulados=[n for n in lotes_que_faltam([*(ja or []), *r.get("novos", [])]) if n not in (dispensados or [])],
                    compostas=_texto_grupos(grupos), texto_compostas=texto_compostas, texto_caixa=texto_caixa)


class Dispensa(BaseModel):
    load: str = Field(max_length=10)
    item: str = Field(max_length=10)
    lotes: str = Field(max_length=200)  # "3-4"
    motivo: str = Field(default="", max_length=200)  # opcional


@roteador.post("/pulados/dispensar", response_model=Painel)
def dispensar_pulo(
    pedido: Dispensa, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Painel:
    """Tira o aviso de amostra pulada (Admin e Analista, pedido de 24/10). O "*" do laudo continua: o lote não veio."""
    linha = con.execute(
        """
        SELECT l.id, array_agg(r.lote) FROM loads l JOIN itens i ON i.id = l.item_id JOIN recebimento_lotes r ON r.load_id = l.id
        WHERE l.numero = %s AND i.codigo = %s GROUP BY l.id
        """,
        (pedido.load.strip(), pedido.item.strip()),
    ).fetchone()
    if not linha:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Load não encontrado.")
    load_id, recebidos = linha
    pedidos = _lotes(pedido.lotes)
    fora = [n for n in pedidos if n not in lotes_que_faltam(recebidos)]
    if fora:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"Não há aviso de amostra pulada para o lote {_faixas(fora)}.")
    con.execute(
        """
        INSERT INTO app.pulos_dispensados (load_id, lote, motivo, dispensado_por)
        SELECT %s, n, nullif(%s, ''), %s FROM unnest(%s::int[]) n ON CONFLICT DO NOTHING
        """,
        (load_id, pedido.motivo.strip(), pessoa.usuario_id, pedidos),
    )
    return painel(pessoa, con)


class ItemLancado(BaseModel):
    recebimento_lote_id: int | None = Field(default=None, ge=1, le=2_000_000_000)
    repeticao_id: int | None = Field(default=None, ge=1, le=2_000_000_000)  # a repetição FQ (160): no lugar do lote
    resultado: str = Field(max_length=12)

    @model_validator(mode="after")
    def _um_so(self) -> "ItemLancado":
        if (self.recebimento_lote_id is None) == (self.repeticao_id is None):
            raise ValueError("Diga o lote ou a repetição, um dos dois.")
        return self


class Lancamento(BaseModel):
    analise: Literal["CT", "BL72", "BL120"]
    itens: list[ItemLancado] = Field(min_length=1, max_length=200)
    previa: bool = True


@roteador.post("/lancar", response_model=Resposta)
def lancar(
    pedido: Lancamento, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Resposta:
    itens, repeticoes_ = [], []
    for i in pedido.itens:
        sinal, valor = _resultado_ufc(i.resultado)
        if i.repeticao_id is not None:
            repeticoes_.append((i.repeticao_id, sinal, valor))
        else:
            itens.append({"recebimento_lote_id": i.recebimento_lote_id, "sinal": sinal, "valor": valor})
    with con.transaction():  # lote e repetição no mesmo pedido: tudo ou nada
        textos, gravados, alarmes = [], 0, 0
        if itens:
            r = _chamar(con, "SELECT lancar_contagem(%s, %s, %s, %s)", (pessoa.usuario_id, pedido.analise, Jsonb(itens), pedido.previa))
            textos.append(r["texto"])
            gravados, alarmes = r.get("gravados", 0), r.get("alarmes", 0)
        for rep_id, sinal, valor in repeticoes_:
            r = _chamar(con, "SELECT lancar_repeticao_fcoj(%s::bigint, %s::bigint, %s::text, %s::text, %s::numeric, %s::boolean)", (pessoa.usuario_id, rep_id, pedido.analise, sinal, valor, pedido.previa))
            textos.append(r["texto"])
            gravados += 0 if pedido.previa else 1
            alarmes += 1 if r.get("alarme") and not pedido.previa else 0
    return Resposta(ok=True, previa=pedido.previa, texto=" ".join(textos), gravados=gravados, alarmes=alarmes)


# --- repetição FQ (160): a amostra já registrada que é refeita ------------------------------------------------------------


class PedidoDeRepeticao(BaseModel):
    load: str = Field(max_length=10)
    item: str = Field(max_length=10)
    lotes: str = Field(max_length=200)  # os lotes já recebidos que serão repetidos: "7" ou "3-4"
    data: date  # a data da análise da repetição (sai na coluna "Data da análise" do laudo)
    previa: bool = True


class RespostaDeRepeticao(BaseModel):
    ok: bool
    previa: bool
    texto: str
    criadas: int = 0


@roteador.post("/repeticao", response_model=RespostaDeRepeticao)
def criar_repeticao(
    pedido: PedidoDeRepeticao, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> RespostaDeRepeticao:
    """"Criar repetição" do Registrar: o lote já recebido ganha uma linha nova no laudo, com "Repetição FQ" na Observação e resultados
    próprios (função criar_repeticao_recebimento, 160). A repetição não entra em composta e não muda o lote."""
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da repetição não pode ser depois de hoje.")
    r = _chamar(con, "SELECT criar_repeticao_recebimento(%s, %s, %s, %s, %s, %s)",
                (pessoa.usuario_id, pedido.load, pedido.item, _lotes(pedido.lotes), pedido.data, pedido.previa))
    return RespostaDeRepeticao(ok=r["ok"], previa=r["previa"], texto=r["texto"], criadas=len(r.get("criadas", [])))


# --- compostas (a função criar_compostas da 043, PB13; permissão na 069) ----------------------------------------------


def recomendar_compostas(lotes: list[int]) -> list[list[int]]:
    """Divide os lotes em compostas de ~5 (pedido do Danyllo, 24/10): até 6 numa composta vale, 7 não.

    O número de compostas é o maior entre "6 por composta" (arredondado para cima) e "5 por composta" (arredondado):
    20 -> 5+5+5+5; 6 -> 6; 7 -> 3+4; 8 -> 4+4; 12 -> 6+6; 18 -> 4+4+5+5. As maiores ficam no fim, na ordem dos lotes.
    """
    ordem = sorted(set(lotes))
    n = len(ordem)
    if n == 0:
        return []
    k = max(-(-n // 6), int(n / 5 + 0.5), 1)
    base, sobra = divmod(n, k)
    tamanhos = [base] * (k - sobra) + [base + 1] * sobra
    grupos, i = [], 0
    for t in tamanhos:
        grupos.append(ordem[i : i + t])
        i += t
    return grupos


def _grupos(texto: str) -> list[list[int]]:
    """"(1-5)(6-10)" ou "1-5; 6-10" -> [[1..5], [6..10]]."""
    partes = re.findall(r"\(([^)]*)\)", texto) or [p for p in re.split(r"[;/|]", texto) if p.strip()]
    if not partes:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Diga os lotes de cada composta, ex.: (1-5)(6-10).")
    return [_lotes(p) for p in partes]


def _texto_grupos(grupos: list[list[int]]) -> str:
    return "".join(f"({_faixas(g)})" for g in grupos)


class CompostaExistente(BaseModel):
    id: int
    lotes: str  # "1-5"


class LoadSemComposta(BaseModel):
    load: str
    item: str
    fabrica: str | None
    recebido_em: date
    livres: str  # lotes ainda fora de composta: "1-20"
    n_livres: int
    compostas: list[CompostaExistente]
    recomendado: str  # "(1-5)(6-10)(11-15)(16-20)"


@roteador.get("/compostas", response_model=list[LoadSemComposta])
def loads_sem_composta(
    busca: str = Query(default="", max_length=30),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[LoadSemComposta]:
    """Os loads com lote ainda fora de composta (os últimos 60 dias, ou o load buscado), com a composição recomendada."""
    termo = busca.strip()
    linhas = con.execute(
        """
        SELECT l.numero, i.codigo, f.nome, max(r.data_recebimento),
               array_agg(r.lote ORDER BY r.lote) FILTER (WHERE cl.composta_id IS NULL),
               (SELECT coalesce(jsonb_agg(jsonb_build_object('id', c.id, 'lotes', (
                         SELECT array_agg(r2.lote ORDER BY r2.lote) FROM composta_lotes cl2
                         JOIN recebimento_lotes r2 ON r2.id = cl2.recebimento_lote_id WHERE cl2.composta_id = c.id)) ORDER BY c.id), '[]')
                FROM compostas c WHERE c.load_id = l.id)
        FROM loads l JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
        JOIN recebimento_lotes r ON r.load_id = l.id LEFT JOIN composta_lotes cl ON cl.recebimento_lote_id = r.id
        WHERE i.codigo <> '129' AND (%(busca)s <> '' AND l.numero = %(busca)s
                                     OR %(busca)s = '' AND r.data_recebimento >= %(desde)s)
        GROUP BY l.id, l.numero, i.codigo, f.nome
        HAVING %(busca)s <> '' OR count(*) FILTER (WHERE cl.composta_id IS NULL) > 0
        ORDER BY max(r.data_recebimento) DESC, l.numero
        LIMIT 100
        """,
        {"busca": termo, "desde": _hoje(con) - timedelta(days=60)},
    ).fetchall()
    return [
        LoadSemComposta(
            load=load, item=item, fabrica=fab, recebido_em=recebido, livres=_faixas(livres or []), n_livres=len(livres or []),
            compostas=[CompostaExistente(id=c["id"], lotes=_faixas(c["lotes"] or [])) for c in compostas],
            recomendado=_texto_grupos(recomendar_compostas(livres or [])),
        )
        for load, item, fab, recebido, livres, compostas in linhas
    ]


class PedidoDeCompostas(BaseModel):
    load: str = Field(max_length=10)
    item: str = Field(max_length=10)
    grupos: str = Field(max_length=300)  # "(1-5)(6-10)"
    previa: bool = True


class RespostaCompostas(BaseModel):
    ok: bool
    previa: bool
    texto: str
    criadas: int = 0


@roteador.post("/compostas", response_model=RespostaCompostas)
def criar_compostas(
    pedido: PedidoDeCompostas, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> RespostaCompostas:
    grupos = _grupos(pedido.grupos)
    r = _chamar(con, "SELECT criar_compostas(%s, %s, %s, %s, %s)", (pessoa.usuario_id, pedido.load, pedido.item, Jsonb(grupos), pedido.previa))
    return RespostaCompostas(ok=r["ok"], previa=r["previa"], texto=r["texto"], criadas=r.get("criadas", 0))


class EdicaoDeComposta(BaseModel):
    lotes: str = Field(max_length=300)  # "17-21" ou "1, 3-5, 7"
    confirmar: bool = False  # false: se algum lote já está em outra composta, avisa e NÃO grava; true: grava mesmo assim (o lote muda de composta)
    motivo: str = Field(default="", max_length=200)


class ConflitoDeComposta(BaseModel):
    composta_id: int
    lotes_tomados: str  # os lotes que ela perde
    lotes_antes: str
    lotes_restantes: str
    aviso: str  # "O lote 18 já está na composta #30 (12-16)."


class RespostaEdicao(BaseModel):
    ok: bool
    gravado: bool
    composta_id: int
    antes: str
    depois: str
    conflitos: list[ConflitoDeComposta] = []


@roteador.post("/compostas/{composta_id}/lotes", response_model=RespostaEdicao)
def editar_lotes_da_composta(
    composta_id: int,
    pedido: EdicaoDeComposta,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> RespostaEdicao:
    """Corrige os lotes de uma composta do recebimento (função editar_composta, 152). Quem e quando ficam no histórico. Lote que já
    está em outra composta não é recusado: sem `confirmar` volta o aviso e nada é gravado; com `confirmar` o lote muda de composta e a
    resposta lista as compostas que o perderam (a tela manda editar). O laudo lê composta_lotes ao vivo: sai com os lotes novos."""
    lotes = sorted(set(_lotes(pedido.lotes)))
    r = _chamar(con, "SELECT editar_composta(%s, %s, %s, %s, %s)", (pessoa.usuario_id, composta_id, lotes, pedido.motivo, pedido.confirmar))
    conflitos = []
    for c in r.get("conflitos", []):
        tomados = _faixas(c["lotes_tomados"])
        conflitos.append(ConflitoDeComposta(
            composta_id=c["composta_id"], lotes_tomados=tomados, lotes_antes=_faixas(c["lotes_antes"]), lotes_restantes=_faixas(c["lotes_restantes"]),
            aviso=f"{'Os lotes' if len(c['lotes_tomados']) > 1 else 'O lote'} {tomados} já {'estão' if len(c['lotes_tomados']) > 1 else 'está'} na composta #{c['composta_id']} ({_faixas(c['lotes_antes'])}).",
        ))
    return RespostaEdicao(ok=r["ok"], gravado=r["gravado"], composta_id=composta_id, antes=_faixas(r.get("antes") or []),
                          depois=_faixas(r["depois"]), conflitos=conflitos)


# --- laudo (APP-059): "Laudo de Análises Microbiológicas – Recebimento", A4 deitado, uma linha por lote --------------
# Como no papel (fotos de 24/10): Load, Fábrica e Item só na primeira linha do load na folha; a data muda quando o lote
# chegou em outro dia; na Observação, "* 33, 34, 37, 38" = os lotes que faltam na sequência do load (saem quando chegam).
# Analista Responsável = quem registrou os lotes da folha; o Visto é à mão. Geometria medida no PDF do modelo (LAB/001,
# revisão 7, enviado pelo Danyllo em 24/10; o PDF fica fora do Git, no banco).

NOME_DO_LAUDO = "recebimento-fcoj"
DIAS_PARA_TRAS = 7  # na primeira vez, a folha começa com os lotes da última semana
LARGURA_DEITADA, ALTURA_DEITADA = 841.89, 595.28
TABELA = laudos.Tabela(
    colunas=(21.0, 91.8, 182.2, 272.7, 347.1, 432.2, 495.9, 566.9, 644.9, 815.2), topo=179.3, base=393.8, linhas=15
)
CABECALHO, SUBCABECALHO = 137.3, 165.0  # topo da tabela e a linha de baixo de "C.T." e "B.L." (onde começam 48h, 72h e 120h)
COLUNAS_DO_PAPEL = ("Load", "Fábrica", "Item", "Lote", "Data da Análise", "48h", "72h", "120h", "Observação")
LINHA_DO_ANALISTA = (136.5, 562.6, 438.5, 451.5)  # x0, x1, topo e base do traço "Analista Responsável"


def _demonstracao() -> bytes:
    """Folha deitada com o título, os cabeçalhos, as 15 linhas e o rodapé, na geometria do papel (sem dado da empresa)."""
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=(LARGURA_DEITADA, ALTURA_DEITADA))
    y = lambda topo: ALTURA_DEITADA - topo  # noqa: E731
    col = TABELA.colunas
    c.setFont("Helvetica-BoldOblique", 11)
    c.drawCentredString(LARGURA_DEITADA / 2, y(121), "Laudo de Análises Microbiológicas – Recebimento (modelo de demonstração)")
    c.setLineWidth(0.6)
    c.rect(col[0], y(TABELA.base), col[-1] - col[0], TABELA.base - CABECALHO)
    c.line(col[5], y(SUBCABECALHO), col[8], y(SUBCABECALHO))
    for x in col[1:-1]:
        c.line(x, y(SUBCABECALHO if x == col[7] else CABECALHO), x, y(TABELA.base))
    for i in range(TABELA.linhas):
        c.line(col[0], y(TABELA.topo + i * TABELA.altura), col[-1], y(TABELA.topo + i * TABELA.altura))
    c.setFont("Helvetica", 9)
    for x0, x1, nome in zip(col, col[1:], COLUNAS_DO_PAPEL):
        c.drawCentredString((x0 + x1) / 2, y(176 if nome in ("48h", "72h", "120h") else 150), nome)
    c.drawCentredString((col[5] + col[6]) / 2, y(150), "C.T. (UFC/ml)")
    c.drawCentredString((col[6] + col[8]) / 2, y(150), "B.L. (UFC/ml)")
    c.drawString(26.6, y(419), "C.T. = Contagem Total e B.L. = Bolores e Leveduras")
    c.drawString(26.6, y(448), "Analista Responsável:")
    c.line(LINHA_DO_ANALISTA[0], y(450), LINHA_DO_ANALISTA[1], y(450))
    c.drawString(565.6, y(448), "Visto:")
    c.line(598.0, y(450), 808.2, y(450))
    c.drawString(26.6, y(476), "Responsável pela Correta Aplicação:")
    c.line(207.0, y(478), 807.4, y(478))
    c.showPage()
    c.save()
    return saida.getvalue()


def modelo_deitado_valido(pdf: bytes) -> None:
    """O modelo do recebimento é uma página A4 deitada (ValueError com a mensagem para a pessoa)."""
    if not pdf.startswith(b"%PDF"):
        raise ValueError("Esse arquivo não é um PDF.")
    try:
        leitor = PdfReader(io.BytesIO(pdf))
        paginas = len(leitor.pages)
        largura, altura = float(leitor.pages[0].mediabox.width), float(leitor.pages[0].mediabox.height)
    except Exception as e:  # PDF quebrado
        raise ValueError("Não consegui abrir esse PDF.") from e
    if paginas != 1:
        raise ValueError("O modelo deve ter uma página só (a folha com as linhas em branco).")
    if abs(largura - LARGURA_DEITADA) > 6 or abs(altura - ALTURA_DEITADA) > 6:
        raise ValueError("O modelo do recebimento deve ser A4 deitado, como o laudo da empresa.")


def lotes_que_faltam(lotes: list[int]) -> list[int]:
    """Os buracos na sequência dos lotes recebidos do load: [23..32, 35, 36, 39, 40] -> [33, 34, 37, 38]."""
    tem = set(lotes)
    return [n for n in range(min(tem), max(tem) + 1) if n not in tem] if tem else []


def distribuir_lotes(con: psycopg.Connection, desde: date | None = None) -> None:
    """Põe nas folhas os lotes (e depois as repetições FQ) que ainda não têm linha."""
    _distribuir_lotes_novos(con, desde)
    _distribuir_repeticoes(con)


def _distribuir_lotes_novos(con: psycopg.Connection, desde: date | None = None) -> None:
    """Põe nas folhas os lotes que ainda não têm linha. Trava para duas telas não dividirem uma vaga.

    Regra do Danyllo (29/11): cada dia de registro tem a(s) sua(s) folha(s); nunca duas datas na mesma folha. O mesmo dia
    vai entrando na mesma folha (ela segue aberta para as leituras de 48h/72h/120h). Faltou vaga: abre outra folha com a
    mesma data. Um load inteiro fica na mesma folha; se não cabe no que sobra, vai inteiro para a próxima. Só um load maior
    que uma folha continua na seguinte (Load, Fábrica, Item e Data se repetem na 1ª linha da continuação)."""
    con.execute("SELECT pg_advisory_xact_lock(60, hashtext(%s))", (NOME_DO_LAUDO,))
    inicio = desde or con.execute(
        "SELECT min(r.data_recebimento) FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id"
    ).fetchone()[0] or _hoje(con) - timedelta(days=DIAS_PARA_TRAS)
    novos = con.execute(
        """
        SELECT r.id, r.data_recebimento, r.load_id FROM recebimento_lotes r JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id
        WHERE i.codigo <> '129' AND r.data_recebimento >= %s
          AND NOT EXISTS (SELECT 1 FROM app.recebimento_laudo x WHERE x.recebimento_lote_id = r.id)
        ORDER BY r.data_recebimento, r.id
        """,
        (inicio,),
    ).fetchall()
    if not novos:
        return
    capacidade = TABELA.linhas
    folhas: dict[int, list] = {}  # folhas abertas: id -> [linhas usadas, dia da folha (None = vazia)]
    for pagina_id, usadas, primeiro, ultimo in con.execute(
        """
        SELECT p.id, count(r.id) + (SELECT count(*) FROM app.repeticoes_fcoj q WHERE q.pagina_id = p.id),
               LEAST(min(r.data_recebimento), (SELECT min(q.data_analise) FROM app.repeticoes_fcoj q WHERE q.pagina_id = p.id)),
               GREATEST(max(r.data_recebimento), (SELECT max(q.data_analise) FROM app.repeticoes_fcoj q WHERE q.pagina_id = p.id))
        FROM app.paginas_laudo p LEFT JOIN app.recebimento_laudo x ON x.pagina_id = p.id
        LEFT JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id
        WHERE p.laudo = %s AND p.impresso_em IS NULL AND p.excluida_em IS NULL GROUP BY p.id ORDER BY p.id
        """,
        (NOME_DO_LAUDO,),
    ).fetchall():
        # folha que já tem duas datas (de antes desta regra) não recebe mais nada: não mistura de novo
        folhas[pagina_id] = [usadas if primeiro == ultimo else capacidade, primeiro]
    da_load: dict[tuple, int] = {}  # (load, dia) -> folha onde o load já está: os lotes que chegam depois ficam juntos
    for pagina_id, load_id, dia in con.execute(
        "SELECT DISTINCT x.pagina_id, r.load_id, r.data_recebimento FROM app.recebimento_laudo x "
        "JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id WHERE x.pagina_id = ANY(%s) ORDER BY x.pagina_id",
        (list(folhas),),
    ).fetchall():
        da_load[(load_id, dia)] = pagina_id

    def vagas(pagina_id: int) -> int:
        return capacidade - folhas[pagina_id][0]

    def folha_do_dia(dia: date, precisa: int) -> int:
        """A primeira folha aberta deste dia (ou vazia) com `precisa` vagas; sem nenhuma, abre outra."""
        for pagina_id, (_, dono) in folhas.items():
            if dono in (None, dia) and vagas(pagina_id) >= precisa:
                folhas[pagina_id][1] = dia
                return pagina_id
        nova = con.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (NOME_DO_LAUDO,)).fetchone()[0]
        folhas[nova] = [0, dia]
        return nova

    por_load: dict[tuple, list[int]] = {}
    for lote_id, dia, load_id in novos:
        por_load.setdefault((dia, load_id), []).append(lote_id)
    for (dia, load_id), ids in por_load.items():
        destinos: list[int] = []
        if len(ids) <= capacidade:  # o load inteiro numa folha só
            atual = da_load.get((load_id, dia))
            pagina = atual if atual is not None and vagas(atual) >= len(ids) else folha_do_dia(dia, len(ids))
            folhas[pagina][0] += len(ids)
            destinos = [pagina] * len(ids)
        else:  # maior que uma folha: enche uma e continua na seguinte
            while len(destinos) < len(ids):
                pagina = folha_do_dia(dia, 1)
                cabem = min(vagas(pagina), len(ids) - len(destinos))
                folhas[pagina][0] += cabem
                destinos += [pagina] * cabem
        for lote_id, pagina in zip(ids, destinos):
            con.execute("INSERT INTO app.recebimento_laudo (recebimento_lote_id, pagina_id) VALUES (%s, %s)", (lote_id, pagina))
        da_load[(load_id, dia)] = destinos[0]


def _distribuir_repeticoes(con: psycopg.Connection) -> None:
    """Põe numa folha ABERTA cada repetição FQ que ainda não tem lugar (a folha finalizada nunca ganha linha). Mesma regra do dia:
    a folha do mesmo dia da análise, com vaga; sem nenhuma, abre outra. Roda depois dos lotes (a trava já foi tomada)."""
    for rep_id, dia in con.execute(
        "SELECT id, data_analise FROM app.repeticoes_fcoj WHERE recebimento_lote_id IS NOT NULL AND pagina_id IS NULL ORDER BY data_analise, id"
    ).fetchall():
        achada = con.execute(
            """
            SELECT p.id FROM app.paginas_laudo p
            WHERE p.laudo = %(n)s AND p.impresso_em IS NULL AND p.excluida_em IS NULL
              AND (SELECT count(*) FROM app.recebimento_laudo x WHERE x.pagina_id = p.id)
                  + (SELECT count(*) FROM app.repeticoes_fcoj q WHERE q.pagina_id = p.id) < %(cap)s
              AND NOT EXISTS (SELECT 1 FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id
                              WHERE x.pagina_id = p.id AND r.data_recebimento <> %(dia)s)
              AND NOT EXISTS (SELECT 1 FROM app.repeticoes_fcoj q WHERE q.pagina_id = p.id AND q.data_analise <> %(dia)s)
            ORDER BY p.id LIMIT 1
            """,
            {"n": NOME_DO_LAUDO, "cap": TABELA.linhas, "dia": dia},
        ).fetchone()
        pagina_id = achada[0] if achada else con.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (NOME_DO_LAUDO,)).fetchone()[0]
        con.execute("UPDATE app.repeticoes_fcoj SET pagina_id = %s WHERE id = %s", (pagina_id, rep_id))


def _ordem_fcoj(aberta: bool) -> str:
    """Folha em preenchimento: pela data da análise e, no empate, pela ordem de registro (11/12). Finalizada: a de antes."""
    return "b.data, b.incluido_em, l.numero, b.lote, b.rep_n, b.rid" if aberta else "b.incluido_em, b.data, l.numero, b.lote, b.rep_n"


def _linhas_fcoj(con: psycopg.Connection, pagina_id: int) -> list[dict]:
    """As linhas da folha do FCOJ, na ordem do PDF (a mesma da tela "Editar linhas"): os lotes e as repetições FQ (160), que são linhas
    normais com resultados próprios e "Repetição FQ" na Observação. `primeira` = primeira linha do load na folha: só nela o PDF escreve
    Load, Fábrica e Item; as caixas e o aviso de lote faltante saem na primeira linha de lote (não de repetição) de cada load."""
    linhas = con.execute(
        """
        WITH b AS (
            SELECT r.id AS rid, NULL::bigint AS rep_id, 0 AS rep_n, r.load_id, r.lote, r.data_recebimento AS data, x.incluido_em,
                   r.registrado_por, (SELECT jsonb_object_agg(c.analise, jsonb_build_object('sinal', c.sinal, 'valor', c.valor))
                                      FROM contagens c WHERE c.recebimento_lote_id = r.id) AS leituras
            FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id WHERE x.pagina_id = %(p)s
            UNION ALL
            SELECT r.id, q.id, q.numero, r.load_id, r.lote, q.data_analise,
                   coalesce(xl.incluido_em, q.registrado_em),  -- na ordem de registro do lote: a repetição sai logo depois dele
                   q.registrado_por, q.resultados
            FROM app.repeticoes_fcoj q JOIN recebimento_lotes r ON r.id = q.recebimento_lote_id
            LEFT JOIN app.recebimento_laudo xl ON xl.recebimento_lote_id = r.id WHERE q.pagina_id = %(p)s
        )
        SELECT l.id, l.numero, f.nome, i.codigo, b.lote, b.data, b.leituras,
               (SELECT array_agg(r2.lote) FROM recebimento_lotes r2 WHERE r2.load_id = l.id),
               coalesce(u.nome, cr.usuario), b.rid, b.rep_id, b.rep_n
        FROM b JOIN loads l ON l.id = b.load_id JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
        LEFT JOIN usuarios u ON u.id = b.registrado_por LEFT JOIN app.credenciais cr ON cr.usuario_id = b.registrado_por
        ORDER BY """ + _ordem_fcoj(laudos.folha_aberta(con, pagina_id)) + """
        """,
        {"p": pagina_id},
    ).fetchall()
    caixas: dict[int, list[int]] = {}  # load -> caixas do arquivo de contra-amostra (ainda em uso), sai uma vez na Observação
    for load_id, caixa in con.execute(
        "SELECT load_id, caixa FROM arquivo_recebimento WHERE descartado_em IS NULL AND load_id = ANY(%s) ORDER BY caixa",
        ([l[0] for l in linhas],),
    ):
        caixas.setdefault(load_id, []).append(caixa)
    saida, anterior, com_aviso = [], None, set()
    for load_id, load, fab, item, lote, recebido, leituras, todos, quem, rid, rep_id, rep_n in linhas:
        primeira = load_id != anterior
        notas = load_id not in com_aviso and not rep_id  # o "CX" e o "*" ficam na primeira linha de LOTE do load na folha
        faltam = lotes_que_faltam(todos or []) if notas else []
        obs = " · ".join(t for t in (
            repeticoes_fcoj.observacao(rep_n) if rep_id else "",
            ("CX: " + ", ".join(map(str, caixas[load_id]))) if notas and load_id in caixas else "",  # caixa: uma vez por load
            ("* " + ", ".join(map(str, faltam))) if faltam else "",  # * = lote faltante
        ) if t)
        if notas:
            com_aviso.add(load_id)
        saida.append(dict(id=rid, load=load, fab=fab or "", item=item, lote=lote, recebido=recebido, leituras=leituras or {}, obs=obs,
                          primeira=primeira, quem=quem, repeticao_id=rep_id))
        anterior = load_id
    return saida


def _gerar_laudo(con: psycopg.Connection, pagina_id: int, modelo: bytes | None) -> bytes:
    celulas, anterior, analistas = [], None, []
    for n, d in enumerate(_linhas_fcoj(con, pagina_id)):
        primeira, recebido = d["primeira"], d["recebido"]
        textos = [
            # a repetição FQ é uma linha completa: Load, Fábrica, Item e data sempre (como no papel), e a Observação "Repetição FQ"
            d["load"] if primeira or d["repeticao_id"] else "", d["fab"] if primeira or d["repeticao_id"] else "",
            d["item"] if primeira or d["repeticao_id"] else "",
            str(d["lote"]),
            recebido.strftime("%d.%m.%y") if primeira or d["repeticao_id"] or recebido != anterior else "",
            *(_texto(d["leituras"].get(cod)) or "" for cod in ANALISES),
            d["obs"],
        ]
        for i, texto in enumerate(textos):
            celulas.append(TABELA.celula(texto, n, i, centro=i != 8, tamanho=8.5))
        anterior = recebido
        nome = laudo_esterilizacao.primeiro_nome(d["quem"]) if d["quem"] else ""
        if nome and nome not in analistas:
            analistas.append(nome)
    # "Analista Responsável": quem foi escolhido para a folha (086); sem escolha, quem registrou
    if texto := nomes_laudo.no_pdf(con, NOME_DO_LAUDO, pagina_id, None, analistas):
        x0, x1, topo, base = LINHA_DO_ANALISTA
        celulas.append(laudos.Celula(texto, x0, x1, topo, base, centro=False, tamanho=12, fixo=True))  # 12 = a letra do rótulo "Analista Responsável:"
    return laudos.preencher(modelo, _demonstracao, celulas)


COLUNAS_DO_EDITOR = ("Load", "Fábrica", "Item", "Lote", "Data da análise", "C.T 48h", "B.L 72h", "B.L 120h", "Observação")


def _editor_fcoj(con: psycopg.Connection, pagina_id: int) -> list[laudo_linhas.LinhaDoLaudo]:
    saida = []
    for d in _linhas_fcoj(con, pagina_id):
        textos = [d["load"], d["fab"], d["item"], str(d["lote"]), d["recebido"].strftime("%d/%m/%Y"),
                  *(_texto(d["leituras"].get(cod)) or "" for cod in ANALISES), d["obs"]]
        if d["repeticao_id"]:
            # a Repetição FQ (160) é uma linha como as outras: Editar (data e resultados) e Excluir (Lixeira). Load, fábrica, item e lote
            # são do lote dela (se mudam, mudam no lote): por isso só os resultados abrem no Editar
            saida.append(laudo_linhas.LinhaDoLaudo(
                id=d["repeticao_id"], tipo="repeticoes_fcoj", campos=["CT", "BL72", "BL120"], data=d["recebido"],
                rotulo=f"a repetição FQ do lote {d['lote']} do load {d['load']}", textos=textos,
            ))
        else:
            saida.append(laudo_linhas.LinhaDoLaudo(
                id=d["id"], data=d["recebido"], rotulo=f"o lote {d['lote']} do load {d['load']}", textos=textos,
            ))
    return saida


# Campos que o botão "Editar" da linha abre (índices = COLUNAS_DO_EDITOR). Load, item e fábrica valem para o load inteiro
# (as mesmas regras do Recebimento: corrigir_load, 036); a Data da análise segue no "Mudar data"; Observação é calculada.
CAMPOS_DO_EDITOR_FCOJ = (
    laudo_linhas.CampoEditavel(chave="numero", rotulo="Load", coluna=0, tipo="texto"),
    laudo_linhas.CampoEditavel(chave="fabrica", rotulo="Fábrica", coluna=1, tipo="texto"),
    laudo_linhas.CampoEditavel(chave="item", rotulo="Item", coluna=2, tipo="texto"),
    laudo_linhas.CampoEditavel(chave="lote", rotulo="Lote", coluna=3, tipo="texto"),
    laudo_linhas.CampoEditavel(chave="CT", rotulo="C.T 48h", coluna=5, tipo="resultado"),
    laudo_linhas.CampoEditavel(chave="BL72", rotulo="B.L 72h", coluna=6, tipo="resultado"),
    laudo_linhas.CampoEditavel(chave="BL120", rotulo="B.L 120h", coluna=7, tipo="resultado"),
)


def _converter_campo_fcoj(campo: laudo_linhas.CampoEditavel, texto: str) -> object:
    """Texto digitado -> o que app.laudo_editar_linha espera. Resultado: a mesma regra do lançamento (0 vira "<10", "<10" e ">N"
    ficam como digitados); vazio = limpar (continua vazio, nunca 0). Texto: aparado; fábrica em maiúsculas."""
    texto = texto.strip()
    if campo.tipo == "resultado":
        if not texto:
            return None
        sinal, valor = _resultado_ufc(texto)
        return {"sinal": sinal, "valor": valor}
    if not texto:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f"{campo.rotulo}: não pode ficar vazio.")
    if campo.chave == "fabrica":
        return texto.upper()
    return texto


laudos.registrar(
    laudos.Laudo(
        editor=laudo_linhas.EditorDeLinhas(
            tipo="recebimento_lotes", colunas=COLUNAS_DO_EDITOR, listar=_editor_fcoj,
            campos=CAMPOS_DO_EDITOR_FCOJ, converter=_converter_campo_fcoj,
            exclusao="tira a linha do laudo e manda o lote (com as leituras dele) para a Lixeira; some também da tela Recebimento",
        ),
        nome=NOME_DO_LAUDO, titulo="Recebimento de FCOJ", modelo=NOME_DO_LAUDO, capacidade=TABELA.linhas,
        contar_sql="""
            WITH pg AS (SELECT %s::bigint AS id)
            SELECT count(*), min(d), max(d) FROM (
                SELECT r.data_recebimento AS d FROM app.recebimento_laudo x JOIN recebimento_lotes r ON r.id = x.recebimento_lote_id
                WHERE x.pagina_id = (SELECT id FROM pg)
                UNION ALL
                SELECT q.data_analise FROM app.repeticoes_fcoj q WHERE q.pagina_id = (SELECT id FROM pg)
            ) t
        """,
        gerar=_gerar_laudo, aceitar_modelo=modelo_deitado_valido, preparar=distribuir_lotes, traco=TABELA,
    )
)


# --- Laudo do Recebimento NFC (073): o mesmo papel e o mesmo modelo do FCOJ, em folhas próprias ----------------------
# Decidido pelo Danyllo em 25/10 (rumo-do-app.md, "Laudos automáticos"): o que muda é o item 129. Uma linha por lote e tipo
# (fresh/past); a data de cada linha; C.T e B.L como lidos na placa (o multiplicado fica no banco); na Observação o tipo e
# a diluição ("past 10¹", "fresh 10³").

NOME_DO_LAUDO_NFC = "recebimento-nfc"


def _diluicao(n: int) -> str:
    return f"10^{n}"  # sempre o mesmo estilo (antes 10^0 misturava com 10¹, 10², 10³)


def distribuir_lotes_nfc(con: psycopg.Connection, desde: date | None = None) -> None:
    """Põe nas folhas, na ordem do recebimento, as linhas do NFC que ainda não têm lugar (a mesma trava do FCOJ)."""
    con.execute("SELECT pg_advisory_xact_lock(60, hashtext(%s))", (NOME_DO_LAUDO_NFC,))
    inicio = desde or con.execute(
        "SELECT min(r.data_recebimento) FROM app.recebimento_nfc_laudo x JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id"
    ).fetchone()[0] or _hoje(con) - timedelta(days=DIAS_PARA_TRAS)
    for (linha_id,) in con.execute(
        """
        SELECT r.id FROM recebimento_nfc r
        WHERE r.data_recebimento >= %s AND NOT EXISTS (SELECT 1 FROM app.recebimento_nfc_laudo x WHERE x.recebimento_nfc_id = r.id)
        ORDER BY r.data_recebimento, r.load_id, r.lote, r.amostra DESC, r.id
        """,
        (inicio,),
    ).fetchall():
        con.execute(
            "INSERT INTO app.recebimento_nfc_laudo (recebimento_nfc_id, pagina_id) VALUES (%s, %s)",
            (linha_id, laudos.pagina_com_vaga(con, NOME_DO_LAUDO_NFC)),
        )
    reorganizar_folhas_nfc(con)


def reorganizar_folhas_nfc(con: psycopg.Connection) -> None:
    """Pedido de 11/12: as linhas saem ordenadas pela data da análise, mesmo digitadas fora de ordem. As folhas EM PREENCHIMENTO
    se refazem: todas as linhas delas, na ordem (data, depois a ordem de registro), enchem as folhas abertas de 15 em 15. Folha
    finalizada nunca é tocada. Só muda de folha a linha que precisa (e só quando a ordem mudou)."""
    abertas = [
        i for (i,) in con.execute(
            "SELECT id FROM app.paginas_laudo WHERE laudo = %s AND impresso_em IS NULL AND excluida_em IS NULL ORDER BY id FOR UPDATE",
            (NOME_DO_LAUDO_NFC,),
        )
    ]
    if len(abertas) < 1:
        return
    for n, (linha_id, atual) in enumerate(
        con.execute(
            """
            SELECT x.recebimento_nfc_id, x.pagina_id FROM app.recebimento_nfc_laudo x
            JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id JOIN loads l ON l.id = r.load_id
            WHERE x.pagina_id = ANY(%s) ORDER BY """ + _ordem_nfc(True),
            (abertas,),
        ).fetchall()
    ):
        destino = abertas[min(n // TABELA.linhas, len(abertas) - 1)]
        if destino != atual:
            con.execute("UPDATE app.recebimento_nfc_laudo SET pagina_id = %s WHERE recebimento_nfc_id = %s", (destino, linha_id))


def _ordem_nfc(aberta: bool) -> str:
    return (
        "r.data_recebimento, x.incluido_em, l.numero, r.lote, r.amostra DESC, r.id" if aberta
        else "x.incluido_em, r.data_recebimento, l.numero, r.lote, r.amostra DESC"
    )


def _gerar_laudo_nfc(con: psycopg.Connection, pagina_id: int, modelo: bytes | None) -> bytes:
    linhas = con.execute(
        """
        SELECT l.id, l.numero, f.nome, i.codigo, r.lote, r.amostra, r.diluicao, r.data_recebimento,
               (SELECT jsonb_object_agg(c.analise, jsonb_build_object('sinal', c.sinal, 'valor', CASE WHEN c.sinal = '<' THEN c.valor ELSE c.valor_lido END))  -- "<" sai pelo final (<10, <100): o 0 digitado
                FROM contagens_nfc c WHERE c.recebimento_nfc_id = r.id),
               coalesce(u.nome, cr.usuario)
        FROM app.recebimento_nfc_laudo x JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id
        JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
        LEFT JOIN usuarios u ON u.id = r.registrado_por LEFT JOIN app.credenciais cr ON cr.usuario_id = r.registrado_por
        WHERE x.pagina_id = %s ORDER BY """ + _ordem_nfc(laudos.folha_aberta(con, pagina_id)) + """
        """,
        (pagina_id,),
    ).fetchall()
    celulas, anterior, analistas = [], None, []
    for n, (load_id, load, fab, item, lote, amostra, diluicao, recebido, leituras, quem) in enumerate(linhas):
        primeira = load_id != anterior
        leituras = leituras or {}
        textos = [
            load if primeira else "", (fab or "") if primeira else "", item if primeira else "", str(lote),
            recebido.strftime("%d.%m.%y"),
            *(_texto(leituras.get(cod)) or "" for cod in ANALISES),
            f"{amostra} {_diluicao(diluicao)}",
        ]
        for i, texto in enumerate(textos):
            celulas.append(TABELA.celula(texto, n, i, centro=i != 8, tamanho=8.5))
        anterior = load_id
        nome = laudo_esterilizacao.primeiro_nome(quem) if quem else ""
        if nome and nome not in analistas:
            analistas.append(nome)
    if texto := nomes_laudo.no_pdf(con, NOME_DO_LAUDO_NFC, pagina_id, None, analistas):
        x0, x1, topo, base = LINHA_DO_ANALISTA
        celulas.append(laudos.Celula(texto, x0, x1, topo, base, centro=False, tamanho=12, fixo=True))  # 12 = a letra do rótulo "Analista Responsável:"
    return laudos.preencher(modelo, _demonstracao, celulas)


def _editor_nfc(con: psycopg.Connection, pagina_id: int) -> list[laudo_linhas.LinhaDoLaudo]:
    saida = []
    for rid, load, fab, item, lote, amostra, diluicao, recebido, leituras in con.execute(
        """
        SELECT r.id, l.numero, f.nome, i.codigo, r.lote, r.amostra, r.diluicao, r.data_recebimento,
               (SELECT jsonb_object_agg(c.analise, jsonb_build_object('sinal', c.sinal, 'valor', CASE WHEN c.sinal = '<' THEN c.valor ELSE c.valor_lido END))
                FROM contagens_nfc c WHERE c.recebimento_nfc_id = r.id)
        FROM app.recebimento_nfc_laudo x JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id
        JOIN loads l ON l.id = r.load_id JOIN itens i ON i.id = l.item_id LEFT JOIN fabricas f ON f.id = l.fabrica_id
        WHERE x.pagina_id = %s ORDER BY """ + _ordem_nfc(laudos.folha_aberta(con, pagina_id)),
        (pagina_id,),
    ).fetchall():
        leituras = leituras or {}
        saida.append(laudo_linhas.LinhaDoLaudo(
            id=rid, data=recebido, rotulo=f"o lote {lote} ({amostra}) do load {load}",
            textos=[load, fab or "", item, str(lote), recebido.strftime("%d/%m/%Y"),
                    *(_texto(leituras.get(cod)) or "" for cod in ANALISES), f"{amostra} {_diluicao(diluicao)}"],
        ))
    return saida


laudos.registrar(
    laudos.Laudo(
        editor=laudo_linhas.EditorDeLinhas(
            tipo="recebimento_nfc", colunas=COLUNAS_DO_EDITOR, listar=_editor_nfc,
            exclusao="tira a linha do laudo e manda o lote NFC (com as leituras dele) para a Lixeira; some também da tela Recebimento NFC",
        ),
        nome=NOME_DO_LAUDO_NFC, titulo="Recebimento NFC", modelo=NOME_DO_LAUDO, capacidade=TABELA.linhas,
        contar_sql="""
            SELECT count(*), min(r.data_recebimento), max(r.data_recebimento)
            FROM app.recebimento_nfc_laudo x JOIN recebimento_nfc r ON r.id = x.recebimento_nfc_id WHERE x.pagina_id = %s
        """,
        gerar=_gerar_laudo_nfc, aceitar_modelo=modelo_deitado_valido, preparar=distribuir_lotes_nfc, traco=TABELA,
    )
)
