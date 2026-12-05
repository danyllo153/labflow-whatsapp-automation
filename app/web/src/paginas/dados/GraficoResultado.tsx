import { useEffect, useMemo, useRef, useState } from "react";
import {
  BarController,
  BarElement,
  Chart as ChartJS,
  Legend,
  LinearScale,
  LineController,
  LineElement,
  LogarithmicScale,
  PointElement,
  Tooltip,
  type ChartData,
  type ChartOptions,
} from "chart.js";
import annotationPlugin from "chartjs-plugin-annotation";
import { Chart } from "react-chartjs-2";

import { lerJson } from "../../api";
import { corDaFabrica, FABRICAS } from "./definicoes";
import { formatar } from "./formatos";

ChartJS.register(LineController, BarController, LinearScale, LogarithmicScale, PointElement, LineElement, BarElement, Tooltip, Legend, annotationPlugin);

/**
 * Tendência do resultado (pedido de 26/10, no lugar do Dashboard de contagem): cada leitura com o valor já multiplicado
 * pela diluição, em escala logarítmica, uma série por análise com cor própria. Segue o filtro e a busca da página
 * (sem filtro de análise, todas juntas; tocar no nome da análise esconde ou mostra a série).
 * - Alerta (só no FCOJ: C.T 200, B.L 50): linha tracejada laranja; ponto acima fica laranja.
 * - Faixa normal: média dos últimos 30 dias de cada série ± 2 desvios, na escala log; ponto fora fica amarelo.
 * - "<10", "<1": ponto vazado no próprio valor, fora da média.
 * Só as páginas de resultado carregam o Chart.js (o módulo é carregado sob demanda); os gráficos simples seguem em SVG.
 */

export interface PontoResultado {
  data: string; // AAAA-MM-DD
  analise: string;
  valor: number;
  menor: boolean;
  acima: boolean;
  load: string | null;
  lote: string | null;
  navio: string | null;
  lido: string | null;
  diluicao: string | null;
  ref?: string | null; // tanque, ponto da água, composta: quando o ponto não é de um load
  fabrica?: string | null; // recebimento, embarque e NFC: para comparar as fábricas (27/10)
}

interface Dados {
  alertas: Record<string, number>;
  rotulo_limite?: "Alerta" | "Limite"; // Alerta (laranja): FCOJ; Limite (vermelho): tanques e Howard, das tabelas com vigência
  escala?: "log" | "linear";
  unidade?: string;
  pontos: PontoResultado[];
  cortado: boolean;
}

export type Estado = "acima" | "fora" | "menor" | "normal";

const DIA_MS = 86_400_000;
// cores bem diferentes entre si (e do laranja do alerta e do amarelo de fora da faixa), legíveis no claro e no escuro
const CORES_ANALISE: Record<string, string> = {
  "C.T": "#2563eb",
  "C.T 48h": "#2563eb",
  "B.L": "#db2777",
  "B.L 72h": "#db2777",
  "B.L 120h": "#16a34a",
};
// as outras séries (pré-leitura, Psicrotróficos, Howard) pegam a próxima cor livre desta lista
const OUTRAS_CORES = ["#7c3aed", "#0891b2", "#65a30d", "#c2410c", "#0f766e", "#be185d", "#4b5563"];
const LARANJA = "#e8590c";
const VERMELHO = "#d92d20";
const AMARELO = "#f5b301";
const AMARELO_BORDA = "#6b4e00";

export function diaDe(data: string): number {
  return Date.UTC(+data.slice(0, 4), +data.slice(5, 7) - 1, +data.slice(8, 10)) / DIA_MS;
}

/** DD/MM, ou DD/MM/AA quando o período passa de um ano (senão 24/09 de 2018 e de 2026 ficam iguais no eixo). */
export function textoDoDia(dia: number, comAno = false): string {
  const t = formatar(new Date(dia * DIA_MS).toISOString().slice(0, 10), "data");
  return comAno ? `${t.slice(0, 6)}${t.slice(8, 10)}` : t.slice(0, 5);
}

