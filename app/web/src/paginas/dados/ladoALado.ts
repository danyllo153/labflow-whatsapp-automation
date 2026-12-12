/**
 * Tabelas "lado a lado" (pedido de 27/11): uma linha por tanque + coleta (Tanques) ou por tanque + coleta (Drops), com
 * cada análise em uma coluna, como no Recebimento FCOJ. Só apresentação: a API continua devolvendo uma linha por análise
 * (o bot e o gráfico leem assim) e o agrupamento é feito aqui, sem mudar regra de leitura nem o banco.
 */
import type { Coluna } from "./definicoes";

/** O que a célula de uma análise mostra: o resultado, ou "Pendente · dd/mm" com a leitura prevista. */
export type Estado = "para_ler" | "em_analise" | "atrasado" | "resultado";
export const ROTULO_DO_ESTADO: Record<Estado, string> = { para_ler: "Para ler", em_analise: "Em análise", atrasado: "Atrasado", resultado: "" };

/** Nos Drops o primeiro estado se chama "Para analisar" (pedido de 02/12); nos Tanques continua "Para ler". */
export const ROTULO_DO_ESTADO_DROP: Record<Estado, string> = { ...ROTULO_DO_ESTADO, para_ler: "Para analisar" };

/** Uma etapa dentro da célula (Pré-leitura, Leitura final, D5...): o estado e o texto que a tela mostra. */
export interface ParteDaCelula {
  prefixo?: string; // "Pré" / "Final" quando a célula tem mais de uma etapa ("P" / "F" na tabela compacta de Tanques terra)
  texto: string;
  estado: Estado;
  nao_ok?: boolean;
  dica?: string; // texto inteiro para quem passa o mouse ou usa leitor de tela, quando o da célula é só a data ("Para ler · 14/12")
}

export interface CelulaDeAnalise {
  texto: string;
  situacao?: string; // etiqueta (Drops: Concluído, Atrasado...)
  nao_ok?: boolean;
  pendente?: boolean;
  estado?: Estado;
  partes?: ParteDaCelula[];
  compacta?: boolean; // P e F um embaixo do outro (Tanques terra)
}

/** Ainda não chegou a hora de ler = "Para ler"; vence hoje = "Em análise"; passou do prazo = "Atrasado". */
export function estadoDaSituacao(situacao: unknown): Estado {
  const s = texto(situacao);
  return s === "Atrasado" ? "atrasado" : s === "Vence hoje" ? "em_analise" : "para_ler";
}

export type LinhaDaTabela = Record<string, unknown>;
export interface Agrupada {
  colunas: Coluna[];
  linhas: LinhaDaTabela[];
}

export type TipoDeAgrupamento = "tanques" | "tanques-terra" | "tanques-navio" | "drops";

const texto = (v: unknown): string => (v === null || v === undefined ? "" : String(v));

/** "2026-12-05" → "05/12" (sem fuso: a data da API já vem em America/Sao_Paulo). */
function diaMes(data: unknown): string {
  const m = /^\d{4}-(\d{2})-(\d{2})/.exec(texto(data));
  return m ? `${m[2]}/${m[1]}` : "—";
}

const PIOR = ["Não ok", "Atrasado", "Vence hoje", "No prazo"];
function pior(situacoes: string[]): string | null {
  for (const s of PIOR) if (situacoes.includes(s)) return s;
  return null;
}

function juntar(a: unknown, b: unknown): string {
  const nomes = new Set([...texto(a).split(", "), ...texto(b).split(", ")].filter(Boolean));
  return [...nomes].join(", ");
}

/** Mantém a ordem em que o grupo apareceu pela primeira vez (a API já ordena por data da coleta, mais nova primeiro). */
function agrupar<T>(linhas: LinhaDaTabela[], chave: (l: LinhaDaTabela) => string, novo: (l: LinhaDaTabela) => T, somar: (g: T, l: LinhaDaTabela) => void): T[] {
  const grupos = new Map<string, T>();
  for (const l of linhas) {
    const k = chave(l);
    let g = grupos.get(k);
    if (!g) grupos.set(k, (g = novo(l)));
    somar(g, l);
  }
  return [...grupos.values()];
}

// ---------------------------------------------------------------- Tanques
const ANALISES_DOS_TANQUES = ["C.T", "B.L", "Psicrotróficos"];

interface GrupoTanque {
  linha: LinhaDaTabela;
  celulas: { Normal: Map<string, LinhaDaTabela[]>; Stress: Map<string, LinhaDaTabela[]> };
}

/** A célula de uma análise: pré-leitura e leitura final juntas (sem duplicar a linha). */
function pior_estado(estados: Estado[]): Estado {
  for (const e of ["atrasado", "em_analise", "para_ler"] as const) if (estados.includes(e)) return e;
  return "resultado";
}

