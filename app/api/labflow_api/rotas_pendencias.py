"""Pendências de hoje: o que vence hoje e o que está atrasado.

Spec: 07-app-pwa.md (v1.0), "3. Início" (cartões Para hoje e Atrasados, lista "Para fazer agora" nos blocos do
relatório do dia); 06-api-e-auth.md, "Primeiros endpoints". Tarefas: APP-010 e APP-014 (número de desvios abertos).
Lê SEMPRE as views do Power BI (schema bi), que já calculam a situação ("Vence hoje", "Atrasado") com o "hoje"
do banco; assim o app, o painel e o relatório do bot contam igual. Exceção: águas e superfícies (APP-037), que
nasceram no app e são lidas do schema app (rotas_aguas.PENDENCIAS_AGUAS_SQL).
"""

from datetime import date
from typing import Literal

import psycopg
from fastapi import APIRouter, Depends, Query
from pydantic import BaseModel

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_aguas import PENDENCIAS_AGUAS_SQL

roteador = APIRouter(tags=["pendências"])

BLOCOS = (
    "FCOJ Recebimento", "FCOJ Embarque", "NFC Tank farm", "NFC Navio", "Recebimento NFC", "Águas e superfícies", "Desvios",
)

# Poda das pendências (leva 3 de desempenho): a "situacao" das views é um CASE sobre CURRENT_DATE, então o PostgreSQL não
# consegue usar índice (nem desfazer o LEFT JOIN da leitura) olhando só `situacao IN ('Vence hoje', 'Atrasado')`, e o
# histórico inteiro (desde 2018) era lido a cada 60 s. Cada condição abaixo é IMPLICADA por essa situação, ramo a ramo, nas
# definições das views (migrations 013, 018/030, 019, 116, 135); por isso o resultado é o mesmo, e o filtro por situação
# continua valendo por cima de tudo. O teste test_pendencias_poda.py compara a consulta com e sem a poda em dados de vários anos.
#   contagens e recebimento_nfc: Lido = c.id IS NOT NULL; "Vence hoje" já 1 dia antes da prevista no B.L 72h (migration 135)
#   testes e desvios: 'Concluído' nunca é pendência; o prazo (proxima_etapa / prazo) é de hoje ou antes
#   drops e leituras_nfc: concluído/lida nunca é pendência; a prevista é de hoje ou antes
PODA_PENDENCIAS = {
    "P_CONTAGENS": "",  # o ramo de contagens usa CONTAGENS_PENDENTES_SQL (abaixo), que já traz só as não lidas
    "P_TESTES": " WHERE status <> 'Concluído' AND proxima_etapa <= CURRENT_DATE",
    "P_DROPS": " WHERE NOT concluido AND prevista <= CURRENT_DATE",
    "P_LEITURAS": " WHERE NOT lida AND prevista <= CURRENT_DATE",
    "P_RECEBIMENTO_NFC": " WHERE NOT lido AND prevista <= CURRENT_DATE + 1",
    "P_DESVIOS": " WHERE status <> 'Concluído' AND prazo <= CURRENT_DATE",
}


