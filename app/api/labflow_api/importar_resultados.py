"""Importar resultados antigos de TAB e Coliformes por planilha (.xlsx): o modelo, a leitura segura e a validação linha a linha.

O laboratório tem anos de resultados em papel e Excel. O app gera o modelo na hora (cabeçalho, aba "Como preencher" e listas de
escolha nas colunas fixas), a pessoa preenche, e a importação mostra uma PRÉVIA antes de gravar (rotas em
rotas_importar_resultados.py; tabelas na migration 116).

Segurança da leitura (o arquivo vem do navegador, então é tratado como desconhecido):
  * só .xlsx de verdade (zip com [Content_Types].xml e xl/workbook.xml); .xlsm, .xls, .csv e o resto são recusados;
  * macros (vbaProject.bin), vínculos externos e fórmulas são recusados: o app lê valores, nunca executa nem calcula nada;
  * tamanho do arquivo, tamanho descompactado (bomba de zip) e número de linhas têm limite;
  * openpyxl em read_only, sem seguir nada de fora; texto que começa com "=" é recusado (não vira fórmula no Excel de volta).
"""

import io
import re
import unicodedata
import zipfile
from dataclasses import dataclass, field
from datetime import date, datetime
from typing import Any

from openpyxl import Workbook, load_workbook
from openpyxl.styles import Alignment, Font, PatternFill
from openpyxl.utils import get_column_letter
from openpyxl.worksheet.datavalidation import DataValidation

from labflow_api.excel import proteger_textos

LIMITE_BYTES = 5 * 1024 * 1024  # o arquivo enviado
LIMITE_DESCOMPACTADO = 60 * 1024 * 1024  # a soma do que há dentro do zip (bomba de zip)
LIMITE_LINHAS = 15_000  # linhas com conteúdo (abaixo dos 20 mil do fecho da Lixeira, que recusa mais que isso de uma vez)
MAX_COLUNAS = 40  # só lê até a coluna 40 (xlsx forjado com dimensão enorme não estoura a memória)
ERROS_MOSTRADOS = 100

TESTES = {"tab": "TAB", "coliformes": "Coliformes", "nfc": "NFC recebimento"}
ORIGENS = ("Recebimento", "Embarque", "Tank farm")
TIPOS_DE_AMOSTRA = ("Composta", "Lote")
RESULTADOS = ("Positivo", "Negativo")

# (cabeçalho, largura, obrigatória, explicação curta)
COLUNAS = [
    ("Data da coleta", 16, True, "Dia em que a amostra foi coletada e o teste feito. Formato dd/mm/aaaa."),
    ("Data do resultado", 18, False, "Dia em que o resultado saiu. Pode ficar em branco. Não pode ser antes da coleta."),
    ("Origem", 14, True, "Escolha na lista: Recebimento, Embarque ou Tank farm."),
    ("Load ou tanque", 18, True, "Recebimento: o número do load. Tank farm: o número do tanque (ex.: 12). Embarque: o load, se souber."),
    ("Navio e fase", 24, False, "Só no Embarque (obrigatório lá), como escrevem hoje: nome do navio, linha e fase. Ex.: NAVIO TESTE 1 L1 F1."),
    ("Fábrica", 14, False, "Escolha na lista. Deixe em branco se não souber (o resultado entra como \"Sem fábrica\" nos gráficos)."),
    ("Composta ou lote", 18, True, "Escolha na lista: Composta (o teste da composta) ou Lote (o teste de um lote só)."),
    ("Número do lote", 16, False, "Só quando for Lote: o número do lote (1, 2, 3...). Em Composta, fica em branco."),
    ("Resultado", 14, True, "Escolha na lista: Positivo ou Negativo."),
    ("Valor", 14, False, "Se o resultado tinha um valor (ex.: 12 UFC/mL), escreva aqui. Pode ficar em branco."),
    ("Feito por", 20, False, "Quem fez o teste. Pode ficar em branco."),
    ("Observação", 40, False, "Qualquer anotação. Pode ficar em branco."),
]
CABECALHOS = [c[0] for c in COLUNAS]

