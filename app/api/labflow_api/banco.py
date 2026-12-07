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
# do Windows. O app NÃO guarda estado na conexão de propósito (nenhum SET ROLE, set_config, search_path, autocommit ou
# row_factory: o papel vem do usuário do LABFLOW_DB_URL). Mesmo assim, ao devolver, o pool: (1) desfaz transação aberta
# (o `with` já faz commit/rollback ao sair); (2) roda `_limpar_sessao` (RESET ALL, tabelas TEMP, travas de aviso); e
# (3) troca a conexão que o PostgreSQL derrubou (check_connection) antes de entregar.
# Tamanho: o anyio roda no máximo 40 rotas síncronas ao mesmo tempo, mas 10 conexões bastam (cada rota segura a conexão
# por milissegundos e o PostgreSQL rende pouco com dezenas de sessões ativas). O excedente espera na fila do pool e, se
# passar de _ESPERA_S, vira 503 "Sistema ocupado" (ver main.py) em vez de travar a tela.
_TAMANHO_MIN = int(os.environ.get("LABFLOW_POOL_MIN", "2"))
_TAMANHO_MAX = int(os.environ.get("LABFLOW_POOL_MAX", "10"))
_ESPERA_S = 5.0


def _limpar_sessao(con: psycopg.Connection) -> None:
    """Zera o estado de sessão antes de a conexão voltar ao pool. Não usa DISCARD ALL: ele não roda dentro de transação
    (o psycopg abre uma ao executar) e derrubaria os prepared statements que o psycopg guarda do lado do cliente
    (prepare_threshold), causando "prepared statement does not exist" na próxima rota."""
    con.execute("RESET ALL")  # SET/set_config de sessão, SET ROLE, search_path
    con.execute("DISCARD TEMP")  # tabelas temporárias
    con.execute("SELECT pg_advisory_unlock_all()")  # travas de aviso da sessão
    con.commit()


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
                check=ConnectionPool.check_connection, reset=_limpar_sessao, open=False,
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