# As leituras (C.T 48h, B.L 72h, B.L 120h) de recebimento e embarque que AINDA NÃO foram lidas, com as colunas de bi.contagens
# que as pendências usam. A view bi.contagens liga a leitura com "c.recebimento_lote_id = ... OR c.embarque_amostra_id = ...":
# com o OU, o PostgreSQL só consegue juntar por `analise` (3 valores) e compara tudo com tudo (custo quadrático no histórico).
# Aqui "não lida" é um NOT EXISTS por origem, cada um pelo índice único de contagens (analise, recebimento_lote_id /
# embarque_amostra_id). É o mesmo conjunto: a linha tem leitura se existe contagem da mesma análise no lote OU na amostra
# (vp.recebimento_lote_id e vp.embarque_amostra_id nunca são os dois não nulos). A situação repete a regra da migration 135;
# o teste de equivalência compara com a view, então uma mudança futura nela quebra o teste em vez de divergir calada.
CONTAGENS_PENDENTES_SQL = """
    SELECT CASE vp.origem WHEN 'recebimento' THEN 'Recebimento' ELSE 'Embarque' END AS origem,
           l.numero AS load,
           trim(nv.nome || ' ' || nv.viagem) AS navio,
           e.linha,
           e.fase,
           CASE WHEN vp.origem = 'embarque' THEN 'A' || vp.numero ELSE vp.numero::text END AS lote_amostra,
           CASE vp.analise WHEN 'CT' THEN 'C.T 48h' WHEN 'BL72' THEN 'B.L 72h' ELSE 'B.L 120h' END AS analise,
           vp.prevista,
           CASE WHEN vp.prevista < CURRENT_DATE THEN 'Atrasado'
                WHEN vp.prevista = CURRENT_DATE OR (vp.analise = 'BL72' AND vp.prevista - 1 <= CURRENT_DATE) THEN 'Vence hoje'
                ELSE 'No prazo' END AS situacao
    FROM vw_contagens_previstas vp
    JOIN loads l ON l.id = vp.load_id
    LEFT JOIN embarque_amostras ea ON ea.id = vp.embarque_amostra_id
    LEFT JOIN embarques e ON e.id = ea.embarque_id
    LEFT JOIN navios nv ON nv.id = e.navio_id
    WHERE vp.prevista <= CURRENT_DATE + 1
      AND NOT EXISTS (SELECT 1 FROM contagens c WHERE c.analise = vp.analise AND c.recebimento_lote_id = vp.recebimento_lote_id)
      AND NOT EXISTS (SELECT 1 FROM contagens c WHERE c.analise = vp.analise AND c.embarque_amostra_id = vp.embarque_amostra_id)
    UNION ALL
    -- a Repetição FQ (160) conta como uma amostra normal, com o prazo a partir da data da análise dela (os resultados dela ficam em
    -- app.repeticoes_fcoj.resultados, não em contagens). Só nesta consulta: a referência sem poda (bi.contagens) não a conhece.
    SELECT CASE WHEN q.recebimento_lote_id IS NOT NULL THEN 'Recebimento' ELSE 'Embarque' END,
           l.numero, trim(nv.nome || ' ' || nv.viagem), e.linha, e.fase,
           CASE WHEN q.embarque_amostra_id IS NOT NULL THEN 'A' || ea.numero ELSE r.lote::text END || ' (repetição)',
           a.nome, q.data_analise + a.dias,
           CASE WHEN q.data_analise + a.dias < CURRENT_DATE THEN 'Atrasado'
                WHEN q.data_analise + a.dias = CURRENT_DATE OR (a.cod = 'BL72' AND q.data_analise + a.dias - 1 <= CURRENT_DATE) THEN 'Vence hoje'
                ELSE 'No prazo' END
    FROM app.repeticoes_fcoj q
    CROSS JOIN (VALUES ('CT', 'C.T 48h', 2), ('BL72', 'B.L 72h', 3), ('BL120', 'B.L 120h', 5)) AS a(cod, nome, dias)
    LEFT JOIN recebimento_lotes r ON r.id = q.recebimento_lote_id
    LEFT JOIN embarque_amostras ea ON ea.id = q.embarque_amostra_id
    LEFT JOIN embarques e ON e.id = ea.embarque_id
    LEFT JOIN navios nv ON nv.id = e.navio_id
    JOIN loads l ON l.id = coalesce(r.load_id, ea.load_id)
    WHERE q.data_analise + a.dias <= CURRENT_DATE + 1 AND NOT (q.resultados ? a.cod)
"""


def montar_pendencias_sql(com_poda: bool = True) -> str:
    """O SQL das pendências; sem poda é a consulta original (a referência dos testes de equivalência)."""
    sql = _PENDENCIAS_MODELO.replace("{T_CONTAGENS}", f"({CONTAGENS_PENDENTES_SQL}) contagens" if com_poda else "bi.contagens")
    for marca, condicao in PODA_PENDENCIAS.items():
        sql = sql.replace("{" + marca + "}", condicao if com_poda else "")
    return sql.replace("{AGUAS}", PENDENCIAS_AGUAS_SQL)  # águas e superfícies ficam no schema app (APP-037)


