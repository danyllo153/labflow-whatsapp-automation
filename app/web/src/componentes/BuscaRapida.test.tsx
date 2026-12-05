import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest";

import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import BuscaRapida, { CHAVE_ULTIMA_BUSCA } from "./BuscaRapida";

const ACHADO = { tipo: "Navio", titulo: "O.ALFA 7", detalhe: "Destino PORTO TESTE", caminho: "/paginas/navios/O.ALFA 7", situacao: null };

function abrir() {
  servidorFalso({
    "GET /me": () => ({ status: 200, corpo: ANA }),
    "GET /busca?q=alfa": () => ({ status: 200, corpo: [ACHADO] }),
  });
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <BuscaRapida />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
}

beforeEach(() => window.localStorage.clear());
afterEach(() => vi.unstubAllGlobals());

describe("Busca do topo: lembra a última busca neste PC (S9)", () => {
  it("guarda só o texto ao abrir um achado e oferece de novo ao reabrir; Limpar apaga", async () => {
    abrir();
    const campo = await screen.findByRole("searchbox");
    await userEvent.type(campo, "alfa");
    await userEvent.click(await screen.findByRole("button", { name: /O\.ALFA 7/ }));
    expect(window.localStorage.getItem(CHAVE_ULTIMA_BUSCA)).toBe("alfa");

    await userEvent.click(campo);
    expect(await screen.findByText("Última busca neste PC")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /alfa/ }));
    expect(campo).toHaveValue("alfa");

    await userEvent.clear(campo);
    await userEvent.click(await screen.findByRole("button", { name: "Limpar a última busca" }));
    expect(window.localStorage.getItem(CHAVE_ULTIMA_BUSCA)).toBeNull();
    expect(screen.queryByText("Última busca neste PC")).not.toBeInTheDocument();
  });

  it("a última busca sobrevive a uma nova abertura da tela", async () => {
    window.localStorage.setItem(CHAVE_ULTIMA_BUSCA, "alfa");
    abrir();
    await userEvent.click(await screen.findByRole("searchbox"));
    expect(await screen.findByRole("button", { name: /alfa/ })).toBeInTheDocument();
  });
});