EXEMPLOS = [  # só dados fictícios
    (date(2024, 3, 12), date(2024, 3, 14), "Recebimento", "90001", None, "FÁBRICA A", "Composta", None, "Negativo", None, "Analista Exemplo", None),
    (date(2024, 3, 12), date(2024, 3, 14), "Recebimento", "90002", None, "FÁBRICA B", "Lote", 2, "Positivo", "12 UFC/mL", "Analista Exemplo", "Repetido e confirmado"),
    (date(2024, 4, 3), date(2024, 4, 5), "Embarque", "90003", "NAVIO TESTE 1 L1 F1", "FÁBRICA C", "Composta", None, "Negativo", None, None, None),
    (date(2024, 5, 20), None, "Tank farm", "7", None, None, "Composta", None, "Negativo", None, None, None),
]


def sem_acento(texto: str) -> str:
    return "".join(c for c in unicodedata.normalize("NFD", texto) if unicodedata.category(c) != "Mn")


def normalizar(texto: Any) -> str:
    """Maiúsculas, sem acento e sem espaço dobrado: serve para comparar nomes e montar a chave anti-duplicado."""
    return re.sub(r"\s+", " ", sem_acento(str(texto or "")).strip()).upper()


# ---------------------------------------------------------------- o modelo
def gerar_modelo(teste: str, fabricas: list[str]) -> bytes:
    """O .xlsx em branco do teste (TAB ou Coliformes): aba de preenchimento, "Como preencher" e as listas escondidas."""
    livro = Workbook()
    aba = livro.active
    aba.title = f"Resultados {teste}"
    listas = livro.create_sheet("Listas")
    ajuda = livro.create_sheet("Como preencher")
    livro.move_sheet(ajuda, offset=-1)  # ordem: Resultados, Como preencher, Listas

    cor_obrigatoria, cor_opcional = PatternFill("solid", fgColor="F6B04A"), PatternFill("solid", fgColor="E8E8E8")
    for i, (nome, largura, obrigatoria, _) in enumerate(COLUNAS, start=1):
        celula = aba.cell(row=1, column=i, value=nome)
        celula.font = Font(bold=True)
        celula.fill = cor_obrigatoria if obrigatoria else cor_opcional
        celula.alignment = Alignment(wrap_text=True, vertical="center")
        aba.column_dimensions[get_column_letter(i)].width = largura
    aba.freeze_panes = "A2"
    # a coluna das datas já vem formatada (as primeiras mil linhas; o resto o Excel formata ao digitar a data)
    for linha in range(2, 1002):
        for coluna in (1, 2):
            aba.cell(row=linha, column=coluna).number_format = "dd/mm/yyyy"
        aba.cell(row=linha, column=4).number_format = "@"  # load e tanque são texto (zeros à esquerda ficam)

    # listas escondidas (a validação aponta para elas: não tem limite de 255 caracteres)
    for coluna, (titulo, itens) in enumerate(
        [("Origem", ORIGENS), ("Composta ou lote", TIPOS_DE_AMOSTRA), ("Resultado", RESULTADOS), ("Fábrica", fabricas)], start=1
    ):
        listas.cell(row=1, column=coluna, value=titulo)
        for i, item in enumerate(itens, start=2):
            listas.cell(row=i, column=coluna, value=item)
    listas.sheet_state = "hidden"

    ate = LIMITE_LINHAS + 1

    def lista(coluna: str, letra_da_lista: str, quantidade: int, mensagem: str) -> None:
        if quantidade == 0:
            return
        v = DataValidation(type="list", formula1=f"=Listas!${letra_da_lista}$2:${letra_da_lista}${quantidade + 1}", allow_blank=True)
        v.error, v.errorTitle, v.showErrorMessage = mensagem, "Valor fora da lista", True
        v.add(f"{coluna}2:{coluna}{ate}")
        aba.add_data_validation(v)

    lista("C", "A", len(ORIGENS), "Escolha Recebimento, Embarque ou Tank farm.")
    lista("G", "B", len(TIPOS_DE_AMOSTRA), "Escolha Composta ou Lote.")
    lista("I", "C", len(RESULTADOS), "Escolha Positivo ou Negativo.")
    lista("F", "D", len(fabricas), "Escolha uma fábrica da lista (ou deixe em branco).")
    datas = DataValidation(type="date", operator="greaterThanOrEqual", formula1="36526", allow_blank=True)  # 01/01/2000
    datas.error, datas.errorTitle, datas.showErrorMessage = "Digite uma data no formato dd/mm/aaaa.", "Data inválida", True
    datas.add(f"A2:B{ate}")
    aba.add_data_validation(datas)
    numero = DataValidation(type="whole", operator="between", formula1="1", formula2="9999", allow_blank=True)
    numero.error, numero.errorTitle, numero.showErrorMessage = "Digite o número do lote (1 a 9999).", "Número inválido", True
    numero.add(f"H2:H{ate}")
    aba.add_data_validation(numero)

    # "Como preencher"
    ajuda.column_dimensions["A"].width = 24
    ajuda.column_dimensions["B"].width = 100
    ajuda["A1"] = f"Importar resultados antigos de {teste}"
    ajuda["A1"].font = Font(bold=True, size=14)
    passos = [
        f"1. Preencha a aba \"Resultados {teste}\": uma linha por resultado. Não mude os títulos da primeira linha nem o nome da aba.",
        "2. As colunas em laranja são obrigatórias; as em cinza podem ficar em branco.",
        "3. Nas colunas com lista (Origem, Fábrica, Composta ou lote, Resultado), escolha pela setinha da célula.",
        "4. No app, toque em \"Importar resultados\" e escolha este arquivo. O app mostra uma prévia (quantas linhas entram, quantas já existem e quais têm erro) e só grava depois do seu \"Importar\".",
        "5. Linha igual a uma que já entrou (mesma origem, load ou tanque, composta ou lote e data da coleta) é ignorada: dá para importar o mesmo arquivo de novo sem duplicar.",
        "6. Errou depois de importar? Na Lixeira (ou na lista de importações da tela) dá para excluir a importação inteira e restaurar por 30 dias.",
        f"7. Limites: arquivo .xlsx de até {LIMITE_BYTES // (1024 * 1024)} MB e {LIMITE_LINHAS:,} linhas por importação".replace(",", ".") + ". Fórmulas e macros não são aceitas: cole só os valores.",
    ]
    for i, passo in enumerate(passos, start=3):
        ajuda.cell(row=i, column=1, value=passo)
    topo = len(passos) + 4
    ajuda.cell(row=topo, column=1, value="Colunas").font = Font(bold=True)
    for i, (nome, _, obrigatoria, explicacao) in enumerate(COLUNAS, start=topo + 1):
        ajuda.cell(row=i, column=1, value=nome + (" *" if obrigatoria else "")).font = Font(bold=True)
        ajuda.cell(row=i, column=2, value=explicacao)
    ex = topo + len(COLUNAS) + 3
    ajuda.cell(row=ex - 1, column=1, value="Exemplo (dados fictícios; não vai para o app, é só para ver como preencher)").font = Font(bold=True)
    for j, nome in enumerate(CABECALHOS, start=1):
        c = ajuda.cell(row=ex, column=j, value=nome)
        c.font = Font(bold=True)
        c.fill = cor_opcional
    for i, linha in enumerate(EXEMPLOS, start=ex + 1):
        for j, v in enumerate(linha, start=1):
            c = ajuda.cell(row=i, column=j, value=v)
            if isinstance(v, date):
                c.number_format = "dd/mm/yyyy"
    for j in range(3, len(COLUNAS) + 1):
        letra = get_column_letter(j)
        if ajuda.column_dimensions[letra].width in (None, 13):
            ajuda.column_dimensions[letra].width = COLUNAS[j - 1][1]

    proteger_textos(livro)  # as fábricas das listas vêm do cadastro: nada que comece com "=" vira fórmula
    saida = io.BytesIO()
    livro.save(saida)
    return saida.getvalue()


