"""Controle de Meio de Cultura / Fluxo Laminar: o branco do dia (capela e cada meio em uso) e o laudo.

Spec: 07-app-pwa.md (v1.0), §7.5 Branco do dia. Tarefa: APP-038. Tabela da migration 063.

Regras (decididas com o Danyllo em 24/10): um dia de análise por linha; tudo começa em "<1"; Wort e PCA ficam com "-"
nos dias sem análise que use esses meios (Wort = tanques terra e navio; PCA = baias, linhas e água de consumo mensal, 01/11): o app sugere, o
analista confirma ou troca. Quem salva é o responsável. Vale a versão de 2024 do modelo (LAB/001, capela em UFC/50 cm²).

Desde 25/10 (APP-067, pedido do Danyllo) o branco é AUTOMÁTICO: todo dia que teve análise (plaqueamento de recebimento,
concentrado, embarque, tanques, NFC, águas, baias ou linhas) já entra preenchido com a sugestão (capela e OSA/PDA "<1";
Wort e PCA "<1" ou "-" conforme o dia), sem o analista registrar; ele só corrige se algo crescer. O app preenche os dias
anteriores (até 30 dias desde 01/11; o dia de hoje fica para amanhã, quando já se sabe tudo o que foi plaqueado) quando
alguém do laboratório abre o app, o branco ou o laudo; o responsável é essa pessoa.
"""

from datetime import date, timedelta

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, status
from pydantic import BaseModel, Field

from labflow_api import laudo_asseptico, laudo_esterilizacao, laudos, nomes_laudo, rotas_turno
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api import responsavel as responsavel_mod
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/fluxo-laminar", tags=["fluxo laminar"])

CAMPOS = ("capela_ct", "capela_bl", "osa", "pda", "wort", "pca")
DUAS_PLACAS = "<1|<1"  # a capela tem duas placas por meio (direita e esquerda), como no papel (pedido de 25/10)


class Valores(BaseModel):
    capela_ct: str
    capela_bl: str
    osa: str
    pda: str
    wort: str
    pca: str


class Registro(Valores):
    id: int | None = None  # para a Lixeira (excluir o dia)
    quem: str
    quando: str


class DiaDoFluxo(BaseModel):
    dia: date
    pode_preencher: bool
    registro: Registro | None
    sugestao: Valores
    motivo_wort: str  # por que o app sugeriu "<1" ou "-"
    motivo_pca: str
    recentes: list[date]


def _hoje(con: psycopg.Connection) -> date:
    return rotas_turno._agora(con).astimezone(FUSO).date()


CONTAGENS_SQL = """
SELECT (SELECT count(*) FROM bi.incubacao WHERE dia_incubacao = %(dia)s AND tipo = 'Tanque'),
       (SELECT count(*) FROM bi.incubacao WHERE dia_incubacao = %(dia)s AND tipo IN ('Recebimento', 'Embarque', 'Recebimento NFC')),
       (SELECT count(*) FROM app.coletas_agua_processo WHERE excluida_em IS NULL
          AND (coletada_em AT TIME ZONE 'America/Sao_Paulo')::date = %(dia)s),
       (SELECT count(*) FROM app.coletas_superficie WHERE excluida_em IS NULL AND analisada_em = %(dia)s),
       (SELECT count(*) FROM app.coletas_agua_consumo WHERE excluida_em IS NULL AND tipo = 'mensal'
          AND (coletada_em AT TIME ZONE 'America/Sao_Paulo')::date = %(dia)s)
"""


def _contagens(con: psycopg.Connection, dia: date) -> tuple[int, int, int, int, int]:
    """Tanques (terra e navio, pelo dia da análise), recebimento/embarque/NFC, água do processo, baias e linhas (CIP) e
    água de consumo mensal plaqueados no dia. TAB e Coliformes não usam a capela; a água de consumo semanal é pH e cloro."""
    return con.execute(CONTAGENS_SQL, {"dia": dia}).fetchone()


