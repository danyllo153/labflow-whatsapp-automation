import { useEffect, useState } from "react";

import { lerJson } from "../../api";
import { corSegura, formatarData } from "./tipos";

/**
 * Planta do navio (N15), gerada da revisão atual: proa em cima; cada fileira (número do tanque) tem os tanques centrais em linhas
 * inteiras (F, C, A) e depois o par P | S. Preenchimento = lote de coleta (data e hora, com legenda; sem coleta = neutro);
 * contorno = cor do destino; tanque que saiu da revisão aparece riscado; "Empty" em cinza. Clicar abre o painel do tanque.
 * Cores só são aplicadas se vierem como #RRGGBB (nunca CSS livre). Textos só pelo React.
 */
interface Caixa {
  codigo: string;
  nomes: string[];
  vazio: boolean;
  fora_da_revisao_atual: boolean;
  produto: string | null;
  ton: number | null;
  item: string | null;
  loads: string[];
  tt: string | null;
  tts_coletados: { tt: string; tipo: string; data: string | null }[];
  destino: string | null;
  destino_cor: string | null;
  lote_cor: string | null;
  lote_rotulo: string | null;
  analises: { analise: string; situacao: string }[];
}

interface Dados {
  modo: "grade" | "pdf";
  linhas: { fileira: number; esq: number | null; centro: number | null; dir: number | null }[];
  pdf: { indice: number; x: number; y: number; w: number; h: number }[];
  tanques: Caixa[];
  lotes: { rotulo: string; cor: string }[];
  avisos: string[];
}

/** Medidas (px) das caixas da planta vinda do PDF e o espaço mínimo entre elas. */
export const CAIXA_L = 130;
export const CAIXA_A = 64;
export const FOLGA = 10;
export const MARGEM = 12;
const LARGURA_BASE = 520;

export interface PosicaoPdf {
  indice: number;
  x: number;
  y: number;
}
export interface Posicionada {
  indice: number;
  left: number;
  top: number;
}

/**
 * Posições em pixels a partir das coordenadas (0 a 1) do PDF: espalha pela largura base, empurra para baixo toda caixa que encostaria
 * em outra (espaçamento mínimo FOLGA) e devolve o tamanho do casco, que cresce para conter todas as caixas.
 */
export function posicionarPdf(pdf: PosicaoPdf[]): { itens: Posicionada[]; largura: number; altura: number } {
  const ordem = [...pdf].sort((a, b) => a.y - b.y || a.x - b.x);
  const itens: Posicionada[] = [];
  const clamp = (v: number) => Math.min(1, Math.max(0, Number.isFinite(v) ? v : 0));
  for (const p of ordem) {
    const cand: Posicionada = {
      indice: p.indice,
      left: MARGEM + clamp(p.x) * (LARGURA_BASE - CAIXA_L),
      top: MARGEM + clamp(p.y) * 400,
    };
    // só empurra para baixo (nunca para cima): cada volta sobe o topo, então termina; o teto é só segurança
    for (let volta = 0; volta < 5000; volta++) {
      const o = itens.find((x) => Math.abs(x.left - cand.left) < CAIXA_L + FOLGA - 0.01 && Math.abs(x.top - cand.top) < CAIXA_A + FOLGA - 0.01);
      if (!o) break;
      cand.top = Math.max(cand.top, o.top + CAIXA_A + FOLGA);
    }
    itens.push(cand);
  }
  const largura = Math.max(LARGURA_BASE, ...itens.map((i) => i.left + CAIXA_L)) + MARGEM;
  const altura = Math.max(0, ...itens.map((i) => i.top + CAIXA_A)) + MARGEM;
  return { itens, largura, altura };
}

