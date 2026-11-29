import { useEffect, useMemo, useRef, useState } from "react";
import { BarController, BarElement, CategoryScale, Chart as ChartJS, Legend, LinearScale, Tooltip, type ChartOptions } from "chart.js";
import { Bar } from "react-chartjs-2";

import { lerJson } from "../../api";
import { corDaFabrica, FABRICAS, varDaFabrica } from "./definicoes";
import { formatar } from "./formatos";

ChartJS.register(BarController, CategoryScale, LinearScale, BarElement, Tooltip, Legend);

/**
 * TAB e Coliformes positivos no ano (pedido de 26/10): colunas por mês, empilhadas por fábrica (cada uma com a sua cor).
 * Tocar na coluna lista os positivos do mês (load ou navio, data e fábrica). Filtro por ano e por fábrica.
 */

export interface TabPositivo {
  data: string;
  fabrica: string | null;
  origem: string;
  referencia: string;
}

const MESES = ["Jan", "Fev", "Mar", "Abr", "Mai", "Jun", "Jul", "Ago", "Set", "Out", "Nov", "Dez"];
const MESES_EXTENSO = ["Janeiro", "Fevereiro", "Março", "Abril", "Maio", "Junho", "Julho", "Agosto", "Setembro", "Outubro", "Novembro", "Dezembro"];
const SEM_FABRICA = "Sem fábrica";

/** Os positivos do mês, um por load ou navio (o mesmo load com várias compostas positivas aparece uma vez, com o total). */
export function agruparPorReferencia(positivos: TabPositivo[]): (TabPositivo & { vezes: number; ultima: string })[] {
  const grupos = new Map<string, TabPositivo & { vezes: number; ultima: string }>();
  for (const p of positivos) {
    const chave = `${p.referencia}|${p.fabrica ?? ""}|${p.origem}`;
    const g = grupos.get(chave);
    if (g) {
      g.vezes += 1;
      if (p.data < g.data) g.data = p.data;
      if (p.data > g.ultima) g.ultima = p.data;
    } else grupos.set(chave, { ...p, vezes: 1, ultima: p.data });
  }
  return [...grupos.values()].sort((a, b) => b.vezes - a.vezes || a.data.localeCompare(b.data));
}

/** Quantos positivos por mês (0 a 11) e fábrica. */
export function contarPorMes(positivos: TabPositivo[]): Map<string, number[]> {
  const contagem = new Map<string, number[]>();
  for (const p of positivos) {
    const f = p.fabrica ?? SEM_FABRICA;
    const meses = contagem.get(f) ?? Array(12).fill(0);
    meses[+p.data.slice(5, 7) - 1] += 1;
    contagem.set(f, meses);
  }
  return contagem;
}

/** O último mês (0 a 11) com positivo; sem nenhum, o mês de hoje. */
export function mesPadrao(positivos: TabPositivo[], hoje: Date = new Date()): number {
  let ultimo = -1;
  for (const p of positivos) ultimo = Math.max(ultimo, +p.data.slice(5, 7) - 1);
  return ultimo >= 0 ? ultimo : hoje.getMonth();
}

/** O topo do eixo: o pico mais uma folga (pico 8 vira 10), para a coluna não encostar na legenda. */
export function topoDoEixo(pico: number): number {
  return Math.max(4, pico + Math.max(1, Math.ceil(pico * 0.2)));
}

/** Fábricas na ordem: as seis fixas, depois as outras (pelo nome) e, por último, "Sem fábrica". */
export function fabricasDaContagem(contagem: Map<string, number[]>): string[] {
  const outras = [...contagem.keys()].filter((f) => f !== SEM_FABRICA && !FABRICAS.includes(f)).sort();
  return [...FABRICAS.filter((f) => contagem.has(f)), ...outras, ...(contagem.has(SEM_FABRICA) ? [SEM_FABRICA] : [])];
}

const MOSTRAR_NO_INICIO = 30; // a lista do mês cresce até caber; passando disso, "e mais N" abre o resto

