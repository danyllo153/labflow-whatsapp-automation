"""Repetição FQ no Recebimento FCOJ e no Embarque FCOJ (migration 160).

Quando a amostra dá resultado alto e é refeita, a repetição é uma linha nova do laudo, com resultados próprios, e a Observação diz
"Repetição FQ". Ela fica em app.repeticoes_fcoj, à parte do lote e da amostra (que seguem únicos). Aqui ficam só os textos que
o laudo e as telas dividem; as rotas moram nos roteadores do Recebimento e do Embarque.
"""

ROTULO = "Repetição FQ"


def observacao(numero: int) -> str:
    """A Observação do laudo: "Repetição FQ" na primeira; da segunda em diante o número ("Repetição FQ 2")."""
    return ROTULO if numero <= 1 else f"{ROTULO} {numero}"


def texto_resultado(c: dict | None) -> str | None:
    """{"sinal": "<", "valor": 10} -> "<10"; {"sinal": "=", "valor": 2.5} -> "2,5" (o mesmo texto do laudo do lote)."""
    if not c:
        return None
    valor = float(c["valor"])
    numero = str(int(valor)) if valor == int(valor) else str(valor).replace(".", ",")
    return ("" if c["sinal"] == "=" else c["sinal"]) + numero
