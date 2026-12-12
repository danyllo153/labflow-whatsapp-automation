/** Páginas do laboratório (07 §5): o que cada uma mostra e filtra. A API já filtra pelas views do Power BI. */

// "analise": célula das tabelas lado a lado (ladoALado.ts: Tanques e Drops, 27/11)
// "tanque_navio": tanque do navio com o navio embaixo; "origem_terra": o(s) tanque(s) terra que o encheram, ou "—" (Tanques navio)
// "destino": o navio e o tanque para onde vai o tanque terra, ou "—" (Tanques terra, 11/12)
// "contagem": o resultado de uma análise na linha do lote (27/10), em vermelho quando a situação dela é Não ok
export type Formato = "texto" | "data" | "dataHora" | "situacao" | "fabrica" | "amostra" | "contagem" | "analise" | "destino" | "tanque_navio" | "origem_terra";

/** O C.T 48h, o B.L 72h e o B.L 120h na mesma linha do lote (Recebimento FCOJ e Embarque, 27/10). */
const COLUNAS_DAS_CONTAGENS: Coluna[] = [
  { chave: "ct_48", rotulo: "C.T 48h", formato: "contagem" },
  { chave: "bl_72", rotulo: "B.L 72h", formato: "contagem" },
  { chave: "bl_120", rotulo: "B.L 120h", formato: "contagem" },
];

export interface Coluna {
  chave: string;
  rotulo: string;
  formato?: Formato;
  principal?: boolean; // no celular, vira o título do cartão
  grupo?: string; // cabeçalho em dois níveis (Normal | Stress): o grupo fica em cima, o rótulo embaixo
  centro?: boolean; // cabeçalho e célula centralizados (colunas de número e data dos Resultados dos tanques)
}

export interface Filtro {
  chave: string; // nome do parâmetro na API
  rotulo: string;
  tipo: "data" | "texto" | "numero" | "opcoes" | "navio" | "oculto" | "alternar"; // "alternar": pílula liga/desliga (valor "true")
  opcoes?: string[];
  /** "navio": o seletor Navio + Viagem (N12) grava navio_id, viagem_id e os dois nomes (só para a etiqueta), que ficam no endereço */
  rotuloDe?: string; // chave que guarda o texto a mostrar na etiqueta (ex.: navio_nome)
  junto?: string[]; // chaves que saem junto quando esta etiqueta é tirada
  rotulos?: Record<string, string>; // valor → texto na tela (ex.: "true" → "Sim")
  dica?: string;
}

export interface DefinicaoDePagina {
  caminho: string; // /paginas/<caminho>
  titulo: string;
  descricao: string;
  api: string;
  colunas: Coluna[];
  filtros: Filtro[];
  impressao: "em pé" | "deitado"; // 07: em pé para listas estreitas, deitado para tabelas largas
  semColetor?: boolean; // 07: o Coletor não vê esta página
  // gráfico de resultado no lugar do Dashboard (26/10); "lotes" (27/10): lotes Ok/Não ok por dia e as leituras com crescimento
  resultado?: { tipo: "tendencia"; data: string; api?: string } | { tipo: "positivos"; teste: "TAB" | "Coliformes" } | { tipo: "lotes" };
  grupo: "Geral" | "NFC" | "FCOJ" | "Testes"; // como a lista de páginas agrupa (pedidos de 23 e 24/10)
  oculta?: boolean; // não aparece na lista, mas o endereço continua abrindo (links antigos)
  linkDaLinha?: (linha: Record<string, unknown>) => string; // tocar na linha abre a página do item
  /** Excluir pela Lixeira (T-excluir-desvio): o tipo da lista da API, o id do registro e o que vai no aviso; null = a linha não se exclui */
  excluirLinha?: (linha: Record<string, unknown>) => { tipo: string; id: number; oQue: string } | null;
  importar?: "tab" | "coliformes" | "nfc"; // botões Baixar modelo e Importar resultados (29/11): só quem registra resultado
  fixos?: Record<string, string>; // filtro sempre aplicado na API (ex.: uma página por teste, 24/10)
  semResumo?: boolean; // sem o cartão "Por situação" (barras) em cima da tabela (Tanques, 28/11)
  agrupar?: "tanques" | "drops"; // lado a lado (27/11): uma linha por tanque e coleta, as análises em colunas (ladoALado.ts)
  dashboard?: { tipo: "colunas" | "tendencia"; coluna: string; aberto?: boolean; soColunas?: boolean }; // gráfico que o Dashboard mostra primeiro (25/10); soColunas: sem o modo Tendência (Coletas, 28/11)
}

