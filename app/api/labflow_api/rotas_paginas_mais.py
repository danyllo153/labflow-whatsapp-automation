"""Páginas do laboratório, só leitura: Embarque, TAB e Coliformes, Recebimento NFC e Visão geral.

Spec: 07-app-pwa.md (v1.0), "5. Páginas do laboratório"; 08-fluxos.md A11. Tarefa: APP-018 (Navios foi para rotas_navios_tanques.py
na APP-019b).
Mesmo padrão das outras páginas: leem SEMPRE pelas views do Power BI (schema bi), mesmos filtros na tela e no Excel.
São páginas de análise: o Coletor não as vê (07, Permissões).
"""

from datetime import date, timedelta
from typing import Any, Literal
from urllib.parse import quote

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from pydantic import BaseModel

from labflow_api import rotas_importar_resultados, testes_por_navio
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.excel import MIME_XLSX, planilha, resposta_xlsx
from labflow_api.permissoes import exigir
from labflow_api.rotas_paginas import (
    ANALISES_DA_TABELA,
    HOJE_SAO_PAULO,
    LIMITE_TUDO,
    RESUMO_DESCRICAO,
    TUDO_DESCRICAO,
    Pagina,
    _barrar_coletor,
    _Filtro,
    _linhas_para_excel,
    _paginar,
    filtro_por_lote,
    por_lote,
)
from labflow_api.rotas_pendencias import BLOCOS, PENDENCIAS_SQL

roteador = APIRouter(prefix="/paginas", tags=["páginas"])
# importar resultados antigos de TAB e Coliformes (migration 116): /paginas/importar-resultados/...
roteador.include_router(rotas_importar_resultados.roteador)


def _periodo(f: _Filtro, coluna: str, de: date | None, ate: date | None) -> None:
    if de:
        f.add(f"{coluna} >= %s", de)
    if ate:
        f.add(f"{coluna} <= %s", ate)


# ---------------------------------------------------------------- Embarque (bi.contagens, origem Embarque)
EMBARQUE_BASE = """
    SELECT navio, linha, fase, load, item, fabrica, lote_amostra AS amostra, analise, prevista, resultado,
           CASE WHEN lido AND alarme THEN 'Não ok' WHEN lido THEN 'Ok' ELSE situacao END AS situacao,
           lido_por, data_leitura
    FROM bi.contagens
    WHERE origem = 'Embarque'
"""
EMBARQUE_POR_AMOSTRA = por_lote(EMBARQUE_BASE, "navio, linha, fase, load, item, fabrica, amostra")
ORDEM_EMBARQUE = "prevista DESC, navio, linha, fase, load, amostra"


