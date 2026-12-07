"""Conexão da API com o PostgreSQL.

O endereço do banco vem SEMPRE da variável de ambiente LABFLOW_DB_URL (nunca senha no repositório).
Spec: docs/specs/lims/06-api-e-auth.md (v1.0), Arquitetura. Tarefa: APP-002.
"""

import atexit
import os
import threading

import psycopg
from psycopg_pool import ConnectionPool


class BancoNaoConfigurado(RuntimeError):
    """LABFLOW_DB_URL não foi definida."""


def url_do_banco() -> str:
    url = os.environ.get("LABFLOW_DB_URL", "").strip()
    if not url:
        raise BancoNaoConfigurado("Defina a variável de ambiente LABFLOW_DB_URL.")
    return url


# Pool de conexões (leva 2 de desempenho): abrir conexão nova a cada requisição custa dezenas de ms no PostgreSQL local
# do Windows. O app NÃO guarda estado na conexão (nenhum SET ROLE, set_config, search_path, autocommit ou row_factory
# na sessão: o papel vem do usuário do LABFLOW_DB_URL e os cursores pedem dict_row por conta própria). Mesmo assim o pool
# devolve cada conexão limpa: transação aberta vira rollback (o `with` já faz commit ou rollback ao sair) e conexão que
# o PostgreSQL derrubou (reinício) é trocada antes de entregar (check_connection).
_TAMANHO_MIN = int(os.environ.get("LABFLOW_POOL_MIN", "2"))
_TAMANHO_MAX = int(os.environ.get("LABFLOW_POOL_MAX", "10"))
_ESPERA_S = 15.0

_trava = threading.Lock()
_pool: ConnectionPool | None = None
_pool_url: str | None = None


def _pool_atual() -> ConnectionPool:
    """Cria o pool na primeira chamada (preguiçoso) e o recria se a URL mudar (testes)."""
    global _pool, _pool_url
    url = url_do_banco()
    with _trava:
        if _pool is not None and _pool_url != url:
            _pool.close()
            _pool = None
        if _pool is None:
            _pool = ConnectionPool(
                url, min_size=_TAMANHO_MIN, max_size=_TAMANHO_MAX, timeout=_ESPERA_S,
                check=ConnectionPool.check_connection, open=False,
            )
            _pool.open()
            _pool_url = url
        return _pool


def fechar_pool() -> None:
    """Fecha o pool (desligar o programa). Seguro chamar várias vezes."""
    global _pool, _pool_url
    with _trava:
        if _pool is not None:
            _pool.close()
        _pool = None
        _pool_url = None


atexit.register(fechar_pool)


def conectar():
    """Pega uma conexão do pool. Use SEMPRE com `with banco.conectar() as con:`: ao sair grava (commit) ou desfaz
    (rollback, se deu erro) e devolve a conexão ao pool, sem fechá-la."""
    return _pool_atual().connection()


def conectar_direto() -> psycopg.Connection:
    """Conexão nova, fora do pool (scripts de linha de comando). Quem chama fecha (use com `with`)."""
    return psycopg.connect(url_do_banco())


def analisar_apos_importacao(con: psycopg.Connection, linhas: int, *tabelas: str, minimo: int = 100) -> None:
    """ANALYZE das tabelas que uma importação grande acabou de encher, para o PostgreSQL planejar as próximas consultas com
    estatística nova (o autovacuum só passa depois, e numa tabela pequena demora). Importação pequena não precisa.
    Nunca derruba a importação: roda num ponto de salvamento e engole erro (ANALYZE sem ser dono só avisa). Nomes de tabela
    vêm do código (nunca do usuário) e entram como identificador."""
    if linhas < minimo:
        return
    from psycopg import sql

    try:
        with con.transaction():
            for t in tabelas:
                esquema, _, nome = t.rpartition(".")
                alvo = sql.Identifier(esquema, nome) if esquema else sql.Identifier(nome)
                con.execute(sql.SQL("ANALYZE {}").format(alvo))
    except psycopg.Error:
        pass
