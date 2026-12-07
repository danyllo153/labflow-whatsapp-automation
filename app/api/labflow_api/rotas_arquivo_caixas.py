"""Caixas do embarque e bags dos tanques terra (pedido do Danyllo, 29/11/2026; migration 115).

Faixas de caixa por navio (cadastro e importação, uma vez, da planilha do laboratório), trocar a caixa do navio, "marcar como
descartada" e desfazer, bags dos tanques (sem descarte automático desde a 119). A regra mora no banco (funções arquivo_*);
aqui ficam a porta de entrada (login, permissão), a leitura da planilha e as listas das telas. Nenhum nome de navio ou número
de load é guardado no código: tudo vem do arquivo que o Admin envia.
"""

from datetime import date
from typing import Literal

import psycopg
from psycopg.types.json import Jsonb
from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel, Field

from labflow_api import arquivo_planilha, banco
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir, pode
from labflow_api.rotas_analise_recebimento import _chamar
from labflow_api.rotas_apps_analise import Gravacao, _resposta
from labflow_api.rotas_importar_resultados import _corpo

roteador = APIRouter(prefix="/arquivo", tags=["caixas do embarque e bags"])

Tipo = Literal["navio", "recebimento", "tanque"]

QUEM = """coalesce(nullif(trim(u.nome), ''), c.usuario)"""
JUNTAR_QUEM = "LEFT JOIN usuarios u ON u.id = {col} LEFT JOIN app.credenciais c ON c.usuario_id = {col}"


# --- faixas ------------------------------------------------------------------------------------------------------------


class Faixa(BaseModel):
    nome: str
    de: int
    ate: int
    caixas: int
    ocupadas: int


class Faixas(BaseModel):
    faixas: list[Faixa]
    pode_configurar: bool


@roteador.get("/faixas", response_model=Faixas)
def faixas(pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)) -> Faixas:
    """As faixas de caixa de cada navio (família) e quantas estão ocupadas."""
    lista = [
        Faixa(nome=n, de=de, ate=ate, caixas=c, ocupadas=o)
        for n, de, ate, c, o in con.execute(
            """
            SELECT f.nome, f.caixa_de, f.caixa_ate, count(k.numero)::int,
                   count(k.numero) FILTER (WHERE EXISTS (SELECT 1 FROM arquivo_navios an
                                                         WHERE an.caixa = k.numero AND an.descartado_em IS NULL))::int
            FROM arquivo_familias f LEFT JOIN arquivo_caixas k ON k.tipo = 'navio' AND k.familia = f.nome
            GROUP BY f.nome, f.caixa_de, f.caixa_ate ORDER BY f.caixa_de, f.nome
            """
        )
    ]
    return Faixas(faixas=lista, pode_configurar=pode(pessoa.cargo, "configurar_turnos"))


class FaixaNova(BaseModel):
    nome: str = Field(min_length=1, max_length=40)
    de: int = Field(ge=1, le=9999)
    ate: int = Field(ge=1, le=9999)
    nome_antigo: str | None = Field(default=None, max_length=40)  # ao mudar o nome de uma faixa que já existe


