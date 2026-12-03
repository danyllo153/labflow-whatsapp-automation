import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";

const navio = (campos = {}) => ({ id: 1, nome: "NAVIO EXEMPLO", ativo: true, nomes_antigos: [], apelidos: [], viagens: 0, ...campos });

function abrir(lista: unknown[] = [navio()], rotas: Parameters<typeof servidorFalso>[0] = {}, caminho = "/navios/nossos") {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode: ["ver_paginas", "registrar_coleta"] } }),
    "GET /navios": () => ({ status: 200, corpo: lista }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Navios › Nossos navios (N03)", () => {
  it("o menu Navios fica no menu e leva ao cadastro", async () => {
    abrir([navio()], {}, "/navios");
    expect(await screen.findByRole("link", { name: "Nossos navios" })).toHaveAttribute("href", "/navios/nossos");
    expect(screen.getAllByRole("link", { name: "Navios" }).some((a) => a.getAttribute("href") === "/navios")).toBe(true);
  });

  it("lista os navios com nomes antigos e apelidos", async () => {
    abrir([navio({ nomes_antigos: [{ nome: "NAVIO ANTIGO", ate: "2026-11-30" }], apelidos: ["EXEMPLO"], viagens: 2 })]);
    const cartao = await screen.findByRole("region", { name: "Navio NAVIO EXEMPLO" });
    expect(cartao).toHaveTextContent("2 viagens");
    expect(cartao).toHaveTextContent("NAVIO ANTIGO (até 30/11/2026)");
    expect(cartao).toHaveTextContent("Apelidos: EXEMPLO");
  });

  it("cadastra um navio", async () => {
    const api = abrir([], { "POST /navios": () => ({ status: 201, corpo: navio() }) });
    const form = await screen.findByRole("form", { name: "Novo navio" });
    await userEvent.type(within(form).getByLabelText("Nome do navio"), "navio exemplo");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar navio" }));
    expect(api.chamadas.find((c) => c.rota === "POST /navios")?.corpo).toEqual({ nome: "navio exemplo" });
    expect(await screen.findByText("Navio NAVIO EXEMPLO cadastrado.")).toBeInTheDocument();
  });

  it("renomeia e mostra a recusa de nome repetido", async () => {
    const api = abrir([navio()], { "PATCH /navios/1": () => ({ status: 409, corpo: { detail: "Já existe um navio com esse nome." } }) });
    await userEvent.click(await screen.findByRole("button", { name: "Renomear" }));
    const form = screen.getByRole("form", { name: "Renomear NAVIO EXEMPLO" });
    await userEvent.clear(within(form).getByLabelText("Novo nome"));
    await userEvent.type(within(form).getByLabelText("Novo nome"), "Navio Teste");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar nome" }));
    expect(api.chamadas.find((c) => c.rota === "PATCH /navios/1")?.corpo).toEqual({ nome: "Navio Teste" });
    expect(await screen.findByRole("alert")).toHaveTextContent("Já existe um navio com esse nome.");
  });

  it("desativa o navio", async () => {
    const api = abrir([navio()], { "PATCH /navios/1": () => ({ status: 200, corpo: navio({ ativo: false }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Desativar" }));
    expect(api.chamadas.find((c) => c.rota === "PATCH /navios/1")?.corpo).toEqual({ ativo: false });
    expect(await screen.findByText("NAVIO EXEMPLO desativado.")).toBeInTheDocument();
  });

  it("Excluir revisão junto do Desativar: escolhe a viagem e confirma", async () => {
    const api = abrir([navio()], {
      "GET /navios/viagens?navio_id=1": () => ({ status: 200, corpo: [{ id: 7, viagem: "999" }] }),
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: [{ numero: 2, atual: true, data_revisao: "2027-01-05", coletas: 0 }, { numero: 1, atual: false, data_revisao: "2027-01-02", coletas: 0 }] }),
      "DELETE /navios/viagens/7/revisoes/1": () => ({ status: 200, corpo: {} }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Excluir revisão" }));
    await userEvent.selectOptions(await screen.findByLabelText("Viagem"), "7");
    await userEvent.click(await screen.findByRole("button", { name: "Excluir revisão 1" }));
    await userEvent.click(screen.getByRole("button", { name: "Sim, excluir" }));
    await waitFor(() => expect(api.chamadas.some((c) => c.rota === "DELETE /navios/viagens/7/revisoes/1")).toBe(true));
  });

  it("não deixa cadastrar nome vazio e escreve o texto sem interpretar HTML", async () => {
    const api = abrir([navio({ nome: "<B>X</B>" })]);
    const form = await screen.findByRole("form", { name: "Novo navio" });
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar navio" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Digite o nome do navio.");
    expect(api.chamadas.some((c) => c.rota.startsWith("POST"))).toBe(false);
    const cartao = await screen.findByRole("region", { name: "Navio <B>X</B>" });
    expect(cartao).toHaveTextContent("<B>X</B>");
    expect(cartao.querySelector("b")).toBeNull();
  });
});
