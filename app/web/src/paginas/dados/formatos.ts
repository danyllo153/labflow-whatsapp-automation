/** Como cada valor aparece na tela e na impressão. Datas sempre em America/Sao_Paulo. */
import type { Formato } from "./definicoes";
import { formatarData, formatarDataHora } from "../../datas";

export function formatar(valor: unknown, formato: Formato = "texto"): string {
  if (valor === null || valor === undefined || valor === "") return "";
  if (formato === "data" && typeof valor === "string") {
    return /^\d{4}-\d{2}-\d{2}/.test(valor) ? formatarData(valor.slice(0, 10)) : valor; // coluna de data pura: o dia que veio, sem fuso
  }
  if (formato === "dataHora" && typeof valor === "string") {
    return Number.isNaN(new Date(valor).getTime()) ? valor : formatarDataHora(valor); // valor estranho não derruba a tela
  }
  return String(valor);
}

/** Etiqueta de situação (07: Ok/Não ok nunca só pela cor; sempre o texto). */
export function classeDaSituacao(situacao: string): string {
  if (["Ok", "Negativo", "Não confirmado", "Repetição ok", "Concluído"].includes(situacao)) return "etiqueta etiqueta-ok";
  if (["Não ok", "Atrasado", "Positivo", "Confirmado", "Repetição não ok"].includes(situacao)) return "etiqueta etiqueta-nao-ok";
  if (situacao === "Vence hoje" || situacao === "Em andamento") return "etiqueta etiqueta-pendente";
  return "etiqueta etiqueta-neutra";
}

/** Só o texto mostrado: "Vence hoje" aparece como "De hoje"; o valor que vai para a API e para o filtro continua o mesmo. */
export function rotuloDaSituacao(situacao: string): string {
  return situacao === "Vence hoje" ? "De hoje" : situacao;
}
