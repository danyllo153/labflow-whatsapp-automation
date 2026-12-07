"""Importar pH e CRL da água de consumo semanal por planilha: prévia, gravação e lista das importações (P25, migration 128).

A físico-química só existe nos pontos da coleta SEMANAL. Cada bloco "UNIDADE TMG - data" da aba "Coleta Semanal" vira UMA coleta
semanal da unidade, com pH e cloro já lançados; o E.coli continua sendo digitado em Leituras. Quem pode: a mesma permissão de lançar
resultado (registrar_analise). A prévia nunca grava; a gravação lê o mesmo arquivo de novo, valida tudo outra vez e grava numa
transação só. Desfazer o lote inteiro: Lixeira (tipo importacoes_agua_fq).

Casar os pontos: o nome da planilha é comparado (sem acento, maiúsculas, sem espaço dobrado) com os pontos SEMANAIS ATIVOS da unidade
no cadastro do app. O que não casar vem na prévia, com o ponto de mesmo número como sugestão, para a pessoa escolher (ou ignorar).
Nunca nasce ponto novo por aqui. Bloco de unidade e dia que já tem coleta semanal (digitada ou importada) não é duplicado: é ignorado.
O arquivo vem como corpo cru do pedido (sem multipart), com limite de tamanho conferido antes de ler.
"""

import json
from datetime import date, datetime

import psycopg
from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.concurrency import run_in_threadpool
from pydantic import BaseModel

from labflow_api import banco
from labflow_api import importar_agua_fq as leitor
from labflow_api import importar_resultados as imp
from labflow_api.dependencias import PessoaLogada, obter_conexao
from labflow_api.permissoes import exigir
from labflow_api.rotas_importar_resultados import _corpo
from labflow_api.rotas_turno import FUSO

roteador = APIRouter(prefix="/aguas/consumo/importar-fq", tags=["água de consumo"])

ERROS_MOSTRADOS = 30
IGNORAR = 0  # a escolha "ignorar este ponto" no ajuste


class ErroDeLinha(BaseModel):
    linha: int
    motivo: str


class MotivoContado(BaseModel):
    motivo: str
    quantidade: int


class PontoDoApp(BaseModel):
    id: int
    nome: str
    ordem: int


class PontoAConferir(BaseModel):
    chave: str  # o que volta em `ajustes`
    unidade: str
    pt: int | None
    nome: str  # como veio na planilha
    blocos: int  # em quantos blocos aparece
    sugestao: int | None  # id do ponto do app de mesmo número (a pessoa confirma ou troca)


class BlocoExemplo(BaseModel):
    unidade: str
    dia: date
    linhas: int
    linha: int


class Previa(BaseModel):
    blocos_lidos: int  # títulos reconhecidos
    blocos_novos: int  # viram coleta
    linhas_novas: int  # linhas de ponto desses blocos (as a conferir contam: entram quando a pessoa escolher)
    ja_existem: int  # blocos ignorados (soma dos três abaixo)
    ja_importados: int  # a unidade e o dia já vieram de uma importação
    ja_no_app: int  # o app já tem coleta semanal da unidade nesse dia
    repetidos_no_arquivo: int
    fora_do_periodo: int  # blocos fora de "de" e "até" (não entram, não são erro)
    com_erro: int  # linhas e títulos com erro (não entram)
    erros: list[ErroDeLinha]
    mais_erros: int
    motivos: list[MotivoContado]
    linhas_ignoradas: int  # linhas que a pessoa mandou ignorar (ajuste)
    avisos: list[ErroDeLinha]  # valores com sinal (<, >) que entram sem o sinal: a linha e o aviso
    com_aviso: int  # quantos
    arredondadas: int  # pH ou CRL com mais de 2 casas (gravados com 2)
    por_unidade: dict[str, int]  # blocos novos por unidade
    periodo_de: date | None
    periodo_ate: date | None
    exemplos: list[BlocoExemplo]
    a_conferir: list[PontoAConferir]
    pontos_do_app: dict[str, list[PontoDoApp]]  # unidade -> pontos semanais ativos (para escolher)


class Gravado(BaseModel):
    importacao_id: int | None
    coletas: int
    linhas: int
    ja_existem: int
    com_erro: int
    texto: str


class Importacao(BaseModel):
    id: int
    arquivo: str | None
    coletas: int
    importado_por: str | None
    importado_em: str


def _hoje(con: psycopg.Connection) -> date:
    from labflow_api import rotas_turno

    return rotas_turno._agora(con).astimezone(FUSO).date()


