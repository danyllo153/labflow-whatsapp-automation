"""N16: analises extras de um tanque FCOJ conforme o destino (funcao pura, sem banco).

Regras do Danyllo (02/12/2026):
- Tanque NFC (item 129): nenhuma analise extra, qualquer que seja o destino.
- Tanque FCOJ (item diferente de 129): Coliformes sempre; Howard se o grupo do destino for EUA;
  "TAB individual" (TAB amostra por amostra, fora da composta) se o destino tem essa regra.
TAB so aparece com a flag do destino (destino com TAB individual): FCOJ de outro destino NAO tem TAB obrigatorio; a analise segue
escolhivel na composta como hoje (nenhum TAB automatico).
Destino desconhecido (None) num tanque FCOJ: so Coliformes.
"""

from dataclasses import dataclass
from typing import Optional

from labflow_api.montagem_navio import eh_nfc

COLIFORMES = "Coliformes"
HOWARD = "Howard"
TAB_INDIVIDUAL = "TAB individual"
GRUPO_HOWARD = "EUA"


@dataclass(frozen=True)
class RegraDestino:
    grupo: Optional[str] = None
    tab_individual: bool = False


def grupo_exige_howard(grupo: Optional[str]) -> bool:
    return grupo is not None and grupo.strip().casefold() == GRUPO_HOWARD.casefold()


def analises_extras(destino: Optional[RegraDestino], item: object) -> list[str]:
    """Analises extras do tanque, na ordem fixa Coliformes, Howard, TAB individual."""
    if eh_nfc(item):
        return []
    extras = [COLIFORMES]
    if destino is not None:
        if grupo_exige_howard(destino.grupo):
            extras.append(HOWARD)
        if destino.tab_individual:
            extras.append(TAB_INDIVIDUAL)
    return extras