# Uma linha por pendência, no mesmo formato para todas as origens. Cada SELECT lê uma view bi.*.
_PENDENCIAS_MODELO = """
SELECT * FROM (
    SELECT CASE origem WHEN 'Recebimento' THEN 'FCOJ Recebimento' ELSE 'FCOJ Embarque' END AS bloco,
           'C.T/B.L' AS tipo,
           CASE WHEN origem = 'Recebimento' THEN 'Load ' || load || ' · lote ' || lote_amostra
                ELSE trim(coalesce(navio, '') || ' linha ' || coalesce(linha::text, '') || ' fase ' || coalesce(fase::text, ''))
                     || ' · load ' || load || ' · ' || lote_amostra END AS referencia,
           analise, prevista, situacao
    FROM {T_CONTAGENS}{P_CONTAGENS}
    UNION ALL
    SELECT CASE origem WHEN 'Recebimento' THEN 'FCOJ Recebimento' WHEN 'Embarque' THEN 'FCOJ Embarque'
                ELSE 'NFC Tank farm' END,
           teste,
           -- "Load 90009 · Composta #18, lote 8": sem o alvo, várias linhas do mesmo load ficavam iguais (APP-014)
           CASE WHEN origem IN ('Recebimento', 'Embarque') AND nullif(load_ou_tanque, '') IS NOT NULL
                THEN 'Load ' || load_ou_tanque || coalesce(' · ' || nullif(alvo, ''), '')
                ELSE coalesce(nullif(alvo, ''), load_ou_tanque) END,
           -- a próxima ação do teste (24/10): "TAB · para espalhar", "Coliformes · para ler"
           teste || CASE WHEN status = 'No caldo' AND teste = 'Coliformes' THEN ' · para estriar'
                         WHEN status = 'No caldo' THEN ' · para espalhar'
                         WHEN status IN ('Estriado', 'Incubado') THEN ' · para ler'
                         WHEN position('confirma' in status) > 0 THEN ' · para confirmar' ELSE '' END,
           proxima_etapa,
           situacao
    FROM bi.testes{P_TESTES}
    UNION ALL
    SELECT CASE origem WHEN 'Terra' THEN 'NFC Tank farm' ELSE 'NFC Navio' END,
           'Drop',
           CASE WHEN origem = 'Terra' THEN 'Tanque ' || tanque ELSE navio || ' · tanque ' || tanque END
             || ' (coleta ' || to_char(data_coleta, 'DD/MM') || ')',
           drop, prevista, situacao
    FROM bi.drops{P_DROPS}
    UNION ALL
    SELECT CASE origem WHEN 'Terra' THEN 'NFC Tank farm' ELSE 'NFC Navio' END,
           'Leitura de NFC',
           CASE WHEN origem = 'Terra' THEN 'Tanque ' || tanque ELSE navio || ' · tanque ' || tanque END
             || ' (coleta ' || to_char(data_coleta, 'DD/MM') || ')',
           analise || ' ' || frasco || ' · ' || etapa, prevista, situacao
    FROM bi.leituras_nfc{P_LEITURAS}
    UNION ALL
    -- o que a lista do bot traz além das leituras e dos testes (PB22, migration 106 do bot): o Stress de tanque por fazer
    -- e a composta esperando o Coliformes obrigatório ou o TAB. TAB e Coliformes em andamento já vêm de bi.testes.
    SELECT CASE WHEN p.grupo = 'Tanques' THEN CASE c.origem WHEN 'terra' THEN 'NFC Tank farm' ELSE 'NFC Navio' END
                ELSE CASE v.origem WHEN 'embarque' THEN 'FCOJ Embarque' ELSE 'FCOJ Recebimento' END END,
           CASE p.grupo WHEN 'Tanques' THEN 'Análise Stress' ELSE 'Composta' END,
           CASE WHEN p.grupo <> 'Tanques' THEN p.alvo
                WHEN c.origem = 'terra' THEN 'Tanque ' || c.tanque || ' (coleta ' || to_char(c.data_coleta, 'DD/MM') || ')'
                ELSE n.nome || ' ' || n.viagem || ' · tanque ' || c.tanque || ' (coleta ' || to_char(c.data_coleta, 'DD/MM') || ')' END,
           CASE p.grupo WHEN 'Tanques' THEN 'Stress · para analisar' ELSE p.etapa END,
           p.prevista,
           CASE WHEN p.atrasado THEN 'Atrasado' ELSE 'Vence hoje' END
    FROM vw_pendencias_do_dia p
    LEFT JOIN coletas c ON p.tabela = 'coletas' AND c.id = p.ref_id
    LEFT JOIN navios n ON n.id = c.navio_id
    LEFT JOIN vw_compostas v ON p.tabela = 'compostas' AND v.id = p.ref_id
    WHERE p.grupo IN ('Tanques', 'Compostas')
      -- o Stress de tanque só entra quando chega o dia dele (24 h depois do Normal); antes disso fica fora
      AND (p.grupo <> 'Tanques' OR p.prevista <= (now() AT TIME ZONE 'America/Sao_Paulo')::date)
    UNION ALL
    -- tanque coletado (terra ou navio) ainda sem o frasco Normal analisado: é a primeira análise, no dia da coleta.
    -- Coleta com data futura só entra quando o dia chega; a janela de 30 dias é a mesma do bloco do Turno.
    SELECT CASE c.origem WHEN 'terra' THEN 'NFC Tank farm' ELSE 'NFC Navio' END,
           'Análise Normal',
           CASE WHEN c.origem = 'terra' THEN 'Tanque ' || c.tanque
                ELSE n.nome || ' ' || n.viagem || ' · tanque ' || c.tanque END
             || ' (coleta ' || to_char(c.data_coleta, 'DD/MM') || ')',
           'Normal · para analisar', c.data_coleta,
           CASE WHEN c.data_coleta < (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN 'Atrasado' ELSE 'Vence hoje' END
    FROM coletas c LEFT JOIN navios n ON n.id = c.navio_id
    WHERE c.data_coleta BETWEEN (now() AT TIME ZONE 'America/Sao_Paulo')::date - 30
                            AND (now() AT TIME ZONE 'America/Sao_Paulo')::date
      AND NOT EXISTS (SELECT 1 FROM analises a WHERE a.coleta_id = c.id AND a.frasco = 'Normal')
    UNION ALL
    SELECT 'Recebimento NFC', 'C.T/B.L', 'Load ' || load || ' · lote ' || lote, analise, prevista, situacao
    FROM bi.recebimento_nfc{P_RECEBIMENTO_NFC}
    UNION ALL
    SELECT 'Desvios', 'Desvio de ' || lower(tipo),
           CASE WHEN origem = 'Terra' THEN 'Tanque ' || tanque ELSE navio || ' · tanque ' || tanque END,
           coalesce(analise, drop, ''), prazo, situacao
    FROM bi.desvios{P_DESVIOS}
    UNION ALL
{AGUAS}
) p
WHERE situacao IN ('Vence hoje', 'Atrasado')
"""
PENDENCIAS_SQL = montar_pendencias_sql(True)