def _ajustes(texto: str) -> dict[str, int]:
    """O `ajustes` do pedido: JSON {chave do ponto: id do ponto do app, ou 0 para ignorar}. Limitado e conferido."""
    if not texto:
        return {}
    try:
        dado = json.loads(texto)
    except ValueError:
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de pontos inválido.") from None
    if not isinstance(dado, dict) or len(dado) > 500 or not all(
        isinstance(k, str) and len(k) <= 120 and isinstance(v, int) and not isinstance(v, bool) and 0 <= v < 2**31 for k, v in dado.items()
    ):
        raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Ajuste de pontos inválido.")
    return dado


def _pontos_do_app(con: psycopg.Connection) -> dict[str, list[PontoDoApp]]:
    saida: dict[str, list[PontoDoApp]] = {"TMG": [], "Santos": []}
    for pid, unidade, nome, ordem in con.execute(
        "SELECT id, unidade, nome, ordem FROM app.pontos_agua_consumo WHERE tipo = 'semanal' AND ativo ORDER BY unidade, ordem, nome"
    ).fetchall():
        saida[unidade].append(PontoDoApp(id=pid, nome=nome, ordem=ordem))
    return saida


def _dias_com_coleta(con: psycopg.Connection, de: date, ate: date) -> dict[tuple[str, date], bool]:
    """(unidade, dia) -> True se a coleta semanal veio de importação, False se foi digitada. Só as não excluídas."""
    return {
        (u, d): imp_id is not None
        for u, d, imp_id in con.execute(
            """SELECT unidade, (coletada_em AT TIME ZONE 'America/Sao_Paulo')::date, max(importacao_id)
               FROM app.coletas_agua_consumo
               WHERE tipo = 'semanal' AND excluida_em IS NULL AND unidade IN ('TMG', 'Santos')
                 AND (coletada_em AT TIME ZONE 'America/Sao_Paulo')::date BETWEEN %s AND %s
               GROUP BY 1, 2""",
            (de, ate),
        ).fetchall()
    }


class _Analise:
    """O que a leitura + o cadastro + o que já existe dizem sobre o arquivo (sem gravar nada)."""

    def __init__(self, con: psycopg.Connection, conteudo: bytes, de: date | None, ate: date | None, ajustes: dict[str, int]):
        try:
            self.lido = leitor.ler(conteudo, _hoje(con))
        except imp.ArquivoRecusado as e:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, str(e)) from None
        self.pontos = _pontos_do_app(con)
        validos = {p.id: u for u, ps in self.pontos.items() for p in ps}
        for chave, escolhido in ajustes.items():
            if escolhido != IGNORAR and validos.get(escolhido) != chave.split("|", 1)[0]:
                raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha só pontos semanais ativos da mesma unidade.")
        self.ajustes = ajustes
        self.erros = list(self.lido.erros)
        self.fora_do_periodo = self.ja_importados = self.ja_no_app = self.repetidos = 0
        self.linhas_ignoradas = 0
        self.blocos: list[tuple[leitor.BlocoFq, list[tuple[leitor.LinhaFq, int | None]]]] = []  # (bloco, [(linha, ponto_id ou None=a conferir)])
        self.a_conferir: dict[str, PontoAConferir] = {}
        dias = [b.dia for b in self.lido.blocos]
        existentes = _dias_com_coleta(con, min(dias), max(dias)) if dias else {}
        vistos: set[tuple[str, date]] = set()
        for b in self.lido.blocos:
            if (de and b.dia < de) or (ate and b.dia > ate):
                self.fora_do_periodo += 1
                continue
            chave_do_dia = (b.unidade, b.dia)
            if chave_do_dia in vistos:
                self.repetidos += 1
                continue
            vistos.add(chave_do_dia)
            if chave_do_dia in existentes:
                if existentes[chave_do_dia]:
                    self.ja_importados += 1
                else:
                    self.ja_no_app += 1
                continue
            casadas = self._casar(b)
            if casadas:
                self.blocos.append((b, casadas))

    def _casar(self, b: leitor.BlocoFq) -> list[tuple[leitor.LinhaFq, int | None]]:
        pontos = self.pontos[b.unidade]
        por_nome = {imp.normalizar(p.nome): p.id for p in pontos}
        por_ordem = {p.ordem: p.id for p in pontos}
        usados: set[int] = set()
        saida: list[tuple[leitor.LinhaFq, int | None]] = []
        for l in b.linhas:
            chave = leitor.chave_do_ponto(b.unidade, l.pt, l.nome)
            pid: int | None = por_nome.get(imp.normalizar(l.nome))
            if pid is None:
                escolha = self.ajustes.get(chave)
                if escolha == IGNORAR:
                    self.linhas_ignoradas += 1
                    continue
                if escolha is None:
                    item = self.a_conferir.get(chave)
                    if item is None:
                        item = self.a_conferir[chave] = PontoAConferir(
                            chave=chave, unidade=b.unidade, pt=l.pt, nome=l.nome, blocos=0, sugestao=por_ordem.get(l.pt) if l.pt else None
                        )
                    item.blocos += 1
                    saida.append((l, None))
                    continue
                pid = escolha
            if pid in usados:
                self.erros.append((l.numero, "Dois pontos da planilha caem no mesmo ponto do app neste bloco"))
                continue
            usados.add(pid)
            saida.append((l, pid))
        return saida