# ---------------------------------------------------------------- a leitura
class ArquivoRecusado(ValueError):
    """O arquivo não é uma planilha aceita (a mensagem vai para a pessoa)."""


@dataclass
class Linha:
    numero: int  # linha na planilha (a primeira de dados é a 2)
    data_coleta: date
    data_resultado: date | None
    origem: str
    referencia: str
    navio_fase: str | None
    fabrica: str | None
    lote: int | None
    alvo: str
    resultado: str
    valor: str | None
    feito_por: str | None
    observacao: str | None
    chave: str = ""
    aba: str = ""  # só a planilha do laboratório (uma aba por load): onde a linha estava; não vai para o banco
    fabrica_veio: str | None = None  # só a planilha do laboratório: o texto da fábrica que NÃO está no cadastro (espera a confirmação)


@dataclass
class Lido:
    validas: list[Linha] = field(default_factory=list)
    erros: list[tuple[int, str]] = field(default_factory=list)  # (linha, motivo)
    lidas: int = 0  # linhas com conteúdo


def conferir_arquivo(conteudo: bytes) -> None:
    """Recusa o que não é .xlsx seguro, ANTES de abrir com o openpyxl."""
    if len(conteudo) > LIMITE_BYTES:
        raise ArquivoRecusado(f"O arquivo passa de {LIMITE_BYTES // (1024 * 1024)} MB. Divida a planilha em partes menores.")
    if not conteudo:
        raise ArquivoRecusado("O arquivo está vazio.")
    if conteudo[:4] != b"PK\x03\x04":
        raise ArquivoRecusado("O arquivo não é um .xlsx. Use o modelo do app (Baixar modelo) e salve como Pasta de Trabalho do Excel (.xlsx).")
    try:
        with zipfile.ZipFile(io.BytesIO(conteudo)) as z:
            nomes = {i.filename.lower() for i in z.infolist()}
            total = sum(i.file_size for i in z.infolist())
    except zipfile.BadZipFile:
        raise ArquivoRecusado("O arquivo está corrompido ou não é um .xlsx.") from None
    if "[content_types].xml" not in nomes or "xl/workbook.xml" not in nomes:
        raise ArquivoRecusado("O arquivo não é um .xlsx do Excel. Use o modelo do app (Baixar modelo).")
    if any("vbaproject" in n for n in nomes):
        raise ArquivoRecusado("A planilha tem macros, que o app não aceita. Salve como .xlsx comum (sem macros).")
    if any(n.startswith("xl/externallinks/") for n in nomes):
        raise ArquivoRecusado("A planilha tem vínculos com outros arquivos, que o app não aceita. Cole só os valores.")
    if total > LIMITE_DESCOMPACTADO:
        raise ArquivoRecusado("A planilha é grande demais por dentro. Divida em partes menores.")