/** Faixa normal: média dos últimos 30 dias (até a última leitura da série) ± 2 desvios, em log; sem "<". */
export function faixaNormal(pontos: PontoResultado[]): { de: number; ate: number } | null {
  const medidos = pontos.filter((p) => !p.menor && p.valor > 0);
  if (medidos.length === 0) return null;
  const fim = Math.max(...medidos.map((p) => diaDe(p.data)));
  const logs = medidos.filter((p) => diaDe(p.data) > fim - 30).map((p) => Math.log10(p.valor));
  if (logs.length < 3) return null;
  const media = logs.reduce((a, b) => a + b, 0) / logs.length;
  const desvio = Math.sqrt(logs.reduce((a, b) => a + (b - media) ** 2, 0) / (logs.length - 1));
  return { de: 10 ** (media - 2 * desvio), ate: 10 ** (media + 2 * desvio) };
}

export function estadoDo(p: PontoResultado, faixa: { de: number; ate: number } | null): Estado {
  if (p.acima) return "acima";
  if (p.menor) return "menor";
  if (faixa && (p.valor < faixa.de || p.valor > faixa.ate)) return "fora";
  return "normal";
}

function token(nome: string, reserva: string): string {
  if (typeof window === "undefined") return reserva;
  return getComputedStyle(document.documentElement).getPropertyValue(nome).trim() || reserva;
}

/** Uma cor diferente para cada série: C.T, B.L 72h e B.L 120h fixas; as outras na ordem, sem repetir. */
export function coresDasSeries(nomes: string[]): string[] {
  let proxima = 0;
  return nomes.map((nome) => CORES_ANALISE[nome] ?? OUTRAS_CORES[proxima++ % OUTRAS_CORES.length]);
}

function transparente(cor: string, alfa: number): string {
  const h = cor.replace("#", "");
  if (h.length !== 6) return cor;
  return `rgba(${parseInt(h.slice(0, 2), 16)}, ${parseInt(h.slice(2, 4), 16)}, ${parseInt(h.slice(4, 6), 16)}, ${alfa})`;
}

function rotuloLog(v: number): string {
  if (v >= 1_000_000) return `${v / 1_000_000} ${v === 1_000_000 ? "milhão" : "milhões"}`;
  if (v >= 1000) return `${v / 1000} mil`;
  return String(v);
}

const POTENCIAS = new Set([1, 10, 100, 1000, 10_000, 100_000, 1_000_000, 10_000_000, 100_000_000]);

