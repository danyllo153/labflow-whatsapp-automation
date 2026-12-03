import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, cargo: "Analista", pode: ["ver_paginas", "registrar_analise"] };
const FABRICAS = ["FTX", "FTY"];
const um = { id: 1, apelido: "CIDADE TESTE", fabrica: "FTX", criado_por: "Ana Teste", criado_em: "03/12/2026 10:00" };

function abrir(apelidos: unknown[] = [], rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: ANALISTA }),
    "GET /admin/fabrica-apelidos": () => ({ status: 200, corpo: { apelidos, fabricas: FABRICAS } }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/admin/fabrica-apelidos"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Apelidos de fábrica", () => {
  it("nasce vazio e explica de onde vêm", async () => {
    abrir();
    expect(await screen.findByText(/Nenhum apelido ainda/)).toBeInTheDocument();
  });

  it("lista o apelido com a fábrica, e o texto entra como texto (sem HTML)", async () => {
    abrir([{ ...um, apelido: "<b>CIDADE</b>" }]);
    expect(await screen.findByText("<b>CIDADE</b>")).toBeInTheDocument();
    const lista = screen.getByRole("region", { name: "Apelidos cadastrados" });
    expect(lista.querySelector("b")).toBeNull();
    expect(within(lista).getByLabelText("Fábrica para <b>CIDADE</b>")).toHaveValue("FTX");
  });

  it("troca a fábrica de um apelido", async () => {
    const api = abrir([um], { "PUT /admin/fabrica-apelidos/1": () => ({ status: 200, corpo: { apelidos: [{ ...um, fabrica: "FTY" }], fabricas: FABRICAS } }) });
    await userEvent.selectOptions(await screen.findByLabelText("Fábrica para CIDADE TESTE"), "FTY");
    expect(await screen.findByText(/agora entra como FTY/)).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "PUT /admin/fabrica-apelidos/1")?.corpo).toEqual({ fabrica: "FTY" });
    expect(screen.getByLabelText("Fábrica para CIDADE TESTE")).toHaveValue("FTY");
  });

  it("remove o apelido", async () => {
    const api = abrir([um], { "DELETE /admin/fabrica-apelidos/1": () => ({ status: 200, corpo: { apelidos: [], fabricas: FABRICAS } }) });
    await userEvent.click(await screen.findByRole("button", { name: "Remover o apelido CIDADE TESTE" }));
    expect(await screen.findByText(/removido/)).toBeInTheDocument();
    expect(api.vezes("DELETE /admin/fabrica-apelidos/1")).toBe(1);
    expect(screen.getByText(/Nenhum apelido ainda/)).toBeInTheDocument();
  });

  it("mostra o erro da API", async () => {
    abrir([um], { "PUT /admin/fabrica-apelidos/1": () => ({ status: 422, corpo: { detail: "Escolha uma fábrica do cadastro." } }) });
    await userEvent.selectOptions(await screen.findByLabelText("Fábrica para CIDADE TESTE"), "FTY");
    expect(await screen.findByRole("alert")).toHaveTextContent("Escolha uma fábrica do cadastro.");
  });
});
