import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ADMIN = { ...ANA, cargo: "Admin", pode: ["ver_paginas", "configurar_turnos"] };

const nivel = (n: string, rotulo: string, vigente: unknown = null) => ({ nivel: n, rotulo, vigente, historico: vigente ? [vigente] : [] });
const parametro = (p: string, rotulo: string, acao: string, vigente: unknown = null) => ({
  parametro: p, rotulo, niveis: [nivel("alerta", "Alerta"), nivel("acao", acao, vigente)],
});
const limites = (vigenteDoTanquinho: unknown = null) => ({
  analises: [
    { analise: "tanquinho", titulo: "Tanquinhos de FCOJ", parametros: [parametro("ct", "Contagem", "Ação", vigenteDoTanquinho), parametro("bl", "B.L", "Ação")] },
    { analise: "swab_srk", titulo: "Swab SRK", parametros: [parametro("ct", "C.T", "Limite"), parametro("bl", "B.L", "Limite")] },
  ],
});

function abrir(corpo: unknown = limites(), rotas: Parameters<typeof servidorFalso>[0] = {}, cargo = ADMIN) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: cargo }),
    "GET /admin/limites": () => ({ status: 200, corpo }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/admin/limites"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Admin → Limites (C20)", () => {
  it("nenhum número vem pronto: tudo aparece como sem limite cadastrado", async () => {
    abrir();
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · Contagem" });
    expect(within(form).getByText(/Alerta: sem limite cadastrado/)).toBeInTheDocument();
    expect(within(form).getByText(/Ação: sem limite cadastrado/)).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Swab SRK · C.T" })).toHaveTextContent("Limite: sem limite cadastrado");
  });

  it("CT-A3: Salvar limite usa o botão principal e tem dica (D2)", async () => {
    abrir();
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · Contagem" });
    const botao = within(form).getByRole("button", { name: "Salvar limite" });
    expect(botao).toHaveClass("botao-principal");
    expect(botao).toHaveAccessibleDescription(/histórico/);
    expect(form).toHaveClass("cad-form");
  });

  it("mostra o limite vigente e o histórico", async () => {
    abrir(limites({ valor: 12.5, vigencia: "2026-12-01", criado_por: "Admin Teste", criado_em: "2026-12-01T12:00:00+00:00" }));
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · Contagem" });
    expect(within(form).getByText(/Ação: 12,5 \(desde 01\/12\/2026\)/)).toBeInTheDocument();
    expect(form).toHaveTextContent("Ação 12,5 desde 01/12/2026 · Admin Teste");
  });

  it("grava o alerta e a ação com a vigência e mostra o aviso", async () => {
    const api = abrir(limites(), { "PUT /admin/limites": () => ({ status: 200, corpo: limites() }) });
    const form = await screen.findByRole("form", { name: "Swab SRK · B.L" });
    await userEvent.type(within(form).getByLabelText("Alerta (novo valor)"), "3");
    await userEvent.type(within(form).getByLabelText("Limite (novo valor)"), "6,5");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    const chamada = api.chamadas.find((c) => c.rota === "PUT /admin/limites");
    expect(chamada?.corpo).toMatchObject({ analise: "swab_srk", parametro: "bl", alerta: 3, acao: 6.5 });
    expect(chamada?.corpo.vigencia).toMatch(/^\d{4}-\d{2}-\d{2}$/);
    expect(await screen.findByText("Swab SRK · B.L: limite salvo.")).toBeInTheDocument();
  });

  it("recusa número negativo, texto e formulário vazio sem falar com o servidor", async () => {
    const api = abrir();
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · B.L" });
    await userEvent.type(within(form).getByLabelText("Alerta (novo valor)"), "-5");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use só números");
    await userEvent.clear(within(form).getByLabelText("Alerta (novo valor)"));
    await userEvent.type(within(form).getByLabelText("Alerta (novo valor)"), "abc");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use só números");
    await userEvent.clear(within(form).getByLabelText("Alerta (novo valor)"));
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("digite o alerta ou a ação");
    expect(api.chamadas.some((c) => c.rota.startsWith("PUT"))).toBe(false);
  });

  it("mostra a recusa do servidor", async () => {
    abrir(limites(), { "PUT /admin/limites": () => ({ status: 422, corpo: { detail: "Ação não pode ser menor que o alerta." } }) });
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · Contagem" });
    await userEvent.type(within(form).getByLabelText("Alerta (novo valor)"), "9");
    await userEvent.type(within(form).getByLabelText("Ação (novo valor)"), "2");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Ação não pode ser menor que o alerta.");
  });

  it("mostra a recusa de vigência repetida (409)", async () => {
    abrir(limites(), { "PUT /admin/limites": () => ({ status: 409, corpo: { detail: "Já existe limite com essa vigência; use outra data." } }) });
    const form = await screen.findByRole("form", { name: "Tanquinhos de FCOJ · Contagem" });
    await userEvent.type(within(form).getByLabelText("Alerta (novo valor)"), "9");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar limite" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Já existe limite com essa vigência; use outra data.");
  });

  it("aparece em Administração só para quem tem a permissão do Admin", async () => {
    abrir();
    expect(await screen.findByRole("link", { name: "Limites" })).toHaveAttribute("href", "/admin/limites");
  });

  it("CT-B2c: dica curta diz o que é alerta, ação e \"vale a partir de\"", async () => {
    abrir();
    const dica = await screen.findByLabelText("O que é cada campo");
    expect(dica).toHaveTextContent(/Alerta.*Ação.*Vale a partir de/);
  });
});