class FiltrosEmbarque:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data prevista da leitura, a partir de"),
        data_ate: date | None = None,
        navio: str | None = Query(default=None, description="Parte do nome, ex.: NAVIO TESTE 1"),
        linha: int | None = None,
        fase: int | None = None,
        load: str | None = None,
        fabrica: str | None = Query(default=None, description="Sigla ou várias, separadas por vírgula: AQA ou AQA,COL"),
        analise: Literal["C.T 48h", "B.L 72h", "B.L 120h"] | None = None,
        situacao: Literal["Ok", "Não ok", "Atrasado", "Vence hoje", "No prazo"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem leu"),
        resultado: str | None = Query(default=None, max_length=10, description='O resultado, ex.: "<10"'),
        digitados_hoje: bool = Query(default=False, description="Só o que teve resultado digitado hoje (dia de São Paulo)"),
    ) -> None:
        self.digitados_hoje = digitados_hoje
        self.data_de, self.data_ate, self.navio, self.linha, self.fase = data_de, data_ate, navio, linha, fase
        self.load, self.fabrica, self.analise, self.situacao, self.quem = load, fabrica, analise, situacao, quem
        self.resultado = resultado

    def montar(self, por_lote: bool = False) -> _Filtro:
        """Uma linha por análise (o gráfico); por_lote: uma linha por amostra, com C.T, B.L 72h e B.L 120h (a tabela)."""
        f = _Filtro()
        _periodo(f, "prevista", self.data_de, self.data_ate)
        if self.digitados_hoje:  # data_leitura: dia (São Paulo) em que o resultado foi gravado; por lote vale a mais recente
            f.add(f"data_leitura = {HOJE_SAO_PAULO}")
        if por_lote:
            f.periodo_do_lote(self.data_de, self.data_ate)  # poda antes de agrupar (o filtro acima continua valendo)
        f.contem("navio", self.navio)
        f.igual("linha", self.linha)
        f.igual("fase", self.fase)
        f.igual("load", self.load.strip() if self.load else None)
        f.uma_de("fabrica", self.fabrica)
        if por_lote:
            filtro_por_lote(f, self.analise, self.situacao, self.resultado)
        else:
            f.igual("analise", self.analise)
            f.igual("situacao", self.situacao)
            f.igual("resultado", "".join(self.resultado.split()) if self.resultado else None)
        f.contem("lido_por", self.quem)
        return f

    def montar_tabela(self) -> _Filtro:
        return self.montar(por_lote=True)

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Prevista de", self.data_de), ("Prevista até", self.data_ate), ("Navio", self.navio),
                ("Linha", self.linha), ("Fase", self.fase), ("Load", self.load), ("Fábrica", self.fabrica),
                ("Análise", self.analise),
                ("Situação", self.situacao), ("Quem leu", self.quem), ("Resultado", self.resultado),
                ("Digitados hoje", "Sim" if self.digitados_hoje else None)]


COLUNAS_EMBARQUE = [
    ("navio", "Navio"), ("linha", "Linha"), ("fase", "Fase"), ("load", "Load"), ("item", "Item"),
    ("fabrica", "Fábrica"), ("amostra", "Amostra"), ("prevista", "Leitura prevista"),
    ("ct_48", "C.T 48h"), ("bl_72", "B.L 72h"), ("bl_120", "B.L 120h"), ("situacao", "Situação"), ("lido_por", "Lido por"),
    ("data_leitura", "Data da leitura"),
]

# ---------------------------------------------------------------- TAB e Coliformes (bi.testes; inclui Howard)
TESTES_BASE = """
    SELECT b.teste_id, b.teste,
           CASE WHEN b.origem = 'Tank farm' AND co.origem = 'navio' THEN 'Navio' ELSE b.origem END AS origem,
           b.load_ou_tanque AS referencia, b.alvo, b.fabrica, b.navio_fase, b.data_feito, b.status, b.resultado,
           b.howard_percentual, b.proxima_etapa, b.situacao, b.feito_por, b.resultado_por, b.data_resultado,
           b.fonte, b.valor, b.observacao, b.importado_por, b.importado_em
    FROM bi.testes b
    LEFT JOIN public.testes tt ON tt.id = b.teste_id
    LEFT JOIN public.coletas co ON co.id = tt.coleta_id
"""
ORDEM_TESTES = "situacao = 'Concluído', data_feito DESC, teste, referencia, alvo"


