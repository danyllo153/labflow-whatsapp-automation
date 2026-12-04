"""Tanquinhos de FCOJ (Bomba 0 a 5, com Swab opcional em cada uma): registrar, ler e laudo.

Pedidos P18 e P19 do Danyllo e as correções de 02/12/2026 (tarefa C19; tabelas da migration 124). O Swab SRK NÃO é tela à
parte: é a marca "Swab" de cada bomba, dentro da tela Tanquinhos de FCOJ (menu Análises FCOJ, com Recebimento e Embarque FCOJ).

Regras:
- uma coleta tem a data e as bombas marcadas (botões Bomba 0 a 5, como na Água do processo); cada bomba pode ter "Swab";
- resultados por bomba: C.T 48h, B.L 72h e B.L 120h (números, nunca negativos). Eles chegam em dias diferentes: o app só
  preenche o que está vazio e nunca troca um valor já gravado;
- situação por alerta e ação: o C.T 48h compara com o C.T e cada B.L com o B.L dos limites do Tanquinho; na bomba com Swab
  valem os limites do Swab SRK. Os limites estão em app.limites_fcoj_micro, com VIGÊNCIA (vale da data em diante; a amostra é
  avaliada pelo limite que valia na data da coleta). Nenhum número está no código nem no repositório: o Admin digita em
  Admin › Limites (C20). Sem limite cadastrado a situação é "sem limite" e a tela não pinta verde nem vermelho;
- passou do limite = maior que o valor (igual não passa), como na água de consumo;
- laudo "tanquinhos-fcoj" no modelo do Recebimento FCOJ (como o Recebimento NFC): uma linha por bomba marcada, Load, Fábrica e
  Item em branco, Lote "B Ø", "B I"... "B V", a data só na primeira linha da coleta, C.T 48h, B.L 72h e B.L 120h, e na
  Observação só a palavra "SWAB" na bomba com Swab;
- quem registra: Admin e Analista (registrar_analise); quem vê: todos menos o Coletor.
"""

from datetime import date, timedelta
from decimal import Decimal
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, Field, StrictFloat, StrictInt, StrictStr

from labflow_api import laudo_esterilizacao, laudos, nomes_laudo
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_aguas import _hoje
from labflow_api.rotas_analise_recebimento import (
    LINHA_DO_ANALISTA,
    NOME_DO_LAUDO as MODELO_DO_RECEBIMENTO,
    TABELA,
    _demonstracao,
    _resultado_ufc,
    modelo_deitado_valido,
)
from labflow_api.rotas_paginas import _barrar_coletor

roteador = APIRouter(prefix="/fcoj-micro", tags=["FCOJ: tanquinhos"])

NOME_DO_LAUDO = "tanquinhos-fcoj"
Situacao = Literal["sem_limite", "ok", "alerta", "acao", "pendente"]
LOTES = ("B Ø", "B I", "B II", "B III", "B IV", "B V")  # Bomba 0 a 5 na coluna Lote do laudo
MAX_LINHAS = 40  # coletas mostradas na tela (as mais novas)
MAX_VALOR = 9_999_999_999  # numeric(12, 2)
DIAS_PARA_TRAS = 400
MAX_TEXTO = 20  # tamanho máximo do que se digita num resultado

# a ordem de gravidade: o resumo da linha é o pior dos parâmetros
GRAVIDADE = {"pendente": -1, "sem_limite": 0, "ok": 1, "alerta": 2, "acao": 3}


# --- limites -----------------------------------------------------------------------------------------------------------

Historico = dict[tuple[str, str], list[tuple[date, Decimal]]]  # (parametro, nivel) -> [(vigência, valor)] da mais antiga à mais nova


def limites_da_analise(con: psycopg.Connection, analise: str) -> Historico:
    historico: Historico = {}
    for parametro, nivel, vigencia, valor in con.execute(
        "SELECT parametro, nivel, vigencia, valor FROM app.limites_fcoj_micro WHERE analise = %s ORDER BY vigencia", (analise,)
    ).fetchall():
        historico.setdefault((parametro, nivel), []).append((vigencia, valor))
    return historico


def limite_em(historico: Historico, parametro: str, nivel: str, dia: date) -> Decimal | None:
    """O valor que valia no dia: o da vigência mais recente que não é depois do dia. Nenhum, se ainda não havia."""
    valor = None
    for vigencia, v in historico.get((parametro, nivel), []):
        if vigencia <= dia:
            valor = v
    return valor


