import { useEffect, useState } from "react";

import { lerJson } from "../../api";
import { classeDaSituacao } from "../dados/formatos";
import { CartaoDeHoje } from "./ListaDeHoje";

/**
 * S3 (piloto, CT-C7): embaixo do formulário de Registrar do Recebimento FCOJ, a lista dos lotes recebidos hoje. Atualiza
 * sozinha a cada registro (`versao` muda quando o Registrar grava); a aba Resultados continua existindo. Texto pelo React.
 */
interface LoteDeHoje {
  id: number;
  load: string;
  item: string;
  fabrica: string | null;
  lote: number;
  recebido_em: string;
  situacao: string;
}

const URL_DO_DIA = "/analises/recebimento-fcoj/resultados?busca=&fabrica=&dias=1";

export default function RecebidosHoje({ versao, hoje }: { versao: number; hoje: string }) {
  const [lotes, setLotes] = useState<LoteDeHoje[] | null>(null);
  const [erro, setErro] = useState("");

  useEffect(() => {
    let vivo = true;
    lerJson<{ lotes: LoteDeHoje[] }>(URL_DO_DIA)
      .then((r) => vivo && (setLotes(r.lotes.filter((l) => l.recebido_em === hoje)), setErro("")))
      .catch(() => vivo && setErro("Não foi possível carregar a lista de hoje."));
    return () => {
      vivo = false;
    };
  }, [versao, hoje]);

  return (
    <CartaoDeHoje
      titulo="Recebido hoje"
      vazio="Nada registrado hoje ainda."
      erro={erro}
      linhas={lotes}
      chave={(l) => l.id}
      colunas={[
        { titulo: "Load", celula: (l) => l.load },
        { titulo: "Item", celula: (l) => l.item },
        { titulo: "Fábrica", celula: (l) => l.fabrica ?? "—" },
        { titulo: "Lote", celula: (l) => l.lote },
        { titulo: "Situação", celula: (l) => <span className={classeDaSituacao(l.situacao)}>{l.situacao}</span> },
      ]}
    />
  );
}
