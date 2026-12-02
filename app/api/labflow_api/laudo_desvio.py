"""Laudo "Desvio em análise" (modelo novo do laboratório, pedido P21): uma folha A4 por desvio.

Diferente dos outros laudos (folhas com várias linhas que se enchem), este é um formulário de um desvio só: o app escreve os campos
sobre o PDF oficial da empresa, que o Admin envia (Admin > modelos) ou que vem no pacote em `dados/modelos/laudo-desvio.pdf`. O
documento do laboratório é um Word: salve-o como PDF (uma página, A4 em pé) e use esse arquivo. O PDF nunca vai para o Git. Sem ele,
o laudo sai num modelo de demonstração com a mesma geometria.

A geometria abaixo foi medida no PDF exportado do modelo (A4, origem em cima à esquerda): as linhas dos campos e as linhas pautadas das
três caixas (Ocorrência com 6 linhas, Planejamento com 20, Conclusão com 6). Campo de assinatura não existe neste modelo.
"""

import io
import re
from dataclasses import dataclass

from pypdf import PdfReader, PdfWriter
from reportlab.lib.pagesizes import A4
from reportlab.pdfgen import canvas

from labflow_api import laudo_esterilizacao
from labflow_api.laudo_esterilizacao import MINIMO_DA_LETRA, caber_ou_cortar

NOME_DO_MODELO = "laudo-desvio"
LARGURA, ALTURA = A4
FONTE = "Times-Roman"
TAMANHO = 10.5
X_FIM = 570.0  # o texto de um campo não passa daqui (a caixa vai até 574,6)

# campo -> (x onde acaba o rótulo impresso, y de cima da linha, y de baixo da linha)
CAMPOS = {
    "local": (110.0, 69.84, 85.58),
    "load": (88.0, 85.58, 105.14),
    "lote": (48.5, 105.14, 125.78),
    "fabrica": (60.5, 125.78, 140.3),
    "tq_tmg": (64.5, 140.3, 154.82),
    "tq_navio": (68.5, 154.82, 169.34),
    "analista": (64.5, 169.34, 183.74),
    "analises": (64.5, 183.74, 198.26),
    "inicio": (136.0, 198.26, 212.3),
    "fim": (151.5, 212.3, 227.42),
}
# caixas de texto: x do começo e do fim, e as divisas (y) das linhas pautadas, de cima para baixo
X_CAIXA = (22.1, 574.6)
OCORRENCIA = (242.54, 256.46, 270.41, 284.33, 298.25, 312.17, 326.21)
PLANEJAMENTO = (349.97, 363.89, 377.81, 391.73, 405.65, 419.57, 433.49, 447.43, 461.35, 475.27, 489.19, 503.11, 517.03, 530.95,
                544.87, 558.91, 572.83, 586.75, 600.67, 614.59, 628.54)
CONCLUSAO = (678.46, 692.38, 706.3, 720.22, 734.14, 748.06, 761.98)
CAIXAS = {"ocorrencia": OCORRENCIA, "planejamento": PLANEJAMENTO, "conclusao": CONCLUSAO}
LINHAS_DE_CAIXA = {n: len(d) - 1 for n, d in CAIXAS.items()}


@dataclass(frozen=True)
class CamposDoDesvio:
    local: str = ""
    load: str = ""
    lote: str = ""
    fabrica: str = ""
    tq_tmg: str = ""
    tq_navio: str = ""
    analista: str = ""
    analises: str = ""
    inicio: str = ""
    fim: str = ""
    ocorrencia: str = ""
    planejamento: str = ""
    conclusao: str = ""


def modelo_de_demonstracao() -> bytes:
    """Folha com a mesma geometria do modelo do laboratório (sem a marca da empresa), para o laudo sair antes de o PDF oficial chegar."""
    saida = io.BytesIO()
    c = canvas.Canvas(saida, pagesize=A4)
    c.setFont("Helvetica-Bold", 24)
    c.drawCentredString(LARGURA / 2, ALTURA - 62, "DESVIO EM ANÁLISE")
    c.setFont("Helvetica-Bold", 8)
    c.setLineWidth(0.5)
    rotulos = {"local": "Local da ocorrência:", "load": "Load / Batch:", "lote": "Lote:", "fabrica": "Fábrica:", "tq_tmg": "TQ TMG:",
               "tq_navio": "TQ Navio:", "analista": "Analista:", "analises": "Análises:", "inicio": "Início (início da análise):",
               "fim": "Fim (prazo final da análise):"}
    linhas_y = sorted({v[1] for v in CAMPOS.values()} | {CAMPOS["fim"][2]} | set(OCORRENCIA))
    for y in linhas_y:
        c.line(X_CAIXA[0], ALTURA - y, X_CAIXA[1], ALTURA - y)
    for nome, (_, topo, base) in CAMPOS.items():
        c.drawString(27.2, ALTURA - (topo + base) / 2 - 3, rotulos[nome])
    c.drawString(27.2, ALTURA - 236.5, "Ocorrência (detalhar em resumo a ocorrência):")
    for x in X_CAIXA:
        c.line(x, ALTURA - 69.84, x, ALTURA - OCORRENCIA[-1])
    for titulo, divisas, topo_do_rotulo in (("Planejamento:", PLANEJAMENTO, 335.93), ("Conclusão:", CONCLUSAO, 664.54)):
        for y in (topo_do_rotulo, *divisas):
            c.line(X_CAIXA[0], ALTURA - y, X_CAIXA[1] - 1.8, ALTURA - y)
        for x in (X_CAIXA[0], X_CAIXA[1] - 1.8):
            c.line(x, ALTURA - topo_do_rotulo, x, ALTURA - divisas[-1])
        c.drawString(27.2, ALTURA - (topo_do_rotulo + divisas[0]) / 2 - 3, titulo)
    c.save()
    return saida.getvalue()


