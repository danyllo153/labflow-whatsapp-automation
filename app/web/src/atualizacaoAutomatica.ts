import { useEffect } from "react";

/**
 * Atualização automática que respeita a aba (leva 3 de desempenho): com a aba escondida ou o navegador minimizado, o
 * tique do relógio não busca nada; ao voltar à aba, busca uma vez só (se algum tique foi pulado), em vez de acumular.
 * Devolve a função que desliga o relógio e o ouvinte. O primeiro carregamento (ao abrir a tela) é de quem chama.
 */
export function agendarAtualizacao(atualizar: () => void, intervaloMs: number): () => void {
  let pulou = false;
  const escondida = () => typeof document !== "undefined" && document.hidden;
  const relogio = window.setInterval(() => {
    if (escondida()) {
      pulou = true;
      return;
    }
    atualizar();
  }, intervaloMs);
  const aoMudarDeAba = () => {
    if (!escondida() && pulou) {
      pulou = false;
      atualizar();
    }
  };
  document.addEventListener("visibilitychange", aoMudarDeAba);
  return () => {
    window.clearInterval(relogio);
    document.removeEventListener("visibilitychange", aoMudarDeAba);
  };
}

/** Carrega ao abrir (e sempre que `carregar` mudar) e depois a cada `intervaloMs`, pausando com a aba escondida. */
export function useAtualizacaoAutomatica(carregar: () => void | Promise<unknown>, intervaloMs: number, ativo = true): void {
  useEffect(() => {
    if (!ativo) return;
    void carregar();
    return agendarAtualizacao(() => void carregar(), intervaloMs);
  }, [carregar, intervaloMs, ativo]);
}
