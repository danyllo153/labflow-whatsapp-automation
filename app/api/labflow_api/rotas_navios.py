"""Nossos navios: o cadastro (P08), dentro da área de Navios (menu, embaixo de Coletas), não em Administração.

Pedido do Danyllo (02/12/2026, tarefa N03; tabelas da migration 130). Cada navio tem um nome atual; ao renomear, o nome velho vai
para "nomes antigos" (com a data até quando valeu) e as coletas antigas continuam ligadas. Desativar tira o navio das listas
de escolha, mas o histórico fica (viagens e coletas dele continuam abrindo). O app nunca apaga navio (sem DELETE no banco).

Permissão: a mesma do resto das coletas (ver `ver_paginas` para ler, `registrar_coleta` para cadastrar, renomear e desativar),
não a de configurar turnos: na Lite todos são Admin e a tela não fica escondida em Administração.
"""

import re
from datetime import date

import psycopg
from fastapi import APIRouter, Depends, HTTPException, status
from pydantic import BaseModel, field_validator

from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_aguas import _hoje

roteador = APIRouter(prefix="/navios", tags=["navios"])

# letras sem acento, números, espaço, ponto e hífen (o nome vai para etiquetas e laudos); começa por letra ou número
NOME = re.compile(r"^[A-Z0-9][A-Z0-9 .\-]{0,39}$")


def _normalizar(nome: str) -> str:
    texto = re.sub(r"\s+", " ", nome.strip()).upper()
    if not NOME.fullmatch(texto):
        raise ValueError("Nome inválido: use até 40 letras (sem acento), números, espaço, ponto ou hífen.")
    return texto


class NomeAntigo(BaseModel):
    nome: str
    ate: date


class Navio(BaseModel):
    id: int
    nome: str
    ativo: bool
    nomes_antigos: list[NomeAntigo]
    apelidos: list[str]
    viagens: int
    situacao: str  # "atracado" (viagem em andamento com revisão atual), "ativo" ou "desativado"
    viagem_atracada: str | None = None  # a viagem da revisão atual, quando atracado


MSG_NOME_COM_VIAGEM = "O nome do navio não leva a viagem: escolha o navio da lista e digite a viagem no campo Viagem."


def nome_leva_viagem(nome: str) -> bool:
    """O nome de um navio NOVO que termina em número ("NAVIO Y 114") é nome com a viagem colada: a viagem vem da revisão."""
    return re.search(r"\d$", nome.strip()) is not None


class NovoNavio(BaseModel):
    nome: str

    @field_validator("nome", mode="before")
    @classmethod
    def _nome(cls, v: object) -> str:
        if not isinstance(v, str):
            raise ValueError("Nome inválido.")
        return _normalizar(v)


class Mudanca(BaseModel):
    nome: str | None = None
    ativo: bool | None = None

    @field_validator("nome", mode="before")
    @classmethod
    def _nome(cls, v: object) -> str | None:
        if v is None:
            return None
        if not isinstance(v, str):
            raise ValueError("Nome inválido.")
        return _normalizar(v)


# o navio "atracado": tem viagem em andamento com revisão atual (a revisão é quem diz que ele está aqui)
_ATRACADA = """(SELECT v.viagem FROM app.navio_viagens v JOIN app.navio_revisoes r ON r.viagem_id = v.id AND r.atual
                WHERE v.navio_id = n.id AND v.situacao = 'em andamento' ORDER BY v.criado_em DESC, v.id DESC LIMIT 1)"""


def _lista(con: psycopg.Connection, so_ativos: bool, navio_id: int | None = None, so_com_revisao: bool = False) -> list[Navio]:
    navios = con.execute(
        f"""SELECT n.id, n.nome, n.ativo, (SELECT count(*) FROM app.navio_viagens v WHERE v.navio_id = n.id), {_ATRACADA}
           FROM app.navios_nossos n
           WHERE (NOT %s OR n.ativo) AND (%s::bigint IS NULL OR n.id = %s) AND (NOT %s OR {_ATRACADA} IS NOT NULL) ORDER BY n.nome""",
        (so_ativos, navio_id, navio_id, so_com_revisao),
    ).fetchall()
    antigos: dict[int, list[NomeAntigo]] = {}
    for nid, nome, ate in con.execute("SELECT navio_id, nome, ate FROM app.navio_nomes WHERE voltou_em IS NULL ORDER BY ate DESC, nome"):
        antigos.setdefault(nid, []).append(NomeAntigo(nome=nome, ate=ate))
    apelidos: dict[str, list[str]] = {}
    for apelido, nome in con.execute("SELECT apelido, nome FROM public.navio_apelidos ORDER BY apelido"):
        apelidos.setdefault(nome, []).append(apelido)
    saida = []
    for nid, nome, ativo, viagens, atracada in navios:
        nomes = [nome] + [a.nome for a in antigos.get(nid, [])]
        aps = sorted({ap for n in nomes for ap in apelidos.get(n, [])})
        saida.append(Navio(id=nid, nome=nome, ativo=ativo, nomes_antigos=antigos.get(nid, []), apelidos=aps, viagens=viagens,
                  situacao="desativado" if not ativo else ("atracado" if atracada is not None else "ativo"),
                  viagem_atracada=atracada if ativo else None))
    return saida