export function celulaDeTanque(itens: LinhaDaTabela[]): CelulaDeAnalise {
  const lido = (l: LinhaDaTabela) => l.situacao === "Lido" || l.resultado === "Ok" || l.resultado === "Não ok";
  const etapas = [...new Set(itens.map((l) => texto(l.etapa)))];
  const ordem = (e: string) => (e === "Pré-leitura" ? 0 : 1);
  const partes: ParteDaCelula[] = etapas
    .sort((a, b) => ordem(a) - ordem(b))
    .map((etapa) => {
      const dela = itens.filter((l) => texto(l.etapa) === etapa);
      // pendente: "Para ler · dd/mm", "Em análise · dd/mm" (vence hoje) ou "Atrasado · dd/mm"
      const unicos = new Map<string, { texto: string; estado: Estado }>();
      for (const l of dela) {
        const pendente = !lido(l);
        const estado: Estado = pendente ? estadoDaSituacao(l.situacao) : "resultado";
        const base = pendente ? `${ROTULO_DO_ESTADO[estado]} · ${diaMes(l.prevista)}` : texto(l.contagem) || texto(l.resultado);
        const t = l.repeticao ? `${base} (repetição)` : base;
        unicos.set(t, { texto: t, estado });
      }
      const lista = [...unicos.values()];
      const estado = pior_estado(lista.map((u) => u.estado));
      return {
        prefixo: etapas.length > 1 ? (etapa === "Pré-leitura" ? "Pré" : "Final") : undefined,
        texto: lista.map((u) => u.texto).join(" / "),
        estado,
        nao_ok: dela.some((l) => l.resultado === "Não ok"),
      };
    });
  const t = partes.map((p) => (p.prefixo ? `${p.prefixo}: ${p.texto}` : p.texto)).join(" · ");
  const estado = pior_estado(partes.map((p) => p.estado));
  return { texto: t, partes, estado, nao_ok: itens.some((l) => l.resultado === "Não ok"), pendente: itens.every((l) => !lido(l)) };
}

