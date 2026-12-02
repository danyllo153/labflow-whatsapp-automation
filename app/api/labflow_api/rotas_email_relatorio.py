"""E-mail do Relatório do dia (P31, tarefa C40, migration 129).

- Admin › Destinatários do e-mail: só o Admin (configurar_turnos) lê, inclui e desativa/reativa. O app nunca apaga um endereço.
- "Gerar e-mail" (Relatório do dia, aba Leituras): baixa um arquivo .eml com `X-Unsent: 1` (o Outlook abre como rascunho), os
  destinatários ATIVOS em "Para", assunto e corpo curtos com a data e o MESMO Excel do relatório (gerado pelo mesmo código da
  rota /relatorio-diario/excel, que não muda). O app NÃO envia nada: a pessoa confere e clica em Enviar no Outlook.

Segurança: o endereço é validado no cadastro (sem espaço, quebra de linha, ";", vírgula, "<", ">", aspas; máx. 254) e de novo
no banco (CHECK) e na hora de montar o .eml; o nome do destinatário não leva caracteres de controle. Nada é montado por
concatenação de texto: o .eml sai da biblioteca `email`, que recusa quebra de linha em cabeçalho.
"""

import re
from datetime import date, datetime
from email.headerregistry import Address
from email.message import EmailMessage
from email.policy import SMTP

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Response, status
from psycopg import errors
from psycopg.rows import dict_row
from pydantic import BaseModel, field_validator

from labflow_api import excel, relatorio_diario
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.nome_exportacao import nome_da_janela, prefixo_exportacao
from labflow_api.permissoes import exigir
from labflow_api.rotas_analise_recebimento import _hoje
from labflow_api.rotas_relatorio_diario import dados_do_dia

roteador = APIRouter(tags=["e-mail do relatório"])

MAX_EMAIL = 254
MAX_NOME = 120
_ASCII = re.compile(r"[!-~]+")
_FORMATO = re.compile(r'[^@\s;,<>"()\\\[\]]+@[^@\s;,<>"()\\\[\]]+')
MSG_SEM_DESTINATARIO = "Nenhum destinatário ativo. Cadastre em Admin › Destinatários do e-mail."


def email_valido(texto: str) -> bool:
    """Um endereço só, simples: nada de espaço, quebra de linha, ';', vírgula nem lista (injeção de cabeçalho)."""
    return 3 <= len(texto) <= MAX_EMAIL and bool(_ASCII.fullmatch(texto)) and bool(_FORMATO.fullmatch(texto)) and "." in texto.rsplit("@", 1)[1]


class NovoDestinatario(BaseModel):
    email: str
    nome: str | None = None

    @field_validator("email")
    @classmethod
    def _email(cls, v: str) -> str:
        # sem strip: espaço ou quebra de linha nas pontas também é recusado (nada de "arrumar" o que veio)
        if not email_valido(v):
            raise ValueError("Digite um único e-mail válido, sem espaço, vírgula nem ponto e vírgula.")
        return v

    @field_validator("nome")
    @classmethod
    def _nome(cls, v: str | None) -> str | None:
        if v is None or not v.strip():
            return None
        v = v.strip()
        if len(v) > MAX_NOME or any(ord(c) < 32 or ord(c) == 127 for c in v):
            raise ValueError(f"O nome pode ter até {MAX_NOME} letras e não pode ter quebra de linha.")
        return v


class Ativar(BaseModel):
    ativo: bool


class Destinatario(BaseModel):
    id: int
    email: str
    nome: str | None
    ativo: bool
    criado_por: str | None
    criado_em: datetime


def _listar(con: psycopg.Connection) -> list[Destinatario]:
    linhas = (
        con.cursor(row_factory=dict_row)
        .execute(
            """SELECT d.id, d.email, d.nome, d.ativo, u.nome AS criado_por, d.criado_em
               FROM app.email_destinatarios d LEFT JOIN usuarios u ON u.id = d.criado_por
               ORDER BY d.ativo DESC, lower(d.email), d.id"""
        )
        .fetchall()
    )
    return [Destinatario(**r) for r in linhas]


