import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const COLETOR = { ...ANA, cargo: "Coletor", pode: ["ver_paginas", "registrar_coleta"] };
const CONSULTOR = { ...ANA, cargo: "Consultor", pode: ["ver_paginas"] };
const a = { id: 1, nome: "DESTINO A", cor: "#2e9e5b", grupo: "EUA", tab_individual: false, ativo: true, exige_howard: true };

function abrir(lista: unknown[] = [], rotas: Parameters<typeof servidorFalso>[0] = {}, cargo = COLETOR) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: cargo }),
    "GET /navios/destinos": () => ({ status: 200, corpo: lista }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/navios/destinos"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Destinos (N16)", () => {
  it("nasce vazio e avisa", async () => {
    abrir();
    expect(await screen.findByText("Nenhum destino cadastrado ainda.")).toBeInTheDocument();
  });

  it("lista com as regras e mostra o nome como texto (sem HTML)", async () => {
    abrir([{ ...a, nome: "<b>DESTINO A</b>" }, { ...a, id: 2, nome: "DESTINO B", grupo: null, exige_howard: false, tab_individual: true, ativo: false }]);
    const lista = await screen.findByRole("region", { name: "Destinos cadastrados" });
    expect(await within(lista).findByText("<b>DESTINO A</b>")).toBeInTheDocument();
    expect(lista.querySelector("b")).toBeNull();
    expect(within(lista).getByText("Howard")).toBeInTheDocument();
    expect(within(lista).getByText("TAB individual")).toBeInTheDocument();
    expect(within(lista).getByText("Desativado")).toBeInTheDocument();
  });

  it("cadastra e manda nome, cor, grupo e regra para a API", async () => {
    const api = abrir([], { "POST /navios/destinos": () => ({ status: 201, corpo: [a] }) });
    const form = await screen.findByRole("form", { name: "Novo destino" });
    await userEvent.type(within(form).getByLabelText("Nome"), "DESTINO A");
    await userEvent.type(within(form).getByLabelText(/Grupo/), "EUA");
    await userEvent.click(within(form).getByRole("button", { name: "Cor #2f6fd0" }));
    await userEvent.click(within(form).getByLabelText(/TAB individual/));
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar" }));
    expect(await screen.findByText("Destino cadastrado.")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /navios/destinos")?.corpo).toEqual({
      nome: "DESTINO A",
      cor: "#2f6fd0",
      grupo: "EUA",
      tab_individual: true,
    });
  });

  it("recusa nome com < antes de chamar a API", async () => {
    const api = abrir();
    const form = await screen.findByRole("form", { name: "Novo destino" });
    await userEvent.type(within(form).getByLabelText("Nome"), "<script>x</script>");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("sem os sinais");
    expect(api.vezes("POST /navios/destinos")).toBe(0);
  });

  it("edita um destino existente", async () => {
    const api = abrir([a], { "PUT /navios/destinos/1": () => ({ status: 200, corpo: [{ ...a, nome: "DESTINO B" }] }) });
    await userEvent.click(await screen.findByRole("button", { name: "Editar DESTINO A" }));
    const form = screen.getByRole("form", { name: "Editar destino" });
    await userEvent.clear(within(form).getByLabelText("Nome"));
    await userEvent.type(within(form).getByLabelText("Nome"), "DESTINO B");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText("Destino atualizado.")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "PUT /navios/destinos/1")?.corpo).toMatchObject({ nome: "DESTINO B", cor: "#2e9e5b" });
  });

  it("desativa pelo botão", async () => {
    const api = abrir([a], { "PUT /navios/destinos/1/ativo": () => ({ status: 200, corpo: [{ ...a, ativo: false }] }) });
    await userEvent.click(await screen.findByRole("button", { name: "Desativar DESTINO A" }));
    expect(await screen.findByText("Destino desativado.")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "PUT /navios/destinos/1/ativo")?.corpo).toEqual({ ativo: false });
  });

  it("quem só lê vê a lista e nenhum botão de escrever", async () => {
    abrir([a], {}, CONSULTOR);
    expect(await screen.findByText("DESTINO A")).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Novo destino" })).toBeNull();
    expect(screen.queryByRole("button", { name: /Desativar|Editar/ })).toBeNull();
  });
});