def _sugestao(con: psycopg.Connection, dia: date) -> tuple[Valores, str, str]:
    """01/11 (Danyllo): Wort só com tanque (lido em 10 dias); PCA só com baia, linha ou água de consumo mensal (a água do
    processo não usa PCA, como no laudo de incubação)."""
    tanques, _, _, superficies, consumo = _contagens(con, dia)
    pca = superficies + consumo
    valores = Valores(capela_ct=DUAS_PLACAS, capela_bl=DUAS_PLACAS, osa="<1", pda="<1", wort="<1" if tanques else "-", pca="<1" if pca else "-")
    motivo_wort = f"{tanques} tanque(s) analisado(s) no dia" if tanques else "nenhum tanque analisado no dia"
    motivo_pca = (
        f"{pca} coleta(s) de baia, linha ou água de consumo mensal no dia" if pca else "nenhuma baia, linha ou água de consumo mensal no dia"
    )
    return valores, motivo_wort, motivo_pca


def _houve_analise(con: psycopg.Connection, dia: date) -> bool:
    """O dia teve plaqueamento: recebimento, recebimento NFC, embarque, tanques, água do processo, baias, linhas ou água de
    consumo mensal (01/11: toda análise cria a linha do branco)."""
    return any(_contagens(con, dia))


JANELA = 30  # dias para trás que o branco ainda preenche sozinho (antes 7: um fim de semana sem abrir a tela perdia dias)


def preencher_sozinho(con: psycopg.Connection, quem: int) -> int:
    """Preenche o branco dos dias anteriores que tiveram análise e ainda não têm branco. Devolve quantos preencheu.

    Roda quando alguém do laboratório abre o app (GET /turno), o branco do dia ou o laudo. Não volta antes do último dia
    de uma folha finalizada (a linha nova cairia fora de ordem) nem, num banco sem branco nenhum, antes de 7 dias."""
    hoje = _hoje(con)
    primeiro, finalizado = con.execute(
        """
        SELECT min(f.dia), max(f.dia) FILTER (WHERE p.impresso_em IS NOT NULL)
        FROM app.fluxo_laminar f JOIN app.paginas_laudo p ON p.id = f.pagina_id
        """
    ).fetchone()
    inicio = max(hoje - timedelta(days=JANELA), primeiro or hoje - timedelta(days=7), (finalizado + timedelta(days=1)) if finalizado else hoje - timedelta(days=JANELA))
    feitos = {d for (d,) in con.execute("SELECT dia FROM app.fluxo_laminar WHERE dia BETWEEN %s AND %s", (inicio, hoje))}
    # o dia que a pessoa mandou para a Lixeira (112) não volta sozinho: só some do preenchimento quando passa dos 30 dias
    feitos |= {
        d
        for (d,) in con.execute(
            """
            SELECT (j.linha ->> 'dia')::date FROM app.lixeira l
            CROSS JOIN LATERAL jsonb_array_elements(l.dados -> 'tabelas') t(tab)
            CROSS JOIN LATERAL jsonb_array_elements(t.tab -> 'linhas') j(linha)
            WHERE l.tipo = 'fluxo_laminar' AND t.tab ->> 'tabela' = 'app.fluxo_laminar'
            """
        )
    }
    preenchidos = 0
    dia = inicio
    while dia < hoje:  # do mais antigo para o mais novo: as linhas do laudo ficam na ordem dos dias; hoje fica para amanhã
        if dia not in feitos and _houve_analise(con, dia):
            valores, _, _ = _sugestao(con, dia)
            con.execute(
                """
                INSERT INTO app.fluxo_laminar (dia, capela_ct, capela_bl, osa, pda, wort, pca, preenchido_por, preenchido_em, pagina_id)
                VALUES (%(dia)s, %(capela_ct)s, %(capela_bl)s, %(osa)s, %(pda)s, %(wort)s, %(pca)s, %(quem)s, clock_timestamp(), %(pagina)s)
                ON CONFLICT (dia) DO NOTHING
                """,
                {**valores.model_dump(), "quem": quem, "dia": dia, "pagina": laudos.pagina_com_vaga(con, "fluxo-laminar")},
            )
            preenchidos += 1
        dia += timedelta(days=1)
    return preenchidos


