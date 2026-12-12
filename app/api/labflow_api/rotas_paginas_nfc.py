"""Páginas do laboratório, só leitura: Tanques, Drops e Desvios (NFC, terra e navio).

Spec: 07-app-pwa.md (v1.0), "5. Páginas do laboratório"; 08-fluxos.md A11. Tarefa: APP-017.
Mesmo padrão de Coletas e Recebimento (rotas_paginas.py): leem SEMPRE pelas views do Power BI (schema bi), com os mesmos
filtros na tela e no Excel. São páginas de análise: o Coletor não as vê (07, Permissões).
"""

from datetime import date
from typing import Any, Literal

import psycopg
from fastapi import APIRouter, Depends, Query, Response

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.excel import MIME_XLSX, planilha, resposta_xlsx
from labflow_api.permissoes import exigir
from labflow_api.rotas_paginas import (
    HOJE_SAO_PAULO,
    LIMITE_TUDO,
    RESUMO_DESCRICAO,
    TUDO_DESCRICAO,
    Pagina,
    _barrar_coletor,
    _Filtro,
    _linhas_para_excel,
    _paginar,
)

roteador = APIRouter(prefix="/paginas", tags=["páginas"])

Origem = Literal["Terra", "Navio"]


def _comum(f: _Filtro, origem: str | None, tanque: str | None, navio: str | None) -> None:
    f.igual("origem", origem)
    f.igual("tanque", tanque.strip().upper() if tanque else None)
    f.contem("navio", navio)


def _periodo(f: _Filtro, coluna: str, de: date | None, ate: date | None) -> None:
    if de:
        f.add(f"{coluna} >= %s", de)
    if ate:
        f.add(f"{coluna} <= %s", ate)


# ---------------------------------------------------------------- Tanques (bi.leituras_nfc)
# metodo (Profundidade/Superficie) e data_analise: a tela de Tanques terra separa o Psicrotróficos em profundidade e superfície.
# destino_*: para onde vai o tanque terra (coleta -> viagem cadastrada, ou navio + viagem digitada ainda sem revisão); o tanque do
# navio vem da ligação mais nova (app.navio_tt_ligacoes -> navio_revisao_tanques) da viagem da coleta. Sem destino (prévia): tudo nulo.
TANQUES_BASE = """
    SELECT t.coleta_id, t.origem, t.tanque, t.navio, t.data_coleta, t.frasco, t.analise, t.metodo, t.etapa, t.prevista,
           t.data_analise, t.contagem, t.resultado, t.situacao, t.lida_por, t.lida_em, t.repeticao,
           d.destino_navio, d.destino_tanque, COALESCE(d.destino_sem_revisao, false) AS destino_sem_revisao, o.origem_terra
    FROM bi.leituras_nfc t
    LEFT JOIN LATERAL (
        SELECT COALESCE(nv.nome, nd.nome) AS destino_navio,
               (SELECT rt.tq_navio
                  FROM app.navio_tt_ligacoes l
                  JOIN app.navio_revisao_tanques rt ON rt.id = l.revisao_tanque_id
                  JOIN app.navio_revisoes r ON r.id = rt.revisao_id
                 WHERE l.coleta_id = c.id AND r.viagem_id = c.navio_viagem_id
                 ORDER BY r.id DESC LIMIT 1) AS destino_tanque,
               (c.navio_viagem_id IS NULL AND c.destino_navio_id IS NOT NULL) AS destino_sem_revisao
          FROM public.coletas c
          LEFT JOIN app.navio_viagens v ON v.id = c.navio_viagem_id
          LEFT JOIN app.navios_nossos nv ON nv.id = v.navio_id
          LEFT JOIN app.navios_nossos nd ON nd.id = c.destino_navio_id
         WHERE c.id = t.coleta_id
    ) d ON t.origem = 'Terra'
    LEFT JOIN LATERAL (
        -- Tanques navio: o(s) tanque(s) terra que encheram este tanque do navio (ligação da revisão mais nova da viagem que tem o tanque)
        SELECT string_agg(ct.tanque, ', ' ORDER BY ct.tanque) AS origem_terra
          FROM (SELECT rt.id
                  FROM public.coletas c
                  JOIN app.navio_revisoes r ON r.viagem_id = c.navio_viagem_id
                  JOIN app.navio_revisao_tanques rt ON rt.revisao_id = r.id AND rt.tq_navio = c.tanque
                 WHERE c.id = t.coleta_id
                 ORDER BY r.id DESC LIMIT 1) ult
          JOIN app.navio_tt_ligacoes l ON l.revisao_tanque_id = ult.id
          JOIN public.coletas ct ON ct.id = l.coleta_id
    ) o ON t.origem = 'Navio'
"""
ORDEM_TANQUES = "data_coleta DESC, origem, navio, tanque, analise, frasco, etapa DESC"


