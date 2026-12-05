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