export default function GraficoResultado({
  api,
  consulta,
  rotuloData,
  aoDesenhar,
  formaInicial = "line",
}: {
  api: string; // ex.: /paginas/recebimento-nfc
  consulta: string; // o filtro e a busca da página
  rotuloData: string; // ex.: "recebido em"
  aoDesenhar?: (canvas: HTMLCanvasElement | null) => void; // para a impressão levar o gráfico como imagem
  formaInicial?: "line" | "bar"; // V1 (05/12): NFC e Howard abrem em colunas; linhas só se a pessoa escolher
}) {
  const [dados, setDados] = useState<Dados | null>(null);
  const [erro, setErro] = useState("");
  const [forma, setForma] = useState<"line" | "bar">(formaInicial);
  // comparar fábricas (27/10): uma série por fábrica, na cor dela, para a análise escolhida
  const [porFabrica, setPorFabrica] = useState(false);
  const [analiseEscolhida, setAnaliseEscolhida] = useState("");
  const grafico = useRef<ChartJS<"line" | "bar"> | null>(null);

  useEffect(() => {
    let vivo = true;
    setDados(null);
    lerJson<Dados>(`${api}/resultados${consulta ? `?${consulta}` : ""}`).then(
      (d) => {
        if (vivo) {
          setDados(d);
          setErro("");
        }
      },
      (e) => vivo && setErro(e instanceof Error ? e.message : "Não foi possível montar o gráfico."),
    );
    return () => {
      vivo = false;
    };
  }, [api, consulta]);

  const analises = useMemo(
    () => (dados ? [...new Set(dados.pontos.map((p) => p.analise))].sort((a, b) => a.localeCompare(b, "pt-BR")) : []),
    [dados],
  );
  const temFabrica = !!dados?.pontos.some((p) => p.fabrica);
  const comparando = porFabrica && temFabrica;
  const analiseDaComparacao = analises.includes(analiseEscolhida) ? analiseEscolhida : analises.find((n) => n.startsWith("C.T")) ?? analises[0] ?? "";

  const series = useMemo(() => {
    if (!dados) return [];
    if (comparando) {
      const daAnalise = dados.pontos.filter((p) => p.analise === analiseDaComparacao);
      const presentes = new Set(daAnalise.map((p) => p.fabrica ?? "Sem fábrica"));
      // as seis fábricas travadas primeiro; o que veio de uma importação (nome por extenso, outra sigla) entra depois, em cinza,
      // com o próprio nome (antes essas leituras sumiam do "Por fábrica" e sobrava só o que foi lançado no app)
      const conhecidas = [...FABRICAS, "Sem fábrica"];
      const outras = [...presentes].filter((f) => !conhecidas.includes(f)).sort((a, b) => a.localeCompare(b, "pt-BR"));
      const nomes = [...conhecidas.filter((f) => presentes.has(f)), ...outras];
      return nomes.map((nome) => {
        const pontos = daAnalise.filter((p) => (p.fabrica ?? "Sem fábrica") === nome);
        const faixa = faixaNormal(pontos);
        return { nome, cor: corDaFabrica(nome), pontos, faixa, estados: pontos.map((p) => estadoDo(p, faixa)), alerta: dados.alertas[analiseDaComparacao] };
      });
    }
    const cores = coresDasSeries(analises);
    return analises.map((nome, i) => {
      const pontos = dados.pontos.filter((p) => p.analise === nome);
      const faixa = faixaNormal(pontos);
      return { nome, cor: cores[i], pontos, faixa, estados: pontos.map((p) => estadoDo(p, faixa)), alerta: dados.alertas[nome] };
    });
  }, [dados, analises, comparando, analiseDaComparacao]);

  useEffect(() => {
    aoDesenhar?.(grafico.current?.canvas ?? null);
  });

  if (erro) return <p className="mensagem-erro">{erro}</p>;
  if (!dados) return <p className="carregando">Montando o gráfico...</p>;

  const texto = token("--texto", "#1d2733");
  const secundario = token("--texto-secundario", "#4a5565");
  const borda = token("--borda", "#e6eaf0");
  const cartao = token("--cartao", "#ffffff");
  const ehLimite = dados.rotulo_limite === "Limite";
  const corDaLinha = ehLimite ? VERMELHO : LARANJA;
  const nomeDaLinha = ehLimite ? "limite" : "alerta";
  const fora = series.reduce((n, s) => n + s.estados.filter((e) => e === "fora").length, 0);
  const acima = series.reduce((n, s) => n + s.estados.filter((e) => e === "acima").length, 0);

  const data: ChartData<"line" | "bar", { x: number; y: number }[]> = {
    datasets: series.map((s) => {
      const cor = (i: number) => {
        const e = s.estados[i];
        return e === "acima" ? corDaLinha : e === "fora" ? AMARELO : e === "menor" ? cartao : s.cor;
      };
      return {
        label: s.nome,
        data: s.pontos.map((p) => ({ x: diaDe(p.data), y: dados.escala === "linear" ? p.valor : Math.max(p.valor, 1) })),
        borderColor: forma === "line" ? s.cor : cartao,
        backgroundColor: (c: { dataIndex: number }) => cor(c.dataIndex),
        pointBackgroundColor: (c: { dataIndex: number }) => cor(c.dataIndex),
        pointBorderColor: (c: { dataIndex: number }) => {
          const e = s.estados[c.dataIndex];
          return e === "fora" ? AMARELO_BORDA : e === "acima" ? cartao : s.cor;
        },
        pointBorderWidth: 2,
        pointRadius: (c: { dataIndex: number }) => (s.estados[c.dataIndex] === "normal" ? 4 : 6),
        pointHoverRadius: 8,
        borderWidth: forma === "line" ? 2.5 : 1,
        tension: 0,
        barThickness: 6,
        minBarLength: 6, // "<1" e valores no pé do eixo viram coluna curta, mas visível
        clip: 8, // o ponto no começo do eixo (ex.: <10) aparece inteiro
      };
    }),
  };

  const anotacoes: Record<string, object> = {};
  series.forEach((s, i) => {
    const visivel = (c: { chart: ChartJS }) => c.chart.isDatasetVisible(i);
    if (!s.faixa) return;
      anotacoes[`faixa${i}`] = {
        // com uma análise só, a faixa é pintada; com várias, só as bordas pontilhadas na cor de cada uma (não embaralha)
        type: "box", yMin: s.faixa.de, yMax: s.faixa.ate, borderWidth: 0,
        backgroundColor: (c: { chart: ChartJS }) => (series.filter((_, j) => c.chart.isDatasetVisible(j)).length === 1 ? transparente(s.cor, 0.12) : "transparent"),
        drawTime: "beforeDatasetsDraw", display: visivel,
      };
      anotacoes[`faixaDe${i}`] = {
        type: "line", yMin: s.faixa.de, yMax: s.faixa.de, borderColor: transparente(s.cor, 0.6), borderWidth: 1, borderDash: [2, 3],
        drawTime: "beforeDatasetsDraw", display: visivel,
      };
      anotacoes[`faixaAte${i}`] = {
        type: "line", yMin: s.faixa.ate, yMax: s.faixa.ate, borderColor: transparente(s.cor, 0.6), borderWidth: 1, borderDash: [2, 3],
        drawTime: "beforeDatasetsDraw", display: visivel,
      };
  });
  // uma linha por valor de alerta (B.L 72h e B.L 120h dividem o 50), visível enquanto alguma das suas análises estiver
  const porAlerta = new Map<number, number[]>();
  series.forEach((s, i) => s.alerta && porAlerta.set(s.alerta, [...(porAlerta.get(s.alerta) ?? []), i]));
  porAlerta.forEach((indices, valor) => {
    const nomes = comparando ? analiseDaComparacao : indices.map((i) => series[i].nome).join(", ");
    anotacoes[`alerta${valor}`] = {
      type: "line", yMin: valor, yMax: valor, borderColor: corDaLinha, borderWidth: 2, borderDash: [6, 4],
      display: (c: { chart: ChartJS }) => indices.some((i) => c.chart.isDatasetVisible(i)),
      label: { display: true, content: `${dados.rotulo_limite ?? "Alerta"} ${nomes} · ${valor.toLocaleString("pt-BR")}`, position: "start", backgroundColor: cartao, color: corDaLinha, font: { size: 11, weight: "bold" }, padding: 3 },
    };
  });

  // o eixo começa na potência de 10 logo abaixo do menor valor (o "<1" fica no 1)
  const dias = dados.pontos.map((p) => diaDe(p.data));
  const comAno = dias.length > 0 && Math.max(...dias) - Math.min(...dias) > 365;
  const menor = Math.max(1, Math.min(...dados.pontos.map((p) => p.valor)));
  // em colunas, o valor 1 (ou "<1") no pé do eixo teria altura zero e a coluna sumiria: o eixo começa uma potência abaixo
  const inicioDoEixo = 10 ** (Math.floor(Math.log10(menor)) - (forma === "bar" && menor <= 1 ? 1 : 0));
  // o eixo do tempo cobre só o período dos pontos (com uma folga), nunca um intervalo maior que o dos dados
  const folga = dias.length > 0 ? Math.max(1, Math.round((Math.max(...dias) - Math.min(...dias)) * 0.03)) : 1;
  const xMin = dias.length > 0 ? Math.min(...dias) - folga : undefined;
  const xMax = dias.length > 0 ? Math.max(...dias) + folga : undefined;

  const opcoes: ChartOptions<"line" | "bar"> = {
    maintainAspectRatio: false,
    animation: false,
    interaction: { mode: "nearest", intersect: true },
    scales: {
      x: { type: "linear", min: xMin, max: xMax, grid: { display: false }, ticks: { color: secundario, stepSize: 1, maxRotation: 0, autoSkipPadding: 16, callback: (v) => textoDoDia(Number(v), comAno) } },
      y:
        dados.escala === "linear"
          ? { type: "linear", beginAtZero: true, grid: { color: borda }, title: { display: true, text: dados.unidade ?? "", color: secundario }, ticks: { color: secundario } }
          : {
              type: "logarithmic", min: inicioDoEixo, grid: { color: borda },
              title: { display: true, text: dados.unidade ?? "UFC/mL (com diluição)", color: secundario },
              ticks: { color: secundario, callback: (v) => (POTENCIAS.has(Number(v)) ? rotuloLog(Number(v)) : "") },
            },
    },
    plugins: {
      legend: {
        position: "top",
        align: "start",
        labels: {
          color: texto,
          usePointStyle: true,
          boxWidth: 8,
          // a legenda leva a cor da análise (o primeiro ponto pode ser laranja, amarelo ou vazado)
          generateLabels: (chart) =>
            series.map((s, i) => ({
              text: s.nome, fillStyle: s.cor, strokeStyle: s.cor, fontColor: texto, pointStyle: "circle" as const,
              hidden: !chart.isDatasetVisible(i), datasetIndex: i,
            })),
        },
      },
      annotation: { annotations: anotacoes },
      tooltip: {
        callbacks: {
          title: (itens) => {
            const p = series[itens[0].datasetIndex].pontos[itens[0].dataIndex];
            return `${p.analise}${p.fabrica ? ` · ${p.fabrica}` : ""} · ${formatar(p.data, "data")} (${rotuloData})`;
          },
          label: (item) => {
            const s = series[item.datasetIndex];
            const p = s.pontos[item.dataIndex];
            const estado = { acima: `Acima do ${nomeDaLinha}`, fora: "Fora da faixa normal", menor: "Abaixo do detectável", normal: "Normal" }[s.estados[item.dataIndex]];
            const valor = `${p.menor ? "<" : ""}${p.valor.toLocaleString("pt-BR")}`;
            return [
              `Com diluição: ${valor} · ${estado}`,
              [p.ref, p.navio && `Navio ${p.navio}`, p.load && `Load ${p.load}`, p.lote && (p.load ? `lote ${p.lote}` : p.lote)].filter(Boolean).join(" · "),
              `Lido ${p.lido ?? "-"}${p.diluicao ? ` · diluição ${p.diluicao}` : ""}`,
            ];
          },
        },
      },
    },
  };

  return (
    <section className="cartao grafico-resultado" aria-label="Tendência do resultado">
      <div className="dashboard-topo">
        <div>
          <h2>Tendência do resultado</h2>
          <span className="texto-secundario">
            {series.reduce((n, s) => n + s.pontos.length, 0)} leituras com o filtro da tela
            {acima > 0 && ` · ${acima} acima do ${nomeDaLinha}`}
            {fora > 0 && ` · ${fora} fora da faixa normal`}
          </span>
        </div>
        {temFabrica && (
          <div role="group" aria-label="Séries do gráfico" className="seletor-segmentado">
            <button type="button" aria-pressed={!porFabrica} onClick={() => setPorFabrica(false)}>
              Por análise
            </button>
            <button type="button" aria-pressed={porFabrica} onClick={() => setPorFabrica(true)}>
              Por fábrica
            </button>
          </div>
        )}
        {comparando && (
          <label className="campo campo-em-linha">
            Análise
            <select value={analiseDaComparacao} onChange={(e) => setAnaliseEscolhida(e.target.value)}>
              {analises.map((a) => (
                <option key={a} value={a}>
                  {a}
                </option>
              ))}
            </select>
          </label>
        )}
        <div role="group" aria-label="Forma do gráfico" className="seletor-segmentado">
          <button type="button" aria-pressed={forma === "line"} onClick={() => setForma("line")}>
            Linha
          </button>
          <button type="button" aria-pressed={forma === "bar"} onClick={() => setForma("bar")}>
            Colunas
          </button>
        </div>
      </div>
      {dados.pontos.length === 0 ? (
        <p className="texto-secundario">Nenhuma leitura com esse filtro.</p>
      ) : (
        <>
          <div className="grafico-resultado-area">
            <Chart
              ref={grafico}
              type={forma}
              data={data as ChartData<"line" | "bar">}
              options={opcoes}
              aria-label={`Tendência de ${series.map((s) => s.nome).join(", ")}: ${series.reduce((n, s) => n + s.pontos.length, 0)} leituras`}
              role="img"
            />
          </div>
          <ul className="legenda-resultado" aria-label="Como ler o gráfico">
            {series.some((s) => s.alerta) && (
              <li>
                <i className="bola" style={{ background: corDaLinha }} /> Acima do {nomeDaLinha} (linha tracejada)
              </li>
            )}
            <li>
              <i className="bola" style={{ background: AMARELO, borderColor: AMARELO_BORDA }} /> Fora da faixa normal
            </li>
            <li>
              <i className="bola vazada" /> Menor que (&lt;10, &lt;1), no próprio valor
            </li>
            <li>
              <i className="faixa" /> Faixa normal: média dos últimos 30 dias ± 2 desvios (pintada com uma análise; com várias, só as bordas)
            </li>
          </ul>
          {dados.cortado && <p className="texto-secundario">Mostrando as últimas leituras: filtre um período menor para ver tudo.</p>}
        </>
      )}
    </section>
  );
}
