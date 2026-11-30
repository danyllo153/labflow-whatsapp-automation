"""O "Quem fez" dos lancamentos (esterilizacao, material asseptico, branco do dia): uma pessoa ativa do app, que sai no laudo no
lugar de quem estava logado. feita_por / preenchido_por continuam sendo quem estava logado (auditoria)."""

import psycopg
from fastapi import HTTPException, status

PESSOAS_SQL = """
SELECT u.id, coalesce(nullif(trim(u.nome), ''), c.usuario)
FROM app.credenciais c JOIN usuarios u ON u.id = c.usuario_id WHERE c.acesso_ativo ORDER BY 2
"""


def validar(con: psycopg.Connection, logado: int, responsavel_id: int | None) -> int | None:
    """None quando e quem esta logado (ou nao veio); senao o id da pessoa ativa. 422 se nao for uma pessoa ativa."""
    if responsavel_id is None or responsavel_id == logado:
        return None
    if con.execute("SELECT 1 FROM app.credenciais WHERE usuario_id = %s AND acesso_ativo", (responsavel_id,)).fetchone() is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha em Quem fez uma pessoa da lista.")
    return responsavel_id
