"""Pendências para o próximo turno (pedido do laboratório, 03/12/2026; migration 143, tabela `app.pendencias_turno`).

O analista passa pendências ao turno seguinte (texto livre, "Preparar <meio>" com ou sem plaquear, "Esterilizar <item>"). No turno
seguinte elas aparecem em "Para fazer agora" como herdadas, com a caixinha de Feito. Marcou = resolvida (quem e quando). Se ninguém
marcar, continua herdada de turno em turno até alguém resolver: nunca vira "não feito" e nunca se apaga.

Este módulo só tem o dado e as consultas (sem rotas), para a tela de atividades e o relatório do turno usarem sem import circular.
"""

from datetime import date
from uuid import uuid4
from typing import Literal

import psycopg
from pydantic import BaseModel, Field, field_validator, model_validator

from labflow_api import rotas_turno
from labflow_api.rotas_turno import Turno

# ----- AS LISTAS FICAM AQUI, NUM LUGAR SÓ (a tela lê da API): para mudar um meio ou um item, mude só estas duas listas ----------------
MEIOS_PARA_PREPARAR = ["OSA", "PDA", "Wort", "PCA", "YEGCA", "Caldo BAT", "Meio BAT", "CR ES", "UPEB"]
ITENS_PARA_ESTERILIZAR = ["Frascos", "Conexões", "Frascos de coleta", "Ponteiras", "Descarte"]

LIMITE_TEXTO = 200  # o texto livre (e o texto final de qualquer pendência)
LIMITE_ITENS = 30  # quantas pendências um clique de "Passar como pendência" grava


class NovaPendencia(BaseModel):
    """Um item do pedido: `livre` (texto), `preparar` (meio, plaquear) ou `esterilizar` (item)."""

    tipo: Literal["livre", "preparar", "esterilizar"]
    texto: str | None = Field(default=None, max_length=LIMITE_TEXTO)
    meio: str | None = Field(default=None, max_length=40)
    plaquear: bool = False
    item: str | None = Field(default=None, max_length=40)

    @field_validator("texto")
    @classmethod
    def _limpar(cls, v: str | None) -> str | None:
        return " ".join(v.split()) if v is not None else None

    @model_validator(mode="after")
    def _conferir(self) -> "NovaPendencia":
        if self.tipo == "livre" and not self.texto:
            raise ValueError("Escreva a pendência.")
        if self.tipo == "preparar" and self.meio not in MEIOS_PARA_PREPARAR:
            raise ValueError("Meio desconhecido.")
        if self.tipo == "esterilizar" and self.item not in ITENS_PARA_ESTERILIZAR:
            raise ValueError("Item de esterilização desconhecido.")
        return self

    def texto_final(self) -> str:
        if self.tipo == "preparar":
            return f"Preparar {self.meio} e plaquear" if self.plaquear else f"Preparar {self.meio}"
        if self.tipo == "esterilizar":
            return f"Esterilizar {self.item}"
        return self.texto or ""


class PedidoPassar(BaseModel):
    itens: list[NovaPendencia] = Field(min_length=1, max_length=LIMITE_ITENS)


class PendenciaHerdada(BaseModel):
    id: int
    texto: str
    turno: str  # o turno em que foi passada
    dia: date
    quem: str | None  # quem passou


class PendenciaPassada(BaseModel):
    """Passada no turno de agora (aparece na caixa; vira herdada só no turno seguinte)."""

    id: int
    texto: str
    quem: str | None
    quando: str  # HH:MM
    resolvida: bool


class PendenciaDoRelatorio(BaseModel):
    """Uma pendência no relatório do turno: passada aqui ou resolvida aqui (com a origem e quem fez cada parte)."""

    texto: str
    turno_origem: str
    dia_origem: date
    passada_por: str | None
    passada_as: str  # HH:MM
    resolvida_por: str | None = None
    resolvida_as: str | None = None  # HH:MM
    resolvida_no_proprio_turno: bool = False  # passada e resolvida ("Já resolvi") no mesmo turno: não chega ao próximo


class PendenciasDoTurno(BaseModel):
    turno: str
    dia: date
    pode_passar: bool
    meios: list[str]
    itens_esterilizar: list[str]
    limite_texto: int
    passadas: list[PendenciaPassada]