class FiltrosTestes:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data em que o teste foi feito, a partir de"),
        data_ate: date | None = None,
        teste: Literal["TAB", "Coliformes", "Howard"] | None = None,
        origem: Literal["Recebimento", "Embarque", "Tank farm", "Navio"] | None = None,
        referencia: str | None = Query(default=None, description="Load ou tanque (parte do texto)"),
        status: Literal["No caldo", "Estriado", "Incubado", "Em confirmação", "Positivo, em confirmação", "Concluído"] | None = None,
        resultado: Literal["Positivo", "Negativo"] | None = None,
        situacao: Literal["Atrasado", "Vence hoje", "No prazo", "Concluído"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem fez ou deu o resultado"),
        navio_id: int | None = Query(default=None, ge=1, description="Navio do cadastro (Nossos navios): todas as amostras dele"),
        viagem_id: int | None = Query(default=None, ge=1, description="Viagem do cadastro: só as amostras dessa viagem"),
        digitados_hoje: bool = Query(default=False, description="Só o que teve resultado digitado hoje (dia de São Paulo)"),
    ) -> None:
        self.digitados_hoje = digitados_hoje
        self.data_de, self.data_ate, self.teste, self.origem, self.referencia = data_de, data_ate, teste, origem, referencia
        self.status, self.resultado, self.situacao, self.quem = status, resultado, situacao, quem
        self.navio_id, self.viagem_id = navio_id, viagem_id
        self.navio_nome: str | None = None
        self.viagem_nome: str | None = None

    def rotular(self, con: psycopg.Connection) -> None:
        self.navio_nome, self.viagem_nome = testes_por_navio.rotulos(con, self.navio_id, self.viagem_id)

    def montar(self) -> _Filtro:
        f = _Filtro()
        _periodo(f, "data_feito", self.data_de, self.data_ate)
        if self.digitados_hoje:  # o resultado do teste foi dado hoje (data_resultado, dia de São Paulo)
            f.add(f"data_resultado = {HOJE_SAO_PAULO}")
        f.igual("teste", self.teste)
        f.igual("origem", self.origem)
        f.contem("referencia", self.referencia)
        f.igual("status", self.status)
        f.igual("resultado", self.resultado)
        f.igual("situacao", self.situacao)
        if self.quem and self.quem.strip():
            q = f"%{self.quem.strip()}%"
            f.add("(feito_por ILIKE %s OR resultado_por ILIKE %s)", q, q)
        if self.navio_id is not None or self.viagem_id is not None:
            f.add(testes_por_navio.CONDICAO_NAVIO, *testes_por_navio.valores(self.navio_id, self.viagem_id))
        return f

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Feito de", self.data_de), ("Feito até", self.data_ate), ("Teste", self.teste), ("Origem", self.origem),
                ("Load ou tanque", self.referencia), ("Status", self.status), ("Resultado", self.resultado),
                ("Situação", self.situacao), ("Quem", self.quem), ("Navio", self.navio_nome), ("Viagem", self.viagem_nome),
                ("Digitados hoje", "Sim" if self.digitados_hoje else None)]


COLUNAS_TESTES = [
    ("teste", "Teste"), ("origem", "Origem"), ("referencia", "Load ou tanque"), ("alvo", "Composta / lote"),
    ("fabrica", "Fábrica"), ("navio_fase", "Navio e fase"), ("data_feito", "Feito em"), ("status", "Status"),
    ("resultado", "Resultado"), ("howard_percentual", "Howard (%)"), ("proxima_etapa", "Próxima etapa"),
    ("situacao", "Situação"), ("feito_por", "Feito por"), ("resultado_por", "Resultado por"),
    ("fonte", "Registro"), ("valor", "Valor"), ("observacao", "Observação"), ("importado_por", "Importado por"),
    ("importado_em", "Importado em"),
]

# ---------------------------------------------------------------- Recebimento NFC (bi.recebimento_nfc)
# Sem situação Ok / Não ok: o NFC recebido não usa os limites do concentrado (decisão de 14/10/2026, migration 027).
RECEBIMENTO_NFC_BASE = """
    SELECT load, item, fabrica, lote, amostra, diluicao_texto AS diluicao, data_recebimento, analise, prevista,
           valor_lido, resultado, situacao, lido_por, data_leitura
    FROM bi.recebimento_nfc
"""
# a tabela (01/11): uma linha por lote e amostra, com o C.T 48h, o B.L 72h e o B.L 120h lado a lado, como no FCOJ.
# Sem Ok / Não ok: a situação da linha é a pior das três (Atrasado, Vence hoje, No prazo) ou Lido quando as três foram lidas.
RECEBIMENTO_NFC_POR_LOTE = f"""
    SELECT load, item, fabrica, lote, amostra, diluicao, data_recebimento, min(prevista) AS prevista,
           {", ".join(f"max(resultado) FILTER (WHERE analise = '{a}') AS {c}, max(situacao) FILTER (WHERE analise = '{a}') AS situacao_{c}"
                      for a, c in ANALISES_DA_TABELA)},
           CASE WHEN bool_or(situacao = 'Atrasado') THEN 'Atrasado' WHEN bool_or(situacao = 'Vence hoje') THEN 'Vence hoje'
                WHEN bool_or(situacao = 'No prazo') THEN 'No prazo' ELSE 'Lido' END AS situacao,
           string_agg(DISTINCT lido_por, ', ') AS lido_por, max(data_leitura) AS data_leitura
    FROM ({RECEBIMENTO_NFC_BASE}) x
    GROUP BY load, item, fabrica, lote, amostra, diluicao, data_recebimento
"""
ORDEM_RECEBIMENTO_NFC = "data_recebimento DESC, load, lote, amostra"


