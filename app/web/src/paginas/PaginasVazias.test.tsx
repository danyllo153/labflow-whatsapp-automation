import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import EmBreve from "./EmBreve";
import NaoEncontrada from "./NaoEncontrada";

/** V12: telas quase vazias (Assistente "em breve" e "página não encontrada") com o botão grande "Voltar ao Início". */
function abrir(elemento: JSX.Element) {
  render(
    <MemoryRouter initialEntries={["/qualquer-coisa"]}>
      <Routes>
        <Route path="/" element={<p>Tela do Início</p>} />
        <Route path="/qualquer-coisa" element={elemento} />
      </Routes>
    </MemoryRouter>,
  );
}

describe("Telas quase vazias (V12)", () => {
  it("Página não encontrada: o botão grande leva para o Início", async () => {
    abrir(<NaoEncontrada />);
    const botao = screen.getByRole("link", { name: "Voltar ao Início" });
    expect(botao).toHaveClass("botao-principal", "botao-grande");
    expect(botao).toHaveAttribute("href", "/");
    await userEvent.click(botao);
    expect(await screen.findByText("Tela do Início")).toBeInTheDocument();
  });

  it("Assistente (em breve): o botão grande leva para o Início", async () => {
    abrir(<EmBreve item={{ caminho: "/assistente", rotulo: "Assistente", tarefa: "T9" } as never} />);
    expect(screen.getByRole("heading", { level: 1, name: "Assistente" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("link", { name: "Voltar ao Início" }));
    expect(await screen.findByText("Tela do Início")).toBeInTheDocument();
  });
});
