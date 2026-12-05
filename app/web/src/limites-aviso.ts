/**
 * Aviso antes de salvar resultado fora do limite (CT-C6, S5). Só PERGUNTA, nunca bloqueia: "C.T 48h = 25: acima da ação (20).
 * Salvar mesmo assim?". Vale para o alerta e para a ação do limite VIGENTE; sem limite cadastrado não pergunta nada.
 * A comparação segue a regra que o servidor usa para pintar a situação: "<N" nunca passa de limite; ">N" já passa de um
 * limite que seja N (igual conta); número exato só passa se for MAIOR que o limite (igual não passa).
 */
export interface LimiteDoDia {
  alerta: number | null;
  acao: number | null;
}

export type ForaDoLimite = "acao" | "alerta" | null;

const LEITURA = /^([<>]?)\s*(\d+(?:[.,]\d+)?)$/;

export function foraDoLimite(texto: string, limite: LimiteDoDia | null | undefined): ForaDoLimite {
  const m = LEITURA.exec(texto.trim());
  if (!m || !limite) return null;
  const [, sinal, numero] = m;
  const valor = Number(numero.replace(",", "."));
  if (sinal === "<") return null; // "<10" nunca dispara
  const passa = (l: number | null) => l !== null && (sinal === ">" ? valor >= l : valor > l);
  if (passa(limite.acao)) return "acao";
  if (passa(limite.alerta)) return "alerta";
  return null;
}

const numero = (n: number) => String(n).replace(".", ",");

/** O texto da pergunta, ou null se não há o que perguntar. `nomeAcao` é "ação" (Tanquinho) ou "limite" (Swab SRK). */
export function perguntaDeLimite(rotulo: string, texto: string, limite: LimiteDoDia | null | undefined, nomeAcao = "ação"): string | null {
  const fora = foraDoLimite(texto, limite);
  if (!fora || !limite) return null;
  const m = LEITURA.exec(texto.trim()) as RegExpExecArray;
  const valor = `${m[1]}${numero(Number(m[2].replace(",", ".")))}`;
  const acima = fora === "acao" ? `acima ${nomeAcao === "limite" ? "do limite" : "da ação"} (${numero(limite.acao as number)})` : `acima do alerta (${numero(limite.alerta as number)})`;
  return `${rotulo} = ${valor}: ${acima}. Salvar mesmo assim?`;
}