export default function TabPositivos({
  teste = "TAB",
  aoDesenhar,
}: {
  teste?: "TAB" | "Coliformes";
  aoDesenhar?: (canvas: HTMLCanvasElement | null) => void;
}) {
  const esteAno = new Date().getFullYear();
  const [ano, setAno] = useState(esteAno);
  const [fabrica, setFabrica] = useState("");
  const [positivos, setPositivos] = useState<TabPositivo[] | null>(null);
  const [erro, setErro] = useState("");
  const [mes, setMes] = useState(new Date().getMonth());
  const [verTodos, setVerTodos] = useState(false);
  const [vistas, setVistas] = useState<string[]>([]); // fábricas que já apareceram nos dados (entram no filtro, mesmo as de fora das seis)
  const grafico = useRef<ChartJS<"bar"> | null>(null);

  useEffect(() => {
    let vivo = true;
    setPositivos(null);
    lerJson<TabPositivo[]>(`/paginas/testes/positivos?teste=${teste}&ano=${ano}${fabrica ? `&fabrica=${fabrica}` : ""}`).then(
      (d) => {
        if (vivo) {
          setPositivos(d);
          setMes(mesPadrao(d)); // abre no último mês com positivo (sem nenhum, o mês de hoje)
          setVerTodos(false);
          setVistas((antes) => [...new Set([...antes, ...d.map((p) => p.fabrica).filter((f): f is string => !!f && !FABRICAS.includes(f))])].sort());
          setErro("");
        }
      },
      (e) => vivo && setErro(e instanceof Error ? e.message : "Não foi possível montar o gráfico."),
    );
    return () => {
      vivo = false;
    };
  }, [ano, fabrica, teste]);

  useEffect(() => {
    aoDesenhar?.(grafico.current?.canvas ?? null);
  });

  const contagem = useMemo(() => contarPorMes(positivos ?? []), [positivos]);
  const fabricas = fabricasDaContagem(contagem);
  const pico = Math.max(0, ...Array.from({ length: 12 }, (_, m) => fabricas.reduce((soma, f) => soma + (contagem.get(f)?.[m] ?? 0), 0)));
  const doMes = (positivos ?? []).filter((p) => +p.data.slice(5, 7) - 1 === mes);
  const agrupados = useMemo(() => agruparPorReferencia(doMes), [doMes]);
  const css = typeof window === "undefined" ? null : getComputedStyle(document.documentElement);
  const secundario = css?.getPropertyValue("--texto-secundario").trim() || "#4a5565";
  const texto = css?.getPropertyValue("--texto").trim() || "#1d2733";
  const borda = css?.getPropertyValue("--borda").trim() || "#e6eaf0";
  const cartao = css?.getPropertyValue("--cartao").trim() || "#ffffff";

  const opcoes: ChartOptions<"bar"> = {
    maintainAspectRatio: false,
    animation: false,
    scales: {
      x: {
        stacked: true,
        grid: { display: false },
        // o mês escolhido fica em negrito e na cor do texto
        ticks: { color: (c) => (c.index === mes ? texto : secundario), font: (c) => ({ weight: c.index === mes ? "bold" : "normal" }) },
      },
      y: { stacked: true, beginAtZero: true, max: topoDoEixo(pico), grid: { color: borda }, ticks: { color: secundario, stepSize: 1, precision: 0 } },
    },
    plugins: {
      legend: { position: "top", align: "start", labels: { color: texto, usePointStyle: true, pointStyle: "rectRounded", boxWidth: 10 } },
      tooltip: { mode: "index", intersect: false, filter: (i) => Number(i.raw) > 0 },
    },
    onClick: (evento, _elementos, chart) => {
      const x = chart.scales.x.getValueForPixel(evento.x ?? 0);
      if (x !== undefined && x >= 0 && x < 12) setMes(Math.round(x));
    },
  };

  return (
    <section className="cartao grafico-resultado" aria-label={`${teste} positivos no ano`}>
      <div className="dashboard-topo">
        <div>
          <h2>{teste} positivos no ano</h2>
          <span className="texto-secundario">
            {positivos ? `${positivos.length} ${positivos.length === 1 ? "positivo" : "positivos"} em ${ano}` : "..."} · clique numa coluna
          </span>
        </div>
      </div>
      <div className="dashboard-escolhas">
        <label className="campo campo-inline">
          Ano
          <select value={ano} onChange={(e) => setAno(Number(e.target.value))}>
            {[0, 1, 2, 3].map((n) => (
              <option key={n} value={esteAno - n}>
                {esteAno - n}
              </option>
            ))}
          </select>
        </label>
        <label className="campo campo-inline">
          Fábrica
          <select value={fabrica} onChange={(e) => setFabrica(e.target.value)}>
            <option value="">Todas</option>
            {[...FABRICAS, ...vistas].map((f) => (
              <option key={f} value={f}>
                {f}
              </option>
            ))}
          </select>
        </label>
      </div>
      {erro ? (
        <p className="mensagem-erro">{erro}</p>
      ) : !positivos ? (
        <p className="carregando">Montando o gráfico...</p>
      ) : positivos.length === 0 ? (
        <p className="texto-secundario aviso-sem-positivos" role="status">
          Nenhum positivo em {ano}
          {fabrica ? ` na fábrica ${fabrica}` : ""}.
        </p>
      ) : (
        <div className="tab-positivos">
          <div className="grafico-resultado-area">
            <Bar
              ref={grafico}
              data={{
                labels: MESES,
                datasets: fabricas.map((f) => ({
                  label: f,
                  data: contagem.get(f) ?? [],
                  backgroundColor: corDaFabrica(f),
                  // a coluna escolhida ganha contorno na cor do texto; as outras, só a linha de separação das fábricas
                  borderColor: (c: { dataIndex: number }) => (c.dataIndex === mes ? texto : cartao),
                  borderWidth: (c: { dataIndex: number }) => (c.dataIndex === mes ? 2 : { top: 2 }),
                  borderSkipped: false,
                })),
              }}
              options={opcoes}
              aria-label={`${teste} positivos por mês em ${ano}: ${positivos.length}`}
              role="img"
            />
          </div>
          <div className="tab-positivos-lista" aria-live="polite">
            <div className="tab-positivos-meses">
              <label className="campo campo-inline">
                Mês
                <select value={mes} onChange={(e) => setMes(Number(e.target.value))}>
                  {MESES_EXTENSO.map((m, i) => (
                    <option key={m} value={i}>
                      {m}
                    </option>
                  ))}
                </select>
              </label>
            </div>
            <h3>
              {MESES_EXTENSO[mes]} · {doMes.length} {doMes.length === 1 ? "positivo" : "positivos"}
            </h3>
            {doMes.length === 0 ? (
              <p className="texto-secundario">Nenhum {teste} positivo neste mês.</p>
            ) : (
              <>
                <ul>
                  {agrupados.slice(0, verTodos ? undefined : MOSTRAR_NO_INICIO).map((p) => (
                    <li key={`${p.referencia}|${p.fabrica}|${p.origem}`}>
                      <i className="quadrado" style={{ background: varDaFabrica(p.fabrica) }} />
                      <span className="tab-positivo-texto">
                        <strong>{p.referencia}</strong>
                        <small>
                          {formatar(p.data, "data")}
                          {p.ultima !== p.data && ` a ${formatar(p.ultima, "data")}`} · {p.fabrica ?? SEM_FABRICA} · {p.origem}
                        </small>
                      </span>
                      {p.vezes > 1 && (
                        <span className="etiqueta etiqueta-nao-ok" title={`${p.vezes} compostas positivas do mesmo load`} aria-label={`${p.vezes} compostas positivas do mesmo load`}>
                          {p.vezes}×
                        </span>
                      )}
                    </li>
                  ))}
                </ul>
                {agrupados.length > MOSTRAR_NO_INICIO && !verTodos && (
                  <button type="button" className="link-botao" onClick={() => setVerTodos(true)}>
                    e mais {agrupados.length - MOSTRAR_NO_INICIO}: mostrar todos
                  </button>
                )}
                {agrupados.some((p) => p.vezes > 1) && (
                  <p className="texto-secundario legenda-vezes">
                    <span className="etiqueta etiqueta-nao-ok">2×</span> compostas positivas do mesmo load
                  </p>
                )}
              </>
            )}
          </div>
        </div>
      )}
    </section>
  );
}