/** Ícone e cor (da família) de cada página; o resto vem de definicoes.ts. */
export const VISUAL_DAS_PAGINAS: Record<string, { icone: string; cor: string; titulo?: string }> = {
  coletas: { icone: "coletas", cor: "geral" },
  recebimento: { icone: "recebimento-fcoj", cor: "fcoj" },
  embarque: { icone: "embarque-fcoj", cor: "embarque" },
  "tanques-terra": { icone: "tanques", cor: "nfc", titulo: "Tanques terra" },
  drops: { icone: "drops", cor: "drops" },
  desvios: { icone: "desvios", cor: "desvios" },
  "recebimento-nfc": { icone: "recebimento-nfc", cor: "nfc-receb" },
  tab: { icone: "tab", cor: "tab" },
  coliformes: { icone: "coliformes", cor: "coli" },
  howard: { icone: "howard", cor: "howard" },
  tanques: { icone: "tanques", cor: "nfc" },
  navios: { icone: "tanques", cor: "nfc", titulo: "Tanques navio" },
  testes: { icone: "tab", cor: "tab" },
};

/** "Vence hoje" aparece como "De hoje" nos filtros de situação (o valor enviado à API continua o mesmo). */
const DE_HOJE = { "Vence hoje": "De hoje" };

export const FABRICAS = ["AQA", "CON", "COL", "UCH", "ITA", "TMG"]; // fábricas travadas (decisão de 14/10)

// uma cor por fábrica, a mesma na tabela e nos gráficos (pedido de 27/10). As cores moram em variáveis do tema (paleta.css:
// --fabrica-1 a --fabrica-6, uma versão para o claro e outra, mais clara, para o escuro); estas são as reservas (testes, sem tema).
const CORES_DAS_FABRICAS = ["#1f6fb5", "#e08a00", "#0f8b8d", "#7d5ba6", "#c2410c", "#5a6677"];
export const COR_SEM_FABRICA = "#8a9a2b";
export const COR_OUTRA_FABRICA = "#7b8494"; // reserva de fábrica sem cor própria
// fábrica que não é uma das seis (ex.: vinda de uma importação, com o nome por extenso): uma cor própria e ESTÁVEL, tirada do nome
// (a mesma fábrica tem sempre a mesma cor na tabela e em todos os gráficos: TAB, Coliformes, NFC). Seis cores extras da mesma
// família da paleta (paleta.css: --fabrica-x1 a --fabrica-x6, claro e escuro). Nenhum nome real mora no código.
const CORES_EXTRAS = ["#a8326b", "#4d7c0f", "#8b5e34", "#be123c", "#4338ca", "#0e7490"];

function semFabrica(fabrica: string | null | undefined): boolean {
  return fabrica == null || fabrica.trim() === "" || fabrica === "Sem fábrica";
}

/** Posição (0 a 5) da cor extra de um nome: a mesma para o mesmo nome, sem acento, maiúscula ou espaço a mais (hash FNV-1a). */
export function indiceExtraDaFabrica(nome: string): number {
  const t = nome.normalize("NFD").replace(/[̀-ͯ]/g, "").replace(/\s+/g, " ").trim().toUpperCase();
  let h = 0x811c9dc5;
  for (let i = 0; i < t.length; i++) h = Math.imul(h ^ t.charCodeAt(i), 0x01000193) >>> 0;
  return h % CORES_EXTRAS.length;
}

