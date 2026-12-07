import { useEffect, useState, type ReactNode } from "react";

import { lerJson } from "../../api";

/**
 * S3 / S14: o cartão "<Tal> hoje" que fica embaixo do formulário de registrar (Recebimento FCOJ e NFC, Tanquinhos, Embarque,
 * Água do processo). Um só componente, para o jeito de mostrar ser o mesmo nas cinco telas. Texto sempre pelo React (nunca HTML).
 */
export interface ColunaDeHoje<T> {
  titulo: string;
  celula: (linha: T) => ReactNode;
}

export function CartaoDeHoje<T>({
  titulo,
  vazio,
  colunas,
  linhas,
  chave,
  erro = "",
}: {
  titulo: string;
  vazio: string;
  colunas: ColunaDeHoje<T>[];
  linhas: T[] | null;
  chave: (linha: T) => string | number;
  erro?: string;
}) {
  return (
    <section className="cartao lista-de-hoje" aria-label={titulo}>
      <h2>{titulo}</h2>
      {erro && <p className="mensagem-erro">{erro}</p>}
      {linhas && linhas.length === 0 && <p className="texto-secundario">{vazio}</p>}
      {linhas && linhas.length > 0 && (
        <div className="tabela-rolavel">
          <table className="tabela-dados">
            <thead>
              <tr>
                {colunas.map((c) => (
                  <th key={c.titulo}>{c.titulo}</th>
                ))}
              </tr>
            </thead>
            <tbody>
              {linhas.map((l) => (
                <tr key={chave(l)}>
                  {colunas.map((c) => (
                    <td key={c.titulo}>{c.celula(l)}</td>
                  ))}
                </tr>
              ))}
            </tbody>
          </table>
        </div>
      )}
    </section>
  );
}

/** Lê uma lista da API e a relê quando `versao` muda (o Registrar grava); `filtrar` deixa só o que é de hoje. */
export function useListaDeHoje<T>(url: string, versao: number, filtrar: (l: T[]) => T[]): { linhas: T[] | null; erro: string } {
  const [linhas, setLinhas] = useState<T[] | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    let vivo = true;
    lerJson<T[]>(url)
      .then((r) => vivo && (setLinhas(filtrar(r)), setErro("")))
      .catch(() => vivo && setErro("Não foi possível carregar a lista de hoje."));
    return () => {
      vivo = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [url, versao]);
  return { linhas, erro };
}