class Pendencia(BaseModel):
    bloco: str
    tipo: str
    referencia: str
    analise: str
    prevista: date | None
    situacao: str  # "Vence hoje" ou "Atrasado"
    grupo: str  # o que se faz junto (24/10): "TAB · para espalhar", "NAVIO TESTE 1 · Psicrotróficos Normal · Leitura final"
    item: str  # o que aparece ao abrir o grupo: a composta, o lote, o tanque


def agrupar(bloco: str, tipo: str, referencia: str, analise: str) -> tuple[str, str]:
    """Grupo e item de uma pendência: o Início mostra o número de cada grupo e abre a lista (pedido de 24/10).

    No navio, o grupo é o navio com a análise e o frasco (Normal ou Stress): os tanques ficam dentro.
    """
    prefixo, item = "", referencia
    if bloco == "NFC Navio" and " · tanque " in referencia:
        # navio: só o nome e o frasco (Normal ou Stress); a análise e o tanque ficam dentro (24/10)
        navio, tanque = referencia.split(" · ", 1)
        frasco = next((f for f in ("Normal", "Stress") if f" {f}" in f" {analise}"), None)
        if frasco:
            return f"{navio} · {frasco}", f"{tanque} · {' '.join(analise.replace(frasco, '').split())}"
        return f"{navio} · {'Drops' if tipo == 'Drop' else tipo}", f"{tanque} · {analise}"
    if tipo in ("C.T/B.L", "Leitura de NFC") or analise.startswith(tipo):
        rotulo = analise or tipo
    elif tipo.startswith("Análise "):  # Normal ou Stress do tanque: "Normal · para analisar"
        rotulo = analise
    elif tipo == "Drop":
        rotulo = f"Drop {analise}"
    else:
        rotulo = f"{tipo} · {analise}" if analise and analise != tipo else tipo
    return prefixo + rotulo, item


class Pendencias(BaseModel):
    vence_hoje: int
    atrasados: int
    desvios_abertos: int  # todos os desvios ainda não concluídos (cartão "Desvios abertos" do Início, APP-014)
    itens: list[Pendencia]


@roteador.get("/pendencias-hoje", response_model=Pendencias)
def pendencias_hoje(
    bloco: Literal[BLOCOS] | None = Query(default=None, description="Só um bloco do relatório do dia"),  # type: ignore[valid-type]
    situacao: Literal["Vence hoje", "Atrasado"] | None = None,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Pendencias:
    if pessoa.cargo == "Coletor":
        # 07: o Coletor vê só as pendências de coleta; coleta não tem prazo nestas views, então não há o que mostrar.
        return Pendencias(vence_hoje=0, atrasados=0, desvios_abertos=0, itens=[])
    sql, valores = PENDENCIAS_SQL, []
    if bloco:
        sql += " AND bloco = %s"
        valores.append(bloco)
    if situacao:
        sql += " AND situacao = %s"
        valores.append(situacao)
    ordem_blocos = ", ".join(f"'{b}'" for b in BLOCOS)
    sql += f" ORDER BY array_position(ARRAY[{ordem_blocos}]::text[], bloco), situacao = 'Vence hoje', prevista, referencia"
    linhas = con.execute(sql, valores).fetchall()
    itens = [
        Pendencia(bloco=b, tipo=t, referencia=r or "", analise=a or "", prevista=p, situacao=s,
                  grupo=(g := agrupar(b, t, r or "", a or ""))[0], item=g[1])
        for b, t, r, a, p, s in linhas
    ]
    abertos = con.execute("SELECT count(*) FROM bi.desvios WHERE status <> 'Concluído'").fetchone()[0]
    return Pendencias(
        vence_hoje=sum(i.situacao == "Vence hoje" for i in itens),
        atrasados=sum(i.situacao == "Atrasado" for i in itens),
        desvios_abertos=abertos,
        itens=itens,
    )