class FiltrosTanques:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data da coleta, a partir de"),
        data_ate: date | None = None,
        origem: Origem | None = None,
        tanque: str | None = None,
        navio: str | None = Query(default=None, description="Parte do nome, ex.: NAVIO TESTE 1"),
        analise: Literal["C.T", "B.L", "Psicrotróficos"] | None = None,
        frasco: Literal["Normal", "Stress"] | None = None,
        etapa: Literal["Pré-leitura", "Leitura final"] | None = None,
        resultado: Literal["Ok", "Não ok", "Pendente"] | None = None,
        situacao: Literal["Lido", "Atrasado", "Vence hoje", "No prazo"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem leu"),
        digitados_hoje: bool = Query(default=False, description="Só as leituras digitadas hoje (dia de São Paulo)"),
    ) -> None:
        self.data_de, self.data_ate, self.origem, self.tanque, self.navio = data_de, data_ate, origem, tanque, navio
        self.analise, self.frasco, self.etapa, self.resultado = analise, frasco, etapa, resultado
        self.situacao, self.quem, self.digitados_hoje = situacao, quem, digitados_hoje

    def montar(self) -> _Filtro:
        f = _Filtro()
        _periodo(f, "data_coleta", self.data_de, self.data_ate)
        _comum(f, self.origem, self.tanque, self.navio)
        f.igual("analise", self.analise)
        f.igual("frasco", self.frasco)
        f.igual("etapa", self.etapa)
        f.igual("resultado", self.resultado)
        f.igual("situacao", self.situacao)
        f.contem("lida_por", self.quem)
        if self.digitados_hoje:  # lida_em: quando a leitura foi gravada; o dia é o de São Paulo
            f.add(f"(lida_em AT TIME ZONE 'America/Sao_Paulo')::date = {HOJE_SAO_PAULO}")
        return f

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Coleta de", self.data_de), ("Coleta até", self.data_ate), ("Origem", self.origem),
                ("Tanque", self.tanque), ("Navio", self.navio), ("Análise", self.analise), ("Frasco", self.frasco),
                ("Etapa", self.etapa), ("Resultado", self.resultado), ("Situação", self.situacao),
                ("Quem leu", self.quem), ("Digitados hoje", "Sim" if self.digitados_hoje else None)]


COLUNAS_TANQUES = [
    ("data_coleta", "Data da coleta"), ("origem", "Origem"), ("navio", "Navio"), ("tanque", "Tanque"),
    ("analise", "Análise"), ("metodo", "Método"), ("frasco", "Frasco"), ("etapa", "Etapa"), ("prevista", "Leitura prevista"),
    ("contagem", "Placas"), ("resultado", "Resultado"), ("situacao", "Situação"), ("lida_por", "Lido por"),
    ("lida_em", "Lido em"),
]