class FiltrosRecebimentoNfc:
    def __init__(
        self,
        data_de: date | None = Query(default=None, description="Data do recebimento, a partir de"),
        data_ate: date | None = None,
        load: str | None = None,
        lote: int | None = None,
        fabrica: str | None = Query(default=None, description="Sigla ou várias, separadas por vírgula: AQA ou AQA,COL"),
        amostra: Literal["Fresh", "Pasteurizado"] | None = None,
        analise: Literal["C.T 48h", "B.L 72h", "B.L 120h"] | None = None,
        situacao: Literal["Lido", "Atrasado", "Vence hoje", "No prazo"] | None = None,
        quem: str | None = Query(default=None, description="Parte do nome de quem leu"),
        digitados_hoje: bool = Query(default=False, description="Só o que teve resultado digitado hoje (dia de São Paulo)"),
    ) -> None:
        self.digitados_hoje = digitados_hoje
        self.data_de, self.data_ate, self.load, self.lote, self.fabrica = data_de, data_ate, load, lote, fabrica
        self.amostra, self.analise, self.situacao, self.quem = amostra, analise, situacao, quem

    def montar(self, por_lote: bool = False) -> _Filtro:
        """Uma linha por análise (o gráfico); por_lote: uma linha por lote e amostra, com as três análises (a tabela)."""
        f = _Filtro()
        _periodo(f, "data_recebimento", self.data_de, self.data_ate)
        if self.digitados_hoje:  # data_leitura: dia (São Paulo) em que o resultado foi gravado; por lote vale a mais recente
            f.add(f"data_leitura = {HOJE_SAO_PAULO}")
        f.igual("load", self.load.strip() if self.load else None)
        f.igual("lote", self.lote)
        f.uma_de("fabrica", self.fabrica)
        f.igual("amostra", self.amostra)
        if por_lote:
            filtro_por_lote(f, self.analise, self.situacao, None)
        else:
            f.igual("analise", self.analise)
            f.igual("situacao", self.situacao)
        f.contem("lido_por", self.quem)
        return f

    def montar_tabela(self) -> _Filtro:
        return self.montar(por_lote=True)

    def descricao(self) -> list[tuple[str, Any]]:
        return [("Recebido de", self.data_de), ("Recebido até", self.data_ate), ("Load", self.load), ("Lote", self.lote),
                ("Fábrica", self.fabrica), ("Amostra", self.amostra), ("Análise", self.analise), ("Situação", self.situacao), ("Quem leu", self.quem),
                ("Digitados hoje", "Sim" if self.digitados_hoje else None)]


COLUNAS_RECEBIMENTO_NFC = [
    ("load", "Load"), ("item", "Item"), ("fabrica", "Fábrica"), ("lote", "Lote"), ("amostra", "Amostra"),
    ("diluicao", "Diluição"), ("data_recebimento", "Recebido em"), ("prevista", "Leitura prevista"),
    ("ct_48", "C.T 48h"), ("bl_72", "B.L 72h"), ("bl_120", "B.L 120h"), ("situacao", "Situação"),
    ("lido_por", "Lido por"), ("data_leitura", "Data da leitura"),
]