def _montar_previa(a: _Analise) -> Previa:
    erros = sorted(a.erros)
    contados: dict[str, int] = {}
    for _, motivo in erros:
        contados[motivo] = contados.get(motivo, 0) + 1
    novos = [b for b, _ in a.blocos]
    por_unidade: dict[str, int] = {}
    for b in novos:
        por_unidade[b.unidade] = por_unidade.get(b.unidade, 0) + 1
    return Previa(
        blocos_lidos=len(a.lido.blocos),
        blocos_novos=len(a.blocos),
        linhas_novas=sum(len(l) for _, l in a.blocos),
        ja_existem=a.ja_importados + a.ja_no_app + a.repetidos,
        ja_importados=a.ja_importados,
        ja_no_app=a.ja_no_app,
        repetidos_no_arquivo=a.repetidos,
        fora_do_periodo=a.fora_do_periodo,
        com_erro=len(erros),
        erros=[ErroDeLinha(linha=n, motivo=m) for n, m in erros[:ERROS_MOSTRADOS]],
        mais_erros=max(0, len(erros) - ERROS_MOSTRADOS),
        motivos=[MotivoContado(motivo=m, quantidade=n) for m, n in sorted(contados.items(), key=lambda kv: -kv[1])[:20]],
        linhas_ignoradas=a.linhas_ignoradas,
        avisos=[ErroDeLinha(linha=l.numero, motivo=m) for _, ls in a.blocos for l, _ in ls for m in l.avisos][:ERROS_MOSTRADOS],
        com_aviso=sum(len(l.avisos) for _, ls in a.blocos for l, _ in ls),
        arredondadas=sum(1 for _, ls in a.blocos for l, _ in ls if l.arredondada),
        por_unidade=por_unidade,
        periodo_de=min((b.dia for b in novos), default=None),
        periodo_ate=max((b.dia for b in novos), default=None),
        exemplos=[BlocoExemplo(unidade=b.unidade, dia=b.dia, linhas=len(ls), linha=b.linha) for b, ls in a.blocos[:5]],
        a_conferir=sorted(a.a_conferir.values(), key=lambda p: (p.unidade, p.pt or 0, p.nome)),
        pontos_do_app=a.pontos,
    )


def _data() -> date | None:
    return Query(default=None, ge=date(2000, 1, 1), le=date(2100, 1, 1))


