import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { Link, MemoryRouter, Route, Routes } from "react-router-dom";
import { describe, expect, it } from "vitest";

import BotaoVoltar, { paginaMae } from "./BotaoVoltar";

const f = { v7_startTransition: true, v7_relativeSplatPath: true };
function Telas({ inicial }: { inicial: string }) {
  return (
    <MemoryRouter initialEntries={[inicial]} future={f}>
      <BotaoVoltar />
      <Routes>
        <Route path="/" element={<p>Início <Link to="/analises/drops">ir</Link></p>} />
        <Route path="/navios" element={<p>Lista de navios</p>} />
        <Route path="/analises/drops" element={<p>Drops <Link to="/navios/viagem/5">viagem</Link></p>} />
        <Route path="/navios/viagem/:id" element={<p>Viagem</p>} />
      </Routes>
    </MemoryRouter>
  );
}

describe("botão Voltar", () => {
  it("não aparece no início", () => {
    render(<Telas inicial="/" />);
    expect(screen.queryByRole("button", { name: /Voltar/ })).toBeNull();
  });
  it("volta para a página anterior do histórico", async () => {
    render(<Telas inicial="/" />);
    await userEvent.click(screen.getByText("ir"));
    await userEvent.click(screen.getByText("viagem"));
    expect(screen.getByText("Viagem")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Voltar/ }));
    expect(screen.getByText(/^Drops/)).toBeInTheDocument();
  });
  it("sem histórico vai para a página-mãe (viagem volta para Navios)", async () => {
    render(<Telas inicial="/navios/viagem/5" />);
    await userEvent.click(screen.getByRole("button", { name: /Voltar/ }));
    expect(screen.getByText("Lista de navios")).toBeInTheDocument();
  });
  it("páginas-mãe conhecidas", () => {
    expect(paginaMae("/paginas/coletas/9")).toBe("/paginas/coletas");
    expect(paginaMae("/conta/senha")).toBe("/conta");
    expect(paginaMae("/analises/embarque-fcoj")).toBe("/paginas");
    expect(paginaMae("/paginas/coletas")).toBe("/paginas");
  });
});
