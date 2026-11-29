import { useEffect, useState } from "react";

import { lerJson } from "../api";

/**
 * "Quem fez" dos lançamentos (esterilização, material asséptico, branco do dia): lista suspensa com as pessoas ativas do app,
 * já com quem está logado escolhido. O nome escolhido é o que vai no laudo; quem estava logado continua guardado para a
 * auditoria. Um componente só para as três telas.
 */

export interface PessoaDaLista {
  id: number;
  nome: string;
}

/** As pessoas ativas e quem está logado (GET /turno/pessoas-ativas). */
export function usePessoasAtivas(): { pessoas: PessoaDaLista[]; eu?: number } {
  const [dados, setDados] = useState<{ pessoas: PessoaDaLista[]; eu?: number }>({ pessoas: [] });
  useEffect(() => {
    lerJson<{ pessoas: PessoaDaLista[]; eu: number }>("/turno/pessoas-ativas").then(setDados, () => setDados({ pessoas: [] }));
  }, []);
  return dados;
}

export default function QuemFez({
  pessoas,
  eu,
  valor,
  aoMudar,
}: {
  pessoas: PessoaDaLista[];
  eu?: number;
  valor: number | null; // null = quem está logado
  aoMudar: (id: number) => void;
}) {
  if (pessoas.length === 0) return null;
  return (
    <label className="campo campo-quem-fez">
      Quem fez
      <select value={valor ?? eu ?? ""} onChange={(e) => aoMudar(Number(e.target.value))}>
        {pessoas.map((p) => (
          <option key={p.id} value={p.id}>
            {p.nome}
          </option>
        ))}
      </select>
    </label>
  );
}
