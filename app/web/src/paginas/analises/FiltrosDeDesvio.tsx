import { CampoData } from "../../componentes/CampoData";

/**
 * Filtros das abas Laudo e Histórico de Desvios: navio, análise, recebimento e período (de/até). Quem usa guarda o estado e monta a
 * consulta com `consultaDosFiltros`; a API recebe tudo por parâmetro (nada de SQL montado com texto). Todo texto entra pelo React.
 */
export interface Filtros {
  navio: string;
  analise: string;
  recebimento: string;
  de: string;
  ate: string;
}
export const SEM_FILTROS: Filtros = { navio: "", analise: "", recebimento: "", de: "", ate: "" };

export const haFiltro = (f: Filtros) => Object.values(f).some((v) => v.trim() !== "");

/** "?navio=...&de=2026-12-01": só o que foi preenchido (data só vai se estiver completa, AAAA-MM-DD). */
export function consultaDosFiltros(f: Filtros, campos: (keyof Filtros)[]): string {
  const p = new URLSearchParams();
  for (const c of campos) {
    const v = f[c].trim();
    if (!v) continue;
    if ((c === "de" || c === "ate") && !/^\d{4}-\d{2}-\d{2}$/.test(v)) continue;
    p.set(c, v);
  }
  const s = p.toString();
  return s ? `?${s}` : "";
}

interface Props {
  valores: Filtros;
  aoMudar: (f: Filtros) => void;
  /** Quais campos aparecem (o Histórico não tem Análises nem Recebimento). */
  campos?: (keyof Filtros)[];
  prefixo: string;
}

const ROTULO: Record<keyof Filtros, string> = { navio: "Navio", analise: "Análise", recebimento: "Recebimento", de: "Data de", ate: "Data até" };
const DICA: Partial<Record<keyof Filtros, string>> = { navio: "TQ Navio ou local", analise: "Ex.: C.T 48h", recebimento: "Recebimento ou Embarque" };

export default function FiltrosDeDesvio({ valores, aoMudar, campos = ["navio", "analise", "recebimento", "de", "ate"], prefixo }: Props) {
  const muda = (c: keyof Filtros, v: string) => aoMudar({ ...valores, [c]: v });
  return (
    <form className="filtros-desvio" aria-label="Filtros dos desvios" onSubmit={(e) => e.preventDefault()}>
      {campos.map((c) => (
        <div className="campo" key={c}>
          <label htmlFor={`${prefixo}-${c}`}>{ROTULO[c]}</label>
          {c === "de" || c === "ate" ? (
            <CampoData id={`${prefixo}-${c}`} value={valores[c]} onChange={(e) => muda(c, e.target.value)} />
          ) : (
            <input id={`${prefixo}-${c}`} type="text" maxLength={60} placeholder={DICA[c]} value={valores[c]} onChange={(e) => muda(c, e.target.value)} />
          )}
        </div>
      ))}
      <div className="filtros-desvio-botao">
        <button type="button" className="botao botao-simples" disabled={!haFiltro(valores)} onClick={() => aoMudar(SEM_FILTROS)}>
          Limpar filtros
        </button>
      </div>
    </form>
  );
}