def classificar(valor: Decimal | None, alerta: Decimal | None, acao: Decimal | None, sinal: str | None = None) -> Situacao:
    """Sem resultado: pendente. Sem nenhum limite: sem_limite (a tela não pinta). Senão, passou da ação, passou do alerta ou ok.
    "<N" (menor que N, vindo da planilha importada) nunca passa de limite nenhum."""
    if valor is None:
        return "pendente"
    if alerta is None and acao is None:
        return "sem_limite"
    if sinal == "<":
        return "ok"
    if sinal == ">":  # ">N" é maior que N: já passa de um limite que seja N
        if acao is not None and valor >= acao:
            return "acao"
        if alerta is not None and valor >= alerta:
            return "alerta"
        return "ok"
    if acao is not None and valor > acao:
        return "acao"
    if alerta is not None and valor > alerta:
        return "alerta"
    return "ok"


def resumo(situacoes: list[Situacao]) -> Situacao:
    lidas = [s for s in situacoes if s != "pendente"]
    return max(lidas, key=GRAVIDADE.__getitem__) if lidas else "pendente"


def _texto(situacao: Situacao, swab: bool) -> str:
    if situacao == "acao":
        return "Passou do limite" if swab else "Passou da ação"
    return {"sem_limite": "Sem limite cadastrado", "ok": "Dentro do limite", "alerta": "Alerta", "pendente": "Sem resultado"}[situacao]


# --- modelos -----------------------------------------------------------------------------------------------------------


class Bomba(BaseModel):
    id: int | None = None  # None na prévia
    bomba: int
    nome: str  # "Bomba 0"
    lote: str  # "B Ø" (o do laudo)
    swab: bool
    ct48: float | None = None
    bl72: float | None = None
    bl120: float | None = None
    ct48_sinal: str | None = None  # "<" ou ">" só nas importadas da planilha (None = valor exato)
    bl72_sinal: str | None = None
    bl120_sinal: str | None = None
    importada: bool = False
    ct_situacao: Situacao
    bl72_situacao: Situacao
    bl120_situacao: Situacao
    situacao: Situacao
    texto: str  # "Dentro do limite", "Alerta", "Passou da ação", "Passou do limite" (Swab), "Sem limite cadastrado"...


class Coleta(BaseModel):
    id: int | None = None
    coletado_em: date
    registrado_por: str | None = None
    bombas: list[Bomba]


class Lista(BaseModel):
    pode_lancar: bool
    pode_exportar: bool = False
    tem_limites: bool  # false = ainda ninguém cadastrou limite (a tela avisa e não pinta nada)
    coletas: list[Coleta]  # a mais nova primeiro


class BombaMarcada(BaseModel):
    bomba: int = Field(ge=0, le=5)
    swab: bool = False


class NovaColeta(BaseModel):
    coletado_em: date
    bombas: list[BombaMarcada] = Field(min_length=1, max_length=6)
    previa: bool = True  # true só mostra o que vai para o banco; false grava


# sem booleano (true virava 1.0); o tamanho do texto é conferido em _ler, para a mensagem de erro nunca ecoar texto enorme
ValorLido = StrictStr | StrictFloat | StrictInt | None


class Resultados(BaseModel):
    """Cada campo: número ("12", "1,5") ou com sinal ("<10", "> 300"). Texto com sinal vem da mesma regra do resto do app."""

    ct48: ValorLido = None
    bl72: ValorLido = None
    bl120: ValorLido = None