# ---------------------------------------------------------------- Rotas de lista e Excel (mesmo molde para todas)
PAGINAS = {
    "embarque": (EMBARQUE_POR_AMOSTRA, ORDEM_EMBARQUE, FiltrosEmbarque, "Embarque", COLUNAS_EMBARQUE),
    "testes": (TESTES_BASE, ORDEM_TESTES, FiltrosTestes, "TAB e Coliformes", COLUNAS_TESTES),
    "recebimento-nfc": (RECEBIMENTO_NFC_POR_LOTE, ORDEM_RECEBIMENTO_NFC, FiltrosRecebimentoNfc, "Recebimento NFC",
                        COLUNAS_RECEBIMENTO_NFC),
}


def _da_tabela(filtros) -> _Filtro:
    """O filtro da tabela: uma linha por amostra no embarque e no NFC (montar_tabela); nas outras, o mesmo do gráfico."""
    return filtros.montar_tabela() if hasattr(filtros, "montar_tabela") else filtros.montar()


def _registrar(caminho: str) -> None:
    base, ordem, Filtros, titulo, colunas = PAGINAS[caminho]

    def lista(
        filtros: Filtros = Depends(),  # type: ignore[valid-type]
        busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
        pagina: int = Query(default=1, ge=1),
        por_pagina: int = Query(default=50, ge=1, le=LIMITE_TUDO),
        tudo: bool = Query(default=False, description=TUDO_DESCRICAO),
        resumo: bool = Query(default=True, description=RESUMO_DESCRICAO),
        pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
        con: psycopg.Connection = Depends(obter_conexao),
    ) -> Pagina:
        _barrar_coletor(pessoa)
        return _paginar(con, base, _da_tabela(filtros), ordem, pagina, por_pagina, busca, tudo, resumo)

    def excel(
        filtros: Filtros = Depends(),  # type: ignore[valid-type]
        busca: str = Query(default="", max_length=60, description="Texto em qualquer coluna"),
        pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
        con: psycopg.Connection = Depends(obter_conexao),
    ) -> Response:
        _barrar_coletor(pessoa)
        if hasattr(filtros, "rotular"):
            filtros.rotular(con)
        linhas = _linhas_para_excel(con, base, _da_tabela(filtros), ordem, busca)
        return resposta_xlsx(planilha(titulo, colunas, linhas, filtros.descricao()), caminho)

    roteador.add_api_route(f"/{caminho}", lista, methods=["GET"], response_model=Pagina, name=f"pagina_{caminho}",
                           summary=f"Página {titulo}")
    roteador.add_api_route(f"/{caminho}/excel", excel, methods=["GET"], response_class=Response,
                           responses={200: {"content": {MIME_XLSX: {}}}}, name=f"excel_{caminho}",
                           summary=f"Excel da página {titulo}")


for _caminho in PAGINAS:
    _registrar(_caminho)


# ---------------------------------------------------------------- Visão geral (números do período e alertas)
class Numero(BaseModel):
    chave: str
    rotulo: str
    valor: int


class PendenciasDoBloco(BaseModel):
    bloco: str
    vence_hoje: int
    atrasados: int


class Alerta(BaseModel):
    pagina: str  # recebimento, embarque ou tanques
    caminho: str  # onde a tela abre o alerta: o tanque, o navio ou a página filtrada
    referencia: str
    analise: str
    resultado: str
    data: date | None


class PontoDoDia(BaseModel):
    dia: date
    registradas: int  # leituras de NFC, drops concluídos, C.T/B.L, Recebimento NFC e resultados de TAB, Coliformes e Howard do dia
    nao_ok: int  # C.T/B.L Não ok, resultados positivos e desvios abertos no dia


