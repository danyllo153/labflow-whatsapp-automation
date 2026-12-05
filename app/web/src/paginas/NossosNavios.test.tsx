import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";

const navio = (campos = {}) => ({ id: 1, nome: "NAVIO EXEMPLO", ativo: true, nomes_antigos: [], apelidos: [], viagens: 0, situacao: "ativo", viagem_atracada: null, ...campos });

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

  it("CT-A3: Cadastrar navio usa o botão principal e as ações têm dica (D1)", async () => {
    abrir([navio()]);
    const form = await screen.findByRole("form", { name: "Novo navio" });
    expect(within(form).getByRole("button", { name: "Cadastrar navio" })).toHaveClass("botao-principal");
    const cartao = await screen.findByRole("region", { name: "Navio NAVIO EXEMPLO" });
    const excluir = within(cartao).getByRole("button", { name: "Excluir navio NAVIO EXEMPLO" });
    expect(excluir).toHaveClass("botao-perigo");
    expect(excluir).toHaveAccessibleDescription(/Lixeira por 30 dias/);
    expect(within(cartao).getByRole("button", { name: "Renomear" })).toHaveAccessibleDescription(/nome antigo fica guardado/);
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

  it("etiqueta de situação: atracado, ativo e desativado (apagado, com Reativar)", async () => {
    abrir([
      navio({ id: 1, nome: "NAVIO TESTE A", situacao: "atracado", viagem_atracada: "190", viagens: 1 }),
      navio({ id: 2, nome: "NAVIO TESTE B" }),
      navio({ id: 3, nome: "NAVIO TESTE C", ativo: false, situacao: "desativado" }),
    ]);
    const a = await screen.findByRole("region", { name: "Navio NAVIO TESTE A" });
    expect(a).toHaveTextContent("Atracado (revisão da viagem 190)");
    expect(screen.getByRole("region", { name: "Navio NAVIO TESTE B" })).toHaveTextContent("Ativo");
    const c = screen.getByRole("region", { name: "Navio NAVIO TESTE C" });
    expect(c).toHaveTextContent("Desativado");
    expect(within(c).getByRole("button", { name: "Reativar" })).toBeInTheDocument();
  });

  it("nome terminado em número mostra o aviso antes de enviar e não envia", async () => {
    const api = abrir([]);
    const form = await screen.findByRole("form", { name: "Novo navio" });
    await userEvent.type(within(form).getByLabelText(/Nome do navio/), "Navio Y 114");
    expect(within(form).getByRole("alert")).toHaveTextContent("O nome do navio não leva a viagem: escolha o navio da lista e digite a viagem no campo Viagem.");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar navio" }));
    expect(api.chamadas.some((c) => c.rota.startsWith("POST"))).toBe(false);
    expect(screen.getAllByText(/O nome do navio não leva a viagem/)).toHaveLength(1); // só abaixo do campo, não repete no topo
  });

  it("confirmação omite o que é zero e abrir Excluir navio fecha o Excluir revisão do mesmo cartão", async () => {
    abrir([navio()], {
      "GET /navios/1/exclusao": () => ({ status: 200, corpo: { viagens: 2, revisoes: 0, amostras_previstas: 0, registrado: {}, pode_excluir: true, motivo: null } }),
      "GET /navios/viagens?navio_id=1": () => ({ status: 200, corpo: [{ id: 7, viagem: "999" }] }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Excluir revisão" }));
    expect(await screen.findByLabelText("Viagem")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Excluir navio NAVIO EXEMPLO" }));
    const aviso = await screen.findByRole("alertdialog");
    expect(aviso).toHaveTextContent("Sai junto com 2 viagens.");
    expect(aviso).not.toHaveTextContent("0 revisões");
    expect(screen.queryByLabelText("Viagem")).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: "Excluir revisão" })); // e o contrário
    expect(screen.queryByRole("alertdialog")).toBeNull();
  });

  it("confirmação com tudo zero é só a pergunta; navio desativado apaga só o nome, não os botões", async () => {
    abrir([navio({ ativo: false, situacao: "desativado" })], {
      "GET /navios/1/exclusao": () => ({ status: 200, corpo: { viagens: 0, revisoes: 0, amostras_previstas: 0, registrado: {}, pode_excluir: true, motivo: null } }),
    });
    const cartao = await screen.findByRole("region", { name: "Navio NAVIO EXEMPLO" });
    expect(cartao).not.toHaveClass("navio-desativado");
    expect(within(cartao).getByRole("heading")).toHaveClass("navio-desativado");
    await userEvent.click(within(cartao).getByRole("button", { name: "Excluir navio NAVIO EXEMPLO" }));
    expect(await screen.findByRole("alertdialog")).toHaveTextContent(/^Excluir o navio NAVIO EXEMPLO\? Fica 30 dias/);
  });

  it("Excluir navio: confirma dizendo o que vai junto e exclui", async () => {
    const api = abrir([navio({ viagens: 1 })], {
      "GET /navios/1/exclusao": () => ({
        status: 200,
        corpo: { viagens: 1, revisoes: 2, amostras_previstas: 3, registrado: {}, pode_excluir: true, motivo: null },
      }),
      "DELETE /navios/1": () => ({ status: 200, corpo: { id: 1 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Excluir navio NAVIO EXEMPLO" }));
    const aviso = await screen.findByRole("alertdialog");
    expect(aviso).toHaveTextContent("Sai junto com 1 viagem e 2 revisões");
    expect(within(aviso).getByRole("button", { name: "Sim, excluir navio" })).toHaveClass("botao-perigo");
    expect(aviso).toHaveTextContent("Lixeira");
    expect(api.chamadas.some((c) => c.rota === "DELETE /navios/1")).toBe(false); // só depois do "sim"
    await userEvent.click(within(aviso).getByRole("button", { name: "Sim, excluir navio" }));
    await waitFor(() => expect(api.chamadas.some((c) => c.rota === "DELETE /navios/1")).toBe(true));
    expect(await screen.findByText("NAVIO EXEMPLO excluído (fica 30 dias na Lixeira).")).toBeInTheDocument();
  });

  it("Excluir navio com amostra: mostra o motivo, sugere desativar e não oferece excluir", async () => {
    const api = abrir([navio()], {
      "GET /navios/1/exclusao": () => ({
        status: 200,
        corpo: { viagens: 1, revisoes: 1, amostras_previstas: 0, registrado: { "amostras coletadas": 2 }, pode_excluir: false, motivo: "NAVIO EXEMPLO tem 2 amostras coletadas registradas: desative em vez de excluir (o histórico continua abrindo)." },
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Excluir navio NAVIO EXEMPLO" }));
    const aviso = await screen.findByRole("alertdialog");
    expect(aviso).toHaveTextContent("desative em vez de excluir");
    expect(within(aviso).queryByRole("button", { name: "Sim, excluir navio" })).toBeNull();
    expect(api.chamadas.some((c) => c.rota.startsWith("DELETE"))).toBe(false);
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