export default function Planta({ viagemId }: { viagemId: number }) {
  const [dados, setDados] = useState<Dados | null>(null);
  const [aberto, setAberto] = useState<number | null>(null);
  const [erro, setErro] = useState("");

  useEffect(() => {
    lerJson<Dados>(`/navios/viagens/${viagemId}/planta`)
      .then(setDados)
      .catch((e: unknown) => setErro(e instanceof Error ? e.message : "Não foi possível carregar a planta."));
  }, [viagemId]);

  if (erro)
    return (
      <p className="mensagem-erro" role="alert">
        {erro}
      </p>
    );
  if (!dados) return <p className="texto-secundario">Carregando...</p>;
  if (dados.tanques.length === 0) return <p className="texto-secundario">{dados.avisos[0] ?? "Sem tanques para desenhar."}</p>;

  function caixa(i: number | null) {
    if (i === null || !dados) return <div className="planta-vazio" aria-hidden="true" />;
    const t = dados.tanques[i];
    const lote = corSegura(t.lote_cor);
    const destino = corSegura(t.destino_cor);
    const classe = ["planta-caixa", t.vazio ? "planta-empty" : "", t.fora_da_revisao_atual ? "planta-fora" : "", aberto === i ? "planta-aberta" : ""].join(" ").trim();
    return (
      <button
        type="button"
        className={classe}
        aria-pressed={aberto === i}
        aria-label={`Tanque ${t.nomes.join(" / ")}${t.fora_da_revisao_atual ? " (fora da revisão atual)" : ""}`}
        data-lote={lote ?? ""}
        data-destino={destino ?? ""}
        style={{ background: t.vazio ? undefined : lote, borderColor: destino }}
        onClick={() => setAberto(i)}
      >
        <span className="planta-texto">
          <strong>{t.nomes.join(" / ")}</strong>
          <span>{t.vazio ? "Empty" : [t.produto, t.tt ? `TT ${t.tt}` : null].filter(Boolean).join(" · ")}</span>
        </span>
      </button>
    );
  }

  const sel = aberto !== null ? dados.tanques[aberto] : null;

  return (
    <div className="planta-area">
      <div>
        {dados.avisos.map((a) => (
          <p key={a} className="texto-secundario">
            {a}
          </p>
        ))}
        <div className="planta-rolagem">
        <div className={`planta-casco${dados.modo === "pdf" ? " planta-casco-livre" : ""}`} aria-label="Planta do navio, proa em cima">
          <p className="texto-secundario planta-proa">Proa</p>
          {dados.modo === "grade" ? (
            dados.linhas.map((l, n) => (
              <div key={n} className="planta-linha">
                {l.centro !== null ? (
                  <div className="planta-central">{caixa(l.centro)}</div>
                ) : (
                  <>
                    {caixa(l.esq)}
                    {caixa(l.dir)}
                  </>
                )}
              </div>
            ))
          ) : (
            (() => {
              const lay = posicionarPdf(dados.pdf);
              return (
                <div className="planta-livre" style={{ width: lay.largura, height: lay.altura }}>
                  {lay.itens.map((p) => (
                    <div key={p.indice} className="planta-posicionada" style={{ left: p.left, top: p.top, width: CAIXA_L, height: CAIXA_A }}>
                      {caixa(p.indice)}
                    </div>
                  ))}
                </div>
              );
            })()
          )}
        </div>
        </div>
        <ul className="planta-legenda" aria-label="Legenda">
          {dados.lotes.map((l) => (
            <li key={l.rotulo}>
              <span className="amostra-cor" aria-hidden="true" style={{ background: corSegura(l.cor) }} /> {l.rotulo}
            </li>
          ))}
          <li>
            <span className="amostra-cor amostra-neutra" aria-hidden="true" /> Sem coleta
          </li>
          <li className="texto-secundario">O contorno de cada caixa é a cor do destino.</li>
        </ul>
      </div>
      <aside className="cartao planta-painel" aria-label="Detalhe do tanque">
        {sel === null ? (
          <p className="texto-secundario">Clique em um tanque para ver os detalhes.</p>
        ) : (
          <>
            <h3>Tanque {sel.nomes.join(" / ")}</h3>
            {sel.fora_da_revisao_atual && <p className="etiqueta etiqueta-neutra">Fora da revisão atual</p>}
            <dl className="planta-dados">
              <dt>Produto</dt>
              <dd>{sel.produto ?? "-"}</dd>
              <dt>Toneladas</dt>
              <dd>{sel.ton ?? "-"}</dd>
              <dt>Load</dt>
              <dd>{sel.loads.join(" / ") || "-"}</dd>
              <dt>Item</dt>
              <dd>{sel.item ?? "-"}</dd>
              <dt>TT</dt>
              <dd>
                {sel.tt ?? "-"}
                {sel.tts_coletados.map((c) => (
                  <span key={`${c.tt}-${c.data}`}>
                    {" "}
                    (TT {c.tt} {c.tipo === "previa" ? "prévia" : "definitivo"}, coletado em {formatarData(c.data)})
                  </span>
                ))}
              </dd>
              <dt>Destino</dt>
              <dd>
                {sel.destino ? (
                  <>
                    <span className="amostra-cor" aria-hidden="true" style={{ background: corSegura(sel.destino_cor) }} /> {sel.destino}
                  </>
                ) : (
                  "-"
                )}
              </dd>
              <dt>Coleta</dt>
              <dd>{sel.lote_rotulo ?? "Sem coleta"}</dd>
            </dl>
            <h4>Análises</h4>
            <ul>
              {sel.analises.length === 0 && <li className="texto-secundario">Sem análises.</li>}
              {sel.analises.map((a, i) => (
                <li key={i}>
                  {a.analise}: {a.situacao}
                </li>
              ))}
            </ul>
          </>
        )}
      </aside>
    </div>
  );
}
