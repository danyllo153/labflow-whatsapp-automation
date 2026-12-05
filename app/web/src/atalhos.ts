import type { KeyboardEvent } from "react";

/**
 * Atalhos dos formulários de lançamento (S12): Tab segue a ordem da tela, Enter envia o formulário (cada formulário é um
 * <form onSubmit>) e Esc NÃO apaga o que foi digitado: o navegador limpa campos de busca com Esc, e aqui isso perderia o texto.
 */
export function naoApagarComEsc(e: KeyboardEvent<HTMLElement>) {
  if (e.key === "Escape") e.preventDefault();
}

/** O "?load=" do endereço (S1): só letras, números e "/", no máximo 40 caracteres; preenche o campo e nunca grava sozinho. */
export function loadDoEndereco(params: URLSearchParams, max = 40): string {
  return (params.get("load") ?? "").replace(/[^0-9A-Za-z/]/g, "").slice(0, max);
}

/**
 * Enter vai para a linha de baixo (como planilha): em listas onde se digita resultado linha por linha, cada campo leva
 * `data-col="<coluna>"` e o Enter pula para o MESMO campo (mesma coluna) da próxima linha, na ordem da tela. Shift+Enter volta
 * uma linha. Procura dentro do `[data-linhas]`, da tabela ou da lista mais próximo. Não grava nada.
 * Devolve true se tratou a tecla (o chamador não faz mais nada). Devolve false na última linha (Enter) para o chamador
 * manter o que já fazia: abrir a prévia, enviar o formulário ou lançar uma vez só. Outras teclas e Tab seguem normais.
 */
export function enterProximaLinha(e: KeyboardEvent<HTMLElement>): boolean {
  if (e.key !== "Enter" || e.ctrlKey || e.altKey || e.metaKey || e.nativeEvent.isComposing) return false;
  const campo = e.currentTarget;
  const col = campo.dataset.col;
  if (col === undefined) return false;
  const raiz = campo.closest("[data-linhas], table, ul") ?? campo.ownerDocument;
  const mesmos = Array.from(raiz.querySelectorAll<HTMLInputElement>("input[data-col]")).filter(
    (x) => x.dataset.col === col && !x.disabled && !x.hidden && x.type !== "checkbox",
  );
  const i = mesmos.indexOf(campo as HTMLInputElement);
  if (i < 0) return false;
  const alvo = mesmos[i + (e.shiftKey ? -1 : 1)];
  if (!alvo) {
    if (!e.shiftKey) return false; // última linha: o Enter faz o que já fazia
    e.preventDefault(); // Shift+Enter na primeira linha: fica onde está, sem enviar o formulário
    return true;
  }
  e.preventDefault();
  alvo.focus();
  alvo.select();
  return true;
}
