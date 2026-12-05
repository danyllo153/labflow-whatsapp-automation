/** Tipos das telas de Navios (N06/N07/N15). Tudo que vem da API (texto de PDF, nome de destino) só entra na tela como texto. */
import { formatarData as formatarDataBr, formatarDataHora } from "../../datas";

export interface ViagemResumo {
  id: number;
  navio_id: number;
  navio: string;
  navio_ativo: boolean;
  viagem: string;
  destino: string | null;
  situacao: "em andamento" | "encerrada";
  revisao: number | null;
  data_revisao: string | null;
  amostras: number;
  coletadas: number;
  analisadas: number;
  /** S10: o que falta fazer, calculado no servidor ('faltam 3 coletas', 'Concluída'). */
  proxima_acao?: string;
}

export interface NavioLista {
  id: number;
  nome: string;
  ativo: boolean;
}

/** Nome de navio NOVO nunca leva a viagem: a viagem vem da revisão (o servidor repete a regra, com a mesma mensagem). */
export const MSG_NOME_COM_VIAGEM = "O nome do navio não leva a viagem: escolha o navio da lista e digite a viagem no campo Viagem.";
export const nomeLevaViagem = (nome: string): boolean => /\d$/.test(nome.trim());

export interface DestinoCadastro {
  id: number;
  nome: string;
  cor: string;
  grupo: string | null;
  tab_individual: boolean;
  ativo: boolean;
  exige_howard: boolean;
}

export interface TanqueEditavel {
  chave: number; // só para o React
  tq_navio: string;
  ton: number | null;
  loads: string[];
  item: string | null;
  itens: string[]; // todos os itens lidos, com sufixo ("2548 SCL")
  tts: string[];
  destino: string | null;
  fase: number | null;
  linha: string | null;
  origens: string[];
  vazio: boolean;
  posicao: Record<string, number> | null;
}

export interface Leitura {
  navio_lido: string | null;
  navio_id: number | null;
  viagem: string | null;
  viagem_existente: { id: number; situacao: string } | null;
  data: string | null;
  numero: number | null;
  tanques: Omit<TanqueEditavel, "chave">[];
  avisos: string[];
}

export interface NovoDestino {
  nome: string;
  cor: string;
  grupo: string | null;
  tab_individual: boolean;
}

export interface TanqueMontado {
  codigo: string;
  vazio: boolean;
  produto: string | null;
  ton: number | null;
  item: string | null;
  tts: string[];
  destino: string | null;
  destino_id: number | null;
  destino_cor: string | null;
  extras: string[];
  amostras: { analise: string; numero: number; total: number }[];
}

export interface QuadroTT {
  coletados: { tt: string; tipo: string; id: number; tanques: string[]; data: string | null }[];
  faltando: { tt: string; tanques: string[] }[];
}

export interface Montagem {
  tanques: TanqueMontado[];
  total_amostras: number;
  tt: QuadroTT;
  compostas_sugeridas: string[][];
  destinos_desconhecidos: string[];
  avisos: string[];
  comparacao?: Comparacao;
}

export interface Comparacao {
  numero_atual?: number;
  entram: string[];
  saem: string[];
  mudam: { tanque: string; campos: Record<string, [unknown, unknown]> }[];
  saem_com_coleta: string[];
}

export const COR = /^#[0-9A-Fa-f]{6}$/;
export const corSegura = (c: string | null | undefined): string | undefined => (c && COR.test(c) ? c : undefined);

export function formatarData(iso: string | null | undefined): string {
  return iso ? formatarDataBr(iso) : "";
}

export function formatarQuando(iso: string): string {
  return Number.isNaN(new Date(iso).getTime()) ? iso : formatarDataHora(iso);
}

/** Mesma chave que o servidor usa para casar o destino da folha com o cadastro: sem caixa e sem - _ ou espaço repetido. */
export const chaveDestino = (t: string | null | undefined): string => (t ?? "").trim().replace(/[-_\s]+/g, " ").toLocaleLowerCase("pt-BR");