/** Normal e Stress na mesma linha do tanque (como o laudo de NFC): cada metade repete as análises. */
export function agruparTanques(linhas: LinhaDaTabela[]): Agrupada {
  const extras: string[] = [];
  const grupos = agrupar<GrupoTanque>(
    linhas,
    (l) => [l.data_coleta, l.origem, l.navio, l.tanque].map(texto).join("|"),
    (l) => ({
      linha: { data_coleta: l.data_coleta, tanque: l.tanque, origem: l.origem, navio: l.navio, lida_por: "", _situacoes: [] as string[] },
      celulas: { Normal: new Map(), Stress: new Map() },
    }),
    (g, l) => {
      const analise = texto(l.analise);
      if (analise && !ANALISES_DOS_TANQUES.includes(analise) && !extras.includes(analise)) extras.push(analise);
      const metade = texto(l.frasco) === "Stress" ? g.celulas.Stress : g.celulas.Normal;
      metade.set(analise, [...(metade.get(analise) ?? []), l]);
      g.linha.lida_por = juntar(g.linha.lida_por, l.lida_por);
      (g.linha._situacoes as string[]).push(l.resultado === "Não ok" ? "Não ok" : texto(l.situacao));
    },
  );
  const nomes = [...ANALISES_DOS_TANQUES, ...extras];
  const resultado = grupos.map((g) => {
    const { _situacoes, ...base } = g.linha;
    const linha: LinhaDaTabela = { ...base, situacao: pior(_situacoes as string[]) ?? "Ok" };
    for (const [prefixo, mapa] of [["n", g.celulas.Normal], ["s", g.celulas.Stress]] as const) {
      for (const [i, nome] of nomes.entries()) {
        const itens = mapa.get(nome);
        if (itens) linha[`${prefixo}_analise_${i}`] = celulaDeTanque(itens);
      }
    }
    return linha;
  });
  const metade = (prefixo: string, grupo: string): Coluna[] =>
    nomes.map((nome, i): Coluna => ({ chave: `${prefixo}_analise_${i}`, rotulo: nome, formato: "analise", grupo }));
  const colunas: Coluna[] = [
    { chave: "tanque", rotulo: "Tanque", principal: true }, // primeira e fixa na rolagem horizontal
    { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
    { chave: "origem", rotulo: "Origem" },
    { chave: "navio", rotulo: "Navio" },
    ...metade("n", "Normal"),
    ...metade("s", "Stress"),
    { chave: "situacao", rotulo: "Situação", formato: "situacao" },
    { chave: "lida_por", rotulo: "Lido por" },
  ];
  return { colunas, linhas: resultado };
}

// ---------------------------------------------------------------- Tanques terra (Resultados)
/** As colunas de análise do Normal e do Stress em Tanques terra: C.T, B.L e os dois Psicrotróficos (profundidade e superfície).
 * O B.L de superfície não existe no processo (decidido em 11/12): fica de fora. */
const COLUNAS_TERRA: { chave: string; rotulo: string; analise: string; metodo: "Profundidade" | "Superficie" }[] = [
  { chave: "ct", rotulo: "C.T 48h", analise: "C.T", metodo: "Profundidade" },
  { chave: "bl", rotulo: "B.L Prof. 120h", analise: "B.L", metodo: "Profundidade" },
  { chave: "pp", rotulo: "Psicro Prof. 240h", analise: "Psicrotróficos", metodo: "Profundidade" },
  { chave: "ps", rotulo: "Psicro Sup. 240h", analise: "Psicrotróficos", metodo: "Superficie" },
];

/** O texto da coluna Navio: "Navio Teste 1 · tanque 3", "Navio Teste 2 · sem revisão ainda" ou "—" (prévia, sem destino). */
export function destinoDoTanque(l: LinhaDaTabela): string {
  const navio = texto(l.destino_navio);
  if (!navio) return "";
  if (l.destino_sem_revisao || !texto(l.destino_tanque)) return `${navio} · sem revisão ainda`;
  return `${navio} · tanque ${texto(l.destino_tanque)}`;
}

/** A célula compacta: P (pré-leitura) e F (leitura final) um embaixo do outro; o que ainda não foi lido mostra só o dia previsto. */
export function celulaCompacta(itens: LinhaDaTabela[]): CelulaDeAnalise {
  const lido = (l: LinhaDaTabela) => l.situacao === "Lido" || l.resultado === "Ok" || l.resultado === "Não ok";
  const partes: ParteDaCelula[] = [];
  for (const [etapa, prefixo] of [["Pré-leitura", "P"], ["Leitura final", "F"]] as const) {
    const dela = itens.filter((l) => texto(l.etapa) === etapa);
    if (dela.length === 0) continue;
    const unicos = new Map<string, ParteDaCelula>();
    for (const l of dela) {
      const pendente = !lido(l);
      const estado: Estado = pendente ? estadoDaSituacao(l.situacao) : "resultado";
      const dia = diaMes(l.prevista);
      const base = pendente ? dia : texto(l.contagem) || texto(l.resultado);
      const t = l.repeticao ? `${base} (rep.)` : base;
      unicos.set(t, { prefixo, texto: t, estado, nao_ok: l.resultado === "Não ok", dica: pendente ? `${ROTULO_DO_ESTADO[estado]} · ${dia}` : undefined });
    }
    partes.push(...unicos.values());
  }
  return { texto: partes.map((p) => `${p.prefixo}: ${p.texto}`).join(" · "), partes, compacta: true, estado: pior_estado(partes.map((p) => p.estado)), nao_ok: partes.some((p) => p.nao_ok) };
}

/** Uma linha por coleta de tanque terra: Coleta | Análise | Tanque | Navio, e depois o Normal (4 análises) e o Stress (data + 4). */
export function agruparTanquesTerra(linhas: LinhaDaTabela[], modo: "terra" | "navio" = "terra"): Agrupada {
  type Grupo = { linha: LinhaDaTabela; itens: Record<"Normal" | "Stress", Map<string, LinhaDaTabela[]>> };
  const grupos = agrupar<Grupo>(
    linhas,
    (l) => (l.coleta_id !== undefined && l.coleta_id !== null ? texto(l.coleta_id) : [l.data_coleta, l.tanque].map(texto).join("|")),
    (l) => ({
      linha: modo === "navio"
        ? { data_coleta: l.data_coleta, tanque: l.tanque, navio: l.navio, origem_terra: texto(l.origem_terra), n_data_analise: null, s_data_analise: null }
        : { data_coleta: l.data_coleta, tanque: l.tanque, destino: destinoDoTanque(l), n_data_analise: null, s_data_analise: null },
      itens: { Normal: new Map(), Stress: new Map() },
    }),
    (g, l) => {
      const metade = texto(l.frasco) === "Stress" ? "Stress" : "Normal";
      const chave = COLUNAS_TERRA.find((c) => c.analise === texto(l.analise) && c.metodo === (texto(l.metodo) === "Superficie" ? "Superficie" : "Profundidade"))?.chave;
      if (!chave) return; // B.L de superfície ou análise desconhecida: não entra na tabela
      g.itens[metade].set(chave, [...(g.itens[metade].get(chave) ?? []), l]);
      const campo = metade === "Stress" ? "s_data_analise" : "n_data_analise";
      if (!g.linha[campo] && l.data_analise) g.linha[campo] = l.data_analise;
    },
  );
  const resultado = grupos.map((g) => {
    const linha: LinhaDaTabela = { ...g.linha };
    for (const [prefixo, mapa] of [["n", g.itens.Normal], ["s", g.itens.Stress]] as const) {
      for (const c of COLUNAS_TERRA) {
        const itens = mapa.get(c.chave);
        if (itens) linha[`${prefixo}_${c.chave}`] = celulaCompacta(itens);
      }
    }
    return linha;
  });
  const metade = (prefixo: string, grupo: string): Coluna[] =>
    COLUNAS_TERRA.map((c): Coluna => ({ chave: `${prefixo}_${c.chave}`, rotulo: c.rotulo, formato: "analise", grupo }));
  const colunas: Coluna[] = [
    { chave: "data_coleta", rotulo: "Coleta", formato: "data" },
    { chave: "n_data_analise", rotulo: "Análise", formato: "data" },
    modo === "navio"
      ? { chave: "tanque", rotulo: "Tanque", principal: true, formato: "tanque_navio" }
      : { chave: "tanque", rotulo: "Tanque", principal: true },
    modo === "navio" ? { chave: "origem_terra", rotulo: "Terra", formato: "origem_terra" } : { chave: "destino", rotulo: "Navio", formato: "destino" },
    ...metade("n", "Normal"),
    { chave: "s_data_analise", rotulo: "Data de análise", formato: "data", grupo: "Stress" },
    ...metade("s", "Stress"),
  ];
  return { colunas, linhas: resultado };
}

// ---------------------------------------------------------------- Drops
const DROPS = ["D5", "D10", "D15"];

export function celulaDeDrop(l: LinhaDaTabela): CelulaDeAnalise {
  const concluido = texto(l.situacao) === "Concluído";
  const estado: Estado = concluido ? "resultado" : estadoDaSituacao(l.situacao);
  return { situacao: texto(l.situacao), texto: `prevista ${diaMes(l.prevista)}`, estado };
}

export function agruparDrops(linhas: LinhaDaTabela[]): Agrupada {
  const resultado = agrupar<LinhaDaTabela>(
    linhas,
    (l) => [l.data_coleta, l.origem, l.navio, l.tanque].map(texto).join("|"),
    (l) => ({ data_coleta: l.data_coleta, tanque: l.tanque, origem: l.origem, navio: l.navio, concluido_por: "", desvio_resultado: "", _situacoes: [] as string[] }),
    (g, l) => {
      const i = DROPS.indexOf(texto(l.drop));
      if (i >= 0) g[`drop_${i}`] = celulaDeDrop(l);
      g.concluido_por = juntar(g.concluido_por, l.concluido_por);
      g.desvio_resultado = juntar(g.desvio_resultado, l.desvio_resultado);
      (g._situacoes as string[]).push(texto(l.situacao));
    },
  ).map(({ _situacoes, ...g }) => ({ ...g, situacao: pior(_situacoes as string[]) ?? "Concluído" }));
  const colunas: Coluna[] = [
    { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
    { chave: "tanque", rotulo: "Tanque", principal: true },
    { chave: "origem", rotulo: "Origem" },
    { chave: "navio", rotulo: "Navio" },
    ...DROPS.map((d, i): Coluna => ({ chave: `drop_${i}`, rotulo: d, formato: "analise" })),
    { chave: "situacao", rotulo: "Situação", formato: "situacao" },
    { chave: "concluido_por", rotulo: "Concluído por" },
    { chave: "desvio_resultado", rotulo: "Desvio", formato: "situacao" },
  ];
  return { colunas, linhas: resultado };
}

export function agruparLinhas(tipo: TipoDeAgrupamento, linhas: LinhaDaTabela[]): Agrupada {
  return tipo === "tanques" ? agruparTanques(linhas) : tipo === "tanques-terra" ? agruparTanquesTerra(linhas) : tipo === "tanques-navio" ? agruparTanquesTerra(linhas, "navio") : agruparDrops(linhas);
}

/** O gráfico "Por situação" acima da tabela, contado nas linhas já agrupadas. */
export function resumoDasLinhas(linhas: LinhaDaTabela[]): { rotulo: string; total: number }[] {
  const ordem = ["Atrasado", "Não ok", "Vence hoje", "No prazo", "Ok", "Concluído"];
  const contagem = new Map<string, number>();
  for (const l of linhas) contagem.set(texto(l.situacao), (contagem.get(texto(l.situacao)) ?? 0) + 1);
  return [...contagem.entries()]
    .map(([rotulo, total]) => ({ rotulo, total }))
    .sort((a, b) => (ordem.indexOf(a.rotulo) + 1 || 99) - (ordem.indexOf(b.rotulo) + 1 || 99));
}
