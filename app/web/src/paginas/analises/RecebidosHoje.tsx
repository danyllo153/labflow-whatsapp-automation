import { useEffect, useState } from "react";

import { lerJson } from "../../api";
import { classeDaSituacao } from "../dados/formatos";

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
    <section className="cartao" aria-label="Recebido hoje">
      <h2>Recebido hoje</h2>
      {erro && <p className="mensagem-erro">{erro}</p>}
      {lotes && lotes.length === 0 && <p className="texto-secundario">Nada registrado hoje ainda.</p>}
      {lotes && lotes.length > 0 && (
        <div className="tabela-rolavel">
          <table className="tabela-dados">
            <thead>
              <tr>
                <th>Load</th>
                <th>Item</th>
                <th>Fábrica</th>
                <th>Lote</th>
                <th>Situação</th>
              </tr>
            </thead>
            <tbody>
              {lotes.map((l) => (
                <tr key={l.id}>
                  <td>{l.load}</td>
                  <td>{l.item}</td>
                  <td>{l.fabrica ?? "—"}</td>
                  <td>{l.lote}</td>
                  <td>
                    <span className={classeDaSituacao(l.situacao)}>{l.situacao}</span>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}
