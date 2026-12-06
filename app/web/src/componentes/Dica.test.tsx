import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import BotaoIcone from "./BotaoIcone";
import Dica from "./Dica";

describe("Dica", () => {
  it("abre no foco do teclado e fecha ao sair", async () => {
    render(
      <Dica texto="Baixa o Excel">
        <button>Exportar</button>
      </Dica>,
    );
    const dica = screen.getByRole("tooltip", { hidden: true });
    expect(dica).not.toBeVisible();
    await userEvent.tab();
    expect(screen.getByRole("button", { name: "Exportar" })).toHaveFocus();
    expect(screen.getByRole("tooltip")).toBeVisible();
    await userEvent.tab();
    expect(screen.getByRole("tooltip", { hidden: true })).not.toBeVisible();
  });

  it("abre com o mouse e fecha ao tirar o mouse", async () => {
    render(
      <Dica texto="Vai para a Lixeira">
        <button>Excluir</button>
      </Dica>,
    );
    await userEvent.hover(screen.getByRole("button", { name: "Excluir" }));
    expect(screen.getByRole("tooltip")).toHaveTextContent("Vai para a Lixeira");
    await userEvent.unhover(screen.getByRole("button", { name: "Excluir" }));
    expect(screen.getByRole("tooltip", { hidden: true })).not.toBeVisible();
  });

  it("liga o botão à dica por aria-describedby", () => {
    render(
      <Dica texto="Explica">
        <button>Ação</button>
      </Dica>,
    );
    const botao = screen.getByRole("button", { name: "Ação" });
    const dica = screen.getByRole("tooltip", { hidden: true });
    expect(botao).toHaveAttribute("aria-describedby", dica.id);
    expect(botao).toHaveAccessibleDescription("Explica");
  });

  it("Esc fecha a dica aberta", async () => {
    render(
      <Dica texto="Texto">
        <button>Ação</button>
      </Dica>,
    );
    await userEvent.tab();
    expect(screen.getByRole("tooltip")).toBeVisible();
    await userEvent.keyboard("{Escape}");
    expect(screen.getByRole("tooltip", { hidden: true })).not.toBeVisible();
  });

  it("<script> no texto aparece como texto, não vira elemento", () => {
    const { container } = render(
      <Dica texto={"<script>window.__x=1</script>"}>
        <button>Ação</button>
      </Dica>,
    );
    expect(container.querySelector("script")).toBeNull();
    expect(screen.getByRole("tooltip", { hidden: true }).textContent).toBe("<script>window.__x=1</script>");
    expect((window as unknown as { __x?: number }).__x).toBeUndefined();
  });
});

describe("BotaoIcone", () => {
  it("usa o rótulo como nome acessível e como dica", async () => {
    render(
      <BotaoIcone rotulo="Baixa o Excel com o filtro atual">
        <svg aria-hidden="true" />
      </BotaoIcone>,
    );
    const botao = screen.getByRole("button", { name: "Baixa o Excel com o filtro atual" });
    expect(botao).toHaveClass("botao-icone");
    expect(botao).toHaveAttribute("type", "button");
    await userEvent.hover(botao);
    expect(screen.getByRole("tooltip")).toHaveTextContent("Baixa o Excel com o filtro atual");
  });

  it("sem rotulo não compila", () => {
    // @ts-expect-error rotulo é obrigatório
    const el = <BotaoIcone>x</BotaoIcone>;
    expect(el).toBeTruthy();
  });

  it("S13: botão desligado recebe foco, abre a dica no teclado e o clique não faz nada", async () => {
    const aoClicar = vi.fn();
    render(
      <Dica texto="Sem mudança para salvar">
        <button type="button" disabled onClick={aoClicar}>Salvar</button>
      </Dica>,
    );
    const botao = screen.getByRole("button", { name: "Salvar" });
    expect(botao).toHaveAttribute("aria-disabled", "true");
    expect(botao).not.toBeDisabled();
    await userEvent.tab();
    expect(botao).toHaveFocus();
    expect(screen.getByRole("tooltip")).toBeVisible();
    await userEvent.click(botao);
    await userEvent.keyboard("{Enter}");
    expect(aoClicar).not.toHaveBeenCalled();
  });

  it("S13: botão ligado continua comum (sem aria-disabled) e clica", async () => {
    const aoClicar = vi.fn();
    render(
      <Dica texto="Salva">
        <button type="button" onClick={aoClicar}>Salvar</button>
      </Dica>,
    );
    const botao = screen.getByRole("button", { name: "Salvar" });
    expect(botao).not.toHaveAttribute("aria-disabled");
    await userEvent.click(botao);
    expect(aoClicar).toHaveBeenCalledTimes(1);
  });
});