def _dia(con: psycopg.Connection, pessoa: PessoaLogada, dia: date) -> DiaDoFluxo:
    linha = con.execute(
        """
        SELECT f.capela_ct, f.capela_bl, f.osa, f.pda, f.wort, f.pca, coalesce(u.nome, c.usuario), f.preenchido_em, f.id
        FROM app.fluxo_laminar f JOIN usuarios u ON u.id = coalesce(f.responsavel_id, f.preenchido_por)
        LEFT JOIN app.credenciais c ON c.usuario_id = coalesce(f.responsavel_id, f.preenchido_por)
        WHERE f.dia = %s
        """,
        (dia,),
    ).fetchone()
    registro = None
    if linha:
        registro = Registro(**dict(zip(CAMPOS, linha[:6])), quem=linha[6], quando=linha[7].astimezone(FUSO).strftime("%d/%m %H:%M"), id=linha[8])
    sugestao, mw, mp = _sugestao(con, dia)
    recentes = [d for (d,) in con.execute("SELECT dia FROM app.fluxo_laminar ORDER BY dia DESC LIMIT 10")]
    return DiaDoFluxo(
        dia=dia, pode_preencher=pode(pessoa.cargo, "registrar_analise"), registro=registro, sugestao=sugestao,
        motivo_wort=mw, motivo_pca=mp, recentes=recentes,
    )


