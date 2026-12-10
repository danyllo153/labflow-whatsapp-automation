"""Desvio concluído no app (drop ou tanque) entra sozinho no Histórico de desvios e na aba Laudo (migration 153).

Antes só o "Desvio em análise" digitado à mão virava laudo e linha do Histórico. Aqui, para cada desvio de drop ou de tanque com
status Concluído que ainda não tem linha, a API cria (numa transação só) a linha do Histórico (app.desvios_importados) e o laudo
finalizado (app.desvios_em_analise), ligados ao desvio por origem_tipo + origem_id. Roda ao fechar o desvio de drop e, para o que
fechou por outro caminho (repetição de tanque, bot) e para o que já estava concluído, ao abrir o Histórico e a aba Laudo. É idempotente:
o índice único da origem e a trava de aviso (advisory lock, sem esperar) impedem duplicar. Excluir o desvio na Lixeira esconde as duas linhas
(ORIGEM_VIVA); restaurar traz de volta. Quem fica como analista e autor é quem deu o resultado (ou quem abriu), nunca quem abriu a tela.
"""

import hashlib
import logging
import re
from datetime import date

import psycopg

registro = logging.getLogger("labflow.desvios_do_app")

FONTE = "Desvio concluído no app"
SITUACAO = "Concluído"
TRAVA = 1535370153  # número qualquer, só para dois pedidos ao mesmo tempo não gerarem em dobro
POR_VEZ = 50

# o desvio de origem ainda existe (não está na Lixeira); linhas à mão (origem_tipo nulo) sempre valem
ORIGEM_VIVA = (
    "(origem_tipo IS NULL OR (origem_tipo = 'drop' AND EXISTS (SELECT 1 FROM public.desvios_drop o WHERE o.id = origem_id)) "
    "OR (origem_tipo = 'tanque' AND EXISTS (SELECT 1 FROM public.desvios_tanque o WHERE o.id = origem_id)))"
)

PENDENTES = """
SELECT 'drop' AS origem_tipo, x.id, b.origem, b.tanque, b.navio, b.analise, b.frasco, b.data_abertura, b.prazo, b.resultado,
       b.temperaturas, b.contagem, coalesce(x.resultado_por, x.aberto_por), b.data_resultado
FROM bi.desvios b JOIN public.desvios_drop x ON b.tipo = 'Drop' AND x.id = b.desvio_id
WHERE b.status = 'Concluído' AND coalesce(x.resultado_por, x.aberto_por) IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM app.desvios_importados h WHERE h.origem_tipo = 'drop' AND h.origem_id = x.id)
UNION ALL
SELECT 'tanque', t.id, b.origem, b.tanque, b.navio, b.analise, b.frasco, b.data_abertura, b.prazo, b.resultado,
       b.temperaturas, b.contagem, coalesce(t.resultado_por, t.aberto_por), b.data_resultado
FROM bi.desvios b JOIN public.desvios_tanque t ON b.tipo = 'Tanque' AND t.id = b.desvio_id - 1000000
WHERE b.status = 'Concluído' AND coalesce(t.resultado_por, t.aberto_por) IS NOT NULL
  AND NOT EXISTS (SELECT 1 FROM app.desvios_importados h WHERE h.origem_tipo = 'tanque' AND h.origem_id = t.id)
ORDER BY 14, 2 LIMIT %s
"""


def _curto(texto: str | None, limite: int) -> str:
    t = re.sub(r"\s+", " ", texto or "").strip()
    return t if len(t) <= limite else t[: limite - 1].rstrip() + "…"


def _dia(d: date | None) -> str:
    return d.strftime("%d/%m/%Y") if d else ""