def modelo_valido(pdf: bytes) -> None:
    """Confere que o PDF enviado é o laudo de desvio: uma página A4 em pé com os títulos do modelo (ValueError para a pessoa)."""
    laudo_esterilizacao.modelo_valido(pdf)  # PDF de verdade, uma página, A4 em pé
    try:
        texto = (PdfReader(io.BytesIO(pdf)).pages[0].extract_text() or "").upper()
    except Exception as e:
        raise ValueError("Não consegui ler esse PDF.") from e
    if "PLANEJAMENTO" not in texto or "DESVIO" not in texto:
        raise ValueError('Esse PDF não parece o laudo "Desvio em análise" (faltam os títulos "Desvio" e "Planejamento").')


def quebrar(c: canvas.Canvas, texto: str, largura: float, tamanho: float, fonte: str = FONTE) -> list[str]:
    """Quebra o texto em linhas que cabem na largura (por palavra; palavra maior que a linha é cortada). Respeita as quebras de linha."""
    linhas: list[str] = []
    for paragrafo in texto.replace("\r", "").split("\n"):
        atual = ""
        for palavra in paragrafo.split():
            while c.stringWidth(palavra, fonte, tamanho) > largura:  # palavra enorme: corta onde cabe
                corte = len(palavra)
                while corte > 1 and c.stringWidth(palavra[:corte], fonte, tamanho) > largura:
                    corte -= 1
                if atual:
                    linhas.append(atual)
                    atual = ""
                linhas.append(palavra[:corte])
                palavra = palavra[corte:]
            tentativa = f"{atual} {palavra}".strip()
            if c.stringWidth(tentativa, fonte, tamanho) <= largura:
                atual = tentativa
            else:
                linhas.append(atual)
                atual = palavra
        linhas.append(atual)
    while linhas and not linhas[-1]:
        linhas.pop()
    return linhas


def _linhas_que_cabem(c: canvas.Canvas, texto: str, largura: float, capacidade: int) -> tuple[list[str], float]:
    """As linhas e a letra: encolhe a letra até caber nas linhas pautadas; no mínimo, corta a última linha com "…"."""
    tamanho = TAMANHO
    linhas = quebrar(c, texto, largura, tamanho)
    while len(linhas) > capacidade and tamanho > MINIMO_DA_LETRA:
        tamanho -= 0.5
        linhas = quebrar(c, texto, largura, tamanho)
    if len(linhas) > capacidade:
        linhas = linhas[:capacidade]
        ultima = linhas[-1]
        while len(ultima) > 1 and c.stringWidth(ultima + "…", FONTE, tamanho) > largura:
            ultima = ultima[:-1]
        linhas[-1] = ultima.rstrip() + "…"
    return linhas, tamanho


def gerar_pdf(campos: CamposDoDesvio, modelo: bytes | None) -> bytes:
    """O PDF do desvio: os campos escritos sobre o modelo (ou o de demonstração)."""
    escritor = PdfWriter(clone_from=io.BytesIO(modelo or modelo_de_demonstracao()))
    folha = escritor.pages[0]
    altura = float(folha.mediabox.height)
    camada = io.BytesIO()
    c = canvas.Canvas(camada, pagesize=(float(folha.mediabox.width), altura))
    c.setFillColorRGB(0, 0, 0)
    for nome, (x_rotulo, topo, base) in CAMPOS.items():
        texto = re.sub(r"\s+", " ", getattr(campos, nome)).strip()
        if not texto:
            continue
        inicio = x_rotulo + 5
        texto, tamanho = caber_ou_cortar(c, texto, X_FIM - inicio, min(TAMANHO, (base - topo) * 0.8), fonte=FONTE)
        c.setFont(FONTE, tamanho)
        c.drawString(inicio, altura - (topo + base) / 2 - tamanho / 3, texto)
    for nome, divisas in CAIXAS.items():
        texto = getattr(campos, nome).strip()
        if not texto:
            continue
        linhas, tamanho = _linhas_que_cabem(c, texto, X_CAIXA[1] - X_CAIXA[0] - 12, LINHAS_DE_CAIXA[nome])
        c.setFont(FONTE, tamanho)
        for i, linha in enumerate(linhas):
            meio = (divisas[i] + divisas[i + 1]) / 2
            c.drawString(X_CAIXA[0] + 6, altura - meio - tamanho / 3, linha)
    c.showPage()
    c.save()
    folha.merge_page(PdfReader(io.BytesIO(camada.getvalue())).pages[0])
    saida = io.BytesIO()
    escritor.write(saida)
    return saida.getvalue()