/** Nome da variável do tema da fábrica: --fabrica-1..6 (as seis siglas), --fabrica-x1..x6 (outras, pelo nome) ou --fabrica-sem. */
function variavelDaFabrica(fabrica: string | null | undefined): string {
  if (semFabrica(fabrica)) return "--fabrica-sem";
  const i = FABRICAS.indexOf(fabrica as string);
  return i < 0 ? `--fabrica-x${indiceExtraDaFabrica(fabrica as string) + 1}` : `--fabrica-${i + 1}`;
}

function reservaDaFabrica(fabrica: string | null | undefined): string {
  if (semFabrica(fabrica)) return COR_SEM_FABRICA;
  const i = FABRICAS.indexOf(fabrica as string);
  return i < 0 ? CORES_EXTRAS[indiceExtraDaFabrica(fabrica as string)] : CORES_DAS_FABRICAS[i];
}

/** Para o HTML (style): acompanha o tema sozinho. */
export function varDaFabrica(fabrica: string | null | undefined): string {
  return `var(${variavelDaFabrica(fabrica)}, ${reservaDaFabrica(fabrica)})`;
}

/** Para o canvas dos gráficos (que não entende var()): a cor do tema de agora. */
export function corDaFabrica(fabrica: string | null | undefined): string {
  const reserva = reservaDaFabrica(fabrica);
  if (typeof window === "undefined") return reserva;
  return getComputedStyle(document.documentElement).getPropertyValue(variavelDaFabrica(fabrica)).trim() || reserva;
}