NOME = "coalesce(u.nome, c.usuario)"
JUNTAS = (
    "JOIN app.turnos t ON t.id = p.criada_turno_id "
    "LEFT JOIN usuarios u ON u.id = p.criada_por LEFT JOIN app.credenciais c ON c.usuario_id = p.criada_por"
)

# As abertas que não foram passadas neste turno/dia: o que o turno de agora herda (do turno anterior e de todos os de antes).
HERDADAS_SQL = f"""
SELECT p.id, p.texto, t.nome, p.criada_dia, {NOME}
FROM app.pendencias_turno p {JUNTAS}
WHERE p.resolvida_em IS NULL AND NOT (p.criada_turno_id = %(turno)s AND p.criada_dia = %(dia)s)
ORDER BY p.criada_em, p.id
"""

PASSADAS_SQL = f"""
SELECT p.id, p.texto, {NOME}, p.criada_em, p.resolvida_em IS NOT NULL
FROM app.pendencias_turno p {JUNTAS}
WHERE p.criada_turno_id = %(turno)s AND p.criada_dia = %(dia)s
ORDER BY p.criada_em, p.id
"""

RESOLVIDAS_AQUI_SQL = f"""
SELECT p.texto, t.nome, p.criada_dia, {NOME}, p.criada_em, coalesce(ur.nome, cr.usuario), p.resolvida_em
FROM app.pendencias_turno p {JUNTAS}
LEFT JOIN usuarios ur ON ur.id = p.resolvida_por LEFT JOIN app.credenciais cr ON cr.usuario_id = p.resolvida_por
WHERE p.resolvida_turno_id = %(turno)s AND p.resolvida_dia = %(dia)s
  AND NOT (p.criada_turno_id = p.resolvida_turno_id AND p.criada_dia = p.resolvida_dia)  -- as do próprio turno aparecem em "passadas"
ORDER BY p.resolvida_em, p.id
"""

# As passadas neste turno, já com a resolução quando alguém marcou "Já resolvi" no mesmo turno (migration 143, mesmas colunas).
PASSADAS_RELATORIO_SQL = f"""
SELECT p.texto, {NOME}, p.criada_em,
       coalesce(ur.nome, cr.usuario), p.resolvida_em,
       p.resolvida_turno_id = p.criada_turno_id AND p.resolvida_dia = p.criada_dia
FROM app.pendencias_turno p {JUNTAS}
LEFT JOIN usuarios ur ON ur.id = p.resolvida_por LEFT JOIN app.credenciais cr ON cr.usuario_id = p.resolvida_por
WHERE p.criada_turno_id = %(turno)s AND p.criada_dia = %(dia)s
ORDER BY p.criada_em, p.id
"""


def herdadas(con: psycopg.Connection, turno: Turno, dia: date) -> list[PendenciaHerdada]:
    return [
        PendenciaHerdada(id=i, texto=t, turno=n, dia=d, quem=q)
        for i, t, n, d, q in con.execute(HERDADAS_SQL, {"turno": turno.id, "dia": dia})
    ]


def passadas(con: psycopg.Connection, turno: Turno, dia: date) -> list[PendenciaPassada]:
    return [
        PendenciaPassada(id=i, texto=t, quem=q, quando=rotas_turno._hhmm(em), resolvida=res)
        for i, t, q, em, res in con.execute(PASSADAS_SQL, {"turno": turno.id, "dia": dia})
    ]


def do_relatorio(con: psycopg.Connection, turno: Turno, dia: date) -> tuple[list[PendenciaDoRelatorio], list[PendenciaDoRelatorio]]:
    """(passadas neste turno, resolvidas neste turno) para o relatório do turno."""
    p = {"turno": turno.id, "dia": dia}
    criadas = [
        PendenciaDoRelatorio(
            texto=t, turno_origem=turno.nome, dia_origem=dia, passada_por=q, passada_as=rotas_turno._hhmm(em),
            resolvida_por=rq if no_turno else None, resolvida_as=rotas_turno._hhmm(rem) if no_turno else None,
            resolvida_no_proprio_turno=bool(no_turno),
        )
        for t, q, em, rq, rem, no_turno in con.execute(PASSADAS_RELATORIO_SQL, p)
    ]
    resolvidas = [
        PendenciaDoRelatorio(
            texto=t, turno_origem=n, dia_origem=d, passada_por=q, passada_as=rotas_turno._hhmm(em),
            resolvida_por=rq, resolvida_as=rotas_turno._hhmm(rem),
        )
        for t, n, d, q, em, rq, rem in con.execute(RESOLVIDAS_AQUI_SQL, p)
    ]
    return criadas, resolvidas