@roteador.put("/faixas", response_model=Gravacao)
def salvar_faixa(
    pedido: FaixaNova, pessoa: PessoaLogada = Depends(exigir("configurar_turnos")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Cadastra ou muda a faixa de caixas de um navio (Admin). A faixa não pode pegar caixas de outro navio nem do recebimento."""
    r = _chamar(con, "SELECT arquivo_familia_salvar(%s, %s, %s, %s, %s)", (pessoa.usuario_id, pedido.nome, pedido.de, pedido.ate, pedido.nome_antigo))
    return _resposta(r, False)


class FaixaTirada(BaseModel):
    nome: str = Field(min_length=1, max_length=40)


@roteador.post("/faixas/remover", response_model=Gravacao)
def tirar_faixa(
    pedido: FaixaTirada, pessoa: PessoaLogada = Depends(exigir("configurar_turnos")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Tira a faixa de um navio (Admin), só se nenhuma caixa dela já guardou navio."""
    return _resposta(_chamar(con, "SELECT arquivo_familia_remover(%s, %s)", (pessoa.usuario_id, pedido.nome)), False)


# --- faixas do recebimento (migration 120): as caixas do recebimento são as que o Admin marca aqui -------------------------------


class FaixaRecebimento(BaseModel):
    de: int
    ate: int
    caixas: int
    ocupadas: int  # caixas da faixa que têm amostra em uso


class FaixasRecebimento(BaseModel):
    faixas: list[FaixaRecebimento]
    texto: str  # os intervalos em palavras (ou "nenhuma definida ainda...")
    pode_configurar: bool


@roteador.get("/faixas-recebimento", response_model=FaixasRecebimento)
def faixas_recebimento(
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> FaixasRecebimento:
    """Os intervalos de caixas que são do recebimento (caixas seguidas viram um intervalo só) e quantas têm amostra em uso."""
    lista = [
        FaixaRecebimento(de=de, ate=ate, caixas=c, ocupadas=o)
        for de, ate, c, o in con.execute(
            """
            SELECT min(x.numero), max(x.numero), count(*)::int, count(*) FILTER (WHERE x.em_uso)::int
            FROM (SELECT k.numero, k.numero - row_number() OVER (ORDER BY k.numero)::int AS grupo,
                         EXISTS (SELECT 1 FROM arquivo_recebimento r WHERE r.caixa = k.numero AND r.descartado_em IS NULL) AS em_uso
                  FROM arquivo_caixas k WHERE k.tipo = 'recebimento') x
            GROUP BY x.grupo ORDER BY 1
            """
        )
    ]
    texto = con.execute("SELECT arquivo_recebimento_faixas_texto()").fetchone()[0]
    return FaixasRecebimento(faixas=lista, texto=texto, pode_configurar=pode(pessoa.cargo, "configurar_turnos"))


class IntervaloRecebimento(BaseModel):
    de: int = Field(ge=1, le=9999)
    ate: int = Field(ge=1, le=9999)


@roteador.put("/faixas-recebimento", response_model=Gravacao)
def salvar_faixa_recebimento(
    pedido: IntervaloRecebimento, pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    """Marca um intervalo de caixas como do recebimento (Admin). Não pega caixa de navio."""
    r = _chamar(con, "SELECT arquivo_recebimento_faixa_salvar(%s, %s, %s)", (pessoa.usuario_id, pedido.de, pedido.ate))
    return _resposta(r, False)


@roteador.post("/faixas-recebimento/remover", response_model=Gravacao)
def tirar_faixa_recebimento(
    pedido: IntervaloRecebimento, pessoa: PessoaLogada = Depends(exigir("configurar_turnos")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravacao:
    """Tira um intervalo de caixas do recebimento (Admin). Caixa que tem (ou já teve) amostra não sai: o aviso diz quais."""
    r = _chamar(con, "SELECT arquivo_recebimento_faixa_tirar(%s, %s, %s)", (pessoa.usuario_id, pedido.de, pedido.ate))
    return _resposta(r, False)


class Importada(BaseModel):
    texto: str
    familias: int
    caixas_importadas: int
    vencidas: int = 0  # das importadas, quantas já entraram vencidas (vermelhas)
    ignoradas: dict[str, int]
    sem_amostra: int


@roteador.put("/importar-planilha", response_model=Importada)
async def importar_planilha(
    pedido: Request, pessoa: PessoaLogada = Depends(exigir("configurar_turnos")), con: psycopg.Connection = Depends(obter_conexao)
) -> Importada:
    """Importa, uma vez, a planilha do arquivo de embarque (.xls ou .xlsx; Admin): as faixas de cada navio e as caixas ocupadas.
    O que já existe é pulado, então repetir a importação não duplica nada. Nenhum dado da planilha vai para o Git."""
    conteudo = await _corpo(pedido)  # em pedaços, parando em 5 MB
    try:
        dados = await run_in_threadpool(lambda: arquivo_planilha.interpretar(arquivo_planilha.ler_grade(conteudo)))  # parse de xls/xlsx é CPU
    except arquivo_planilha.PlanilhaInvalida as erro:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(erro)) from None
    except Exception:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Não consegui ler a planilha: confira se o arquivo abre no Excel.") from None
    def gravar() -> dict:
        r = _chamar(con, "SELECT arquivo_importar_planilha(%s, %s)", (pessoa.usuario_id, Jsonb({"familias": dados["familias"], "caixas": dados["caixas"]})))
        return r

    r = await run_in_threadpool(gravar)
    return Importada(texto=r["texto"], familias=r["familias"], caixas_importadas=r["caixas_importadas"], vencidas=r.get("vencidas", 0),
                     ignoradas=r["ignoradas"], sem_amostra=dados["sem_amostra"])


# --- trocar a caixa, descartar à mão e desfazer ----------------------------------------------------------------------------


class TrocaDeCaixa(BaseModel):
    numero: int
    nova: int
    previa: bool = True


@roteador.post("/trocar-caixa", response_model=Gravacao)
def trocar_caixa(
    pedido: TrocaDeCaixa, pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Muda o navio e a viagem de uma caixa para outra caixa livre de navio (a automática é a próxima da faixa)."""
    r = _chamar(con, "SELECT arquivo_trocar_caixa_navio(%s, %s, %s, %s)", (pessoa.usuario_id, pedido.numero, pedido.nova, pedido.previa))
    return _resposta(r, pedido.previa)


class DescarteManual(BaseModel):
    tipo: Tipo
    numero: int
    id: int | None = None  # a bag (tipo tanque)
    previa: bool = True


@roteador.post("/descartar-manual", response_model=Gravacao)
def descartar_manual(
    pedido: DescarteManual, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Marca como descartada, mesmo antes da data (a automação de descarte pode ter sido esquecida): libera a caixa e grava
    quem fez e quando."""
    r = _chamar(con, "SELECT arquivo_descartar_manual(%s, %s, %s, %s, %s)", (pessoa.usuario_id, pedido.tipo, pedido.numero, pedido.id, pedido.previa))
    return _resposta(r, pedido.previa)


@roteador.post("/reabrir", response_model=Gravacao)
def reabrir(
    pedido: DescarteManual, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> Gravacao:
    """Desfaz o último descarte da caixa (ou da bag): ela volta como estava, desde que continue livre."""
    r = _chamar(con, "SELECT arquivo_reabrir(%s, %s, %s, %s, %s)", (pessoa.usuario_id, pedido.tipo, pedido.numero, pedido.id, pedido.previa))
    return _resposta(r, pedido.previa)


class UltimoDescarte(BaseModel):
    em: str
    por: str | None  # vazio: foi a liberação sozinha
    automatico: bool
    reabrivel: bool


@roteador.get("/descarte/{tipo}/{numero}", response_model=UltimoDescarte | None)
def ultimo_descarte(
    tipo: Literal["navio", "recebimento"], numero: int,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao),
) -> UltimoDescarte | None:
    """Quem descartou a caixa por último, e quando (para a tela mostrar e oferecer o Desfazer)."""
    if tipo == "navio":
        linha = con.execute(
            f"""
            SELECT an.descartado_em AT TIME ZONE 'America/Sao_Paulo', {QUEM}, an.descartado_por IS NULL,
                   NOT EXISTS (SELECT 1 FROM arquivo_navios x WHERE x.caixa = an.caixa AND x.descartado_em IS NULL)
            FROM arquivo_navios an {JUNTAR_QUEM.format(col='an.descartado_por')}
            WHERE an.caixa = %s AND an.descartado_em IS NOT NULL ORDER BY an.descartado_em DESC, an.id DESC LIMIT 1
            """,
            (numero,),
        ).fetchone()
    else:
        linha = con.execute(
            f"""
            SELECT r.descartado_em AT TIME ZONE 'America/Sao_Paulo', {QUEM}, r.descartado_por IS NULL, true
            FROM arquivo_recebimento r {JUNTAR_QUEM.format(col='r.descartado_por')}
            WHERE r.caixa = %s AND r.descartado_em IS NOT NULL ORDER BY r.descartado_em DESC, r.id DESC LIMIT 1
            """,
            (numero,),
        ).fetchone()
    if not linha:
        return None
    return UltimoDescarte(em=linha[0].strftime("%d/%m/%Y %H:%M"), por=linha[1], automatico=linha[2], reabrivel=linha[3])


# --- bags dos tanques terra ------------------------------------------------------------------------------------------------


class Bag(BaseModel):
    id: int
    coleta_id: int
    tanque: str
    data_coleta: date
    data_descarte: date
    situacao: Literal["Arquivado", "Vencido", "Descartado"]
    descartado_em: str | None
    descartado_por: str | None
    automatico: bool = False
    registrado_por: str | None
    # só vale como arquivada depois que alguém marca (migration 121)
    pendente_arquivar: bool = False
    arquivado_por: str | None = None
    arquivado_em: str | None = None


class TanqueComBags(BaseModel):
    tanque: str
    bags: list[Bag]


class Bags(BaseModel):
    tanques: list[TanqueComBags]
    pode_gravar: bool


def _tanque_ordenado(t: str) -> tuple[int, int, str]:
    return (0, int(t), t) if t.isdigit() else (1, 0, t)


def _ler_bags(con: psycopg.Connection, descartadas: bool, tanque: str | None = None, bag_id: int | None = None) -> dict[str, list[Bag]]:
    """As bags por tanque terra. `tanque` e `bag_id` só restringem a leitura (o que volta é igual ao do filtro feito depois)."""
    por_tanque: dict[str, list[Bag]] = {str(n): [] for (n,) in con.execute("SELECT numero FROM arquivo_caixas WHERE tipo = 'tanque'")}
    for linha in con.execute(
        f"""
        SELECT a.id, c.id, c.tanque, c.data_coleta, a.data_descarte,
               CASE WHEN a.status = 'Descartado' THEN 'Descartado'
                    WHEN a.data_descarte <= (now() AT TIME ZONE 'America/Sao_Paulo')::date THEN 'Vencido' ELSE 'Arquivado' END,
               a.descartado_em AT TIME ZONE 'America/Sao_Paulo', coalesce(nullif(trim(ud.nome), ''), cd.usuario),
               a.status = 'Descartado' AND a.descartado_por IS NULL,
               coalesce(nullif(trim(ur.nome), ''), cr.usuario),
               m.ref_id IS NULL, coalesce(nullif(trim(um.nome), ''), cm.usuario), m.arquivado_em AT TIME ZONE 'America/Sao_Paulo'
        FROM arquivo_amostras a JOIN coletas c ON c.id = a.coleta_id
        LEFT JOIN arquivo_marcas m ON m.item = 'bag' AND m.ref_id = a.id
        LEFT JOIN usuarios um ON um.id = m.arquivado_por LEFT JOIN app.credenciais cm ON cm.usuario_id = m.arquivado_por
        LEFT JOIN usuarios ud ON ud.id = a.descartado_por LEFT JOIN app.credenciais cd ON cd.usuario_id = a.descartado_por
        LEFT JOIN usuarios ur ON ur.id = a.registrado_por LEFT JOIN app.credenciais cr ON cr.usuario_id = a.registrado_por
        WHERE a.tipo = 'bag' AND (%s OR a.status = 'Arquivado')
          AND (%s::text IS NULL OR c.tanque = %s::text) AND (%s::bigint IS NULL OR a.id = %s::bigint)
        ORDER BY c.data_coleta DESC, a.id DESC
        """,
        (descartadas, tanque, tanque, bag_id, bag_id),
    ):
        i, coleta, tanque_da_bag, dia, descarte, situacao, em, por, auto, reg, pendente, marcou, marcou_em = linha
        por_tanque.setdefault(tanque_da_bag, []).append(Bag(
            id=i, coleta_id=coleta, tanque=tanque_da_bag, data_coleta=dia, data_descarte=descarte, situacao=situacao,
            descartado_em=em.strftime("%d/%m/%Y %H:%M") if em else None, descartado_por=por, automatico=auto, registrado_por=reg,
            pendente_arquivar=pendente, arquivado_por=marcou, arquivado_em=marcou_em.strftime("%d/%m/%Y %H:%M") if marcou_em else None,
        ))
    return por_tanque


@roteador.get("/bags", response_model=Bags)
def bags(
    descartadas: bool = False,
    pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao),
) -> Bags:
    """Uma seção por tanque terra, com um cartão por bag (1 por coleta NFC do tanque; descarte 1 ano depois da coleta)."""
    por_tanque = _ler_bags(con, descartadas)
    return Bags(
        tanques=[TanqueComBags(tanque=t, bags=por_tanque[t]) for t in sorted(por_tanque, key=_tanque_ordenado)],
        pode_gravar=pode(pessoa.cargo, "registrar_analise"),
    )


class FolhaNfc(BaseModel):
    pagina_id: int
    finalizada: bool


class DetalheDaBag(BaseModel):
    bag: Bag
    folhas_nfc: list[FolhaNfc]
    rastreio: str  # a tela de rastreio da coleta (sem o /app)


def _detalhes(con: psycopg.Connection, bags_lidas: list[Bag]) -> list[DetalheDaBag]:
    """O detalhe de várias bags de uma vez: o laudo é preparado uma vez e as folhas vêm numa consulta só."""
    if not bags_lidas:
        return []
    from labflow_api import laudos

    laudo = laudos.LAUDOS.get("nfc-tanques")
    if laudo is not None and laudo.preparar:
        laudo.preparar(con)  # põe nas folhas o que ainda não tem lugar
    folhas: dict[str, list[FolhaNfc]] = {}
    for ref, p, f in con.execute(
        """
        SELECT DISTINCT l.ref, l.pagina_id, p.impresso_em IS NOT NULL FROM app.laudo_linhas l
        JOIN app.paginas_laudo p ON p.id = l.pagina_id AND p.excluida_em IS NULL
        WHERE l.laudo = 'nfc-tanques' AND l.ref = ANY(%s) ORDER BY l.ref, l.pagina_id
        """,
        ([str(b.coleta_id) for b in bags_lidas],),
    ):
        folhas.setdefault(ref, []).append(FolhaNfc(pagina_id=p, finalizada=f))
    return [
        DetalheDaBag(bag=b, folhas_nfc=folhas.get(str(b.coleta_id), []), rastreio=f"/paginas/tanques-terra/{b.coleta_id}")
        for b in bags_lidas
    ]


@roteador.get("/bags/{bag_id}", response_model=DetalheDaBag)
def detalhe_da_bag(
    bag_id: int, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> DetalheDaBag:
    """O que é a bag (amostra NFC do tanque e a data da coleta), a data de descarte, o laudo NFC e o rastreio."""
    achada = next((b for bs in _ler_bags(con, True, bag_id=bag_id).values() for b in bs if b.id == bag_id), None)
    if achada is None:
        raise HTTPException(status.HTTP_404_NOT_FOUND, "Bag não encontrada.")
    return _detalhes(con, [achada])[0]


@roteador.get("/bags-da-caixa/{numero}", response_model=list[DetalheDaBag])
def detalhes_das_bags_da_caixa(
    numero: int, pessoa: PessoaLogada = Depends(exigir("ver_paginas")), con: psycopg.Connection = Depends(obter_conexao)
) -> list[DetalheDaBag]:
    """O detalhe de TODAS as bags (descartadas inclusive) da caixa do tanque `numero`, numa chamada só (antes: uma por bag).

    Mesma permissão da lista de bags e do detalhe de uma bag (ver_paginas); as bags são do laboratório todo, como lá, e o
    número vem da URL só para escolher a caixa. Caixa sem bag devolve lista vazia."""
    return _detalhes(con, _ler_bags(con, True, tanque=str(numero)).get(str(numero), []))