# ---------------------------------------------------------------- Drops (bi.drops)
DROPS_BASE = """
    SELECT origem, tanque, navio, data_coleta, drop, prevista, situacao, concluido_por, concluido_em,
           desvio_resultado
    FROM bi.drops
"""
ORDEM_DROPS = "prevista DESC, origem, navio, tanque, drop"


class FiltrosDrops:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data prevista do drop, a partir de"),
        data_ate: date | None = None,
        origem: Origem | None = None,
        tanque: str | None = None,
        navio: str | None = Query(default=None, description="Parte do nome"),
        drop: Literal["D5", "D10", "D15"] | None = None,
        situacao: Literal["Concluído", "Atrasado", "Vence hoje", "No prazo"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem concluiu"),
    ) -> None:
        self.data_de, self.data_ate, self.origem, self.tanque, self.navio = data_de, data_ate, origem, tanque, navio
        self.drop, self.situacao, self.quem = drop, situacao, quem

    def montar(self) -> _Filtro:
        f = _Filtro()
        _periodo(f, "prevista", self.data_de, self.data_ate)
        _comum(f, self.origem, self.tanque, self.navio)
        f.igual("drop", self.drop)
        f.igual("situacao", self.situacao)
        f.contem("concluido_por", self.quem)
        return f

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Prevista de", self.data_de), ("Prevista até", self.data_ate), ("Origem", self.origem),
                ("Tanque", self.tanque), ("Navio", self.navio), ("Drop", self.drop), ("Situação", self.situacao),
                ("Quem concluiu", self.quem)]


COLUNAS_DROPS = [
    ("data_coleta", "Data da coleta"), ("origem", "Origem"), ("navio", "Navio"), ("tanque", "Tanque"),
    ("drop", "Drop"), ("prevista", "Prevista"), ("situacao", "Situação"), ("concluido_por", "Concluído por"),
    ("concluido_em", "Concluído em"), ("desvio_resultado", "Desvio"),
]

# ---------------------------------------------------------------- Desvios (bi.desvios: de drop e de tanque)
DESVIOS_BASE = """
    SELECT desvio_id, tipo, origem, tanque, navio, data_coleta, analise, frasco, data_abertura, prazo, status, resultado,
           contagem, temperaturas, aberto_por, resultado_por, data_resultado, situacao
    FROM bi.desvios
"""
ORDEM_DESVIOS = "status = 'Concluído', prazo DESC, data_abertura DESC, tanque"


class FiltrosDesvios:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data de abertura, a partir de"),
        data_ate: date | None = None,
        tipo: Literal["Drop", "Tanque"] | None = None,
        origem: Origem | None = None,
        tanque: str | None = None,
        navio: str | None = Query(default=None, description="Parte do nome"),
        aberto: Literal["Abertos", "Concluídos"] | None = Query(default=None, description="Abertos ou concluídos"),
        situacao: Literal["Atrasado", "Vence hoje", "No prazo", "Concluído"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem abriu ou deu o resultado"),
    ) -> None:
        self.data_de, self.data_ate, self.tipo, self.origem = data_de, data_ate, tipo, origem
        self.tanque, self.navio, self.aberto, self.situacao, self.quem = tanque, navio, aberto, situacao, quem

    def montar(self) -> _Filtro:
        f = _Filtro()
        _periodo(f, "data_abertura", self.data_de, self.data_ate)
        f.igual("tipo", self.tipo)
        _comum(f, self.origem, self.tanque, self.navio)
        if self.aberto == "Abertos":
            f.add("status <> 'Concluído'")
        elif self.aberto == "Concluídos":
            f.add("status = 'Concluído'")
        f.igual("situacao", self.situacao)
        if self.quem and self.quem.strip():
            q = f"%{self.quem.strip()}%"
            f.add("(aberto_por ILIKE %s OR resultado_por ILIKE %s)", q, q)
        return f

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Aberto de", self.data_de), ("Aberto até", self.data_ate), ("Tipo", self.tipo),
                ("Origem", self.origem), ("Tanque", self.tanque), ("Navio", self.navio), ("Abertos ou concluídos", self.aberto),
                ("Situação", self.situacao), ("Quem", self.quem)]