def criar(con: psycopg.Connection, turno: Turno, dia: date, usuario_id: int, itens: list[NovaPendencia]) -> None:
    """Grava todas de uma vez (a mesma transação da requisição), com o mesmo `envio`."""
    envio = uuid4()
    for item in itens:
        con.execute(
            """
            INSERT INTO app.pendencias_turno (tipo, texto, criada_turno_id, criada_dia, criada_por, criada_em, envio)
            VALUES (%s, %s, %s, %s, %s, clock_timestamp(), %s)
            """,
            (item.tipo, item.texto_final(), turno.id, dia, usuario_id, envio),
        )


def resolver(con: psycopg.Connection, pendencia_id: int, turno: Turno, dia: date, usuario_id: int) -> bool:
    """Marca como resolvida (quem e quando). Falso se não é uma herdada deste turno ou se alguém já resolveu."""
    if pendencia_id not in {h.id for h in herdadas(con, turno, dia)}:
        return False
    return con.execute(
        """
        UPDATE app.pendencias_turno
        SET resolvida_turno_id = %s, resolvida_dia = %s, resolvida_por = %s, resolvida_em = clock_timestamp()
        WHERE id = %s AND resolvida_em IS NULL
        """,
        (turno.id, dia, usuario_id, pendencia_id),
    ).rowcount == 1


def retirar(con: psycopg.Connection, pendencia_id: int, turno: Turno, dia: date, usuario_id: int) -> bool:
    """"Já resolvi": resolve uma pendência passada NESTE turno, para ela não chegar ao próximo. Nada se apaga: grava quem e quando
    nas mesmas colunas de resolução. Falso se não é deste turno/dia ou se já foi resolvida."""
    return con.execute(
        """
        UPDATE app.pendencias_turno
        SET resolvida_turno_id = %s, resolvida_dia = %s, resolvida_por = %s, resolvida_em = clock_timestamp()
        WHERE id = %s AND resolvida_em IS NULL AND criada_turno_id = %s AND criada_dia = %s
        """,
        (turno.id, dia, usuario_id, pendencia_id, turno.id, dia),
    ).rowcount == 1


def do_dia_para_excel(con: psycopg.Connection, dia: date) -> list[dict]:
    """As pendências passadas ou resolvidas no dia (todos os turnos), para a aba do Relatório do dia (Excel)."""
    linhas = con.execute(
        f"""
        SELECT t.nome, p.texto, {NOME}, p.criada_em, coalesce(ur.nome, cr.usuario), p.resolvida_em, p.criada_dia, p.resolvida_dia,
               p.resolvida_turno_id = p.criada_turno_id AND p.resolvida_dia = p.criada_dia
        FROM app.pendencias_turno p {JUNTAS}
        LEFT JOIN usuarios ur ON ur.id = p.resolvida_por LEFT JOIN app.credenciais cr ON cr.usuario_id = p.resolvida_por
        WHERE p.criada_dia = %(dia)s OR p.resolvida_dia = %(dia)s
           OR (p.criada_dia < %(dia)s AND (p.resolvida_dia IS NULL OR p.resolvida_dia > %(dia)s))  -- herdada, ainda aberta naquele dia
        ORDER BY p.criada_em, p.id
        """,
        {"dia": dia},
    ).fetchall()
    saida = []
    for turno, texto, quem, criada_em, resolvida_por, resolvida_em, dia_origem, resolvida_dia, no_proprio_turno in linhas:
        rastro = f"Passada por {quem or 'sem nome'} às {rotas_turno._hhmm(criada_em)}"
        if resolvida_em is not None:
            rastro += f" · resolvida por {resolvida_por or 'sem nome'} em {resolvida_em.astimezone(rotas_turno.FUSO):%d/%m às %H:%M}"
            if no_proprio_turno:
                rastro += " (no próprio turno, não passou ao próximo)"
        if dia_origem < dia and resolvida_dia != dia:
            situacao = f"Aberta (herdada de {dia_origem:%d/%m})"  # passada antes e ainda esperando alguém neste dia
        else:
            situacao = "Resolvida" if resolvida_dia is not None and resolvida_dia <= dia else "Aberta"
        saida.append({"turno": f"{turno} {dia_origem:%d/%m}", "texto": texto, "situacao": situacao, "rastro": rastro})
    return saida
