import type { Pendencia } from "./BlocosDePendencias";
import { destinoDe } from "./CartaoAgora";

/**
 * "Registrar agora" do Início (S1): o link da tela certa já com o load na URL (?load=). O link só ABRE e preenche; quem
 * grava é a pessoa, na tela de destino. Item sem load na referência (tanque, água) abre a mesma tela de sempre.
 */

/** O número do load na referência da pendência ("Load 90008 · lote 4" -> "90008"); sem load, null. */
export function loadDe(p: Pendencia): string | null {
  const m = /\bLoad\s+([0-9A-Za-z][0-9A-Za-z.-]{0,19})/i.exec(p.referencia);
  return m ? m[1] : null;
}

/** Desvio e item sem tela própria não têm "Registrar agora". */
export function caminhoRegistrar(p: Pendencia, grupo: Pendencia[] = [p]): string | null {
  if (p.bloco === "Desvios") return null;
  const { caminho } = destinoDe(p, grupo);
  if (caminho === "/paginas") return null;
  const load = loadDe(p);
  if (!load) return caminho;
  const [base, consulta = ""] = caminho.split("?");
  const params = new URLSearchParams(consulta);
  params.set("load", load);
  return `${base}?${params.toString()}`;
}