# um ponto por dia do período, pelas mesmas views do Power BI (APP-032: gráficos da Visão geral)
SERIE_SQL = """
WITH dias AS (SELECT g::date AS dia FROM generate_series(%(de)s::date, %(ate)s::date, interval '1 day') AS g),
reg AS (
    SELECT dia, count(*) AS n FROM (
        SELECT (lida_em AT TIME ZONE 'America/Sao_Paulo')::date AS dia FROM bi.leituras_nfc
          WHERE lida_em >= %(de)s::date - 1 AND lida_em < %(ate)s::date + 2
        UNION ALL
        SELECT (concluido_em AT TIME ZONE 'America/Sao_Paulo')::date FROM bi.drops
          WHERE concluido_em >= %(de)s::date - 1 AND concluido_em < %(ate)s::date + 2
        UNION ALL
        SELECT data_leitura FROM bi.contagens WHERE lido AND data_leitura BETWEEN %(de)s AND %(ate)s
        UNION ALL
        SELECT data_leitura FROM bi.recebimento_nfc WHERE lido AND data_leitura BETWEEN %(de)s AND %(ate)s
        UNION ALL
        SELECT data_resultado FROM bi.testes WHERE data_resultado BETWEEN %(de)s AND %(ate)s
    ) x GROUP BY dia
),
nok AS (
    SELECT dia, count(*) AS n FROM (
        SELECT data_leitura AS dia FROM bi.contagens WHERE lido AND alarme AND data_leitura BETWEEN %(de)s AND %(ate)s
        UNION ALL
        SELECT data_resultado FROM bi.testes WHERE positivo AND data_resultado BETWEEN %(de)s AND %(ate)s
        UNION ALL
        SELECT data_abertura FROM bi.desvios WHERE data_abertura BETWEEN %(de)s AND %(ate)s
    ) x GROUP BY dia
)
SELECT d.dia, coalesce(reg.n, 0), coalesce(nok.n, 0)
FROM dias d LEFT JOIN reg ON reg.dia = d.dia LEFT JOIN nok ON nok.dia = d.dia
ORDER BY d.dia
"""
LIMITE_SERIE_DIAS = 366


class VisaoGeral(BaseModel):
    data_de: date
    data_ate: date
    numeros: list[Numero]
    pendencias: list[PendenciasDoBloco]
    alertas: list[Alerta]  # os Não ok do período, mais recentes primeiro (até 20)
    serie: list[PontoDoDia]  # um ponto por dia do período, para os gráficos


NUMEROS_SQL = [
    ("coletas", "Coletas", "SELECT count(*) FROM bi.coletas WHERE data_coleta BETWEEN %(de)s AND %(ate)s"),
    ("leituras_tanques", "Leituras de tanque feitas",
     "SELECT count(*) FROM bi.leituras_nfc WHERE lida AND data_coleta BETWEEN %(de)s AND %(ate)s"),
    ("tanques_nao_ok", "Leituras de tanque Não ok",
     "SELECT count(*) FROM bi.leituras_nfc WHERE resultado = 'Não ok' AND data_coleta BETWEEN %(de)s AND %(ate)s"),
    ("drops_concluidos", "Drops concluídos",
     "SELECT count(*) FROM bi.drops WHERE concluido AND prevista BETWEEN %(de)s AND %(ate)s"),
    ("recebimento_lidas", "Leituras de recebimento",
     "SELECT count(*) FROM bi.contagens WHERE origem = 'Recebimento' AND lido AND prevista BETWEEN %(de)s AND %(ate)s"),
    ("recebimento_nao_ok", "Recebimento Não ok",
     "SELECT count(*) FROM bi.contagens WHERE origem = 'Recebimento' AND lido AND alarme AND prevista BETWEEN %(de)s AND %(ate)s"),
    ("embarque_nao_ok", "Embarque Não ok",
     "SELECT count(*) FROM bi.contagens WHERE origem = 'Embarque' AND lido AND alarme AND prevista BETWEEN %(de)s AND %(ate)s"),
    ("testes_positivos", "TAB e Coliformes positivos",
     "SELECT count(*) FROM bi.testes WHERE resultado = 'Positivo' AND data_feito BETWEEN %(de)s AND %(ate)s"),
    ("desvios_abertos", "Desvios abertos (agora)", "SELECT count(*) FROM bi.desvios WHERE status <> 'Concluído'"),
]