def _nome_em_uso(con: psycopg.Connection, nome: str, exceto: int | None = None) -> bool:
    """O nome já é de outro navio (atual ou antigo) ou é apelido de outro nome?"""
    return con.execute(
        """SELECT 1 FROM app.navios_nossos WHERE nome = %(n)s AND id IS DISTINCT FROM %(x)s
           UNION ALL SELECT 1 FROM app.navio_nomes WHERE nome = %(n)s AND navio_id IS DISTINCT FROM %(x)s
           UNION ALL SELECT 1 FROM public.navio_apelidos WHERE apelido = %(n)s LIMIT 1""",
        {"n": nome, "x": exceto},
    ).fetchone() is not None


@roteador.get("", response_model=list[Navio])
def listar(
    so_ativos: bool = False,
    so_com_revisao: bool = False,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> list[Navio]:
    """`so_ativos=true` é o que os seletores usam: navio desativado some das listas. `so_com_revisao=true` lista só os navios
    atracados (viagem em andamento com revisão atual): é o que "Navio atracado (com revisão)" do tanque terra mostra."""
    return _lista(con, so_ativos, None, so_com_revisao)


@roteador.post("", response_model=Navio, status_code=status.HTTP_201_CREATED)
def criar(
    pedido: NovoNavio,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Navio:
    if nome_leva_viagem(pedido.nome):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, MSG_NOME_COM_VIAGEM)
    if _nome_em_uso(con, pedido.nome):
        raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um navio (ou nome antigo, ou apelido) com esse nome.")
    nid = con.execute(
        "INSERT INTO app.navios_nossos (nome, criado_por) VALUES (%s, %s) RETURNING id", (pedido.nome, pessoa.usuario_id)
    ).fetchone()[0]
    return _lista(con, False, nid)[0]


@roteador.patch("/{navio_id}", response_model=Navio)
def mudar(
    navio_id: int,
    pedido: Mudanca,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Navio:
    if pedido.nome is None and pedido.ativo is None:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Informe o novo nome ou se o navio está ativo.")
    atual = con.execute("SELECT nome FROM app.navios_nossos WHERE id = %s FOR UPDATE", (navio_id,)).fetchone()
    if atual is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
    if pedido.nome is not None and pedido.nome != atual[0]:
        if _nome_em_uso(con, pedido.nome, exceto=navio_id):
            raise HTTPException(status.HTTP_409_CONFLICT, "Já existe um navio (ou nome antigo, ou apelido) com esse nome.")
        hoje = _hoje(con)
        # o nome que ele volta a ter deixa de ser "antigo" (o período fica guardado, com a data da volta)
        con.execute("UPDATE app.navio_nomes SET voltou_em = %s WHERE navio_id = %s AND nome = %s", (hoje, navio_id, pedido.nome))
        # o nome que ele deixa vira antigo: se já foi dele antes, só atualiza o período
        if not con.execute(
            "UPDATE app.navio_nomes SET ate = %s, voltou_em = NULL WHERE navio_id = %s AND nome = %s RETURNING 1",
            (hoje, navio_id, atual[0]),
        ).fetchone():
            con.execute(
                "INSERT INTO app.navio_nomes (navio_id, nome, ate, criado_por) VALUES (%s, %s, %s, %s)",
                (navio_id, atual[0], hoje, pessoa.usuario_id),
            )
        con.execute("UPDATE app.navios_nossos SET nome = %s WHERE id = %s", (pedido.nome, navio_id))
    if pedido.ativo is not None:
        con.execute("UPDATE app.navios_nossos SET ativo = %s WHERE id = %s", (pedido.ativo, navio_id))
    return _lista(con, False, navio_id)[0]


# ------------------------------------------------------------------------------------------------ excluir navio (148)
class ResumoExclusao(BaseModel):
    viagens: int
    revisoes: int
    amostras_previstas: int  # linhas montadas pela revisão que ainda não foram coletadas (saem junto)
    registrado: dict[str, int]  # o que impede: {"amostras coletadas": 2, ...} (vazio = pode excluir)
    pode_excluir: bool
    motivo: str | None = None


# (rótulo, SQL com %(n)s = id do navio): o que conta como "registrado". coletas.navio_viagem_id/destino_navio_id (mig 131 e 145),
# amostras coletadas, embarques, caixas de arquivo, água de consumo e anexos. As amostras só previstas e a contra amostra montada
# pela revisão são derivadas dela e saem junto.
_REGISTRADOS = (
    ("amostras coletadas", """SELECT count(*) FROM app.navio_amostras a JOIN app.navio_viagens v ON v.id = a.viagem_id
                              WHERE v.navio_id = %(n)s AND a.coleta_id IS NOT NULL"""),
    ("coletas", """SELECT count(*) FROM public.coletas c WHERE c.destino_navio_id = %(n)s
                   OR c.navio_viagem_id IN (SELECT id FROM app.navio_viagens WHERE navio_id = %(n)s)"""),
    ("embarques", "SELECT count(*) FROM public.embarques e WHERE e.navio_viagem_id IN (SELECT id FROM app.navio_viagens WHERE navio_id = %(n)s)"),
    ("caixas no arquivo", "SELECT count(*) FROM public.arquivo_navios a WHERE a.navio_viagem_id IN (SELECT id FROM app.navio_viagens WHERE navio_id = %(n)s)"),
    ("coletas de água de consumo", "SELECT count(*) FROM app.coletas_agua_consumo a WHERE a.navio_viagem_id IN (SELECT id FROM app.navio_viagens WHERE navio_id = %(n)s)"),
    ("anexos", "SELECT count(*) FROM app.navio_anexos a WHERE a.viagem_id IN (SELECT id FROM app.navio_viagens WHERE navio_id = %(n)s)"),
)


# como cada item aparece na frase do 409, com a concordância: "1 coleta registrada", "2 coletas registradas"
_FRASES = {
    "amostras coletadas": ("amostra coletada", "amostras coletadas"),
    "coletas": ("coleta registrada", "coletas registradas"),
    "embarques": ("embarque registrado", "embarques registrados"),
    "caixas no arquivo": ("caixa no arquivo", "caixas no arquivo"),
    "coletas de água de consumo": ("coleta de água de consumo", "coletas de água de consumo"),
    "anexos": ("anexo registrado", "anexos registrados"),
}


def _resumo_exclusao(con: psycopg.Connection, nome: str, navio_id: int) -> ResumoExclusao:
    viagens, revisoes, previstas = con.execute(
        """SELECT (SELECT count(*) FROM app.navio_viagens WHERE navio_id = %(n)s),
                  (SELECT count(*) FROM app.navio_revisoes r JOIN app.navio_viagens v ON v.id = r.viagem_id WHERE v.navio_id = %(n)s),
                  (SELECT count(*) FROM app.navio_amostras a JOIN app.navio_viagens v ON v.id = a.viagem_id
                    WHERE v.navio_id = %(n)s AND a.coleta_id IS NULL)""",
        {"n": navio_id},
    ).fetchone()
    registrado = {}
    for rotulo, consulta in _REGISTRADOS:
        n = con.execute(consulta, {"n": navio_id}).fetchone()[0]
        if n:
            registrado[rotulo] = n
    motivo = None
    if registrado:
        itens = [f"{n} {_FRASES[r][0] if n == 1 else _FRASES[r][1]}" for r, n in registrado.items()]
        lista = itens[0] if len(itens) == 1 else ", ".join(itens[:-1]) + " e " + itens[-1]
        motivo = f"{nome} tem {lista}: desative em vez de excluir (o histórico continua abrindo)."
    return ResumoExclusao(
        viagens=viagens, revisoes=revisoes, amostras_previstas=previstas, registrado=registrado, pode_excluir=not registrado, motivo=motivo
    )


@roteador.get("/{navio_id}/exclusao", response_model=ResumoExclusao)
def previa_exclusao(
    navio_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> ResumoExclusao:
    """O que iria junto com o navio e o que impede, sem excluir nada (a tela mostra antes de confirmar)."""
    achado = con.execute("SELECT nome FROM app.navios_nossos WHERE id = %s", (navio_id,)).fetchone()
    if achado is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
    return _resumo_exclusao(con, achado[0], navio_id)


@roteador.delete("/{navio_id}")
def excluir(
    navio_id: int,
    pessoa: PessoaLogada = Depends(exigir("registrar_coleta")),  # a mesma permissão de desativar
    con: psycopg.Connection = Depends(obter_conexao),
) -> dict:
    """Excluir de vez: só navio sem amostra, coleta, análise, embarque, caixa ou anexo registrado (senão 409: desative). Sai com as
    viagens, revisões e nomes antigos vazios; a foto fica 30 dias na Lixeira (restaura em Lixeira, com os mesmos ids)."""
    with con.transaction():
        achado = con.execute("SELECT nome FROM app.navios_nossos WHERE id = %s FOR UPDATE", (navio_id,)).fetchone()
        if achado is None:
            raise HTTPException(status.HTTP_404_NOT_FOUND, "Navio não encontrado.")
        resumo = _resumo_exclusao(con, achado[0], navio_id)
        if not resumo.pode_excluir:
            raise HTTPException(status.HTTP_409_CONFLICT, resumo.motivo)
        try:
            lixeira_id = con.execute("SELECT app.lixeira_excluir('navios_nossos', %s, %s)", (navio_id, pessoa.usuario_id)).fetchone()[0]
        except psycopg.errors.RaiseException as erro:
            raise HTTPException(status.HTTP_409_CONFLICT, erro.diag.message_primary or "Não foi possível excluir o navio.") from None
    return {"id": navio_id, "nome": achado[0], "lixeira_id": lixeira_id, "viagens": resumo.viagens, "revisoes": resumo.revisoes}
