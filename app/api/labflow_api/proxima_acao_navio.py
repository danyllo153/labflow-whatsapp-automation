"""S10: a próxima ação de uma viagem de navio, para o cartão da aba Navios (função pura, sem banco, sem rota).

Entrada: as contagens que a rota de viagens já calcula (amostras previstas pela revisão atual, coletadas e analisadas).
Saída: uma frase curta com o que falta ("faltam 3 coletas"), ou "Concluída" quando tudo foi feito.
A TAB individual e as demais análises extras do destino ainda não têm registro por amostra no banco: ficam fora daqui.
"""


def _plural(n: int, singular: str, plural: str) -> str:
    return f"falta 1 {singular}" if n == 1 else f"faltam {n} {plural}"


def proxima_acao(situacao: str, tem_revisao: bool, amostras: int, coletadas: int, analisadas: int) -> str:
    if situacao != "em andamento":
        return "Viagem encerrada"
    if not tem_revisao:
        return "Falta subir a revisão do navio"
    if amostras <= 0:
        return "A revisão não tem amostras: confira os tanques"
    sem_coleta = max(amostras - coletadas, 0)
    if sem_coleta:
        return _plural(sem_coleta, "coleta", "coletas")
    sem_analise = max(amostras - analisadas, 0)
    if sem_analise:
        return _plural(sem_analise, "análise", "análises")
    return "Concluída"