def _ler(valor: str | float | None, swab: bool = False) -> tuple[str | None, Decimal | None]:
    """(sinal, valor) pela regra comum `_resultado` (<N, >N, =N ou só N); None se o campo veio vazio. Recusa texto e negativo."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None, None
    if len(str(valor)) > MAX_TEXTO:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Resultado inválido. Use <1, um número ou >300.")
    sinal, numero = _resultado_ufc(str(valor), swab)
    if numero > MAX_VALOR:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Resultado grande demais.")
    return sinal, _decimal(numero)


# --- leitura -----------------------------------------------------------------------------------------------------------


def _decimal(n: float | None) -> Decimal | None:
    return None if n is None else Decimal(str(n)).quantize(Decimal("0.01"))


def _sinal(s: str | None) -> str | None:
    return s if s in ('<', '>') else None  # "=" é o valor exato: a tela não mostra sinal


def _bomba(hist_tanquinho: Historico, hist_swab: Historico, id_: int | None, bomba: int, swab: bool, dia: date,
           ct48: Decimal | None, bl72: Decimal | None, bl120: Decimal | None,
           sinais: tuple[str | None, str | None, str | None] = (None, None, None), importada: bool = False) -> Bomba:
    hist = hist_swab if swab else hist_tanquinho  # com Swab marcado valem os limites do Swab SRK
    ct = lambda: (limite_em(hist, "ct", "alerta", dia), limite_em(hist, "ct", "acao", dia))  # noqa: E731
    bl = lambda: (limite_em(hist, "bl", "alerta", dia), limite_em(hist, "bl", "acao", dia))  # noqa: E731
    s_ct, s72, s120 = classificar(ct48, *ct(), sinais[0]), classificar(bl72, *bl(), sinais[1]), classificar(bl120, *bl(), sinais[2])
    geral = resumo([s_ct, s72, s120])
    f = lambda d: None if d is None else float(d)  # noqa: E731
    return Bomba(
        id=id_, bomba=bomba, nome=f"Bomba {bomba}", lote=LOTES[bomba], swab=swab, ct48=f(ct48), bl72=f(bl72), bl120=f(bl120),
        ct48_sinal=_sinal(sinais[0]), bl72_sinal=_sinal(sinais[1]), bl120_sinal=_sinal(sinais[2]), importada=importada,
        ct_situacao=s_ct, bl72_situacao=s72, bl120_situacao=s120, situacao=geral, texto=_texto(geral, swab),
    )


def _lista(con: psycopg.Connection, pessoa: PessoaLogada) -> Lista:
    h_t, h_s = limites_da_analise(con, "tanquinho"), limites_da_analise(con, "swab_srk")
    coletas: dict[int, Coleta] = {}
    for tid, dia, quem, bid, bomba, swab, c, b72, b120, s_c, s_72, s_120, importada in con.execute(
        """
        SELECT t.id, t.coletado_em, u.nome, b.id, b.bomba, b.swab, b.ct48, b.bl72, b.bl120,
               b.ct48_sinal, b.bl72_sinal, b.bl120_sinal, (t.importacao_id IS NOT NULL)
        FROM (SELECT * FROM app.tanquinhos_fcoj ORDER BY coletado_em DESC, id DESC LIMIT %s) t
        JOIN app.tanquinhos_bombas b ON b.tanquinho_id = t.id LEFT JOIN usuarios u ON u.id = t.registrado_por
        ORDER BY t.coletado_em DESC, t.id DESC, b.bomba
        """,
        (MAX_LINHAS,),
    ).fetchall():
        coleta = coletas.setdefault(tid, Coleta(id=tid, coletado_em=dia, registrado_por=quem, bombas=[]))
        coleta.bombas.append(_bomba(h_t, h_s, bid, bomba, swab, dia, c, b72, b120, (s_c, s_72, s_120), importada))
    return Lista(pode_lancar=pode(pessoa.cargo, "registrar_analise"), pode_exportar=pode(pessoa.cargo, "imprimir_exportar"), tem_limites=bool(h_t or h_s), coletas=list(coletas.values()))


@roteador.get("/tanquinhos", response_model=Lista)
def ver(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)) -> Lista:
    _barrar_coletor(pessoa)
    return _lista(con, pessoa)


# --- registrar e completar ---------------------------------------------------------------------------------------------


def _conferir_data(con: psycopg.Connection, dia: date) -> None:
    hoje = _hoje(con)
    if dia > hoje:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da coleta não pode ser no futuro.")
    if (hoje - dia).days > DIAS_PARA_TRAS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da coleta está muito antiga. Confira o ano.")


@roteador.post("/tanquinhos", response_model=Coleta)
def registrar(
    pedido: NovaColeta,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Coleta:
    _barrar_coletor(pessoa)
    marcadas = sorted(pedido.bombas, key=lambda b: b.bomba)
    if len({b.bomba for b in marcadas}) != len(marcadas):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Bomba repetida.")
    _conferir_data(con, pedido.coletado_em)
    h_t, h_s = limites_da_analise(con, "tanquinho"), limites_da_analise(con, "swab_srk")
    ids: list[int | None] = [None] * len(marcadas)
    tid = None
    if not pedido.previa:
        tid = con.execute(
            "INSERT INTO app.tanquinhos_fcoj (coletado_em, registrado_por) VALUES (%s, %s) RETURNING id",
            (pedido.coletado_em, pessoa.usuario_id),
        ).fetchone()[0]
        ids = [
            con.execute(
                "INSERT INTO app.tanquinhos_bombas (tanquinho_id, bomba, swab) VALUES (%s, %s, %s) RETURNING id",
                (tid, b.bomba, b.swab),
            ).fetchone()[0]
            for b in marcadas
        ]
    return Coleta(
        id=tid, coletado_em=pedido.coletado_em, registrado_por=pessoa.nome,
        bombas=[_bomba(h_t, h_s, i, b.bomba, b.swab, pedido.coletado_em, None, None, None) for i, b in zip(ids, marcadas)],
    )


@roteador.put("/tanquinhos/bombas/{bomba_id}", response_model=Lista)
def completar(
    bomba_id: int,
    pedido: Resultados,
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Lista:
    """Preenche o que ainda está vazio (C.T 48h, B.L 72h ou B.L 120h lido depois). Valor já gravado não se troca por aqui."""
    _barrar_coletor(pessoa)
    achada = con.execute("SELECT swab FROM app.tanquinhos_bombas WHERE id = %s", (bomba_id,)).fetchone()
    swab = bool(achada and achada[0])  # bomba com Swab: 0 vira "<1" (sem Swab, "<10")
    lidos = [_ler(v, swab) for v in (pedido.ct48, pedido.bl72, pedido.bl120)]
    if all(n is None for _, n in lidos):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Preencha o resultado que falta.")
    atual = con.execute("SELECT ct48, bl72, bl120 FROM app.tanquinhos_bombas WHERE id = %s FOR UPDATE", (bomba_id,)).fetchone()
    if atual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bomba não encontrada.")
    novos = [n for _, n in lidos]
    if any(n is not None and a is not None for n, a in zip(novos, atual)):
        raise HTTPException(status.HTTP_409_CONFLICT, "Esse resultado já foi registrado. Para trocar, peça a correção ao Admin.")
    con.execute(
        "UPDATE app.tanquinhos_bombas SET "
        "ct48_sinal = CASE WHEN ct48 IS NULL AND %s::numeric IS NOT NULL THEN %s ELSE ct48_sinal END, "
        "bl72_sinal = CASE WHEN bl72 IS NULL AND %s::numeric IS NOT NULL THEN %s ELSE bl72_sinal END, "
        "bl120_sinal = CASE WHEN bl120 IS NULL AND %s::numeric IS NOT NULL THEN %s ELSE bl120_sinal END, "
        "ct48 = coalesce(ct48, %s), bl72 = coalesce(bl72, %s), bl120 = coalesce(bl120, %s), "
        "lido_por = %s, lido_em = clock_timestamp() WHERE id = %s",
        (novos[0], lidos[0][0], novos[1], lidos[1][0], novos[2], lidos[2][0], *novos, pessoa.usuario_id, bomba_id),
    )
    return _lista(con, pessoa)


# --- laudo: "Laudo de Análises Microbiológicas – Recebimento", o mesmo modelo, em folhas próprias ----------------------


def distribuir_bombas(con: psycopg.Connection) -> None:
    """Põe nas folhas as linhas (bombas) que ainda não têm lugar. Uma coleta fica inteira na mesma folha e uma folha tem
    uma data só (a mesma regra do recebimento); sem folha aberta com vaga, abre outra."""
    con.execute("SELECT pg_advisory_xact_lock(60, hashtext(%s))", (NOME_DO_LAUDO,))
    novas: dict[tuple[date, int], list[int]] = {}
    for dia, tid, bid in con.execute(
        """
        SELECT t.coletado_em, t.id, b.id FROM app.tanquinhos_bombas b JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
        WHERE t.importacao_id IS NULL AND NOT EXISTS (SELECT 1 FROM app.tanquinhos_laudo x WHERE x.bomba_id = b.id)
        ORDER BY t.coletado_em, t.id, b.bomba
        """
    ).fetchall():
        novas.setdefault((dia, tid), []).append(bid)
    if not novas:
        return
    folhas: dict[int, list] = {}  # id -> [linhas usadas, dia da folha (None = vazia)]
    for pagina_id, usadas, primeiro, ultimo in con.execute(
        """
        SELECT p.id, count(x.bomba_id), min(t.coletado_em), max(t.coletado_em)
        FROM app.paginas_laudo p LEFT JOIN app.tanquinhos_laudo x ON x.pagina_id = p.id
        LEFT JOIN app.tanquinhos_bombas b ON b.id = x.bomba_id LEFT JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
        WHERE p.laudo = %s AND p.impresso_em IS NULL AND p.excluida_em IS NULL GROUP BY p.id ORDER BY p.id
        """,
        (NOME_DO_LAUDO,),
    ).fetchall():
        folhas[pagina_id] = [usadas if primeiro == ultimo else TABELA.linhas, primeiro]
    for (dia, _), ids in novas.items():
        pagina = next((i for i, (usadas, dono) in folhas.items() if dono in (None, dia) and TABELA.linhas - usadas >= len(ids)), None)
        if pagina is None:
            pagina = con.execute("INSERT INTO app.paginas_laudo (laudo) VALUES (%s) RETURNING id", (NOME_DO_LAUDO,)).fetchone()[0]
            folhas[pagina] = [0, dia]
        folhas[pagina][0] += len(ids)
        folhas[pagina][1] = dia
        for bid in ids:
            con.execute("INSERT INTO app.tanquinhos_laudo (bomba_id, pagina_id) VALUES (%s, %s)", (bid, pagina))


def _numero(n: Decimal | None, sinal: str | None = None) -> str:
    """O número como o analista digitou: "12", "1,5", "<10" (o sinal "=" não se imprime)."""
    if n is None:
        return ""
    texto = str(int(n)) if n == int(n) else str(n.normalize()).replace(".", ",")
    return texto if sinal in (None, "=") else f"{sinal}{texto}"


def _gerar_laudo(con: psycopg.Connection, pagina_id: int, modelo: bytes | None) -> bytes:
    linhas = con.execute(
        """
        SELECT t.id, t.coletado_em, b.bomba, b.swab, b.ct48, b.bl72, b.bl120, coalesce(u.nome, cr.usuario),
               b.ct48_sinal, b.bl72_sinal, b.bl120_sinal
        FROM app.tanquinhos_laudo x JOIN app.tanquinhos_bombas b ON b.id = x.bomba_id JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id
        LEFT JOIN usuarios u ON u.id = t.registrado_por LEFT JOIN app.credenciais cr ON cr.usuario_id = t.registrado_por
        WHERE x.pagina_id = %s ORDER BY t.coletado_em, t.id, b.bomba
        """,
        (pagina_id,),
    ).fetchall()
    celulas, anterior, analistas = [], None, []
    for n, (tid, dia, bomba, swab, ct48, bl72, bl120, quem, s_ct, s_72, s_120) in enumerate(linhas):
        textos = [
            "", "", "",  # Load, Fábrica e Item ficam em branco
            LOTES[bomba],
            dia.strftime("%d.%m.%y") if tid != anterior else "",  # a data só na primeira linha da coleta
            _numero(ct48, s_ct), _numero(bl72, s_72), _numero(bl120, s_120),
            "SWAB" if swab else "",
        ]
        for i, texto in enumerate(textos):
            celulas.append(TABELA.celula(texto, n, i, centro=i != 8, tamanho=8.5))
        anterior = tid
        nome = laudo_esterilizacao.primeiro_nome(quem) if quem else ""
        if nome and nome not in analistas:
            analistas.append(nome)
    if texto := nomes_laudo.no_pdf(con, NOME_DO_LAUDO, pagina_id, None, analistas):
        x0, x1, topo, base = LINHA_DO_ANALISTA
        celulas.append(laudos.Celula(texto, x0, x1, topo, base, centro=False, tamanho=12, fixo=True))
    return laudos.preencher(modelo, _demonstracao, celulas)


laudos.registrar(
    laudos.Laudo(
        nome=NOME_DO_LAUDO, titulo="Tanquinhos de FCOJ", modelo=MODELO_DO_RECEBIMENTO, capacidade=TABELA.linhas,
        contar_sql="""
            SELECT count(*), min(t.coletado_em), max(t.coletado_em)
            FROM app.tanquinhos_laudo x JOIN app.tanquinhos_bombas b ON b.id = x.bomba_id
            JOIN app.tanquinhos_fcoj t ON t.id = b.tanquinho_id WHERE x.pagina_id = %s
        """,
        gerar=_gerar_laudo, aceitar_modelo=modelo_deitado_valido, preparar=distribuir_bombas, traco=TABELA,
    )
)