@roteador.post("/previa", response_model=Previa)
async def previa(
    pedido: Request,
    de: date | None = _data(),
    ate: date | None = _data(),
    ajustes: str = Query(default="", max_length=20000),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Previa:
    """Lê a planilha e diz o que aconteceria. Não grava nada."""
    conteudo = await _corpo(pedido)
    escolhas = _ajustes(ajustes)
    return await run_in_threadpool(lambda: _montar_previa(_Analise(con, conteudo, de, ate, escolhas)))


@roteador.post("/gravar", response_model=Gravado, status_code=status.HTTP_201_CREATED)
async def gravar(
    pedido: Request,
    arquivo: str = Query(default="", max_length=200),
    de: date | None = _data(),
    ate: date | None = _data(),
    ajustes: str = Query(default="", max_length=20000),
    pessoa: PessoaLogada = Depends(exigir("registrar_analise")),
    con: psycopg.Connection = Depends(obter_conexao),
) -> Gravado:
    """Cria uma coleta semanal por bloco novo, com pH e cloro, tudo numa transação (ou nada). Quem importou e quando ficam no lote."""
    conteudo = await _corpo(pedido)
    nome_do_arquivo = "".join(c for c in arquivo if c.isprintable() and c not in "\\/")[:120].strip() or None
    escolhas = _ajustes(ajustes)

    def trabalhar() -> Gravado:
        a = _Analise(con, conteudo, de, ate, escolhas)
        if a.a_conferir:
            raise HTTPException(status.HTTP_422_UNPROCESSABLE_ENTITY, "Escolha o ponto do app (ou ignorar) para cada ponto que não casou.")
        ja_existem = a.ja_importados + a.ja_no_app + a.repetidos
        if not a.blocos:
            return Gravado(importacao_id=None, coletas=0, linhas=0, ja_existem=ja_existem, com_erro=len(a.erros), texto="Nada novo para importar.")
        return _gravar(con, a, nome_do_arquivo, pessoa, ja_existem)

    return await run_in_threadpool(trabalhar)


def _gravar(con: psycopg.Connection, a: _Analise, nome_do_arquivo: str | None, pessoa: PessoaLogada, ja_existem: int) -> Gravado:
    nomes = {p.id: (p.nome, p.ordem) for ps in a.pontos.values() for p in ps}
    coletas = linhas = perdidos = 0
    with con.transaction():
        lote = con.execute(
            "INSERT INTO app.importacoes_agua_fq (arquivo, coletas, importado_por) VALUES (%s, 0, %s) RETURNING id",
            (nome_do_arquivo, pessoa.usuario_id),
        ).fetchone()[0]
        for bloco, itens in a.blocos:
            quando = datetime(bloco.dia.year, bloco.dia.month, bloco.dia.day, 8, 0, tzinfo=FUSO)
            try:
                with con.transaction():  # ponto de salvamento: se outra pessoa criou a mesma coleta no meio tempo, só este bloco sai
                    cid = con.execute(
                        """INSERT INTO app.coletas_agua_consumo
                             (unidade, tipo, coletada_em, coletada_por, importacao_id, fq_analisada_em)
                           VALUES (%s, 'semanal', %s, %s, %s, %s) RETURNING id""",
                        (bloco.unidade, quando, pessoa.usuario_id, lote, quando),
                    ).fetchone()[0]
                    ordenados = sorted(itens, key=lambda it: (nomes[it[1]][1], it[0].numero))
                    with con.cursor() as cur:
                        cur.executemany(
                            """INSERT INTO app.resultados_agua_consumo (coleta_id, ordem, ponto, ph, cloro, lido_por, lido_em)
                               VALUES (%s, %s, %s, %s, %s, %s, clock_timestamp())""",
                            [
                                (cid, ordem, nomes[pid][0], l.ph, l.cloro, pessoa.usuario_id)
                                for ordem, (l, pid) in enumerate(ordenados, start=1)
                            ],
                        )
                coletas += 1
                linhas += len(ordenados)
            except psycopg.errors.UniqueViolation:
                perdidos += 1
        if coletas == 0:
            raise HTTPException(status.HTTP_409_CONFLICT, "Nada novo para importar: as coletas já foram criadas por outra pessoa.")
        con.execute("UPDATE app.importacoes_agua_fq SET coletas = %s WHERE id = %s", (coletas, lote))
        banco.analisar_apos_importacao(con, linhas, "app.coletas_agua_consumo", "app.resultados_agua_consumo")
    return Gravado(
        importacao_id=lote, coletas=coletas, linhas=linhas, ja_existem=ja_existem + perdidos, com_erro=len(a.erros),
        texto=f"{coletas} coleta(s) semanal(is) criada(s), com {linhas} ponto(s) de pH e CRL.",
    )


@roteador.get("", response_model=list[Importacao])
def importacoes(pessoa: PessoaLogada = Depends(exigir("registrar_analise")), con: psycopg.Connection = Depends(obter_conexao)) -> list[Importacao]:
    """As importações que estão valendo (as excluídas estão na Lixeira), da mais nova para a mais antiga."""
    linhas = con.execute(
        """SELECT i.id, i.arquivo, i.coletas, coalesce(nullif(trim(u.nome), ''), c.usuario), i.importado_em
           FROM app.importacoes_agua_fq i LEFT JOIN usuarios u ON u.id = i.importado_por
           LEFT JOIN app.credenciais c ON c.usuario_id = i.importado_por
           ORDER BY i.importado_em DESC, i.id DESC LIMIT 50"""
    ).fetchall()
    return [
        Importacao(id=i, arquivo=a, coletas=n, importado_por=q, importado_em=em.astimezone(FUSO).strftime("%d/%m/%Y %H:%M"))
        for i, a, n, q, em in linhas
    ]
