"""Os apps de análise da Fase E, passos E3 a E8: tanques, testes, drops, embarque, NFC recebido e desvios.

Spec: rumo-do-app.md, "Fase E"; 07-app-pwa.md §5.2. Tarefa: APP-061. Cada gravação chama a MESMA função do banco que o bot
chama (042 a 047, PB12 a PB17; permissão na 069), com a mesma regra, as mesmas recusas e, quando a função tem, a mesma
prévia ("o que vai ser criado") antes do Confirmar. Aqui ficam só as listas do que falta fazer (para marcar na tela) e a
tradução da tela para os parâmetros das funções.
"""

import re
from datetime import date, timedelta
from typing import Any, Literal

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from psycopg.rows import dict_row
from psycopg.types.json import Jsonb
from pydantic import BaseModel, Field, model_validator

from labflow_api import desvios_do_app
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.destinos_analises import HOWARD, TAB_INDIVIDUAL, RegraDestino, analises_extras
from labflow_api.montagem_navio import TanqueRevisao, quantidade_nao_nfc, sugerir_compostas
from labflow_api.permissoes import exigir
from labflow_api.rotas_admin import _recusa_do_banco
from labflow_api.rotas_analise_recebimento import LIBERA, LIMITE, PRAZO, _chamar, _faixas, _grupos, _hoje, _lotes, _resultado, _resultado_ufc

roteador = APIRouter(prefix="/analises", tags=["apps de análise (Fase E)"])


class Gravacao(BaseModel):
    """A resposta da função do banco: o texto pronto (o mesmo do bot) e os números para a tela."""

    ok: bool = True
    previa: bool = False
    texto: str
    dados: dict[str, Any] = {}


def _resposta(r: dict, previa: bool, texto: str | None = None) -> Gravacao:
    return Gravacao(ok=r.get("ok", True), previa=r.get("previa", previa), texto=texto or r.get("texto", ""), dados=r)


def _com_caixa_do_arquivo(con: psycopg.Connection, g: Gravacao, navio: str) -> Gravacao:
    """Acrescenta à resposta de um registro de navio a caixa do arquivo (a próxima livre da faixa do navio) ou o aviso claro de
    faixa cheia / navio sem faixa (migration 115). O registro nunca é impedido: o aviso só diz o que fazer."""
    info = con.execute("SELECT arquivo_caixa_do_navio(%s)", (navio,)).fetchone()[0]
    if info.get("texto"):
        g.texto = f"{g.texto} {info['texto']}".strip()
        g.dados = {**g.dados, "caixa_arquivo": info}
    return g


def _tanques(texto: str) -> list[str]:
    """"1C, 2P 3S" -> ["1C", "2P", "3S"]."""
    tanques = [t.upper() for t in re.split(r"[,;\s]+", texto.strip()) if t]
    if not tanques:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Diga os tanques (ex.: 44, 45 ou 1C, 2P).")
    return tanques


def _ids(ids: list[int]) -> list[int]:
    if not ids:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Marque pelo menos um item.")
    return ids


# --- E3: tanques terra e navios (042) ---------------------------------------------------------------------------------


class Coleta(BaseModel):
    origem: Literal["terra", "navio"]
    navio: str = Field(default="", max_length=40)  # "NAVIO TESTE 1"
    tanques: str = Field(max_length=200)
    data: date
    coletado_por: str = Field(default="", max_length=60)
    previa: bool = True
    # N13: a coleta NOVA de tanque terra diz se é "previa" ou "definitivo" (este com a viagem do navio de destino)
    tipo_tt: Literal["previa", "definitivo"] | None = None
    viagem_id: int | None = None
    # migration 145: navio que vai embarcar (ainda sem revisão) + viagem digitada (até 20 caracteres; o servidor confere de novo)
    destino_navio_id: int | None = None
    destino_viagem: str | None = Field(default=None, max_length=200)