export const PAGINAS: DefinicaoDePagina[] = [
  {
    caminho: "coletas",
    oculta: true, // tem item próprio no menu lateral (26/10), fora dos grupos de análise
    grupo: "Geral",
    titulo: "Coletas",
    descricao: "Coletas de tanques de terra e de navio, com quem coletou e quem digitou.",
    api: "/paginas/coletas",
    impressao: "em pé",
    linkDaLinha: (l) => `/paginas/coletas/${l.coleta_id}`,
    dashboard: { tipo: "colunas", coluna: "coletado_por", aberto: true, soColunas: true }, // quem coletou o quê, já aberto (25/10)
    colunas: [
      { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
      { chave: "tanque", rotulo: "Tanque", principal: true },
      { chave: "origem", rotulo: "Origem" },
      { chave: "navio", rotulo: "Navio" },
      { chave: "coletado_por", rotulo: "Coletado por" },
      { chave: "digitado_por", rotulo: "Digitado por" },
      { chave: "registrado_em", rotulo: "Registrado em", formato: "dataHora" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Data de", tipo: "data" },
      { chave: "data_ate", rotulo: "Data até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Terra", "Navio"] },
      { chave: "tanque", rotulo: "Tanque", tipo: "texto" },
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem coletou ou digitou" },
    ],
  },
  {
    caminho: "recebimento",
    grupo: "FCOJ",
    titulo: "Recebimento FCOJ",
    descricao: "Concentrado recebido: C.T e B.L por load e lote, com a situação Ok / Não ok e o gráfico.",
    api: "/paginas/recebimento",
    impressao: "deitado",
    semColetor: true,
    resultado: { tipo: "lotes" },
    linkDaLinha: (l) => `/paginas/loads/${encodeURIComponent(String(l.load))}`, // o load com os lotes e as compostas (27/10)
    colunas: [
      { chave: "load", rotulo: "Load", principal: true },
      { chave: "lote", rotulo: "Lote" },
      { chave: "fabrica", rotulo: "Fábrica", formato: "fabrica" },
      { chave: "item", rotulo: "Item" },
      { chave: "prevista", rotulo: "Leitura prevista", formato: "data" },
      // uma linha por lote (27/10): o C.T e os dois B.L lado a lado
      ...COLUNAS_DAS_CONTAGENS,
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "lido_por", rotulo: "Lido por" },
      { chave: "data_leitura", rotulo: "Data da leitura", formato: "data" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Prevista de", tipo: "data" },
      { chave: "data_ate", rotulo: "Prevista até", tipo: "data" },
      { chave: "load", rotulo: "Load", tipo: "texto" },
      { chave: "lote", rotulo: "Lote", tipo: "numero" },
      { chave: "fabrica", rotulo: "Fábrica", tipo: "opcoes", opcoes: FABRICAS },
      { chave: "analise", rotulo: "Análise", tipo: "opcoes", opcoes: ["C.T 48h", "B.L 72h", "B.L 120h"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Ok", "Não ok", "Atrasado", "Vence hoje", "No prazo"], rotulos: DE_HOJE },
      { chave: "resultado", rotulo: "Resultado", tipo: "texto", dica: "ex.: <10 (com a análise, só nela)" },
      { chave: "quem", rotulo: "Quem leu", tipo: "texto" },
      // só os lotes com algum resultado digitado hoje (pílula ao lado das fábricas; a etiqueta mostra "Sim")
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "tanques",
    grupo: "NFC",
    oculta: true, // substituída por Tanques terra e pela página de cada navio (23/10)
    titulo: "Tanques",
    descricao: "Leituras de C.T, B.L e Psicrotróficos por tanque (normal e stress), com o resultado Ok / Não ok.",
    api: "/paginas/tanques",
    agrupar: "tanques", // sem gráfico nem cartão "Por situação" (28/11): a tabela Normal | Stress ocupa o espaço
    semResumo: true,
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
      { chave: "tanque", rotulo: "Tanque", principal: true },
      { chave: "origem", rotulo: "Origem" },
      { chave: "navio", rotulo: "Navio" },
      { chave: "analise", rotulo: "Análise" },
      { chave: "frasco", rotulo: "Frasco" },
      { chave: "etapa", rotulo: "Etapa" },
      { chave: "prevista", rotulo: "Leitura prevista", formato: "data" },
      { chave: "contagem", rotulo: "Placas" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "lida_por", rotulo: "Lido por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Coleta de", tipo: "data" },
      { chave: "data_ate", rotulo: "Coleta até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Terra", "Navio"] },
      { chave: "tanque", rotulo: "Tanque", tipo: "texto" },
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "analise", rotulo: "Análise", tipo: "opcoes", opcoes: ["C.T", "B.L", "Psicrotróficos"] },
      { chave: "frasco", rotulo: "Frasco", tipo: "opcoes", opcoes: ["Normal", "Stress"] },
      { chave: "etapa", rotulo: "Etapa", tipo: "opcoes", opcoes: ["Pré-leitura", "Leitura final"] },
      { chave: "resultado", rotulo: "Resultado", tipo: "opcoes", opcoes: ["Ok", "Não ok", "Pendente"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Lido", "Atrasado", "Vence hoje", "No prazo"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem leu", tipo: "texto" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "drops",
    grupo: "NFC",
    titulo: "Drops",
    descricao: "D5, D10 e D15 previstos e concluídos, com quem concluiu e o desvio, se houve.",
    api: "/paginas/drops",
    agrupar: "drops",
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "prevista", rotulo: "Prevista", formato: "data" },
      { chave: "tanque", rotulo: "Tanque", principal: true },
      { chave: "drop", rotulo: "Drop" },
      { chave: "origem", rotulo: "Origem" },
      { chave: "navio", rotulo: "Navio" },
      { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "concluido_por", rotulo: "Concluído por" },
      { chave: "desvio_resultado", rotulo: "Desvio", formato: "situacao" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Prevista de", tipo: "data" },
      { chave: "data_ate", rotulo: "Prevista até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Terra", "Navio"] },
      { chave: "tanque", rotulo: "Tanque", tipo: "texto" },
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "drop", rotulo: "Drop", tipo: "opcoes", opcoes: ["D5", "D10", "D15"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Concluído", "Atrasado", "Vence hoje", "No prazo"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem concluiu", tipo: "texto" },
    ],
  },
  {
    caminho: "desvios",
    grupo: "NFC",
    titulo: "Desvios",
    descricao: "Desvios de drop e de tanque, e as repetições; os abertos primeiro.",
    api: "/paginas/desvios",
    impressao: "deitado",
    semColetor: true,
    // o id do desvio de tanque vem somado de 1.000.000 (bi.desvios) para não repetir o do drop
    excluirLinha: (l) => {
      const id = Number(l.desvio_id);
      if (!Number.isFinite(id)) return null;
      const quem = `${l.tanque ?? ""}${l.navio ? ` do ${l.navio}` : ""}`.trim();
      return id > 1_000_000
        ? { tipo: "desvios_tanque", id: id - 1_000_000, oQue: `o desvio de tanque ${quem}` }
        : { tipo: "desvios_drop", id, oQue: `o desvio de drop ${quem}` };
    },
    colunas: [
      { chave: "tipo", rotulo: "Tipo" },
      { chave: "tanque", rotulo: "Tanque", principal: true },
      { chave: "origem", rotulo: "Origem" },
      { chave: "navio", rotulo: "Navio" },
      { chave: "analise", rotulo: "Análise" },
      { chave: "frasco", rotulo: "Frasco" },
      { chave: "data_abertura", rotulo: "Aberto em", formato: "data" },
      { chave: "prazo", rotulo: "Prazo", formato: "data" },
      { chave: "status", rotulo: "Status" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "temperaturas", rotulo: "Cresceu em" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "aberto_por", rotulo: "Aberto por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Aberto de", tipo: "data" },
      { chave: "data_ate", rotulo: "Aberto até", tipo: "data" },
      { chave: "tipo", rotulo: "Tipo", tipo: "opcoes", opcoes: ["Drop", "Tanque"] },
      { chave: "aberto", rotulo: "Abertos ou concluídos", tipo: "opcoes", opcoes: ["Abertos", "Concluídos"] },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Terra", "Navio"] },
      { chave: "tanque", rotulo: "Tanque", tipo: "texto" },
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Atrasado", "Vence hoje", "No prazo", "Concluído"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem abriu ou deu o resultado" },
    ],
  },
  {
    caminho: "embarque",
    grupo: "FCOJ",
    titulo: "Embarque FCOJ",
    descricao: "Concentrado embarcado: C.T e B.L das amostras por navio, linha e fase.",
    api: "/paginas/embarque",
    resultado: { tipo: "lotes" },
    impressao: "deitado",
    semColetor: true,
    linkDaLinha: (l) => `/paginas/navios/${encodeURIComponent(String(l.navio))}`, // o navio com todas as análises (27/10)
    colunas: [
      { chave: "navio", rotulo: "Navio", principal: true },
      { chave: "linha", rotulo: "Linha" },
      { chave: "fase", rotulo: "Fase" },
      { chave: "load", rotulo: "Load" },
      { chave: "fabrica", rotulo: "Fábrica", formato: "fabrica" },
      { chave: "amostra", rotulo: "Amostra" },
      { chave: "prevista", rotulo: "Leitura prevista", formato: "data" },
      ...COLUNAS_DAS_CONTAGENS,
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "lido_por", rotulo: "Lido por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Prevista de", tipo: "data" },
      { chave: "data_ate", rotulo: "Prevista até", tipo: "data" },
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "linha", rotulo: "Linha", tipo: "numero" },
      { chave: "fase", rotulo: "Fase", tipo: "numero" },
      { chave: "load", rotulo: "Load", tipo: "texto" },
      { chave: "fabrica", rotulo: "Fábrica", tipo: "opcoes", opcoes: FABRICAS },
      { chave: "analise", rotulo: "Análise", tipo: "opcoes", opcoes: ["C.T 48h", "B.L 72h", "B.L 120h"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Ok", "Não ok", "Atrasado", "Vence hoje", "No prazo"], rotulos: DE_HOJE },
      { chave: "resultado", rotulo: "Resultado", tipo: "texto", dica: "ex.: <10 (com a análise, só nela)" },
      { chave: "quem", rotulo: "Quem leu", tipo: "texto" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "tab",
    grupo: "Testes",
    titulo: "TAB",
    fixos: { teste: "TAB" },
    resultado: { tipo: "positivos", teste: "TAB" },
    importar: "tab",
    descricao: "TAB por composta, lote e tanque: no caldo, estriado, incubado, em confirmação, resultado e próxima etapa.",
    api: "/paginas/testes",
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "referencia", rotulo: "Load ou tanque", principal: true },
      { chave: "alvo", rotulo: "Composta / lote" },
      { chave: "origem", rotulo: "Origem" },
      { chave: "data_feito", rotulo: "Feito em", formato: "data" },
      { chave: "status", rotulo: "Status" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "proxima_etapa", rotulo: "Próxima etapa", formato: "data" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "feito_por", rotulo: "Feito por" },
      { chave: "fonte", rotulo: "Registro" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Feito de", tipo: "data" },
      { chave: "data_ate", rotulo: "Feito até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Recebimento", "Embarque", "Tank farm", "Navio"] },
      { chave: "referencia", rotulo: "Load ou tanque", tipo: "texto" },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["No caldo", "Estriado", "Incubado", "Em confirmação", "Positivo, em confirmação", "Concluído"] },
      { chave: "resultado", rotulo: "Resultado", tipo: "opcoes", opcoes: ["Positivo", "Negativo"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Atrasado", "Vence hoje", "No prazo", "Concluído"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem fez ou deu o resultado" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
      { chave: "navio_id", rotulo: "Navio", tipo: "navio", rotuloDe: "navio_nome", junto: ["navio_nome", "viagem_id", "viagem_nome"] },
      { chave: "viagem_id", rotulo: "Viagem", tipo: "oculto", rotuloDe: "viagem_nome", junto: ["viagem_nome"] },
    ],
  },
  {
    caminho: "coliformes",
    grupo: "Testes",
    titulo: "Coliformes",
    fixos: { teste: "Coliformes" },
    resultado: { tipo: "positivos", teste: "Coliformes" },
    importar: "coliformes",
    descricao: "Coliformes por composta e lote: no caldo, estriado, resultado e próxima etapa.",
    api: "/paginas/testes",
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "referencia", rotulo: "Load ou tanque", principal: true },
      { chave: "alvo", rotulo: "Composta / lote" },
      { chave: "origem", rotulo: "Origem" },
      { chave: "data_feito", rotulo: "Feito em", formato: "data" },
      { chave: "status", rotulo: "Status" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "proxima_etapa", rotulo: "Próxima etapa", formato: "data" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "feito_por", rotulo: "Feito por" },
      { chave: "fonte", rotulo: "Registro" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Feito de", tipo: "data" },
      { chave: "data_ate", rotulo: "Feito até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Recebimento", "Embarque", "Tank farm", "Navio"] },
      { chave: "referencia", rotulo: "Load ou tanque", tipo: "texto" },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["No caldo", "Estriado", "Concluído"] },
      { chave: "resultado", rotulo: "Resultado", tipo: "opcoes", opcoes: ["Positivo", "Negativo"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Atrasado", "Vence hoje", "No prazo", "Concluído"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem fez ou deu o resultado" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
      { chave: "navio_id", rotulo: "Navio", tipo: "navio", rotuloDe: "navio_nome", junto: ["navio_nome", "viagem_id", "viagem_nome"] },
      { chave: "viagem_id", rotulo: "Viagem", tipo: "oculto", rotuloDe: "viagem_nome", junto: ["viagem_nome"] },
    ],
  },
  {
    caminho: "howard",
    grupo: "Testes",
    titulo: "Howard",
    fixos: { teste: "Howard" },
    resultado: { tipo: "tendencia", data: "feito em", api: "/paginas/howard" },
    descricao: "Howard (bolores na câmara) por composta: percentual de campos positivos e situação.",
    api: "/paginas/testes",
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "referencia", rotulo: "Load ou tanque", principal: true },
      { chave: "alvo", rotulo: "Composta / lote" },
      { chave: "origem", rotulo: "Origem" },
      { chave: "data_feito", rotulo: "Feito em", formato: "data" },
      { chave: "status", rotulo: "Status" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "howard_percentual", rotulo: "Howard (%)" },
      { chave: "proxima_etapa", rotulo: "Próxima etapa", formato: "data" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "feito_por", rotulo: "Feito por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Feito de", tipo: "data" },
      { chave: "data_ate", rotulo: "Feito até", tipo: "data" },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Recebimento", "Embarque", "Tank farm", "Navio"] },
      { chave: "referencia", rotulo: "Load ou tanque", tipo: "texto" },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["No caldo", "Estriado", "Incubado", "Em confirmação", "Positivo, em confirmação", "Concluído"] },
      { chave: "resultado", rotulo: "Resultado", tipo: "opcoes", opcoes: ["Positivo", "Negativo"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Atrasado", "Vence hoje", "No prazo", "Concluído"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem fez ou deu o resultado" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "testes",
    grupo: "FCOJ",
    oculta: true, // virou uma página por teste (TAB, Coliformes, Howard), pedido de 24/10
    titulo: "TAB e Coliformes",
    descricao: "TAB, Coliformes e Howard por composta, lote e tanque: status, resultado e próxima etapa.",
    api: "/paginas/testes",
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "teste", rotulo: "Teste" },
      { chave: "referencia", rotulo: "Load ou tanque", principal: true },
      { chave: "alvo", rotulo: "Composta / lote" },
      { chave: "origem", rotulo: "Origem" },
      { chave: "data_feito", rotulo: "Feito em", formato: "data" },
      { chave: "status", rotulo: "Status" },
      { chave: "resultado", rotulo: "Resultado", formato: "situacao" },
      { chave: "howard_percentual", rotulo: "Howard (%)" },
      { chave: "proxima_etapa", rotulo: "Próxima etapa", formato: "data" },
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "feito_por", rotulo: "Feito por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Feito de", tipo: "data" },
      { chave: "data_ate", rotulo: "Feito até", tipo: "data" },
      { chave: "teste", rotulo: "Teste", tipo: "opcoes", opcoes: ["TAB", "Coliformes", "Howard"] },
      { chave: "origem", rotulo: "Origem", tipo: "opcoes", opcoes: ["Recebimento", "Embarque", "Tank farm", "Navio"] },
      { chave: "referencia", rotulo: "Load ou tanque", tipo: "texto" },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["No caldo", "Estriado", "Incubado", "Em confirmação", "Positivo, em confirmação", "Concluído"] },
      { chave: "resultado", rotulo: "Resultado", tipo: "opcoes", opcoes: ["Positivo", "Negativo"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Atrasado", "Vence hoje", "No prazo", "Concluído"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem", tipo: "texto", dica: "quem fez ou deu o resultado" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "recebimento-nfc",
    grupo: "NFC",
    titulo: "Recebimento NFC",
    importar: "nfc",
    descricao: "Lotes de NFC recebidos: fresh e pasteurizado, diluição e C.T/B.L já multiplicados.",
    api: "/paginas/recebimento-nfc",
    resultado: { tipo: "tendencia", data: "recebido em" },
    impressao: "deitado",
    semColetor: true,
    colunas: [
      { chave: "load", rotulo: "Load", principal: true },
      { chave: "lote", rotulo: "Lote" },
      { chave: "fabrica", rotulo: "Fábrica", formato: "fabrica" },
      { chave: "amostra", rotulo: "Amostra", formato: "amostra" },
      { chave: "diluicao", rotulo: "Diluição" },
      { chave: "data_recebimento", rotulo: "Recebido em", formato: "data" },
      { chave: "prevista", rotulo: "Leitura prevista", formato: "data" },
      // uma linha por lote e amostra (01/11): o C.T e os dois B.L lado a lado, já com a diluição, como no FCOJ
      ...COLUNAS_DAS_CONTAGENS,
      { chave: "situacao", rotulo: "Situação", formato: "situacao" },
      { chave: "lido_por", rotulo: "Lido por" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Recebido de", tipo: "data" },
      { chave: "data_ate", rotulo: "Recebido até", tipo: "data" },
      { chave: "load", rotulo: "Load", tipo: "texto" },
      { chave: "lote", rotulo: "Lote", tipo: "numero" },
      { chave: "fabrica", rotulo: "Fábrica", tipo: "opcoes", opcoes: FABRICAS },
      { chave: "amostra", rotulo: "Amostra", tipo: "opcoes", opcoes: ["Fresh", "Pasteurizado"] },
      { chave: "analise", rotulo: "Análise", tipo: "opcoes", opcoes: ["C.T 48h", "B.L 72h", "B.L 120h"] },
      { chave: "situacao", rotulo: "Situação", tipo: "opcoes", opcoes: ["Lido", "Atrasado", "Vence hoje", "No prazo"], rotulos: DE_HOJE },
      { chave: "quem", rotulo: "Quem leu", tipo: "texto" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "tanques-terra",
    grupo: "NFC",
    titulo: "Tanques terra",
    descricao: "Um tanque por coleta, com o que já foi lido, o que falta e o status. Clique no tanque para ver tudo dele.",
    api: "/paginas/tanques-terra",
    impressao: "deitado",
    semColetor: true,
    linkDaLinha: (l) => `/paginas/tanques-terra/${l.coleta_id}`,
    colunas: [
      { chave: "tanque", rotulo: "Tanque", principal: true },
      { chave: "data_coleta", rotulo: "Data da coleta", formato: "data" },
      { chave: "status", rotulo: "Status", formato: "situacao" },
      { chave: "leituras", rotulo: "Leituras" },
      { chave: "lidas", rotulo: "Lidas" },
      { chave: "pendentes", rotulo: "Pendentes" },
      { chave: "atrasadas", rotulo: "Atrasadas" },
      { chave: "nao_ok", rotulo: "Não ok" },
      { chave: "drops_pendentes", rotulo: "Drops pendentes" },
      { chave: "desvios_abertos", rotulo: "Desvios abertos" },
      { chave: "testes_abertos", rotulo: "TAB aberto" },
    ],
    filtros: [
      { chave: "data_de", rotulo: "Coleta de", tipo: "data" },
      { chave: "data_ate", rotulo: "Coleta até", tipo: "data" },
      { chave: "tanque", rotulo: "Tanque", tipo: "texto" },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["Em andamento", "Atrasado", "Concluído"] },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
  {
    caminho: "navios",
    grupo: "NFC",
    titulo: "Navios",
    descricao: "Todos os navios, de NFC e de concentrado (FCOJ), com o status. Clique no navio para ver os tanques e o concentrado dele.",
    api: "/paginas/navios",
    impressao: "deitado",
    semColetor: true,
    linkDaLinha: (l) => `/paginas/navios/${encodeURIComponent(String(l.navio))}`,
    colunas: [
      { chave: "navio", rotulo: "Navio e viagem", principal: true },
      { chave: "produto", rotulo: "Produto" },
      { chave: "status", rotulo: "Status", formato: "situacao" },
      { chave: "tanques_nfc", rotulo: "Tanques NFC" },
      { chave: "pendentes_nfc", rotulo: "Pendentes NFC" },
      { chave: "embarques_fcoj", rotulo: "Embarques FCOJ" },
      { chave: "pendentes_fcoj", rotulo: "Pendentes FCOJ" },
      { chave: "nao_ok", rotulo: "Não ok" },
      { chave: "desvios_abertos", rotulo: "Desvios abertos" },
      { chave: "testes_abertos", rotulo: "TAB/Coliformes/Howard abertos" },
      { chave: "ultima_data", rotulo: "Última data", formato: "data" },
    ],
    filtros: [
      { chave: "navio", rotulo: "Navio", tipo: "texto", dica: "parte do nome" },
      { chave: "produto", rotulo: "Produto", tipo: "opcoes", opcoes: ["NFC", "FCOJ"] },
      { chave: "status", rotulo: "Status", tipo: "opcoes", opcoes: ["Em andamento", "Atrasado", "Concluído"] },
      { chave: "data_de", rotulo: "Última data de", tipo: "data" },
      { chave: "data_ate", rotulo: "Última data até", tipo: "data" },
      { chave: "digitados_hoje", rotulo: "Digitados hoje", tipo: "alternar", rotulos: { true: "Sim" } },
    ],
  },
];