@roteador.get("", response_model=DiaDoFluxo)
def ver(
    dia: date | None = Query(default=None),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> DiaDoFluxo:
    if pode(pessoa.cargo, "registrar_analise"):
        preencher_sozinho(con, pessoa.usuario_id)
    return _dia(con, pessoa, dia or _hoje(con))


class Preenchimento(BaseModel):
    capela_ct: str = Field(default="<1|<1", max_length=10)
    capela_bl: str = Field(default="<1|<1", max_length=10)
    osa: str = Field(default="<1", max_length=10)
    pda: str = Field(default="<1", max_length=10)
    wort: str = Field(default="-", max_length=10)
    pca: str = Field(default="-", max_length=10)
    responsavel_id: int | None = None  # "Quem fez": uma pessoa ativa; sem isso, quem está logado


@roteador.put("/{dia}", response_model=DiaDoFluxo)
def preencher(
    dia: date, pedido: Preenchimento, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> DiaDoFluxo:
    if not laudo_asseptico.dia_valido(dia, _hoje(con)):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha hoje ou um dos 7 dias anteriores.")
    responsavel = responsavel_mod.validar(con, pessoa.usuario_id, pedido.responsavel_id)
    valores = {c: ("".join(getattr(pedido, c).split()) or ("-" if c in ("wort", "pca") else "<1")) for c in CAMPOS}
    if con.execute("SELECT 1 FROM app.fluxo_laminar WHERE dia = %s", (dia,)).fetchone():
        con.execute(
            """
            UPDATE app.fluxo_laminar SET capela_ct = %(capela_ct)s, capela_bl = %(capela_bl)s, osa = %(osa)s, pda = %(pda)s,
                   wort = %(wort)s, pca = %(pca)s, preenchido_por = %(quem)s, responsavel_id = %(resp)s,
                   preenchido_em = clock_timestamp() WHERE dia = %(dia)s
            """,
            {**valores, "quem": pessoa.usuario_id, "resp": responsavel, "dia": dia},
        )
    else:
        con.execute(
            """
            INSERT INTO app.fluxo_laminar (dia, capela_ct, capela_bl, osa, pda, wort, pca, preenchido_por, responsavel_id, preenchido_em, pagina_id)
            VALUES (%(dia)s, %(capela_ct)s, %(capela_bl)s, %(osa)s, %(pda)s, %(wort)s, %(pca)s, %(quem)s, %(resp)s, clock_timestamp(), %(pagina)s)
            """,
            {**valores, "quem": pessoa.usuario_id, "resp": responsavel, "dia": dia, "pagina": laudos.pagina_com_vaga(con, "fluxo-laminar")},
        )
    return _dia(con, pessoa, dia)


# --- laudo (LAB/001, versão de 2024): 39 dias por folha ------------------------------------------------------------------

TABELA = laudos.Tabela(
    colunas=(28.9, 101.1, 160.0, 223.7, 278.2, 331.9, 389.6, 447.5, 514.3, 584.5), topo=173.66, base=693.58, linhas=39
)
DEMONSTRACAO = laudos.demonstracao(
    "Controle de Meio de Cultura / Fluxo Laminar", TABELA, ("Data", "Capela C.T.", "Capela B.L.", "OSA", "PDA", "Wort", "PCA", "Nome", "Visto")
)


# Quando cada placa pode ser lida, em dias depois do plaqueamento (o método: OSA/PCA 48 h, PDA 72 h e 120 h, Wort 240 h); a
# capela segue o meio da contagem (C.T. no OSA, B.L. no PDA). Antes disso a célula fica em branco: "<1" ainda não é resultado.
LIDO_EM = {"capela_ct": 2, "capela_bl": 5, "osa": 2, "pda": 5, "wort": 10, "pca": 2}


def _no_laudo(campo: str, valor: str, dia: date, hoje: date) -> str:
    if valor == "-":
        return valor
    if hoje < dia + timedelta(days=LIDO_EM[campo]):
        return ""
    if campo.startswith("capela") and valor == "<1":
        return DUAS_PLACAS  # linhas gravadas antes de 25/10, com uma placa só
    return valor


def _gerar(con: psycopg.Connection, pagina_id: int, modelo: bytes | None) -> bytes:
    """A folha como o papel (25/10): Times 11, data dd.mm.aaaa, capela "<1|<1", o meio só depois de lido e, na folha
    marcada como impressa, o traço que fecha as linhas vazias."""
    hoje = _hoje(con)
    celulas = []
    linhas = con.execute(
        """
        SELECT f.dia, f.capela_ct, f.capela_bl, f.osa, f.pda, f.wort, f.pca, coalesce(u.nome, c.usuario)
        FROM app.fluxo_laminar f JOIN usuarios u ON u.id = coalesce(f.responsavel_id, f.preenchido_por)
        LEFT JOIN app.credenciais c ON c.usuario_id = coalesce(f.responsavel_id, f.preenchido_por)
        WHERE f.pagina_id = %s ORDER BY f.dia
        """,
        (pagina_id,),
    ).fetchall()
    for n, (dia, *valores, quem) in enumerate(linhas):
        textos = [dia.strftime("%d.%m.%Y"), *(_no_laudo(c, v, dia, hoje) for c, v in zip(CAMPOS, valores)),
                  nomes_laudo.no_pdf(con, "fluxo-laminar", pagina_id, dia, [laudo_esterilizacao.primeiro_nome(quem)])]
        for i, texto in enumerate(textos):
            celulas.append(TABELA.celula(texto, n, i, tamanho=11))
    return laudos.preencher(modelo, DEMONSTRACAO, celulas)  # o traço da folha impressa é do motor (laudos.baixar_pdf)


laudos.registrar(
    laudos.Laudo(
        nome="fluxo-laminar", titulo="Controle de meio de cultura e fluxo laminar", modelo="fluxo-laminar", capacidade=TABELA.linhas,
        contar_sql="SELECT count(*), min(dia), max(dia) FROM app.fluxo_laminar WHERE pagina_id = %s",
        gerar=_gerar, traco=TABELA, preparar_por=preencher_sozinho,
    )
)
