import { act, render } from "@testing-library/react";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { useAtualizacaoAutomatica } from "./atualizacaoAutomatica";

function Tela({ carregar, ativo = true }: { carregar: () => void; ativo?: boolean }) {
  useAtualizacaoAutomatica(carregar, 1000, ativo);
  return null;
}

function aba(escondida: boolean) {
  Object.defineProperty(document, "hidden", { configurable: true, get: () => escondida });
  document.dispatchEvent(new Event("visibilitychange"));
}

describe("useAtualizacaoAutomatica", () => {
  beforeEach(() => {
    vi.useFakeTimers();
    aba(false);
  });
  afterEach(() => {
    aba(false);
    vi.useRealTimers();
  });

  it("carrega ao abrir e a cada intervalo com a aba à vista", () => {
    const carregar = vi.fn();
    render(<Tela carregar={carregar} />);
    expect(carregar).toHaveBeenCalledTimes(1);
    act(() => void vi.advanceTimersByTime(3000));
    expect(carregar).toHaveBeenCalledTimes(4);
  });

  it("com a aba escondida não busca nada; ao voltar busca uma vez só", () => {
    const carregar = vi.fn();
    render(<Tela carregar={carregar} />);
    expect(carregar).toHaveBeenCalledTimes(1);
    aba(true);
    act(() => void vi.advanceTimersByTime(5000)); // cinco tiques pulados
    expect(carregar).toHaveBeenCalledTimes(1);
    aba(false);
    expect(carregar).toHaveBeenCalledTimes(2); // uma busca ao voltar, não cinco
    act(() => void vi.advanceTimersByTime(1000));
    expect(carregar).toHaveBeenCalledTimes(3); // e o relógio segue normal
  });

  it("se a aba nunca ficou escondida, voltar a ela não busca de novo", () => {
    const carregar = vi.fn();
    render(<Tela carregar={carregar} />);
    aba(true);
    aba(false);
    expect(carregar).toHaveBeenCalledTimes(1);
  });

  it("ao sair da tela, desliga o relógio e o ouvinte", () => {
    const carregar = vi.fn();
    const { unmount } = render(<Tela carregar={carregar} />);
    unmount();
    aba(true);
    act(() => void vi.advanceTimersByTime(5000));
    aba(false);
    expect(carregar).toHaveBeenCalledTimes(1);
  });

  it("inativo (ativo=false) não carrega nem agenda", () => {
    const carregar = vi.fn();
    render(<Tela carregar={carregar} ativo={false} />);
    act(() => void vi.advanceTimersByTime(3000));
    expect(carregar).not.toHaveBeenCalled();
  });
});