def _texto(valor: Any) -> str:
    if valor is None:
        return ""
    if isinstance(valor, float) and valor.is_integer():
        return str(int(valor))
    if isinstance(valor, (datetime, date)):
        return valor.strftime("%d/%m/%Y")
    return re.sub(r"\s+", " ", str(valor)).strip()


def _data(valor: Any) -> date | None:
    """Data do Excel (data de verdade) ou texto dd/mm/aaaa, dd-mm-aaaa, aaaa-mm-dd. Outra coisa: ValueError."""
    if valor is None or (isinstance(valor, str) and not valor.strip()):
        return None
    if isinstance(valor, datetime):
        return valor.date()
    if isinstance(valor, date):
        return valor
    if isinstance(valor, str):
        t = valor.strip()
        for formato in ("%d/%m/%Y", "%d-%m-%Y", "%d.%m.%Y", "%Y-%m-%d"):
            try:
                return datetime.strptime(t, formato).date()
            except ValueError:
                continue
    raise ValueError("data inválida")


def _ler_grade(conteudo: bytes, teste: str) -> list[tuple[int, list[Any]]]:
    """As linhas da aba "Resultados <teste>": [(número da linha, valores por coluna do modelo)], só com conteúdo."""
    conferir_arquivo(conteudo)
    try:
        livro = load_workbook(io.BytesIO(conteudo), read_only=True, data_only=False, keep_links=False)
    except Exception:
        raise ArquivoRecusado("Não consegui abrir a planilha. Use o modelo do app (Baixar modelo).") from None
    try:
        alvo = f"resultados {teste}".lower()
        nome = next((n for n in livro.sheetnames if n.strip().lower() == alvo), None)
        if nome is None:
            outro = "Coliformes" if teste == "TAB" else "TAB"
            dica = f" Esta parece ser a do {outro}." if any(n.strip().lower() == f"resultados {outro}".lower() for n in livro.sheetnames) else ""
            raise ArquivoRecusado(f"Não achei a aba \"Resultados {teste}\". Use o modelo do {teste} (Baixar modelo).{dica}")
        folha = livro[nome]
        linhas = folha.iter_rows(max_col=MAX_COLUNAS, values_only=False)
        try:
            cabecalho = next(linhas)
        except StopIteration:
            raise ArquivoRecusado("A aba está vazia: falta a linha de títulos do modelo.") from None
        achados = {normalizar(str(c.value).replace("*", "")): i for i, c in enumerate(cabecalho) if c.value is not None}
        faltam = [n for n in CABECALHOS if normalizar(n) not in achados]
        if faltam:
            raise ArquivoRecusado("Faltam colunas na primeira linha: " + ", ".join(faltam) + ". Use o modelo do app (Baixar modelo).")
        posicao = [achados[normalizar(n)] for n in CABECALHOS]
        saida: list[tuple[int, list[Any]]] = []
        for n, celulas in enumerate(linhas, start=2):
            valores: list[Any] = []
            for p in posicao:
                c = celulas[p] if p < len(celulas) else None
                if c is None:
                    valores.append(None)
                    continue
                if getattr(c, "data_type", None) == "f" or (isinstance(c.value, str) and c.value.lstrip().startswith("=")):
                    valores.append(_Formula(n, CABECALHOS[posicao.index(p)]))
                else:
                    valores.append(c.value)
            if all(v is None or (isinstance(v, str) and not v.strip()) for v in valores):
                continue  # linha em branco
            saida.append((n, valores))
            if len(saida) > LIMITE_LINHAS:
                raise ArquivoRecusado(f"A planilha tem mais de {LIMITE_LINHAS:,} linhas. Divida em partes menores.".replace(",", "."))
        return saida
    finally:
        livro.close()