@roteador.get("/admin/email-destinatarios", response_model=list[Destinatario])
def listar(pessoa: PessoaLogada = Depends(exigir("configurar_turnos")), con: psycopg.Connection = Depends(obter_conexao)):
    return _listar(con)


@roteador.post("/admin/email-destinatarios", response_model=list[Destinatario], status_code=status.HTTP_201_CREATED)
def incluir(
    pedido: NovoDestinatario,
    pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    if con.execute("SELECT 1 FROM app.email_destinatarios WHERE lower(email) = lower(%s)", (pedido.email,)).fetchone():
        raise HTTPException(status.HTTP_409_CONFLICT, "Esse e-mail já está cadastrado.")
    try:
        con.execute(
            "INSERT INTO app.email_destinatarios (email, nome, criado_por) VALUES (%s, %s, %s)",
            (pedido.email, pedido.nome, pessoa.usuario_id),
        )
    except errors.UniqueViolation:
        raise HTTPException(status.HTTP_409_CONFLICT, "Esse e-mail já está cadastrado.") from None
    return _listar(con)


@roteador.put("/admin/email-destinatarios/{destinatario_id}", response_model=list[Destinatario])
def ativar_ou_desativar(
    destinatario_id: int,
    pedido: Ativar,
    pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
):
    achou = con.execute(
        "UPDATE app.email_destinatarios SET ativo = %s WHERE id = %s RETURNING id", (pedido.ativo, destinatario_id)
    ).fetchone()
    if achou is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Destinatário não encontrado.")
    return _listar(con)


def nome_do_anexo(dia: date) -> str:
    marca = prefixo_exportacao()
    data = dia.strftime("%d-%m-%Y")
    return f"Relatório diário - {marca} {data}.xlsx" if marca else f"Relatório diário {data}.xlsx"


def montar_eml(destinatarios: list[tuple[str, str | None]], dia: date, excel_bytes: bytes) -> bytes:
    """O rascunho: sem From (o Outlook preenche), `X-Unsent: 1`, o Excel anexado como veio, sem mudar nenhum byte."""
    data = dia.strftime("%d/%m/%Y")
    msg = EmailMessage(policy=SMTP)
    msg["X-Unsent"] = "1"
    # Address monta o cabeçalho com aspas e codificação corretas e recusa quebra de linha
    msg["To"] = [Address(display_name=(n or ""), addr_spec=e) for e, n in destinatarios]
    msg["Subject"] = f"Relatório diário de leituras - {data}"
    msg.set_content(
        f"Olá,\n\nSegue em anexo o relatório diário de leituras de {data}.\n\nAtenciosamente.\n",
        charset="utf-8",
        cte="quoted-printable",  # só ASCII no fio: o Outlook não erra os acentos
    )
    maintype, subtype = excel.MIME_XLSX.split("/", 1)
    msg.add_attachment(excel_bytes, maintype=maintype, subtype=subtype, filename=nome_do_anexo(dia))
    return msg.as_bytes()


@roteador.get("/relatorio-diario/email")
def gerar_email(
    dia: date | None = Query(default=None),
    pessoa: PessoaLogada = Depends(exigir("imprimir_exportar")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Response:
    if pessoa.cargo == "Coletor":  # o Coletor exporta só as próprias coletas: não vê a lista de e-mails
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Sem permissão para gerar o e-mail.")
    ativos = [
        (e, n)
        for e, n in con.execute("SELECT email, nome FROM app.email_destinatarios WHERE ativo ORDER BY lower(email), id").fetchall()
        if email_valido(e)  # defesa extra: nunca vai cru ao cabeçalho
    ]
    if not ativos:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, MSG_SEM_DESTINATARIO)
    d = dia or _hoje(con)
    conteudo = relatorio_diario.montar_livro([dados_do_dia(con, d)], relatorio_diario.caminho_do_molde(), nome_da_janela())
    eml = montar_eml(ativos, d, conteudo)
    return Response(
        content=eml,
        media_type="message/rfc822",
        headers={"Content-Disposition": f'attachment; filename="relatorio-diario-{d.isoformat()}.eml"'},
    )
