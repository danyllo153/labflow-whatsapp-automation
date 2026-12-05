/**
 * Datas na TELA (CT-A2). Só exibição: o que vai para a API, o `input type=date`, a ordenação,
 * os filtros, o Excel/CSV e os laudos continuam com a data ISO (AAAA-MM-DD).
 * Fuso sempre America/Sao_Paulo. Data pura (AAAA-MM-DD) é lida como data local: nunca passa por UTC.
 */

const VAZIO = "—";
const FUSO = "America/Sao_Paulo";

const JA_BR = /^\d{2}\/\d{2}\/\d{4}/;
const PURA = /^(\d{4})-(\d{2})-(\d{2})$/;
// AAAA-MM-DD seguido de hora (T ou espaço), com ou sem segundos/fração; fuso opcional (Z, +03:00, -0300)
const COM_HORA = /^(\d{4})-(\d{2})-(\d{2})[T ](\d{2}):(\d{2})(?::\d{2}(?:\.\d+)?)?\s*(Z|[+-]\d{2}(?::?\d{2})?)?$/i;

function diaValido(a: string, m: string, d: string): boolean {
  const mes = Number(m);
  const dia = Number(d);
  if (mes < 1 || mes > 12 || dia < 1) return false;
  const ultimo = new Date(Date.UTC(Number(a), mes, 0)).getUTCDate();
  return dia <= ultimo;
}

function partesEmSaoPaulo(instante: Date): { dia: string; mes: string; ano: string; hora: string; minuto: string } {
  const p = Object.fromEntries(
    new Intl.DateTimeFormat("pt-BR", {
      timeZone: FUSO,
      day: "2-digit",
      month: "2-digit",
      year: "numeric",
      hour: "2-digit",
      minute: "2-digit",
      hourCycle: "h23",
    })
      .formatToParts(instante)
      .map((x) => [x.type, x.value]),
  );
  return { dia: p.day, mes: p.month, ano: p.year, hora: p.hour, minuto: p.minute };
}

type Valor = string | Date | null | undefined;

interface Lido {
  dia: string;
  mes: string;
  ano: string;
  hora?: string;
  minuto?: string;
}

/** Lê o valor sem nunca passar a data pura por UTC; `null` se for vazio ou inválido. */
function ler(valor: Valor): Lido | null | "ja-br" {
  if (valor === null || valor === undefined) return null;
  if (valor instanceof Date) {
    if (Number.isNaN(valor.getTime())) return null;
    const p = partesEmSaoPaulo(valor);
    return { dia: p.dia, mes: p.mes, ano: p.ano, hora: p.hora, minuto: p.minuto };
  }
  const t = String(valor).trim();
  if (!t) return null;
  if (JA_BR.test(t)) return "ja-br";
  const pura = PURA.exec(t);
  if (pura) return diaValido(pura[1], pura[2], pura[3]) ? { ano: pura[1], mes: pura[2], dia: pura[3] } : null;
  const c = COM_HORA.exec(t);
  if (c) {
    if (!diaValido(c[1], c[2], c[3]) || Number(c[4]) > 23 || Number(c[5]) > 59) return null;
    if (c[6]) {
      const instante = new Date(t.replace(" ", "T"));
      if (Number.isNaN(instante.getTime())) return null;
      const p = partesEmSaoPaulo(instante);
      return { dia: p.dia, mes: p.mes, ano: p.ano, hora: p.hora, minuto: p.minuto };
    }
    return { ano: c[1], mes: c[2], dia: c[3], hora: c[4], minuto: c[5] }; // sem fuso: já é o horário local
  }
  return null;
}

/** 2026-12-05 → 05/12/2026. Vazio ou inválido → "—"; texto que já está em dd/mm/aaaa passa igual. */
export function formatarData(valor: Valor): string {
  const l = ler(valor);
  if (l === "ja-br") return String(valor).trim().slice(0, 10);
  return l ? `${l.dia}/${l.mes}/${l.ano}` : VAZIO;
}

/** 2026-12-05T17:30:00Z → 05/12/2026 14:30 (São Paulo). Só data (sem hora) → só a data. */
export function formatarDataHora(valor: Valor): string {
  const l = ler(valor);
  if (l === "ja-br") return String(valor).trim();
  if (!l) return VAZIO;
  return l.hora === undefined ? `${l.dia}/${l.mes}/${l.ano}` : `${l.dia}/${l.mes}/${l.ano} ${l.hora}:${l.minuto}`;
}

/** 05/12 — só para eixo de gráfico e legenda curta. */
export function formatarDiaMes(valor: Valor): string {
  const l = ler(valor);
  if (l === "ja-br") return String(valor).trim().slice(0, 5);
  return l ? `${l.dia}/${l.mes}` : VAZIO;
}