@roteador.post("/tanques/coleta", response_model=Gravacao)
def registrar_coleta(
    pedido: Coleta, pessoa: PessoaLogada = Depends(exigir("registrar_coleta")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    from labflow_api.rotas_tanques_navio import definir_tipo_da_coleta_terra, exigir_revisao_do_navio, gravar_tipo_da_coleta_terra

    tanques = _tanques(pedido.tanques)
    if pedido.origem == "navio":
        exigir_revisao_do_navio(con, pedido.navio)
    destino = (
        definir_tipo_da_coleta_terra(con, pedido.tipo_tt, pedido.viagem_id, pedido.destino_navio_id, pedido.destino_viagem)
        if pedido.origem == "terra"
        else None
    )
    valores = (pessoa.usuario_id, pedido.origem, pedido.navio, tanques, pedido.data, pedido.coletado_por or None, pedido.previa)
    if pedido.origem == "terra" and not pedido.previa:
        try:
            with con.transaction():
                r = con.execute("SELECT registrar_coleta(%s, %s, %s, %s, %s, %s, %s)", valores).fetchone()[0]
                gravar_tipo_da_coleta_terra(con, pessoa, sorted({t.upper() for t in tanques}), pedido.data, pedido.tipo_tt, destino)
        except psycopg.errors.RaiseException as erro:
            raise _recusa_do_banco(erro) from None
        return _resposta(r, False)
    r = _chamar(con, "SELECT registrar_coleta(%s, %s, %s, %s, %s, %s, %s)", valores)
    g = _resposta(r, pedido.previa)
    return _com_caixa_do_arquivo(con, g, pedido.navio) if pedido.origem == "navio" and pedido.navio.strip() else g


class AnaliseDeTanque(BaseModel):
    origem: Literal["terra", "navio"]
    navio: str = Field(default="", max_length=40)
    tanques: str = Field(max_length=200)
    frasco: Literal["Normal", "Stress"]
    data: date
    previa: bool = True


@roteador.post("/tanques/analise", response_model=Gravacao)
def registrar_analise(
    pedido: AnaliseDeTanque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    navio = pedido.navio if pedido.origem == "navio" else None  # sem navio = tanque de terra
    r = _chamar(
        con, "SELECT registrar_analise(%s, %s, %s, %s, %s, %s)",
        (pessoa.usuario_id, navio, _tanques(pedido.tanques), pedido.frasco, pedido.data, pedido.previa),
    )
    return _resposta(r, pedido.previa)


class LeituraPendente(BaseModel):
    analise_id: int
    etapa: Literal["pre", "final"]
    origem: str
    tanque: str
    navio: str | None
    frasco: str
    analise: str  # "C.T 48h", "B.L 72h"...
    prevista: date
    situacao: str  # "Atrasado" | "Vence hoje"
    pode_placas: bool  # a pré-leitura do C.T não existe


@roteador.get("/tanques/leituras", response_model=list[LeituraPendente])
def leituras_pendentes(
    busca: str = Query(default="", max_length=40),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[LeituraPendente]:
    """As leituras de tanque que já venceram (até hoje) e ninguém fez: o que o analista marca ou digita as placas."""
    hoje = _hoje(con)
    termo = busca.strip()
    return [
        LeituraPendente(
            analise_id=a, etapa="pre" if et == "Pré-leitura" else "final", origem=o, tanque=t, navio=n, frasco=f,
            analise=lr, prevista=p, situacao="Atrasado" if p < hoje else "Vence hoje", pode_placas=True,
        )
        for a, et, o, t, n, f, lr, p in con.execute(
            """
            SELECT analise_id, etapa, origem, tanque, navio, frasco, linha_relatorio, prevista FROM bi.leituras_nfc
            WHERE NOT lida AND prevista <= %(hoje)s
              AND (%(termo)s = '' OR tanque ILIKE %(parecido)s OR coalesce(navio, '') ILIKE %(parecido)s)
            ORDER BY prevista, navio NULLS FIRST, tanque, analise_id, etapa DESC
            LIMIT 300
            """,
            {"hoje": hoje, "termo": termo, "parecido": f"%{termo}%"},
        )
    ]


class ItemLeitura(BaseModel):
    analise_id: int
    etapa: Literal["pre", "final"]


class ItemOk(ItemLeitura):
    nao_ok: bool = False  # só na pré-leitura: "Não OK" sem número (a leitura conta como feita)


class Concluir(BaseModel):
    itens: list[ItemOk] = Field(min_length=1, max_length=200)


class ColetasDoDia(BaseModel):
    data: date
    pessoa: str
    alvo: str = ""  # o tanque (terra) ou o navio (navio): o painel empilha as barras por ele (27/10)
    n: int


@roteador.get("/tanques/coletas", response_model=list[ColetasDoDia])
def coletas_dos_tanques(
    origem: Literal["terra", "navio"] = "terra",
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[ColetasDoDia]:
    """Coletas do último ano por dia, quem coletou e tanque (terra) ou navio: o painel agrupa por semana, mês ou pessoa e
    empilha por tanque ou navio (pedido de 27/10)."""
    linhas = con.execute(
        """
        SELECT data_coleta, coalesce(registrado_por, '-'), CASE WHEN origem = 'Navio' THEN coalesce(navio, '-') ELSE tanque END, count(*)
        FROM bi.coletas
        WHERE origem = %s AND data_coleta > %s
        GROUP BY 1, 2, 3 ORDER BY 1, 2, 3
        """,
        ["Terra" if origem == "terra" else "Navio", _hoje(con) - timedelta(days=365)],
    ).fetchall()
    return [ColetasDoDia(data=d, pessoa=p, alvo=a, n=n) for d, p, a, n in linhas]


RECUSA_FINAL_SEM_RESULTADO = "A leitura final de B.L e de Psicrotróficos pede o resultado: digite as placas (ex.: <1, <1, 2)."


def exigir_resultado_na_final(con: psycopg.Connection, itens: list[dict]) -> None:
    """Pré-leitura de B.L e de Psicrotróficos aceita só o OK; a leitura final dos dois pede o resultado (placas). Recusa o OK da
    final de B.L/Psicrotróficos que ainda não tem as 3 placas gravadas. C.T não muda (a final dele é a única leitura)."""
    ids = sorted({int(i["analise_id"]) for i in itens if i.get("etapa") == "final"})
    if not ids:
        return
    sem = con.execute(
        """
        SELECT 1 FROM analises a
        WHERE a.id = ANY(%s) AND a.sub_analise IN ('BL', 'WORT')
          AND (SELECT count(*) FROM leituras_placas p WHERE p.analise_id = a.id AND p.etapa = 'final') < 3
        LIMIT 1
        """,
        (ids,),
    ).fetchone()
    if sem:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, RECUSA_FINAL_SEM_RESULTADO)


@roteador.post("/tanques/leituras/concluir", response_model=Gravacao)
def concluir_leituras(
    pedido: Concluir, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    itens = [i.model_dump() for i in pedido.itens]
    if any(i["nao_ok"] and i["etapa"] != "pre" for i in itens):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, RECUSA_FINAL_SEM_RESULTADO)  # Não OK sem número só na pré
    exigir_resultado_na_final(con, itens)
    return _resposta(_chamar(con, "SELECT concluir_leitura(%s, %s)", (pessoa.usuario_id, Jsonb(itens))), False)


class ItemPlacas(ItemLeitura):
    placas: str = Field(max_length=40)  # "<1, <1, 2"


class Placas(BaseModel):
    itens: list[ItemPlacas] = Field(min_length=1, max_length=100)
    previa: bool = True


def _tres_placas(texto: str) -> list[dict]:
    partes = [p for p in re.split(r"[,;/\s]+", texto.strip()) if p]
    if len(partes) != 3:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, f'Diga as 3 placas (ex.: <1, <1, 2), não "{texto.strip()}".')
    placas = []
    for n, p in enumerate(partes, start=1):
        sinal, valor = _resultado(p)
        placas.append({"placa": n, "sinal": sinal, "valor": valor})
    return placas


@roteador.post("/tanques/placas", response_model=Gravacao)
def lancar_placas(
    pedido: Placas, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    itens = [{"analise_id": i.analise_id, "etapa": i.etapa, "placas": _tres_placas(i.placas)} for i in pedido.itens]
    return _resposta(_chamar(con, "SELECT lancar_placas(%s, %s, %s)", (pessoa.usuario_id, Jsonb(itens), pedido.previa)), pedido.previa)


# --- E4: compostas, TAB, Coliformes e Howard (043) --------------------------------------------------------------------


class TestePendente(BaseModel):
    teste_id: int
    teste: str  # TAB | Coliformes
    alvo: str  # "Load 43669 · #87 (1-5)" ou "NAVIO TESTE 1 L1 F2 · #12"
    status: str
    proxima: str  # "espalhar" | "ler" | "confirmar" | "resultado do lote"
    prevista: date | None
    situacao: str
    lote_aberto: bool  # Coliformes aberto por lote (o resultado é do lote)


@roteador.get("/testes/pendentes", response_model=list[TestePendente])
def testes_pendentes(
    busca: str = Query(default="", max_length=40),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[TestePendente]:
    """TAB e Coliformes que não acabaram, com a próxima ação de cada um (a mesma regra da teste_acao)."""
    termo = busca.strip()
    linhas = con.execute(
        """
        SELECT t.id, initcap(lower(t.tipo)), coalesce(nullif(b.load_ou_tanque, ''), '') AS ref, b.composta, b.lotes, t.status,
               coalesce(t.confirmacao_prevista, t.leitura_prevista, t.espalhar_prevista), b.situacao, t.teste_pai_id IS NOT NULL,
               (SELECT r.lote FROM recebimento_lotes r WHERE r.id = t.recebimento_lote_id)
        FROM testes t LEFT JOIN bi.testes b ON b.teste_id = t.id
        WHERE t.tipo IN ('TAB', 'COLIFORMES') AND t.status <> 'Concluída'
          AND NOT (t.tipo = 'COLIFORMES' AND t.teste_pai_id IS NULL AND t.status = 'Em confirmação')
          AND (%(termo)s = '' OR coalesce(b.load_ou_tanque, '') ILIKE %(parecido)s OR coalesce(b.composta::text, '') = %(termo)s)
        ORDER BY 7 NULLS LAST, t.tipo, t.id
        LIMIT 300
        """,
        {"termo": termo, "parecido": f"%{termo}%"},
    ).fetchall()
    proximas = {"No caldo": "espalhar", "Incubada": "ler", "Estriada": "ler", "Em confirmação": "confirmar"}
    saida = []
    for id_, tipo, ref, composta, lotes, st, prevista, situacao, filho, lote in linhas:
        alvo = " · ".join(x for x in (ref, f"#{composta}" if composta else "", f"({lotes})" if lotes else "", f"lote {lote}" if lote else "") if x)
        proxima = "resultado do lote" if filho else proximas.get(st, st.lower())
        saida.append(TestePendente(teste_id=id_, teste=tipo, alvo=alvo or f"teste {id_}", status=st, proxima=proxima,
                                   prevista=prevista, situacao=situacao or "", lote_aberto=filho))
    return saida


class AcaoDeTeste(BaseModel):
    acao: Literal["espalhar", "confirmar", "negativos", "resultado", "abrir"]
    tipo: Literal["TAB", "COLIFORMES"]
    ids: list[int] = Field(max_length=200)
    resultado: Literal["Positivo", "Negativo"] | None = None


@roteador.post("/testes/acao", response_model=Gravacao)
def acao_de_teste(
    pedido: AcaoDeTeste, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Uma etapa em lote ("espalhei todos", "todos negativos"): a tela mostra a lista marcada e só o Confirmar chama aqui."""
    r = _chamar(
        con, "SELECT teste_acao(%s, %s, %s, %s, %s, NULL)",
        (pessoa.usuario_id, pedido.acao, pedido.tipo, _ids(pedido.ids), pedido.resultado),
    )
    return _resposta(r, False)


class CompostaSemTeste(BaseModel):
    composta_id: int
    alvo: str
    criada_em: date
    pede: bool = True  # a composta pede esse teste (a regra abaixo); com todas=true vêm também as que não pedem
    editavel: bool = False  # composta do recebimento (tem load): dá para corrigir os lotes (POST /analises/recebimento-fcoj/compostas/{id}/lotes)
    lotes: str = ""  # "17-21": o que vai pré-preenchido na edição


# O que cada composta pede (27/10): o recebimento segue a regra do banco (104: TAB em toda composta; Coliformes na primeira
# composta de cada load, já que feito o de uma as outras não pedem, e em toda composta da COL); o embarque, o que o analista
# marcou ao criar a composta (app.compostas_testes, 081). Composta do embarque sem marca (as de antes): Coliformes pela 104,
# Howard sim, TAB não.
PEDE_O_TESTE = {
    "TAB": "(c.embarque_id IS NULL OR coalesce(p.tab, false))",
    "COLIFORMES": """(CASE WHEN c.embarque_id IS NOT NULL THEN coalesce(p.coliformes, c.coliformes_obrigatorio)
                           ELSE c.coliformes_obrigatorio AND (coalesce(fb.nome, '') = 'COL' OR NOT EXISTS (
                               SELECT 1 FROM compostas c2 JOIN testes t2 ON t2.composta_id = c2.id AND t2.tipo = 'COLIFORMES'
                               WHERE c2.load_id = c.load_id)) END)""",
    "HOWARD": "(c.embarque_id IS NOT NULL AND coalesce(p.howard, true))",
}

COMPOSTAS_SEM_TESTE_SQL = """
SELECT * FROM (SELECT c.id, coalesce('Load ' || l.numero, n.nome || ' ' || n.viagem || ' L' || e.linha || ' F' || e.fase),
       (c.criada_em AT TIME ZONE 'America/Sao_Paulo')::date,
       (SELECT array_agg(coalesce(r.lote, a.numero) ORDER BY coalesce(r.lote, a.numero)) FROM composta_lotes cl
        LEFT JOIN recebimento_lotes r ON r.id = cl.recebimento_lote_id
        LEFT JOIN embarque_amostras a ON a.id = cl.embarque_amostra_id WHERE cl.composta_id = c.id),
       {pede}, c.load_id IS NOT NULL AND c.embarque_id IS NULL
FROM compostas c LEFT JOIN loads l ON l.id = c.load_id LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
LEFT JOIN embarques e ON e.id = c.embarque_id LEFT JOIN navios n ON n.id = e.navio_id
LEFT JOIN app.compostas_testes p ON p.composta_id = c.id
WHERE c.criada_em >= now() - interval '60 days' AND (%(tipo)s <> 'HOWARD' OR c.embarque_id IS NOT NULL)
  AND NOT EXISTS (SELECT 1 FROM testes t WHERE t.composta_id = c.id AND t.tipo = %(tipo)s)
  AND NOT EXISTS (SELECT 1 FROM public.compostas_ocultas o WHERE o.composta_id = c.id AND o.tipo = %(tipo)s)  -- 146: folha e análises apagadas
  AND (%(todas)s OR {pede})
ORDER BY c.id DESC LIMIT 200) ultimas
ORDER BY 3, 2, 1  -- criação (a mais antiga primeiro), depois o load e o número da composta; o LIMIT pega as 200 mais novas
"""


def compostas_a_fazer(con: psycopg.Connection, tipo: str, todas: bool = False) -> list[CompostaSemTeste]:
    pede = PEDE_O_TESTE[tipo]
    linhas = con.execute(COMPOSTAS_SEM_TESTE_SQL.format(pede=pede), {"tipo": tipo, "todas": todas}).fetchall()
    return [CompostaSemTeste(composta_id=i, alvo=f"{alvo} · #{i}" + (f" ({_faixas(lotes)})" if lotes else ""), criada_em=d, pede=pd,
                           editavel=ed, lotes=_faixas(lotes) if lotes and ed else "")
            for i, alvo, d, lotes, pd, ed in linhas]


@roteador.get("/testes/compostas", response_model=list[CompostaSemTeste])
def compostas_sem_teste(
    tipo: Literal["TAB", "COLIFORMES", "HOWARD"] = Query(...),
    todas: bool = Query(default=False),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[CompostaSemTeste]:
    """Compostas dos últimos 60 dias sem esse teste que PEDEM o teste (Howard: só as do embarque); todas=true traz também
    as que não pedem (para uma exceção), com pede=false."""
    return compostas_a_fazer(con, tipo, todas)


class TanqueTerraSemTab(BaseModel):
    coleta_id: int
    tanque: str
    data_coleta: date
    alvo: str  # "Tanque terra · TQ 12 · coleta 14/12"


@roteador.get("/testes/tanques-terra", response_model=list[TanqueTerraSemTab])
def tanques_terra_sem_tab(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[TanqueTerraSemTab]:
    """Tanques de terra coletados (últimos 60 dias) que ainda não têm TAB: pendentes desde o dia em que a coleta foi registrada
    (159). A regra é a do bot: o TAB do tanque é por coleta (tanque + data), uma linha de testes com coleta_id."""
    linhas = con.execute(
        """
        SELECT c.id, c.tanque, c.data_coleta FROM coletas c
        WHERE c.origem = 'terra' AND c.data_coleta >= (now() AT TIME ZONE 'America/Sao_Paulo')::date - 60
          AND NOT EXISTS (SELECT 1 FROM testes t WHERE t.tipo = 'TAB' AND t.coleta_id = c.id)
        ORDER BY c.data_coleta, length(c.tanque), c.tanque, c.id LIMIT 200
        """
    ).fetchall()
    return [TanqueTerraSemTab(coleta_id=i, tanque=t, data_coleta=d, alvo=f"Tanque terra · TQ {t} · coleta {d:%d/%m}") for i, t, d in linhas]


class TesteFeito(BaseModel):
    tipo: Literal["TAB", "COLIFORMES"]
    composta_ids: list[int] = Field(default_factory=list, max_length=200)
    coleta_ids: list[int] = Field(default_factory=list, max_length=200)  # tanques terra (só no TAB)
    data: date
    previa: bool = True


@roteador.post("/testes/feito", response_model=Gravacao)
def teste_feito(
    pedido: TesteFeito, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    if pedido.coleta_ids and pedido.tipo != "TAB":
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Tanque terra só tem TAB.")
    if not pedido.coleta_ids:
        r = _chamar(
            con, "SELECT teste_feito(%s, %s, %s, %s, %s)",
            (pessoa.usuario_id, pedido.tipo, _ids(pedido.composta_ids), pedido.data, pedido.previa),
        )
        return _resposta(r, pedido.previa)
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data do TAB dos tanques não pode ser no futuro.")
    # compostas e tanques terra na mesma gravação: tudo ou nada (uma transação só)
    try:
        with con.transaction():
            rc = (
                con.execute("SELECT teste_feito(%s, %s, %s, %s, %s)", (pessoa.usuario_id, pedido.tipo, _ids(pedido.composta_ids), pedido.data, pedido.previa)).fetchone()[0]
                if pedido.composta_ids else None
            )
            rt = con.execute(
                "SELECT tab_tanques_feito(%s, %s, %s, %s)", (pessoa.usuario_id, _ids(pedido.coleta_ids), pedido.data, pedido.previa)
            ).fetchone()[0]
    except psycopg.errors.RaiseException as erro:
        raise _recusa_do_banco(erro) from None
    except (psycopg.errors.UniqueViolation, psycopg.errors.LockNotAvailable):
        raise HTTPException(status.HTTP_409_CONFLICT, "Outra pessoa acabou de iniciar esse TAB. Atualize a tela.") from None
    if rc is None:
        return _resposta(rt, pedido.previa)
    texto = f"{rc.get('texto', '')} {rt.get('texto', '')}".strip()
    return _resposta({**rc, "tanques": rt, "criados": [*rc.get("criados", []), *rt.get("criados", [])]}, pedido.previa, texto)


class Howard(BaseModel):
    composta_id: int
    percentual: int = Field(ge=0, le=100)
    data: date | None = None  # data da análise; sem valor = hoje em São Paulo (o banco recusa futura)


@roteador.post("/testes/howard", response_model=Gravacao)
def howard(
    pedido: Howard, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    if pedido.percentual % 2:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O Howard é par: cada campo positivo de 50 vale 2%.")
    r = _chamar(
        con, "SELECT teste_howard(%s, %s, %s, %s)", (pessoa.usuario_id, pedido.composta_id, pedido.percentual, pedido.data)
    )
    return _resposta(r, False)


# --- E5: drops (044) --------------------------------------------------------------------------------------------------


class DropPendente(BaseModel):
    drop_id: int
    drop: str  # D5 | D10 | D15
    origem: str
    tanque: str
    navio: str | None
    data_coleta: date
    prevista: date
    situacao: str


class DesvioDeDrop(BaseModel):
    desvio_id: int
    drop: str
    origem: str
    tanque: str
    navio: str | None
    aberto_em: date
    prazo: date | None
    situacao: str


class Drops(BaseModel):
    pendentes: list[DropPendente]
    desvios: list[DesvioDeDrop]


@roteador.get("/drops", response_model=Drops)
def drops(
    busca: str = Query(default="", max_length=40),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Drops:
    """Os drops que venceram e não foram concluídos, e os desvios de drop abertos (esperando a leitura em 7, 13 e 25 °C)."""
    hoje, termo = _hoje(con), busca.strip()
    filtro = {"hoje": hoje, "termo": termo, "parecido": f"%{termo}%"}
    pendentes = [
        DropPendente(drop_id=i, drop=d, origem=o, tanque=t, navio=n, data_coleta=c, prevista=p, situacao=s)
        for i, d, o, t, n, c, p, s in con.execute(
            """
            SELECT drop_id, drop, origem, tanque, navio, data_coleta, prevista, situacao FROM bi.drops
            WHERE NOT concluido AND prevista <= %(hoje)s
              AND (%(termo)s = '' OR tanque ILIKE %(parecido)s OR coalesce(navio, '') ILIKE %(parecido)s)
            ORDER BY prevista, navio NULLS FIRST, tanque, drop LIMIT 300
            """,
            filtro,
        )
    ]
    desvios = [
        DesvioDeDrop(desvio_id=i, drop=d, origem=o, tanque=t, navio=n, aberto_em=a, prazo=p, situacao=s)
        for i, d, o, t, n, a, p, s in con.execute(
            """
            SELECT desvio_id, drop, origem, tanque, navio, data_abertura, prazo, situacao FROM bi.desvios
            WHERE tipo = 'Drop' AND status <> 'Concluído'
              AND (%(termo)s = '' OR tanque ILIKE %(parecido)s OR coalesce(navio, '') ILIKE %(parecido)s)
            ORDER BY prazo NULLS LAST, desvio_id LIMIT 200
            """,
            filtro,
        )
    ]
    return Drops(pendentes=pendentes, desvios=desvios)


class ConcluirDrops(BaseModel):
    ids: list[int] = Field(max_length=300)
    previa: bool = True


@roteador.post("/drops/concluir", response_model=Gravacao)
def concluir_drops(
    pedido: ConcluirDrops, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    r = _chamar(
        con, "SELECT concluir_drops(%s, %s, NULL, NULL, NULL, %s)", (pessoa.usuario_id, _ids(pedido.ids), pedido.previa)
    )
    return _resposta(r, pedido.previa)


class AbrirDesvioDeDrop(BaseModel):
    drop_id: int


@roteador.post("/drops/desvio", response_model=Gravacao)
def abrir_desvio_drop(
    pedido: AbrirDesvioDeDrop, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    return _resposta(_chamar(con, "SELECT abrir_desvio_drop(%s, %s)", (pessoa.usuario_id, pedido.drop_id)), False)


class FecharDesvioDeDrop(BaseModel):
    temperaturas: list[Literal[7, 13, 25]] = Field(max_length=3)  # onde confirmou; vazio = não confirmou


@roteador.post("/drops/desvio/{desvio_id}/fechar", response_model=Gravacao)
def fechar_desvio_drop(
    desvio_id: int, pedido: FecharDesvioDeDrop, pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    r = _chamar(con, "SELECT fechar_desvio_drop(%s, %s, %s)", (pessoa.usuario_id, desvio_id, sorted(set(pedido.temperaturas))))
    if isinstance(r, dict) and r.get("ok"):
        desvios_do_app.sincronizar(con)  # laudo e linha do Histórico de desvios, na hora (153)
    return _resposta(r, False)


# --- E6: embarque FCOJ (045; C.T/B.L por amostra pela lancar_contagem da 040) -----------------------------------------


class Embarque(BaseModel):
    navio: str = Field(max_length=40)
    linha: int = Field(ge=1, le=9)  # N09: Linha e Fase de 1 a 9 (registro antigo fora disso continua abrindo e leva composta)
    fase: int = Field(ge=1, le=9)
    load: str = Field(max_length=60)  # "43783" ou vários (102): "43783/43784"
    item: str = Field(max_length=60)  # um por load, na mesma ordem, ou um só para todos
    amostras: str = Field(max_length=200)  # "1-5"
    data: date
    previa: bool = True


def sem_ponto_de_milhar(texto: str) -> str:
    """"43.865/43.866" -> "43865/43866" (a revisão do navio escreve load e item com ponto de milhar; o banco guarda só letras e
    números). Só tira o ponto entre dígitos seguido de exatamente 3 dígitos; "1.5" e qualquer outro sinal continuam recusados."""
    return re.sub(r"(?<=\d)\.(?=\d{3}(?!\d))", "", texto)


def _varios(texto: str) -> str:
    """"43783, 43784" ou "43783 43784" vira "43783/43784", como a registrar_embarque (102) entende. Tira o ponto de milhar."""
    return "/".join(p for p in re.split(r"[\s,;/]+", sem_ponto_de_milhar(texto).strip()) if p)


@roteador.post("/embarque/registrar", response_model=Gravacao)
def registrar_embarque(
    pedido: Embarque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data do embarque não pode ser depois de hoje.")
    r = _chamar(
        con, "SELECT registrar_embarque(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
        (pessoa.usuario_id, pedido.navio, pedido.linha, pedido.fase, _varios(pedido.load), _varios(pedido.item), _lotes(pedido.amostras),
         pedido.data, pedido.previa),
    )
    return _com_caixa_do_arquivo(con, _resposta(r, pedido.previa), pedido.navio)


class CompostasDoEmbarque(BaseModel):
    navio: str = Field(max_length=40)
    linha: int = Field(ge=1, le=99)
    fase: int = Field(ge=1, le=99)
    grupos: str = Field(default="", max_length=300)  # "(1-3)(4-5)": uma composta por parêntese
    previa: bool = True
    # o que as compostas de `grupos` vão fazer (27/10; app.compostas_testes): ficam esperando essas análises
    tab: bool = False
    coliformes: bool = True
    howard: bool = False
    # 149 (TAB individual): "1-12" cria UMA composta de TAB por amostra listada (só TAB), na mesma gravação dos `grupos`
    # (Coliformes/Howard em grupos de até 5, nas MESMAS amostras). Vale preencher só um dos dois campos.
    tab_1x1: str = Field(default="", max_length=300)


ANALISES = ("TAB", "COLIFORMES", "HOWARD")


class CompostasSugeridas(BaseModel):
    grupos: list[str]  # ["1-5", "6-10"]: faixas de amostras (A1 a A5...); com analise=TAB: uma por amostra ["1", "2", ...]
    texto: str  # "(1-5)(6-10)", o formato que o campo Compostas aceita
    analise: str = "COLIFORMES"  # a análise para a qual são as amostras sem composta (149)
    individual: bool = False  # true: uma composta por amostra (TAB 1x1)


def _amostras_sem_composta(con: psycopg.Connection, navio: str, linha: int, fase: int, analise: str) -> list[int]:
    """Números das amostras do embarque que ainda NÃO estão em composta que faça essa análise (149: a mesma amostra pode estar em
    uma composta de TAB 1x1 e em outra de Coliformes/Howard em grupos)."""
    return [
        n for (n,) in con.execute(
            """
            SELECT a.numero FROM embarque_amostras a JOIN embarques e ON e.id = a.embarque_id JOIN navios n ON n.id = e.navio_id
            WHERE n.nome || ' ' || n.viagem = %s AND e.linha = %s AND e.fase = %s
              AND NOT EXISTS (SELECT 1 FROM composta_lotes cl WHERE cl.embarque_amostra_id = a.id AND %s = ANY (composta_analises(cl.composta_id)))
            ORDER BY a.numero
            """,
            (navio.strip(), linha, fase, analise),
        ).fetchall()
    ]


def _grupos_de_5(numeros: list[int]) -> list[str]:
    return [_faixas([int(x) for x in g]) for g in sugerir_compostas([TanqueRevisao(tanque=str(n)) for n in numeros])]


@roteador.get("/embarque/compostas-sugeridas", response_model=CompostasSugeridas)
def compostas_sugeridas(
    navio: str = Query(max_length=40),
    linha: int = Query(ge=1, le=99),
    fase: int = Query(ge=1, le=99),
    analise: Literal["TAB", "COLIFORMES", "HOWARD"] = Query(default="COLIFORMES"),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> CompostasSugeridas:
    """N10: as amostras do embarque que ainda não estão em composta DESSA análise, em grupos de 5 na ordem (sugestão: a pessoa ajusta e
    confirma). `analise=TAB` devolve uma por amostra (TAB individual, 149); o padrão COLIFORMES é o comportamento de sempre."""
    numeros = _amostras_sem_composta(con, navio, linha, fase, analise)
    if analise == "TAB":
        faixas = [str(n) for n in numeros]
    else:
        faixas = _grupos_de_5(numeros)
    return CompostasSugeridas(grupos=faixas, texto="".join(f"({f})" for f in faixas), analise=analise, individual=analise == "TAB")


class SugestaoDaRevisao(BaseModel):
    encontrada: bool  # achou a viagem, a revisão atual e pelo menos um tanque FCOJ dessa linha e fase
    tab: bool = False
    howard: bool = False
    tab_destinos: list[str] = []
    howard_destinos: list[str] = []
    esperadas: int | None = None  # amostras FCOJ que a revisão prevê para esta linha e fase (toneladas / 200 para cima, até 5 por tanque)
    registradas: int = 0  # amostras já registradas no embarque (navio + linha + fase)
    texto: str = ""  # "Sugerido pela revisão: TAB (destino X), Howard (destino EUA)"
    # 149: com destino de TAB individual, os dois conjuntos de compostas (as amostras podem estar nos dois):
    tab_1x1: list[str] = []  # amostras registradas ainda sem composta de TAB, uma por composta: ["1", "2", ...]
    texto_tab_1x1: str = ""  # "(1)(2)(3)": o que vai em `tab_1x1` do POST /embarque/compostas
    grupos_coliformes_howard: list[str] = []  # amostras registradas ainda sem composta de Coliformes, em grupos de 5: ["1-5", "6-10"]
    texto_grupos: str = ""  # "(1-5)(6-10)": o que vai em `grupos`


def _viagem_do_texto(con: psycopg.Connection, texto: str) -> int | None:
    """"NAVIO TESTE 190" (como o embarque guarda: nome + viagem) -> id da viagem do cadastro novo (nome atual ou antigo; zeros à esquerda
    da viagem não contam)."""
    partes = texto.strip().upper().rsplit(" ", 1)
    if len(partes) != 2:
        return None
    nome, viagem = partes[0].strip(), re.sub(r"^0+(?=.)", "", partes[1])
    achado = con.execute(
        """SELECT v.id FROM app.navio_viagens v
           WHERE regexp_replace(v.viagem, '^0+(?=.)', '') = %(viagem)s
             AND (v.navio_id IN (SELECT id FROM app.navios_nossos WHERE nome = %(nome)s)
                  OR v.navio_id IN (SELECT navio_id FROM app.navio_nomes WHERE nome = %(nome)s))
           ORDER BY v.id LIMIT 1""",
        {"nome": nome, "viagem": viagem},
    ).fetchone()
    return achado[0] if achado else None


def _numero_da_linha(linha: str | None) -> int | None:
    m = re.fullmatch(r"L?0*(\d+)", (linha or "").strip(), re.IGNORECASE)
    return int(m.group(1)) if m else None


class ViagemDoTexto(BaseModel):
    navio_id: int | None = None
    viagem_id: int | None = None


@roteador.get("/embarque/viagem-do-texto", response_model=ViagemDoTexto)
def viagem_do_texto(
    navio: str = Query(max_length=60),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ViagemDoTexto:
    """"NAVIO TESTE 190" (como o embarque guarda) -> o navio e a viagem do cadastro novo, para a tela manter o seletor escolhido."""
    vid = _viagem_do_texto(con, navio)
    if vid is None:
        return ViagemDoTexto()
    achado = con.execute("SELECT navio_id FROM app.navio_viagens WHERE id = %s", (vid,)).fetchone()
    if achado is None:  # a viagem sumiu entre as duas consultas (excluída agora): 404 em vez de 500
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Viagem não encontrada.")
    return ViagemDoTexto(navio_id=achado[0], viagem_id=vid)


@roteador.get("/embarque/sugestao-analises", response_model=SugestaoDaRevisao)
def sugestao_analises_do_embarque(
    navio: str = Query(max_length=60),
    linha: int = Query(ge=1, le=99),
    fase: int = Query(ge=1, le=99),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> SugestaoDaRevisao:
    """TAB e Howard sugeridos pelos destinos dos tanques FCOJ da revisão atual que enchem esta linha e fase (a mesma regra da revisão e da
    Previsão: destino com TAB individual pede TAB; destino do grupo EUA pede Howard). Coliformes segue a regra de sempre. Só sugere: quem
    decide é a pessoa, ao marcar as compostas."""
    vazio = SugestaoDaRevisao(encontrada=False)
    viagem_id = _viagem_do_texto(con, navio)
    if viagem_id is None:
        return vazio
    tanques = con.cursor(row_factory=dict_row).execute(
        """SELECT t.linha, t.item, t.toneladas, d.nome AS destino_nome, d.grupo AS destino_grupo, d.tab_individual AS destino_tab
           FROM app.navio_revisoes r JOIN app.navio_revisao_tanques t ON t.revisao_id = r.id
           LEFT JOIN app.navio_destinos d ON d.id = t.destino_id
           WHERE r.viagem_id = %s AND r.atual AND NOT t.vazio AND t.fase = %s ORDER BY t.id""",
        (viagem_id, fase),
    ).fetchall()
    tab: list[str] = []
    howard: list[str] = []
    achou = False
    esperadas = 0
    for t in tanques:
        if _numero_da_linha(t["linha"]) != linha:
            continue
        regra = RegraDestino(grupo=t["destino_grupo"], tab_individual=bool(t["destino_tab"])) if t["destino_nome"] else None
        extras = analises_extras(regra, t["item"])
        if not extras:  # NFC: sem análise extra
            continue
        achou = True
        esperadas += quantidade_nao_nfc(t["toneladas"])  # a mesma regra que monta as amostras do navio e a Previsão
        if TAB_INDIVIDUAL in extras and t["destino_nome"] not in tab:
            tab.append(t["destino_nome"])
        if HOWARD in extras and t["destino_nome"] not in howard:
            howard.append(t["destino_nome"])
    if not achou:
        return vazio
    partes = []
    if tab:
        partes.append(f"TAB ({', '.join(tab)})")
    if howard:
        partes.append(f"Howard ({', '.join(howard)})")
    texto = f"Sugerido pela revisão: {', '.join(partes)}." if partes else ""
    registradas = con.execute(
        """SELECT count(*) FROM embarque_amostras a JOIN embarques e ON e.id = a.embarque_id JOIN navios n ON n.id = e.navio_id
           WHERE n.nome || ' ' || n.viagem = %s AND e.linha = %s AND e.fase = %s""",
        (navio.strip(), linha, fase),
    ).fetchone()[0]
    tab_1x1: list[str] = []
    grupos: list[str] = []
    if tab:  # destino com TAB individual: TAB 1 por amostra e Coliformes (e Howard) em grupos de 5, nas mesmas amostras
        tab_1x1 = [str(n) for n in _amostras_sem_composta(con, navio, linha, fase, "TAB")]
        grupos = _grupos_de_5(_amostras_sem_composta(con, navio, linha, fase, "COLIFORMES"))
    return SugestaoDaRevisao(encontrada=True, tab=bool(tab), howard=bool(howard), tab_destinos=tab, howard_destinos=howard,
                              esperadas=esperadas or None, registradas=registradas, texto=texto,
                              tab_1x1=tab_1x1, texto_tab_1x1="".join(f"({x})" for x in tab_1x1),
                              grupos_coliformes_howard=grupos, texto_grupos="".join(f"({x})" for x in grupos))


@roteador.post("/embarque/compostas", response_model=Gravacao)
def compostas_do_embarque(
    pedido: CompostasDoEmbarque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    """Cria as compostas do embarque. Desde a 149 a mesma amostra pode estar em compostas de análises DIFERENTES (TAB 1x1 e Coliformes/Howard em
    grupos de 5); só é recusada a amostra que já está em outra composta com a MESMA análise. `grupos` e `tab_1x1` entram juntos, na mesma
    transação: se um falhar, nenhum é criado."""
    conjuntos: list[tuple[list[list[int]], bool, bool, bool]] = []
    if pedido.grupos.strip():
        conjuntos.append((_grupos(pedido.grupos), pedido.tab, pedido.coliformes, pedido.howard))
    if pedido.tab_1x1.strip():
        individuais = [[n] for n in sorted(set(_lotes(pedido.tab_1x1)))]
        conjuntos.append((individuais, True, False, False))
    if not conjuntos:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Diga as amostras de cada composta (grupos) ou as do TAB individual (tab_1x1).")
    if len(conjuntos) == 2 and pedido.tab and {n for g in conjuntos[0][0] for n in g} & {g[0] for g in conjuntos[1][0]}:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Uma amostra não pode estar em duas compostas de TAB: tire o TAB dos grupos ou da lista 1x1.")
    resultados: list[dict] = []
    textos: list[str] = []
    with con.transaction():
        for grupos, tab, coliformes, howard in conjuntos:
            r = _chamar(
                con, "SELECT criar_compostas_embarque_analises(%s, %s, %s, %s, %s, %s, %s, %s, %s)",
                (pessoa.usuario_id, pedido.navio, pedido.linha, pedido.fase, Jsonb(grupos), pedido.previa, tab, coliformes, howard),
            )
            marcas = [nome for nome, sim in (("TAB", tab), ("Coliformes", coliformes), ("Howard", howard)) if sim]
            textos.append(r.get("texto", "") + f"\nVão esperar: {', '.join(marcas) if marcas else 'nenhuma análise'}.")
            resultados.append(r)
    if len(resultados) == 1:
        return _resposta(resultados[0], pedido.previa, textos[0])
    ids = [i for r in resultados for i in (r.get("ids") or [])]
    dados = {"ok": True, "previa": pedido.previa, "ids": ids, "criadas": len(ids), "conjuntos": resultados}
    return _resposta(dados, pedido.previa, "\n".join(textos))


def _marcar_testes(con: psycopg.Connection, composta_id: int, tab: bool, coliformes: bool, howard: bool, quem: int) -> None:
    con.execute(
        """INSERT INTO app.compostas_testes (composta_id, tab, coliformes, howard, marcado_por) VALUES (%s, %s, %s, %s, %s)
           ON CONFLICT (composta_id) DO UPDATE SET tab = EXCLUDED.tab, coliformes = EXCLUDED.coliformes, howard = EXCLUDED.howard,
               marcado_por = EXCLUDED.marcado_por, marcado_em = clock_timestamp()""",
        (composta_id, tab, coliformes, howard, quem),
    )


class TestesDaComposta(BaseModel):
    composta_id: int
    alvo: str  # "NAVIO TESTE 1 L1 F2 · #12 (1-3)"
    criada_em: date
    tab: bool
    coliformes: bool
    howard: bool
    feitos: list[str]  # os testes que já começaram: "TAB", "Coliformes", "Howard"


@roteador.get("/embarque/compostas-recentes", response_model=list[TestesDaComposta])
def compostas_recentes_do_embarque(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[TestesDaComposta]:
    """As compostas do embarque dos últimos 30 dias, com o que cada uma vai fazer (para marcar ou desmarcar)."""
    linhas = con.execute(
        """
        SELECT c.id, n.nome || ' ' || n.viagem || ' L' || e.linha || ' F' || e.fase, (c.criada_em AT TIME ZONE 'America/Sao_Paulo')::date,
               (SELECT array_agg(a.numero ORDER BY a.numero) FROM composta_lotes cl JOIN embarque_amostras a ON a.id = cl.embarque_amostra_id
                WHERE cl.composta_id = c.id),
               coalesce(p.tab, false), coalesce(p.coliformes, c.coliformes_obrigatorio), coalesce(p.howard, true),
               (SELECT array_agg(DISTINCT t.tipo) FROM testes t WHERE t.composta_id = c.id)
        FROM compostas c JOIN embarques e ON e.id = c.embarque_id JOIN navios n ON n.id = e.navio_id
        LEFT JOIN app.compostas_testes p ON p.composta_id = c.id
        WHERE c.criada_em >= now() - interval '30 days'
        ORDER BY c.id DESC LIMIT 100
        """
    ).fetchall()
    nomes = {"TAB": "TAB", "COLIFORMES": "Coliformes", "HOWARD": "Howard"}
    return [
        TestesDaComposta(composta_id=i, alvo=f"{alvo} · #{i}" + (f" ({_faixas(am)})" if am else ""), criada_em=d, tab=tab,
                         coliformes=col, howard=how, feitos=[nomes.get(t, t) for t in (feitos or [])])
        for i, alvo, d, am, tab, col, how, feitos in linhas
    ]


class MarcasDaComposta(BaseModel):
    tab: bool
    coliformes: bool
    howard: bool


@roteador.put("/compostas/{composta_id}/testes", response_model=list[TestesDaComposta])
def marcar_testes_da_composta(
    composta_id: int, pedido: MarcasDaComposta, pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[TestesDaComposta]:
    if con.execute("SELECT 1 FROM compostas WHERE id = %s AND embarque_id IS NOT NULL", (composta_id,)).fetchone() is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Composta do embarque não encontrada.")
    try:
        with con.transaction():
            _marcar_testes(con, composta_id, pedido.tab, pedido.coliformes, pedido.howard, pessoa.usuario_id)
    except psycopg.errors.RaiseException as erro:  # 149: a amostra já está em outra composta com essa análise
        raise HTTPException(status.HTTP_409_CONFLICT, erro.diag.message_primary or "Essa análise já está em outra composta da amostra.") from None
    return compostas_recentes_do_embarque(pessoa, con)


class AmostraDoEmbarque(BaseModel):
    id: int  # embarque_amostra_id
    embarque: str  # "NAVIO TESTE 1 L1 F2"
    amostra: str  # "A3"
    load: str | None
    data: date
    ct: str | None
    bl72: str | None
    bl120: str | None
    composta: int | None  # a primeira composta da amostra (a de menor número); com TAB 1x1 (149) a amostra tem 2 ou mais: ver `compostas`
    compostas: list[int] = []  # todas as compostas em que a amostra está (149: TAB 1x1 + Coliformes/Howard em grupos)
    situacao: str = "Ok"  # como no recebimento (01/11): Não ok, Atrasado, Para hoje, No prazo ou Ok
    repeticao: int = 0  # 0 = a amostra; 1, 2... = a repetição FQ (160); nela `data` é a data da análise da repetição
    repeticao_id: int | None = None  # app.repeticoes_fcoj.id (lançar o resultado da repetição usa este, não o `id`)


def _nao_ok(resultado: str | None, cod: str) -> bool:
    """O mesmo alarme do bot (040): "<" nunca é alarme; "=" ou ">" a partir do limite."""
    if not resultado or resultado.startswith("<"):
        return False
    try:
        return float(resultado.lstrip(">=").replace(",", ".")) >= LIMITE[cod]
    except ValueError:
        return False


def _situacao_da_amostra(data: date, resultados: dict[str, str | None], hoje: date) -> str:
    if any(_nao_ok(resultados.get(cod), cod) for cod in PRAZO):
        return "Não ok"
    pendentes = [cod for cod in PRAZO if resultados.get(cod) is None]
    if not pendentes:
        return "Ok"
    if any(data + timedelta(days=PRAZO[cod]) < hoje for cod in pendentes):
        return "Atrasado"
    # o B.L 72h é lido junto com o C.T 48h (P33): conta como "para hoje" a partir dos 48h
    return "Para hoje" if any(data + timedelta(days=LIBERA[cod]) <= hoje for cod in pendentes) else "No prazo"


@roteador.get("/embarque/amostras", response_model=list[AmostraDoEmbarque])
def amostras_do_embarque(
    busca: str = Query(default="", max_length=40),
    dias: int = Query(default=30, ge=1, le=365),
    so_pendentes: bool = Query(default=False),  # só atrasados, para hoje e não ok (a leitura, 01/11)
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[AmostraDoEmbarque]:
    termo = busca.strip()
    hoje = _hoje(con)
    linhas = con.execute(
        """
        SELECT a.id, n.nome || ' ' || n.viagem || ' L' || e.linha || ' F' || e.fase, 'A' || a.numero, l.numero, a.data_embarque,
               (SELECT jsonb_object_agg(c.analise, CASE WHEN c.sinal = '=' THEN '' ELSE c.sinal END || trim_scale(c.valor)::text)
                FROM contagens c WHERE c.embarque_amostra_id = a.id),
               (SELECT array_agg(cl.composta_id ORDER BY cl.composta_id) FROM composta_lotes cl WHERE cl.embarque_amostra_id = a.id)
        FROM embarque_amostras a JOIN embarques e ON e.id = a.embarque_id JOIN navios n ON n.id = e.navio_id
        LEFT JOIN loads l ON l.id = a.load_id
        WHERE a.data_embarque >= %(desde)s
          AND (%(termo)s = '' OR (n.nome || ' ' || n.viagem) ILIKE %(parecido)s OR coalesce(l.numero, '') ILIKE %(parecido)s)
        ORDER BY a.data_embarque DESC, n.nome, e.linha, e.fase, a.numero LIMIT 400
        """,
        {"desde": hoje - timedelta(days=dias), "termo": termo, "parecido": f"%{termo}%"},
    ).fetchall()
    saida = [
        AmostraDoEmbarque(id=i, embarque=em, amostra=am, load=ld, data=d, ct=(r or {}).get("CT"), bl72=(r or {}).get("BL72"),
                          bl120=(r or {}).get("BL120"), composta=(c or [None])[0], compostas=c or [], situacao=_situacao_da_amostra(d, r or {}, hoje))
        for i, em, am, ld, d, r, c in linhas
    ]
    return [a for a in saida if a.situacao not in ("Ok", "No prazo")] if so_pendentes else saida


REPETICOES_EMBARQUE_SQL = """
SELECT a.id, n.nome || ' ' || n.viagem || ' L' || e.linha || ' F' || e.fase, 'A' || a.numero, l.numero, q.data_analise,
       (SELECT jsonb_object_agg(k, CASE WHEN v ->> 'sinal' = '=' THEN '' ELSE v ->> 'sinal' END || trim_scale((v ->> 'valor')::numeric)::text)
        FROM jsonb_each(q.resultados) AS t(k, v)), q.id, q.numero
FROM app.repeticoes_fcoj q JOIN embarque_amostras a ON a.id = q.embarque_amostra_id JOIN embarques e ON e.id = a.embarque_id
JOIN navios n ON n.id = e.navio_id LEFT JOIN loads l ON l.id = a.load_id
WHERE q.data_analise >= %(desde)s
  AND (%(termo)s = '' OR (n.nome || ' ' || n.viagem) ILIKE %(parecido)s OR coalesce(l.numero, '') ILIKE %(parecido)s)
ORDER BY q.data_analise DESC, n.nome, e.linha, e.fase, a.numero, q.numero LIMIT 400
"""


@roteador.get("/embarque/repeticoes", response_model=list[AmostraDoEmbarque])
def repeticoes_do_embarque(
    busca: str = Query(default="", max_length=40),
    dias: int = Query(default=30, ge=1, le=365),
    so_pendentes: bool = Query(default=False),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[AmostraDoEmbarque]:
    """As repetições FQ (160) no formato da amostra, para a tela de lançar resultado. Ficam à parte de /embarque/amostras: as compostas e
    as listas de hoje não contam repetição."""
    termo, hoje = busca.strip(), _hoje(con)
    linhas = con.execute(REPETICOES_EMBARQUE_SQL, {"desde": hoje - timedelta(days=dias), "termo": termo, "parecido": f"%{termo}%"}).fetchall()
    saida = [
        AmostraDoEmbarque(id=i, embarque=em, amostra=am, load=ld, data=d, ct=(r or {}).get("CT"), bl72=(r or {}).get("BL72"),
                          bl120=(r or {}).get("BL120"), composta=None, compostas=[], situacao=_situacao_da_amostra(d, r or {}, hoje),
                          repeticao=n, repeticao_id=rep_id)
        for i, em, am, ld, d, r, rep_id, n in linhas
    ]
    return [a for a in saida if a.situacao not in ("Ok", "No prazo")] if so_pendentes else saida


class RepeticaoDoEmbarque(BaseModel):
    navio: str = Field(max_length=40)
    linha: int = Field(ge=1, le=99)
    fase: int = Field(ge=1, le=99)
    amostras: str = Field(max_length=200)  # as já registradas que serão repetidas: "3" ou "2-3"
    data: date  # a data da análise da repetição
    previa: bool = True


@roteador.post("/embarque/repeticao", response_model=Gravacao)
def criar_repeticao_do_embarque(
    pedido: RepeticaoDoEmbarque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """"Criar repetição" do Registrar do embarque: a amostra já registrada ganha uma linha nova no laudo, com "Repetição FQ" na Observação
    e resultados próprios (função criar_repeticao_embarque, 160). A repetição não entra em composta."""
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data da repetição não pode ser depois de hoje.")
    r = _chamar(con, "SELECT criar_repeticao_embarque(%s, %s, %s, %s, %s, %s, %s)",
                (pessoa.usuario_id, pedido.navio, pedido.linha, pedido.fase, _lotes(pedido.amostras), pedido.data, pedido.previa))
    return _resposta(r, pedido.previa)


class NavioNaoOk(BaseModel):
    navio: str
    lidos: int
    nao_ok: int


class PainelDoEmbarque(BaseModel):
    atrasados: int
    para_hoje: int
    nao_ok_semana: int
    navios: list[NavioNaoOk]  # últimos 30 dias, os com Não ok primeiro


@roteador.get("/embarque/painel", response_model=PainelDoEmbarque)
def painel_do_embarque(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)) -> PainelDoEmbarque:
    """Painel do Embarque igual ao do Recebimento FCOJ (padronização de 26/10), pela bi.contagens (o mesmo alarme do bot)."""
    hoje = _hoje(con)
    a, h, n = con.execute(
        """
        SELECT count(*) FILTER (WHERE situacao = 'Atrasado'), count(*) FILTER (WHERE situacao = 'Vence hoje'),
               count(*) FILTER (WHERE lido AND alarme AND data_leitura > %(hoje)s - 7)
        FROM bi.contagens WHERE origem = 'Embarque'
        """,
        {"hoje": hoje},
    ).fetchone()
    # a Repetição FQ (160) conta como uma amostra normal: mesmo prazo e mesma regra de "vence hoje" (B.L 72h junto com o C.T 48h)
    ra, rh = con.execute(
        """
        SELECT count(*) FILTER (WHERE q.data_analise + a.dias < %(hoje)s),
               count(*) FILTER (WHERE q.data_analise + a.dias >= %(hoje)s
                                  AND (q.data_analise + a.dias = %(hoje)s OR (a.cod = 'BL72' AND q.data_analise + a.dias - 1 <= %(hoje)s)))
        FROM app.repeticoes_fcoj q CROSS JOIN (VALUES ('CT', 2), ('BL72', 3), ('BL120', 5)) AS a(cod, dias)
        WHERE q.embarque_amostra_id IS NOT NULL AND NOT (q.resultados ? a.cod)
        """,
        {"hoje": hoje},
    ).fetchone()
    a, h = a + ra, h + rh
    navios = con.execute(
        """
        SELECT navio, count(*), count(*) FILTER (WHERE alarme)
        FROM bi.contagens WHERE origem = 'Embarque' AND lido AND data_leitura > %(hoje)s - 30
        GROUP BY navio ORDER BY 3 DESC, 2 DESC, 1 LIMIT 8
        """,
        {"hoje": hoje},
    ).fetchall()
    return PainelDoEmbarque(atrasados=a, para_hoje=h, nao_ok_semana=n,
                            navios=[NavioNaoOk(navio=nv or "-", lidos=l, nao_ok=no) for nv, l, no in navios])


class NavioEmbarcado(BaseModel):
    navio: str
    ultima_data: date | None
    amostras: int
    lidos: int
    pendentes: int
    nao_ok: int


class NaviosEmbarcados(BaseModel):
    total: int
    navios: list[NavioEmbarcado]


@roteador.get("/embarque/navios", response_model=NaviosEmbarcados)
def navios_embarcados(
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=10, ge=1, le=50),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> NaviosEmbarcados:
    """Últimos navios embarcados (pedido de 27/10), do mais novo ao mais antigo; tocar no navio abre a página dele."""
    linhas = con.execute(
        """
        SELECT navio, max(prevista), count(DISTINCT (linha, fase, lote_amostra)), count(*) FILTER (WHERE lido),
               count(*) FILTER (WHERE NOT lido), count(*) FILTER (WHERE lido AND alarme), count(*) OVER ()
        FROM bi.contagens WHERE origem = 'Embarque' AND navio IS NOT NULL
        GROUP BY navio ORDER BY 2 DESC NULLS LAST, 1 LIMIT %s OFFSET %s
        """,
        [por_pagina, (pagina - 1) * por_pagina],
    ).fetchall()
    total = linhas[0][6] if linhas else 0
    return NaviosEmbarcados(total=total, navios=[
        NavioEmbarcado(navio=n, ultima_data=d, amostras=a, lidos=l, pendentes=p, nao_ok=no) for n, d, a, l, p, no, _ in linhas
    ])


@roteador.get("/tanques/navios", response_model=NaviosEmbarcados)
def navios_dos_tanques(
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=10, ge=1, le=50),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> NaviosEmbarcados:
    """Últimos navios com tanques coletados (27/10, igual aos últimos navios do embarque): os tanques, as leituras que
    faltam e os tanques não ok; tocar no navio abre a página dele."""
    linhas = con.execute(
        """
        SELECT navio, max(data_coleta), count(DISTINCT coleta_id), count(*) FILTER (WHERE lida), count(*) FILTER (WHERE NOT lida),
               count(DISTINCT coleta_id) FILTER (WHERE resultado = 'Não ok'), count(*) OVER ()
        FROM bi.leituras_nfc WHERE origem = 'Navio' AND navio IS NOT NULL
        GROUP BY navio ORDER BY 2 DESC NULLS LAST, 1 LIMIT %s OFFSET %s
        """,
        [por_pagina, (pagina - 1) * por_pagina],
    ).fetchall()
    total = linhas[0][6] if linhas else 0
    return NaviosEmbarcados(total=total, navios=[
        NavioEmbarcado(navio=n, ultima_data=d, amostras=a, lidos=l, pendentes=p, nao_ok=no) for n, d, a, l, p, no, _ in linhas
    ])


class ItemLancadoNoEmbarque(BaseModel):
    """Uma amostra do embarque OU a repetição FQ dela (160): exatamente um dos dois ids. Id inválido é 422, nunca 500."""

    embarque_amostra_id: int | None = Field(default=None, ge=1, le=2_000_000_000)
    repeticao_id: int | None = Field(default=None, ge=1, le=2_000_000_000)
    resultado: str = Field(default="", max_length=20)

    @model_validator(mode="after")
    def _um_so(self) -> "ItemLancadoNoEmbarque":
        if (self.embarque_amostra_id is None) == (self.repeticao_id is None):
            raise ValueError("Cada item leva a amostra do embarque ou a repetição, não os dois nem nenhum.")
        return self


class LancarNoEmbarque(BaseModel):
    analise: Literal["CT", "BL72", "BL120"]
    itens: list[ItemLancadoNoEmbarque] = Field(min_length=1, max_length=200)  # [{embarque_amostra_id | repeticao_id, resultado "<1"}]
    previa: bool = True


@roteador.post("/embarque/lancar", response_model=Gravacao)
def lancar_no_embarque(
    pedido: LancarNoEmbarque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    itens, repeticoes_ = [], []
    for i in pedido.itens:
        sinal, valor = _resultado_ufc(i.resultado)
        if i.repeticao_id is not None:  # a repetição FQ (160) no lugar da amostra
            repeticoes_.append((i.repeticao_id, sinal, valor))
        else:
            itens.append({"embarque_amostra_id": i.embarque_amostra_id, "sinal": sinal, "valor": valor})
    with con.transaction():  # amostra e repetição no mesmo pedido: tudo ou nada
        textos, dados = [], {}
        if itens:
            r = _chamar(con, "SELECT lancar_contagem(%s, %s, %s, %s)", (pessoa.usuario_id, pedido.analise, Jsonb(itens), pedido.previa))
            textos.append(r["texto"])
            dados = r
        for rep_id, sinal, valor in repeticoes_:
            r = _chamar(con, "SELECT lancar_repeticao_fcoj(%s::bigint, %s::bigint, %s::text, %s::text, %s::numeric, %s::boolean)", (pessoa.usuario_id, rep_id, pedido.analise, sinal, valor, pedido.previa))
            textos.append(r["texto"])
            dados = dados or r
    return _resposta(dados, pedido.previa, " ".join(textos))


# --- E7: recebimento de NFC (046) -------------------------------------------------------------------------------------


class LoteNfc(BaseModel):
    lote: int = Field(ge=1, le=9999)
    amostra: Literal["fresh", "past"]
    diluicao: int = Field(ge=0, le=9)


class RecebimentoNfc(BaseModel):
    load: str = Field(max_length=10)
    fabrica: str = Field(max_length=10)
    data: date
    lotes: list[LoteNfc] = Field(min_length=1, max_length=60)
    previa: bool = True


@roteador.post("/recebimento-nfc/registrar", response_model=Gravacao)
def registrar_nfc(
    pedido: RecebimentoNfc, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    if pedido.data > _hoje(con):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "A data do recebimento não pode ser depois de hoje.")
    repetidos = sorted({f"{l.lote} {l.amostra}" for i, l in enumerate(pedido.lotes) if any(o.lote == l.lote and o.amostra == l.amostra for o in pedido.lotes[:i])})
    if repetidos:  # a função do banco (ON CONFLICT) não aceita a mesma linha duas vezes no pedido: era erro 500 na tela
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Lote repetido no pedido: " + ", ".join(repetidos) + ". Cada lote e amostra entra uma vez.")
    blocos = [{
        "load": sem_ponto_de_milhar(pedido.load.strip()), "fabrica": pedido.fabrica.strip().upper(), "item": "129",
        "itens": [{**l.model_dump(), "data": pedido.data.strftime("%d/%m/%Y")} for l in pedido.lotes],
    }]
    r = _chamar(con, "SELECT registrar_recebimento_nfc(%s, %s, %s)", (pessoa.usuario_id, Jsonb(blocos), pedido.previa))
    # a função do NFC não monta texto: a tela recebe um pronto, no mesmo jeito das outras
    linhas = [
        f"lote {g['lote']} {g['amostra']} 10^{g['diluicao']}" + ("" if g.get("novo") else f" (já existia, diluição era 10^{g.get('era')})")
        for g in r.get("gravados") or []
    ]
    conflito = "; ".join(f"load {c['load']} já é da fábrica {c['cadastrada']}" for c in r.get("conflitos") or [])
    texto = (f"Load {sem_ponto_de_milhar(pedido.load.strip())} ({pedido.fabrica.strip().upper()}), recebido em {pedido.data:%d/%m/%Y}: "
             + ", ".join(linhas) + "." + (f" ⚠️ Fica de fora: {conflito}." if conflito else ""))
    return _resposta(r, pedido.previa, texto)


class LoteNfcPendente(BaseModel):
    id: int  # recebimento_nfc
    load: str
    fabrica: str | None
    lote: int
    amostra: str
    diluicao: int
    recebido_em: date
    analise: Literal["CT", "BL72", "BL120"]
    prevista: date
    liberada: date  # o dia em que aceita a digitação (B.L 72h junto com o C.T 48h)
    situacao: str


@roteador.get("/recebimento-nfc/pendentes", response_model=list[LoteNfcPendente])
def nfc_pendentes(
    busca: str = Query(default="", max_length=40),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[LoteNfcPendente]:
    """C.T 48h, B.L 72h e B.L 120h do NFC recebido que já venceram e não têm resultado."""
    hoje, termo = _hoje(con), busca.strip()
    return [
        LoteNfcPendente(id=i, load=ld, fabrica=f, lote=lt, amostra=am, diluicao=dl, recebido_em=rec, analise=an, prevista=p,
                        situacao="Atrasado" if p < hoje else "Vence hoje", liberada=lb)
        for i, ld, f, lt, am, dl, rec, an, p, lb in con.execute(
            """
            SELECT r.id, l.numero, fb.nome, r.lote, r.amostra, r.diluicao, r.data_recebimento, a.cod, r.data_recebimento + a.dias,
                   r.data_recebimento + a.libera
            FROM recebimento_nfc r JOIN loads l ON l.id = r.load_id LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
            CROSS JOIN (VALUES ('CT', 2, 2), ('BL72', 3, 2), ('BL120', 5, 5)) AS a(cod, dias, libera)
            WHERE r.data_recebimento + a.libera <= %(hoje)s AND r.data_recebimento >= %(hoje)s - 60
              AND NOT EXISTS (SELECT 1 FROM contagens_nfc c WHERE c.recebimento_nfc_id = r.id AND c.analise = a.cod)
              AND (%(termo)s = '' OR l.numero ILIKE %(parecido)s)
            ORDER BY 9, l.numero, r.lote, r.amostra, a.dias LIMIT 400
            """,
            {"hoje": hoje, "termo": termo, "parecido": f"%{termo}%"},
        )
    ]


class LoteNfcDeHoje(BaseModel):
    id: int  # recebimento_nfc
    load: str
    fabrica: str | None
    lote: int
    amostra: str
    diluicao: int
    recebido_em: date
    situacao: str  # "Concluído" (C.T 48h, B.L 72h e B.L 120h lidos) ou "Em andamento"


@roteador.get("/recebimento-nfc/hoje", response_model=list[LoteNfcDeHoje])
def nfc_recebidos_hoje(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[LoteNfcDeHoje]:
    """S14: os lotes de NFC recebidos hoje (America/Sao_Paulo), para a lista embaixo do Registrar. Só leitura."""
    hoje = _hoje(con)
    return [
        LoteNfcDeHoje(id=i, load=ld, fabrica=f, lote=lt, amostra=am, diluicao=dl, recebido_em=rec, situacao="Concluído" if lidas >= 3 else "Em andamento")
        for i, ld, f, lt, am, dl, rec, lidas in con.execute(
            """
            SELECT r.id, l.numero, fb.nome, r.lote, r.amostra, r.diluicao, r.data_recebimento,
                   (SELECT count(DISTINCT c.analise) FROM contagens_nfc c WHERE c.recebimento_nfc_id = r.id)
            FROM recebimento_nfc r JOIN loads l ON l.id = r.load_id LEFT JOIN fabricas fb ON fb.id = l.fabrica_id
            WHERE r.data_recebimento = %s
            ORDER BY r.id LIMIT 400
            """,
            (hoje,),
        )
    ]


class LancarNfc(BaseModel):
    itens: list[dict] = Field(min_length=1, max_length=200)  # [{id, analise, resultado "<1"}] — o lido na placa
    previa: bool = True


@roteador.post("/recebimento-nfc/lancar", response_model=Gravacao)
def lancar_nfc(
    pedido: LancarNfc, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    itens = []
    for i in pedido.itens:
        if str(i.get("analise", "")).upper() not in ("CT", "BL72", "BL120"):
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Análise inválida: CT, BL72 ou BL120.")
        sinal, valor = _resultado_ufc(str(i.get("resultado", "")), nfc=True)
        itens.append({"id": int(i["id"]), "analise": str(i["analise"]).upper(), "sinal": sinal, "lido": valor})
    r = _chamar(con, "SELECT lancar_contagem_nfc(%s, %s, %s)", (pessoa.usuario_id, Jsonb(itens), pedido.previa))
    lotes = {
        i: (load, lote, amostra, dil)
        for i, load, lote, amostra, dil in con.execute(
            "SELECT r.id, l.numero, r.lote, r.amostra, r.diluicao FROM recebimento_nfc r JOIN loads l ON l.id = r.load_id WHERE r.id = ANY(%s)",
            ([i["id"] for i in itens],),
        )
    }
    nomes = {"CT": "C.T 48h", "BL72": "B.L 72h", "BL120": "B.L 120h"}
    linhas = []
    for i in itens:
        load, lote, amostra, dil = lotes.get(i["id"], ("?", "?", "", 0))
        sinal = "" if i["sinal"] == "=" else i["sinal"]
        final = f"{i['lido'] * 10 ** dil:g}"
        linhas.append(f"load {load} lote {lote} {amostra} · {nomes[i['analise']]}: lido {sinal}{i['lido']:g} → {sinal}{final} (10^{dil})")
    texto = "\n".join(linhas) + (f"\n⚠️ Corrige {r.get('correcoes')} resultado anterior." if r.get("correcoes") else "")
    return _resposta(r, pedido.previa, texto)


# --- E8: desvios de tanque e a leitura do dia (047) ------------------------------------------------------------------


class LeituraNaoOk(BaseModel):
    analise_id: int
    etapa: Literal["pre", "final"]
    origem: str
    tanque: str
    navio: str | None
    frasco: str
    analise: str
    resultado: str | None  # "12, 30, >300"
    lida_em: date | None


class DesvioDeTanque(BaseModel):
    desvio_id: int
    origem: str
    tanque: str
    navio: str | None
    analise: str | None
    frasco: str | None
    aberto_em: date
    prazo: date | None
    repeticao_feita: bool
    situacao: str


class Desvios(BaseModel):
    para_abrir: list[LeituraNaoOk]
    abertos: list[DesvioDeTanque]
    abertos_drop: list[DesvioDeDrop] = []  # os desvios de drop abertos: a aba Desvios de drop saiu de Drops e eles vêm para cá
    dia_finalizado: bool


@roteador.get("/desvios", response_model=Desvios)
def desvios(
    busca: str = Query(default="", max_length=40),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Desvios:
    """As leituras de tanque não ok sem desvio (o bot pergunta; aqui o analista abre) e os desvios de tanque abertos."""
    hoje, termo = _hoje(con), busca.strip()
    filtro = {"hoje": hoje, "termo": termo, "parecido": f"%{termo}%"}
    para_abrir = [
        LeituraNaoOk(analise_id=a, etapa="pre" if et == "Pré-leitura" else "final", origem=o, tanque=t, navio=n, frasco=f,
                     analise=lr, resultado=res, lida_em=(em.date() if em else None))
        for a, et, o, t, n, f, lr, res, em in con.execute(
            """
            SELECT b.analise_id, b.etapa, b.origem, b.tanque, b.navio, b.frasco, b.linha_relatorio,
                   concat_ws(', ', trim_scale(b.placa_1), trim_scale(b.placa_2), trim_scale(b.placa_3)), b.lida_em AT TIME ZONE 'America/Sao_Paulo'
            FROM bi.leituras_nfc b
            WHERE b.lida AND b.resultado = 'Não ok' AND b.repeticao IS NOT TRUE
              AND NOT EXISTS (SELECT 1 FROM desvios_tanque d WHERE d.analise_id = b.analise_id)
              AND b.data_analise >= %(hoje)s - 30
              AND (%(termo)s = '' OR b.tanque ILIKE %(parecido)s OR coalesce(b.navio, '') ILIKE %(parecido)s)
            ORDER BY b.prevista DESC, b.navio NULLS FIRST, b.tanque LIMIT 200
            """,
            filtro,
        )
    ]
    abertos = [
        DesvioDeTanque(desvio_id=i, origem=o, tanque=t, navio=n, analise=an, frasco=f, aberto_em=a, prazo=p,
                       repeticao_feita=rep is not None, situacao=s)
        for i, o, t, n, an, f, a, p, rep, s in con.execute(
            """
            SELECT d.id, b.origem, b.tanque, b.navio, b.analise, b.frasco, b.data_abertura, b.prazo, d.repeticao_em, b.situacao
            FROM bi.desvios b JOIN desvios_tanque d ON d.id = b.desvio_id - 1000000  -- a view soma 1.000.000 no id do tanque
            WHERE b.tipo = 'Tanque' AND b.status <> 'Concluído'
              AND (%(termo)s = '' OR b.tanque ILIKE %(parecido)s OR coalesce(b.navio, '') ILIKE %(parecido)s)
            ORDER BY b.prazo NULLS LAST, b.desvio_id LIMIT 200
            """,
            filtro,
        )
    ]
    abertos_drop = [
        DesvioDeDrop(desvio_id=i, drop=d, origem=o, tanque=t, navio=n, aberto_em=a, prazo=p, situacao=s)
        for i, d, o, t, n, a, p, s in con.execute(
            """
            SELECT desvio_id, drop, origem, tanque, navio, data_abertura, prazo, situacao FROM bi.desvios
            WHERE tipo = 'Drop' AND status <> 'Concluído'
              AND (%(termo)s = '' OR tanque ILIKE %(parecido)s OR coalesce(navio, '') ILIKE %(parecido)s)
            ORDER BY prazo NULLS LAST, desvio_id LIMIT 200
            """,
            filtro,
        )
    ]
    finalizado = con.execute("SELECT EXISTS (SELECT 1 FROM leituras_finalizadas WHERE dia = %s)", (hoje,)).fetchone()[0]
    return Desvios(para_abrir=para_abrir, abertos=abertos, abertos_drop=abertos_drop, dia_finalizado=finalizado)


class AbrirDesvioDeTanque(BaseModel):
    analise_id: int
    etapa: Literal["pre", "final"]


@roteador.post("/desvios/abrir", response_model=Gravacao)
def abrir_desvio_tanque(
    pedido: AbrirDesvioDeTanque, pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    r = _chamar(con, "SELECT abrir_desvio_tanque(%s, %s, %s)", (pessoa.usuario_id, pedido.analise_id, pedido.etapa))
    return _resposta(r, False)


@roteador.post("/desvios/{desvio_id}/repeticao", response_model=Gravacao)
def registrar_repeticao(
    desvio_id: int, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    return _resposta(_chamar(con, "SELECT registrar_repeticao(%s, %s)", (pessoa.usuario_id, desvio_id)), False)


class FinalizarDia(BaseModel):
    previa: bool = True


@roteador.post("/leitura-do-dia/finalizar", response_model=Gravacao)
def finalizar_leitura_do_dia(
    pedido: FinalizarDia, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """O "leitura do dia finalizada" do bot: placas sem digitar viram "<1", drops e TAB/Coliformes de hoje negativos."""
    r = _chamar(con, "SELECT finalizar_leitura_do_dia(%s, %s)", (pessoa.usuario_id, pedido.previa))
    return _resposta(r, pedido.previa)
