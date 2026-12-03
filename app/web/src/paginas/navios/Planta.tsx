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
  origem?: string | null;
  fase?: number | null;
  linha?: string | null;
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
export const CAIXA_L = 220;
export const CAIXA_A = 92;
export const FOLGA = 10;
export const MARGEM = 12;
const LARGURA_BASE = 500;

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

/** Preto ou branco, o que contrastar mais com a cor de fundo (#RRGGBB já validada). */
function textoSobre(cor: string | undefined): string | undefined {
  if (!cor) return undefined;
  const [r, g, b] = [1, 3, 5].map((i) => parseInt(cor.slice(i, i + 2), 16));
  return 0.299 * r + 0.587 * g + 0.114 * b > 150 ? "#111" : "#fff";
}

const PADRAO_TANQUE = /^(\d{1,2})([PSCFA])$/i;
const ORDEM_LETRA: Record<string, number> = { F: 0, C: 1, P: 2, S: 2, A: 3 };

/**
 * Grade simétrica: uma linha por número de tanque (F, C, P|S, A nessa ordem); P à esquerda e S à direita na MESMA linha, C e F/A
 * centralizados. Vale quando TODOS os nomes seguem número + P/S/C/F/A. A posição do PDF só desempata (ordem de cima para baixo);
 * devolve null se algum código estiver fora do padrão (aí vale a posição do PDF).
 */
export function posicionarSimetrica(
  tanques: { indice: number; nome: string; x: number; y: number }[],
): { itens: Posicionada[]; largura: number; altura: number } | null {
  const lidos = tanques.map((t) => ({ ...t, m: PADRAO_TANQUE.exec(t.nome.trim()) }));
  if (lidos.length === 0 || lidos.some((t) => t.m === null)) return null;
  const chave = (t: (typeof lidos)[number]) => ({ n: Number(t.m![1]), l: t.m![2].toUpperCase() });
  const linhas = new Map<string, typeof lidos>();
  for (const t of lidos) {
    const { n, l } = chave(t);
    const k = `${n}|${ORDEM_LETRA[l]}`;
    linhas.set(k, [...(linhas.get(k) ?? []), t]);
  }
  const ordenadas = [...linhas.entries()]
    .map(([k, v]) => ({ n: Number(k.split("|")[0]), o: Number(k.split("|")[1]), v: [...v].sort((a, b) => a.y - b.y || a.x - b.x) }))
    .sort((a, b) => a.n - b.n || a.o - b.o);
  const esquerda = MARGEM;
  const direita = LARGURA_BASE - CAIXA_L;
  const centro = (LARGURA_BASE + MARGEM - CAIXA_L) / 2;
  const itens: Posicionada[] = [];
  let top = MARGEM;
  for (const linha of ordenadas) {
    if (linha.o === 2) {
      // par P | S; se houver mais de um do mesmo lado (nomes repetidos), cada excedente ganha uma linha própria
      const ps = linha.v.filter((t) => chave(t).l === "P");
      const ss = linha.v.filter((t) => chave(t).l === "S");
      for (let i = 0; i < Math.max(ps.length, ss.length); i++, top += CAIXA_A + FOLGA) {
        if (ps[i]) itens.push({ indice: ps[i].indice, left: esquerda, top });
        if (ss[i]) itens.push({ indice: ss[i].indice, left: direita, top });
      }
    } else {
      for (const t of linha.v) {
        itens.push({ indice: t.indice, left: centro, top });
        top += CAIXA_A + FOLGA;
      }
    }
  }
  return { itens, largura: LARGURA_BASE + MARGEM, altura: top - FOLGA + MARGEM };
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
          {t.vazio ? (
            <>
              <strong>{t.nomes.join(" / ")}</strong>
              <span>Empty</span>
            </>
          ) : (
            <>
              <span className="planta-par">
                <strong>{t.nomes.join(" / ")}</strong>
                <strong>{t.ton !== null ? `${t.ton.toLocaleString("pt-BR")} ton` : ""}</strong>
                <strong>{t.linha ?? ""}</strong>
              </span>
              <span className="planta-par">
                <span>{t.loads.length > 0 ? `Load: ${t.loads.join(" / ")}` : ""}</span>
                <span>{t.item ? `item: ${t.item}` : ""}</span>
              </span>
              <span className="planta-par">
                <span>{t.origem ? `Origem: ${t.origem}` : ""}</span>
                <span>{t.tt ? `TT: ${t.tt}` : ""}</span>
              </span>
              <span className="planta-par">
                <span>
                  {t.destino ? (
                    <>
                      Destino: <mark className="planta-destino" style={{ background: destino, color: textoSobre(destino) }}>{t.destino}</mark>
                    </>
                  ) : (
                    ""
                  )}
                </span>
                <span>{t.fase ? `FASE ${t.fase}` : ""}</span>
              </span>
            </>
          )}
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
              const lay =
                posicionarSimetrica(dados.pdf.map((p) => ({ indice: p.indice, nome: dados.tanques[p.indice]?.nomes[0] ?? "", x: p.x, y: p.y }))) ??
                posicionarPdf(dados.pdf);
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
              <dt>Origem</dt>
              <dd>{sel.origem ?? "-"}</dd>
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
