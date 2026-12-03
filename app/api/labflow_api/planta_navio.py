"""N15: arranjo da planta do navio, gerado da propria revisao (funcao pura, sem banco, sem cadastro de modelos).

Regras (decisao 02/12/2026):
- O numero do tanque e a fileira (1, 2, 3...). Nome sem numero ("OC/OP/OS") vai para a fileira 0, no topo.
- Letras centrais (C, F, A; "O" tambem vale como central): cada tanque central numa linha inteira, nesta ordem: F, C, A.
  Depois o par nP (esquerda) | nS (direita). Letra desconhecida = central, com aviso.
- Compartimento com varios nomes ("2PF/2PA", guardado como "2PF2PA") e uma caixa so, na coluna do primeiro nome.
- "Empty" (vazio) aparece como caixa cinza.
- Se TODOS os tanques tiverem a posicao lida do PDF (x/y em pontos, y de baixo para cima), a planta repete a folha (modo "pdf").
"""

import re
from dataclasses import dataclass, field

_NOME = re.compile(r"(\d{0,2})([A-Za-z]{1,2})")
LETRAS_CENTRAIS = "CFAO"
ORDEM_CENTRAL = {"F": 0, "C": 1, "O": 1, "A": 2}


def separar_nomes(codigo: str) -> list[str]:
    """'2PF2PA' -> ['2PF', '2PA']; 'OCOPOS' -> ['OC', 'OP', 'OS']; '2P' -> ['2P']. Aceita tambem '/' entre os nomes."""
    saida: list[str] = []
    for pedaco in re.split(r"[/\s]+", codigo.strip().upper()):
        achados = [m.group(0) for m in _NOME.finditer(pedaco)]
        if achados and "".join(achados) == pedaco:
            saida.extend(achados)
        elif pedaco:
            saida.append(pedaco)
    return saida or [codigo.strip().upper()]


@dataclass
class Posicao:
    fileira: int
    coluna: str  # "E" esquerda, "C" centro, "D" direita
    ordem: int
    aviso: str | None = None


def posicionar(codigo: str) -> Posicao:
    nome = separar_nomes(codigo)[0]
    m = _NOME.fullmatch(nome)
    if not m:
        return Posicao(0, "C", 9, f"Tanque {codigo}: nome fora do padrão, desenhado ao centro.")
    fileira = int(m.group(1)) if m.group(1) else 0
    letras = m.group(2).upper()
    primeira = letras[0]
    if primeira == "P":
        return Posicao(fileira, "E", 0)
    if primeira == "S":
        return Posicao(fileira, "D", 0)
    aviso = None
    if primeira not in LETRAS_CENTRAIS:
        aviso = f"Tanque {codigo}: letra {primeira} desconhecida, desenhado ao centro."
    ordem = ORDEM_CENTRAL.get(letras[-1], ORDEM_CENTRAL.get(primeira, 3))
    return Posicao(fileira, "C", ordem, aviso)


@dataclass
class Resultado:
    modo: str  # "grade" ou "pdf"
    linhas: list = field(default_factory=list)  # grade: [{"fileira", "esq", "centro", "dir"}] (cada lado e o indice do tanque ou None)
    pdf: list = field(default_factory=list)  # pdf: [{"indice", "x", "y", "w", "h"}] normalizado de 0 a 1 (y de cima para baixo)
    avisos: list = field(default_factory=list)


def arranjar(tanques: list[dict]) -> Resultado:
    """`tanques`: dicts com 'codigo', 'vazio' e, se houver, 'posicao'. Devolve indices da lista recebida."""
    uteis = [i for i, t in enumerate(tanques) if not t.get("vazio")]
    if uteis and all(isinstance(tanques[i].get("posicao"), dict) for i in uteis) and len(
        {tanques[i]["posicao"].get("pagina") for i in uteis}
    ) == 1:
        return _por_pdf(tanques)
    res = Resultado("grade")
    slots: dict[tuple[int, str, int], list[int]] = {}
    for i, t in enumerate(tanques):
        p = posicionar(t["codigo"])
        if p.aviso:
            res.avisos.append(p.aviso)
        slots.setdefault((p.fileira, p.coluna, p.ordem), []).append(i)
    fileiras = sorted({k[0] for k in slots})
    for f in fileiras:
        centrais = sorted(k for k in slots if k[0] == f and k[1] == "C")
        for k in centrais:
            for i in slots[k]:
                res.linhas.append({"fileira": f, "esq": None, "centro": i, "dir": None})
        esq = [i for k in sorted(slots) if k[0] == f and k[1] == "E" for i in slots[k]]
        dire = [i for k in sorted(slots) if k[0] == f and k[1] == "D" for i in slots[k]]
        for n in range(max(len(esq), len(dire))):
            res.linhas.append(
                {"fileira": f, "esq": esq[n] if n < len(esq) else None, "centro": None, "dir": dire[n] if n < len(dire) else None}
            )
    return res


def _por_pdf(tanques: list[dict]) -> Resultado:
    res = Resultado("pdf")
    com = [(i, t["posicao"]) for i, t in enumerate(tanques) if isinstance(t.get("posicao"), dict)]
    xs = [p["x"] for _, p in com] + [p["x"] + p.get("largura", 0) for _, p in com]
    ys = [p["y"] for _, p in com] + [p["y"] + p.get("altura", 0) for _, p in com]
    x0, x1, y0, y1 = min(xs), max(xs), min(ys), max(ys)
    larg, alt = (x1 - x0) or 1.0, (y1 - y0) or 1.0
    for i, p in com:
        res.pdf.append(
            {
                "indice": i,
                "x": round((p["x"] - x0) / larg, 4),
                "y": round(1 - (p["y"] + p.get("altura", 0) - y0) / alt, 4),  # PDF conta y de baixo para cima
                "w": round(max(p.get("largura", 0), 1) / larg, 4),
                "h": round(max(p.get("altura", 0), 1) / alt, 4),
            }
        )
    return res