@dataclass
class _Formula:
    linha: int
    coluna: str


def ler(conteudo: bytes, teste: str, fabricas: set[str], hoje: date) -> Lido:
    """Lê e valida a planilha. `fabricas`: nomes cadastrados em maiúsculas (sem acento não: o nome do cadastro). Nunca grava."""
    por_nome_da_fabrica = {normalizar(f): f for f in fabricas}
    lido = Lido()
    vistos: dict[str, Linha] = {}
    for n, v in _ler_grade(conteudo, teste):
        lido.lidas += 1
        try:
            linha = _validar_linha(n, v, por_nome_da_fabrica, hoje)
        except ValueError as erro:
            lido.erros.append((n, str(erro)))
            continue
        linha.chave = "|".join(
            [teste, normalizar(linha.origem), normalizar(linha.referencia), normalizar(linha.navio_fase), normalizar(linha.alvo), linha.data_coleta.isoformat()]
        )
        antes = vistos.get(linha.chave)
        if antes is not None and antes.resultado != linha.resultado:
            lido.erros.append((n, f"Mesma coleta da linha {antes.numero}, mas com resultado diferente ({antes.resultado} e {linha.resultado}). Confira qual vale."))
            continue
        if antes is None:
            vistos[linha.chave] = linha
        lido.validas.append(linha)  # a repetida segue: quem separa "repetida no arquivo" é a prévia
    return lido


