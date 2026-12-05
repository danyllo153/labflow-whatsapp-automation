import { useCallback, useRef } from "react";

import { lerJson } from "../../api";
import type { LimiteDoDia } from "../../limites-aviso";

/** O que a rota GET /fcoj-micro/limites-vigentes devolve (CT-C6): o limite que valia no dia da coleta. */
interface Vigentes {
  tanquinho: { ct: LimiteDoDia; bl: LimiteDoDia };
  swab_srk: { ct: LimiteDoDia; bl: LimiteDoDia };
}

/** Busca do limite vigente, uma vez por dia de coleta (guarda a resposta). Se a leitura falhar, devolve null: o app não pergunta e grava (nunca bloqueia). */
export type BuscarLimite = (dia: string, swab: boolean, parametro: "ct" | "bl") => Promise<LimiteDoDia | null>;

export function useBuscarLimite(): BuscarLimite {
  const guardado = useRef(new Map<string, Promise<Vigentes | null>>());
  return useCallback(async (dia, swab, parametro) => {
    let promessa = guardado.current.get(dia);
    if (!promessa) {
      promessa = lerJson<Vigentes>(`/fcoj-micro/limites-vigentes?dia=${encodeURIComponent(dia)}`).catch(() => null);
      guardado.current.set(dia, promessa);
    }
    const v = await promessa;
    return v ? v[swab ? "swab_srk" : "tanquinho"][parametro] : null;
  }, []);
}
