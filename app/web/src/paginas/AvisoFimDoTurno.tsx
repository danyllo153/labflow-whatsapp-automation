import { Link } from "react-router-dom";

import { agrupar, type Pendencia } from "../componentes/BlocosDePendencias";
import { tipoDa } from "../componentes/TabelaDePendencias";

/**
 * Lembrete de fim de turno (S8): antes de sair, mostra o que ainda falta. Usa a MESMA conta do Início
 * (GET /pendencias-hoje: "Ler hoje" = leituras; "Para analisar" = coletas e análises), então os números batem.
 * Não bloqueia: "Sair mesmo assim" sempre deixa sair.
 */

export interface FaltaNoTurno {
  leituras: Pendencia[];
  coletas: Pendencia[];
}

/** Separa as pendências do dia do mesmo jeito que o Início (desvios não entram). */
export function faltaDoTurno(itens: Pendencia[]): FaltaNoTurno {
  return {
    leituras: itens.filter((i) => tipoDa(i) === "ler"),
    coletas: itens.filter((i) => tipoDa(i) === "analisar"),
  };
}

export function totalQueFalta(f: FaltaNoTurno): number {
  return f.leituras.length + f.coletas.length;
}

const LIMITE_DA_LISTA = 5;

function Lista({ itens }: { itens: Pendencia[] }) {
  const grupos = agrupar(itens);
  return (
    <ul className="lista-simples">
      {grupos.slice(0, LIMITE_DA_LISTA).map((g) => (
        <li key={g.nome}>
          {g.nome} <strong>{g.itens.length}</strong>
          {g.atrasados > 0 ? <span className="texto-secundario"> · {g.atrasados} atrasada{g.atrasados === 1 ? "" : "s"}</span> : null}
        </li>
      ))}
      {grupos.length > LIMITE_DA_LISTA && <li className="texto-secundario">e mais {grupos.length - LIMITE_DA_LISTA}</li>}
    </ul>
  );
}

export default function AvisoFimDoTurno({
  falta,
  enviando,
  aoSair,
  aoVoltar,
}: {
  falta: FaltaNoTurno;
  enviando: boolean;
  aoSair: () => void;
  aoVoltar: () => void;
}) {
  const { leituras, coletas } = falta;
  return (
    <div className="confirmacao aviso-fim-turno" role="alertdialog" aria-label="Ainda faltam pendências">
      <p>
        <strong>Ainda faltam:</strong>{" "}
        {[
          leituras.length > 0 && `${leituras.length} ${leituras.length === 1 ? "leitura" : "leituras"}`,
          coletas.length > 0 && `${coletas.length} ${coletas.length === 1 ? "coleta ou análise" : "coletas e análises"}`,
        ]
          .filter(Boolean)
          .join(" e ")}
        .
      </p>
      {leituras.length > 0 && (
        <>
          <p className="texto-secundario">Leituras</p>
          <Lista itens={leituras} />
        </>
      )}
      {coletas.length > 0 && (
        <>
          <p className="texto-secundario">Coletas e análises</p>
          <Lista itens={coletas} />
        </>
      )}
      <div className="botoes-lado">
        <button type="button" className="botao botao-principal" onClick={aoVoltar}>
          Voltar ao turno
        </button>
        <button type="button" className="botao botao-simples" disabled={enviando} onClick={aoSair}>
          Sair mesmo assim
        </button>
        <Link to="/" className="botao botao-simples" onClick={aoVoltar}>
          Ver no Início
        </Link>
      </div>
    </div>
  );
}