def _textos(r: tuple) -> dict:
    """Os campos da folha do laudo e as colunas do Histórico, a partir do que o desvio já sabe."""
    tipo, _id, origem, tanque, navio, analise, frasco, aberto, prazo, resultado, temperaturas, placas, _quem, fechado = r
    terra = origem == "Terra"
    drop = tipo == "drop"
    local = "Tank farm (terra)" if terra else f"Navio {navio}" if navio else "Navio"
    analises = " ".join(x for x in (analise, f"(frasco {frasco})" if frasco else None) if x)
    if drop:
        ocorrencia = f"Crescimento em {analise or 'drop'} (desvio de drop) no tanque {tanque}."
        plano = "Confirmar o crescimento na repetição, em 7, 13 e 25 °C" + (f", com prazo até {_dia(prazo)}." if prazo else ".")
        conclusao = f"{resultado}" + (f": cresceu em {temperaturas}" if temperaturas else "") + (f" (resultado em {_dia(fechado)})." if fechado else ".")
    else:
        ocorrencia = f"Leitura não ok em {analise or 'análise de tanque'}" + (f", placas {placas}" if placas else "") + f" no tanque {tanque}."
        plano = "Repetir a análise com o frasco de arquivo" + (f", com prazo até {_dia(prazo)}." if prazo else ".")
        conclusao = f"{resultado}" + (f" (resultado em {_dia(fechado)})." if fechado else ".")
    return {
        "local": _curto(local, 60), "tq_tmg": _curto(tanque, 40) if terra else "", "tq_navio": "" if terra else _curto(tanque, 60),
        "analises": _curto(analises, 200), "ocorrencia": _curto(ocorrencia, 500), "plano": plano, "conclusao": conclusao,
    }


def _gerar(con: psycopg.Connection, r: tuple) -> None:
    tipo, id_ = r[0], r[1]
    quem, aberto, fechado = r[12], r[7], r[13]
    t = _textos(r)
    inicio = aberto
    fim = max(fechado or aberto, aberto)  # a folha exige Fim >= Início
    chave = hashlib.sha256(f"desvio-app|{tipo}|{id_}".encode()).hexdigest()
    lote = con.execute(
        "INSERT INTO app.importacoes_desvios (arquivo, linhas, importado_por) VALUES (%s, 1, %s) RETURNING id", (FONTE, quem)
    ).fetchone()[0]
    con.execute(
        """
        INSERT INTO app.desvios_importados
          (importacao_id, chave, fonte, linha, data_ocorrencia, navio, tanque_terra, tanque_navio, ocorrencia, acao_corretiva, situacao,
           origem_tipo, origem_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s)
        """,
        (lote, chave, FONTE, id_, fim, t["local"], t["tq_tmg"] or None, t["tq_navio"] or None, t["ocorrencia"],
         _curto(f"{t['plano']} Conclusão: {t['conclusao']}", 1000), SITUACAO, tipo, id_),
    )
    novo = con.execute(
        """
        INSERT INTO app.desvios_em_analise
          (local_ocorrencia, tq_tmg, tq_navio, analista_id, analises, inicio, fim, ocorrencia, planejamento, conclusao, criado_por,
           origem_tipo, origem_id)
        VALUES (%s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s, %s) RETURNING id
        """,
        (t["local"], t["tq_tmg"], t["tq_navio"], quem, t["analises"], inicio, fim, t["ocorrencia"], t["plano"][:4000], t["conclusao"][:4000],
         quem, tipo, id_),
    ).fetchone()[0]
    con.execute(
        "UPDATE app.desvios_em_analise SET situacao = 'finalizado', historico_chave = %s, finalizado_por = %s, "
        "finalizado_em = clock_timestamp(), atualizado_em = clock_timestamp() WHERE id = %s",
        (chave, quem, novo),
    )


def sincronizar(con: psycopg.Connection) -> int:
    """Gera o laudo e a linha do Histórico dos desvios concluídos que ainda não têm. Devolve quantos gerou; nunca derruba a tela."""
    try:
        with con.transaction():
            if not con.execute("SELECT pg_try_advisory_xact_lock(%s)", (TRAVA,)).fetchone()[0]:
                return 0  # outro pedido já está gerando: a tela não fica em fila (a próxima abertura completa)
            pendentes = con.execute(PENDENTES, (POR_VEZ,)).fetchall()
            for r in pendentes:
                _gerar(con, r)
            return len(pendentes)
    except psycopg.Error as e:
        registro.warning("Desvios do app: não gerou laudo/Histórico: %s", e)
        return 0