COLUNAS_DESVIOS = [
    ("tipo", "Tipo"), ("origem", "Origem"), ("navio", "Navio"), ("tanque", "Tanque"), ("data_coleta", "Data da coleta"),
    ("analise", "Análise"), ("frasco", "Frasco"), ("data_abertura", "Aberto em"), ("prazo", "Prazo"),
    ("status", "Status"), ("resultado", "Resultado"), ("contagem", "Placas"), ("temperaturas", "Cresceu em"),
    ("aberto_por", "Aberto por"), ("resultado_por", "Resultado por"), ("data_resultado", "Data do resultado"),
    ("situacao", "Situação"),
]


# ---------------------------------------------------------------- Rotas (tela e Excel)
@roteador.get("/tanques", response_model=Pagina)
def tanques(
    filtros: FiltrosTanques = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=LIMITE_TUDO),
    tudo: bool = Query(default=False, description=TUDO_DESCRICAO),
    resumo: bool = Query(default=True, description=RESUMO_DESCRICAO),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Pagina:
    _barrar_coletor(pessoa)
    return _paginar(con, TANQUES_BASE, filtros.montar(), ORDEM_TANQUES, pagina, por_pagina, busca, tudo, resumo)


@roteador.get("/drops", response_model=Pagina)
def drops(
    filtros: FiltrosDrops = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=LIMITE_TUDO),
    tudo: bool = Query(default=False, description=TUDO_DESCRICAO),
    resumo: bool = Query(default=True, description=RESUMO_DESCRICAO),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Pagina:
    _barrar_coletor(pessoa)
    return _paginar(con, DROPS_BASE, filtros.montar(), ORDEM_DROPS, pagina, por_pagina, busca, tudo, resumo)


@roteador.get("/desvios", response_model=Pagina)
def desvios(
    filtros: FiltrosDesvios = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pagina: int = Query(default=1, ge=1),
    por_pagina: int = Query(default=50, ge=1, le=LIMITE_TUDO),
    tudo: bool = Query(default=False, description=TUDO_DESCRICAO),
    resumo: bool = Query(default=True, description=RESUMO_DESCRICAO),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Pagina:
    _barrar_coletor(pessoa)
    return _paginar(con, DESVIOS_BASE, filtros.montar(), ORDEM_DESVIOS, pagina, por_pagina, busca, tudo, resumo)


_XLSX = {"response_class": Response, "responses": {200: {"content": {MIME_XLSX: {}}}}}


@roteador.get("/tanques/excel", **_XLSX)
def tanques_excel(
    filtros: FiltrosTanques = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    _barrar_coletor(pessoa)
    linhas = _linhas_para_excel(con, TANQUES_BASE, filtros.montar(), ORDEM_TANQUES, busca)
    return resposta_xlsx(planilha("Tanques", COLUNAS_TANQUES, linhas, filtros.descricao()), "tanques")


@roteador.get("/drops/excel", **_XLSX)
def drops_excel(
    filtros: FiltrosDrops = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    _barrar_coletor(pessoa)
    linhas = _linhas_para_excel(con, DROPS_BASE, filtros.montar(), ORDEM_DROPS, busca)
    return resposta_xlsx(planilha("Drops", COLUNAS_DROPS, linhas, filtros.descricao()), "drops")


@roteador.get("/desvios/excel", **_XLSX)
def desvios_excel(
    filtros: FiltrosDesvios = Depends(),
    busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    _barrar_coletor(pessoa)
    linhas = _linhas_para_excel(con, DESVIOS_BASE, filtros.montar(), ORDEM_DESVIOS, busca)
    return resposta_xlsx(planilha("Desvios", COLUNAS_DESVIOS, linhas, filtros.descricao()), "desvios")
