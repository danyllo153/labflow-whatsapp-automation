/**
 * Data e hora no modelo do Brasil (DD/MM/AAAA e 24 h), igual em qualquer Windows e navegador.
 * O campo nativo (type="date") segue o idioma do navegador: num PC em inglês aparece MM/DD/AAAA. Por isso a tela
 * usa um campo de texto com máscara; o que vai para a API continua ISO (AAAA-MM-DD e HH:MM).
 */

/** Deixa só os dígitos e põe as barras: "2512" -> "25/12", "25122026" -> "25/12/2026". */
export function mascararData(texto: string): string {
  const d = texto.replace(/\D/g, "").slice(0, 8);
  if (d.length <= 2) return d;
  if (d.length <= 4) return `${d.slice(0, 2)}/${d.slice(2)}`;
  return `${d.slice(0, 2)}/${d.slice(2, 4)}/${d.slice(4)}`;
}

/** "25/12/2026" -> "2026-12-25"; texto incompleto ou data que não existe (31/02) -> "". */
export function dataParaIso(texto: string): string {
  const m = /^(\d{2})\/(\d{2})\/(\d{4})$/.exec(texto);
  if (!m) return "";
  const [, dia, mes, ano] = m;
  const d = new Date(Date.UTC(Number(ano), Number(mes) - 1, Number(dia)));
  if (d.getUTCFullYear() !== Number(ano) || d.getUTCMonth() !== Number(mes) - 1 || d.getUTCDate() !== Number(dia)) return "";
  if (Number(ano) < 1900) return "";
  return `${ano}-${mes}-${dia}`;
}

/** "2026-12-25" (ou começo de um timestamp ISO) -> "25/12/2026"; vazio ou fora do padrão -> "". */
export function isoParaData(iso: string | null | undefined): string {
  const m = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso ?? "");
  return m ? `${m[3]}/${m[2]}/${m[1]}` : "";
}

/** Máscara de hora em 24 h: "0830" -> "08:30". */
export function mascararHora(texto: string): string {
  const d = texto.replace(/\D/g, "").slice(0, 4);
  return d.length <= 2 ? d : `${d.slice(0, 2)}:${d.slice(2)}`;
}

/** "08:30" -> "08:30"; incompleto ou fora de 00:00 a 23:59 -> "". Aceita "08:30:00" vindo da API. */
export function horaParaIso(texto: string): string {
  const m = /^(\d{2}):(\d{2})/.exec(texto);
  if (!m || Number(m[1]) > 23 || Number(m[2]) > 59) return "";
  return `${m[1]}:${m[2]}`;
}