def _validar_linha(n: int, v: list[Any], fabricas: dict[str, str], hoje: date) -> Linha:
    for valor in v:
        if isinstance(valor, _Formula):
            raise ValueError(f"A coluna \"{valor.coluna}\" tem fórmula. Cole só o valor (o app não calcula fórmulas).")
    (coleta, resultado_em, origem, referencia, navio, fabrica, tipo, numero_lote, resultado, valor, feito_por, obs) = v

    try:
        data_coleta = _data(coleta)
    except ValueError:
        raise ValueError("Data da coleta inválida (use dd/mm/aaaa).") from None
    if data_coleta is None:
        raise ValueError("Falta a data da coleta.")
    if data_coleta < date(2000, 1, 1):
        raise ValueError("Data da coleta antes de 2000: confira o ano.")
    if data_coleta > hoje:
        raise ValueError("Data da coleta no futuro: confira o dia.")
    try:
        data_resultado = _data(resultado_em)
    except ValueError:
        raise ValueError("Data do resultado inválida (use dd/mm/aaaa).") from None
    if data_resultado is not None and data_resultado < data_coleta:
        raise ValueError("A data do resultado é antes da data da coleta.")
    if data_resultado is not None and data_resultado > hoje:
        raise ValueError("Data do resultado no futuro: confira o dia.")

    achada = {normalizar(o): o for o in ORIGENS}
    achada["TANK-FARM"] = "Tank farm"
    achada["TANKFARM"] = "Tank farm"
    origem_t = achada.get(normalizar(origem))
    if origem_t is None:
        raise ValueError("Origem inválida: escolha Recebimento, Embarque ou Tank farm.")

    tipo_t = {normalizar(t): t for t in TIPOS_DE_AMOSTRA}.get(normalizar(tipo))
    if tipo_t is None:
        raise ValueError("Composta ou lote: escolha Composta ou Lote.")
    lote = None
    if tipo_t == "Lote":
        t = _texto(numero_lote)
        if not re.fullmatch(r"\d{1,4}", t) or int(t) < 1:
            raise ValueError("Falta o número do lote (1 a 9999): a linha é de Lote.")
        lote = int(t)
    alvo = f"Lote {lote}" if lote else "Composta"

    resultado_t = {normalizar(r): r for r in RESULTADOS}.get(normalizar(resultado))
    if resultado_t is None:
        raise ValueError("Resultado inválido: escolha Positivo ou Negativo.")

    texto = {
        "referencia": _texto(referencia),
        "navio": _texto(navio),
        "valor": _texto(valor),
        "feito_por": _texto(feito_por),
        "obs": _texto(obs),
    }
    limites = {"referencia": 60, "navio": 80, "valor": 60, "feito_por": 80, "obs": 300}
    nomes = {"referencia": "Load ou tanque", "navio": "Navio e fase", "valor": "Valor", "feito_por": "Feito por", "obs": "Observação"}
    for chave, t in texto.items():
        if t.startswith("="):
            raise ValueError(f"A coluna \"{nomes[chave]}\" começa com \"=\": o app não aceita fórmulas.")
        if len(t) > limites[chave]:
            raise ValueError(f"A coluna \"{nomes[chave]}\" passa de {limites[chave]} caracteres.")
        if any(ord(c) < 32 for c in t):
            raise ValueError(f"A coluna \"{nomes[chave]}\" tem caractere de controle.")

    ref, navio_fase = texto["referencia"], texto["navio"] or None
    if origem_t == "Embarque":
        if not navio_fase:
            raise ValueError("Falta o navio e a fase (obrigatório no Embarque).")
        ref = ref or navio_fase
    else:
        navio_fase = None  # só o Embarque usa navio e fase
        if not ref:
            raise ValueError("Falta o load ou o tanque.")
    if origem_t == "Tank farm":
        numero = re.sub(r"^\s*tanque\s*", "", ref, flags=re.IGNORECASE).strip()
        if not numero:
            raise ValueError("Falta o número do tanque.")
        ref = f"Tanque {numero}"

    fab = None
    if _texto(fabrica):
        fab = fabricas.get(normalizar(fabrica))
        if fab is None:
            raise ValueError("Fábrica que não está no cadastro: escolha uma da lista.")

    return Linha(
        numero=n, data_coleta=data_coleta, data_resultado=data_resultado, origem=origem_t, referencia=ref, navio_fase=navio_fase,
        fabrica=fab, lote=lote, alvo=alvo, resultado=resultado_t, valor=texto["valor"] or None, feito_por=texto["feito_por"] or None,
        observacao=texto["obs"] or None,
    )