ALERTAS_SQL = """
    SELECT * FROM (
        SELECT CASE origem WHEN 'Recebimento' THEN 'recebimento' ELSE 'embarque' END AS pagina,
               CASE WHEN origem = 'Recebimento' THEN 'Load ' || load || ' · lote ' || lote_amostra
                    ELSE coalesce(navio, '') || ' · load ' || load || ' · ' || lote_amostra END AS referencia,
               analise, resultado, data_leitura AS data, load, navio, NULL::bigint AS coleta_id, origem
        FROM bi.contagens WHERE lido AND alarme AND prevista BETWEEN %(de)s AND %(ate)s
        UNION ALL
        SELECT 'tanques',
               CASE WHEN origem = 'Terra' THEN 'Tanque ' || tanque ELSE navio || ' · tanque ' || tanque END,
               analise || ' ' || frasco || ' · ' || etapa, contagem, (lida_em AT TIME ZONE 'America/Sao_Paulo')::date,
               NULL, navio, coleta_id, origem
        FROM bi.leituras_nfc WHERE resultado = 'Não ok' AND data_coleta BETWEEN %(de)s AND %(ate)s
    ) a
    ORDER BY data DESC NULLS LAST, referencia
    LIMIT 20
"""


def _caminho_do_alerta(pagina: str, load: str | None, navio: str | None, coleta_id: int | None, origem: str) -> str:
    if pagina == "tanques":
        return f"/paginas/tanques-terra/{coleta_id}" if origem == "Terra" else f"/paginas/navios/{quote(navio or '')}"
    if pagina == "embarque":
        return f"/paginas/navios/{quote(navio or '')}"
    return f"/paginas/recebimento?load={quote(load or '')}"

DIAS_PADRAO = 30


@roteador.get("/visao-geral", response_model=VisaoGeral)
def visao_geral(
    data_de: date | None = Query(default=None, description="Início do período (padrão: 30 dias atrás)"),
    data_ate: date | None = Query(default=None, description="Fim do período (padrão: hoje)"),
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> VisaoGeral:
    _barrar_coletor(pessoa)
    hoje = con.execute("SELECT CURRENT_DATE").fetchone()[0]  # "hoje" do banco (America/Sao_Paulo), como as views
    ate = data_ate or hoje
    de = data_de or (ate - timedelta(days=DIAS_PADRAO - 1))
    if de > ate:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "O início do período é depois do fim.")
    periodo = {"de": de, "ate": ate}
    numeros = [Numero(chave=c, rotulo=r, valor=con.execute(sql, periodo).fetchone()[0]) for c, r, sql in NUMEROS_SQL]
    por_bloco = {
        b: (vh, at)
        for b, vh, at in con.execute(
            f"SELECT bloco, count(*) FILTER (WHERE situacao = 'Vence hoje'), count(*) FILTER (WHERE situacao = 'Atrasado') "
            f"FROM ({PENDENCIAS_SQL}) p GROUP BY bloco"
        ).fetchall()
    }
    pendencias = [PendenciasDoBloco(bloco=b, vence_hoje=por_bloco.get(b, (0, 0))[0], atrasados=por_bloco.get(b, (0, 0))[1])
                  for b in BLOCOS]
    alertas = [
        Alerta(pagina=p, caminho=_caminho_do_alerta(p, ld, nv, cid, og), referencia=r or "", analise=a or "",
               resultado=res or "", data=d)
        for p, r, a, res, d, ld, nv, cid, og in con.execute(ALERTAS_SQL, periodo).fetchall()
    ]
    if (ate - de).days >= LIMITE_SERIE_DIAS:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha um período de até um ano.")
    serie = [PontoDoDia(dia=d, registradas=r, nao_ok=n) for d, r, n in con.execute(SERIE_SQL, periodo).fetchall()]
    return VisaoGeral(data_de=de, data_ate=ate, numeros=numeros, pendencias=pendencias, alertas=alertas, serie=serie)
