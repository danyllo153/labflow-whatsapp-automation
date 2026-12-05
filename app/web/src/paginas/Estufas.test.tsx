import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import type { DadosEstufas, EstufaDoTurno } from "./Estufas";

function estufa(id: number, extra: Partial<EstufaDoTurno> = {}): EstufaDoTurno {
  return {
    id,
    auxiliar: id === 6,
    faixa: id === 6 ? null : { minimo: "35.0", maximo: "37.0" },
    supervisorio: null,
    field_chart: null,
    status: "Pendente",
    diferenca: null,
    chamar_tecnico: false,
    ...extra,
  };
}

const BASE: DadosEstufas = {
  turno_id: 1,
  turno: "Manhã",
  dia: "2026-10-22",
  pode_registrar: true,
  resumo: { total: 3, conferidas: 1, nao_ok: 1, pendentes: 2 },
  estufas: [
    estufa(3, {
      status: "Não ok",
      supervisorio: { ok: false, temperatura: "43.8", observacao: null, quem: "Ana Souza", quando: "09:10" },
      field_chart: { ok: false, temperatura: "45.0", observacao: null, quem: "Ana Souza", quando: "09:11" },
      diferenca: "-1.2",
      chamar_tecnico: true,
    }),
    estufa(4),
    estufa(6),
  ],
};

function abrir(caminho = "/turno", dados: DadosEstufas = BASE, rotas: Parameters<typeof servidorFalso>[0] = {}, cargo = "Operador") {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo } }),
    "GET /estufas": () => ({ status: 200, corpo: dados }),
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

describe("Estufas (APP-027; Painel e Field digitados, C06)", () => {
  it("mostra o resumo, a faixa, Painel e Field coloridos e a diferença com Chamar técnico", async () => {
    abrir();
    expect(await screen.findByText(/^Turno Manhã de 22\/10\/2026:/)).toHaveTextContent("Turno Manhã de 22/10/2026: 1 de 3 conferidas · 1 Não ok.");
    const e3 = screen.getByRole("region", { name: "Estufa 03" });
    expect(e3).toHaveTextContent("35,0 °C a 37,0 °C");
    const painel = within(within(e3).getByRole("group", { name: "Painel da Estufa 03" })).getByRole("textbox");
    expect(painel).toHaveValue("43,8");
    expect(painel).toHaveClass("temp-fora");
    expect(within(e3).getByRole("textbox", { name: /Field, Estufa 03/ })).toHaveValue("45,0");
    expect(e3).toHaveTextContent("Diferença (Painel − Field): -1,2 °C");
    expect(within(e3).getByText("Chamar técnico")).toBeInTheDocument();
    expect(screen.getByRole("region", { name: "Estufa 06" })).toHaveTextContent("auxiliar");
    expect(screen.queryByText("Sup.")).not.toBeInTheDocument();
  });

  it("Painel e Field são obrigatórios: com um só, não grava e avisa", async () => {
    const api = abrir("/turno", BASE, { "PUT /estufas/4": () => ({ status: 200, corpo: BASE }) });
    await userEvent.type(await screen.findByRole("textbox", { name: /Painel, Estufa 04/ }), "36,5");
    const form = screen.getByRole("form", { name: "Salvar temperaturas da Estufa 04" });
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(screen.getByRole("region", { name: "Estufa 04" })).toHaveTextContent("os dois são obrigatórios");
    expect(api.vezes("PUT /estufas/4")).toBe(0);
  });

  it("texto no lugar do número não grava", async () => {
    const api = abrir("/turno", BASE, { "PUT /estufas/4": () => ({ status: 200, corpo: BASE }) });
    await userEvent.type(await screen.findByRole("textbox", { name: /Painel, Estufa 04/ }), "quente");
    await userEvent.type(screen.getByRole("textbox", { name: /Field, Estufa 04/ }), "36,5");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(screen.getByRole("region", { name: "Estufa 04" })).toHaveTextContent("Digite só números");
    expect(api.vezes("PUT /estufas/4")).toBe(0);
  });

  it("envia os dois números e pinta verde dentro da faixa e vermelho fora, antes mesmo de salvar", async () => {
    const api = abrir("/turno", BASE, { "PUT /estufas/4": () => ({ status: 200, corpo: BASE }) });
    const painel = await screen.findByRole("textbox", { name: /Painel, Estufa 04/ });
    const field = screen.getByRole("textbox", { name: /Field, Estufa 04/ });
    await userEvent.type(painel, "36,5");
    await userEvent.type(field, "37,5");
    expect(painel).toHaveClass("temp-dentro");
    expect(field).toHaveClass("temp-fora");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /estufas/4")?.corpo).toEqual({ painel: 36.5, field: 37.5 });
  });

  it("diferença de 1,0 não chama o técnico; 1,1 chama", async () => {
    abrir();
    const painel = await screen.findByRole("textbox", { name: /Painel, Estufa 04/ });
    const field = screen.getByRole("textbox", { name: /Field, Estufa 04/ });
    await userEvent.type(painel, "36,0");
    await userEvent.type(field, "35,0");
    const e4 = screen.getByRole("region", { name: "Estufa 04" });
    expect(e4).toHaveTextContent("Diferença (Painel − Field): 1,0 °C");
    expect(within(e4).queryByText("Chamar técnico")).not.toBeInTheDocument();
    await userEvent.clear(painel);
    await userEvent.type(painel, "36,1");
    expect(within(e4).getByText("Chamar técnico")).toBeInTheDocument();
    // os dois dentro da faixa (35 a 37), mas a diferença passou de 1: valores e linha ficam vermelhos
    expect(painel).toHaveClass("temp-fora");
    expect(field).toHaveClass("temp-fora");
    expect(e4).toHaveClass("estufa-nao-ok");
  });

  it("Cancelar volta ao que estava salvo", async () => {
    abrir();
    const painel = await screen.findByRole("textbox", { name: /Painel, Estufa 04/ });
    await userEvent.type(painel, "36,5");
    await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
    expect(painel).toHaveValue("");
    expect(screen.queryByRole("form", { name: /^Salvar temperaturas/ })).not.toBeInTheDocument();
  });

  it("mostra o erro da API", async () => {
    abrir("/turno", BASE, { "PUT /estufas/4": () => ({ status: 422, corpo: { detail: "Valor fora do que um termômetro marca." } }) });
    await userEvent.type(await screen.findByRole("textbox", { name: /Painel, Estufa 04/ }), "36,5");
    await userEvent.type(screen.getByRole("textbox", { name: /Field, Estufa 04/ }), "36,5");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await within(screen.getByRole("region", { name: "Estufa 04" })).findByRole("alert")).toHaveTextContent("fora do que um termômetro");
  });

  it("leitura antiga (OK sem número) continua aparecendo", async () => {
    const antiga = estufa(4, {
      status: "Ok",
      supervisorio: { ok: true, temperatura: null, observacao: null, quem: "Ana Souza", quando: "09:10" },
      field_chart: { ok: true, temperatura: null, observacao: null, quem: "Ana Souza", quando: "09:11" },
    });
    abrir("/turno", { ...BASE, estufas: [antiga] });
    const e4 = await screen.findByRole("region", { name: "Estufa 04" });
    expect(within(e4).getAllByLabelText(/Leitura antiga: Ok/)).toHaveLength(2);
    expect(within(e4).getByRole("textbox", { name: /Painel, Estufa 04/ })).toHaveValue("");
  });

  it("quem só consulta vê as estufas sem os botões", async () => {
    abrir("/turno", { ...BASE, pode_registrar: false }, {}, "Consultor");
    expect(await screen.findByText("O seu cargo vê as estufas, mas não confere.")).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /Painel, Estufa 03/ })).not.toBeInTheDocument();
    expect(within(screen.getByRole("group", { name: "Painel da Estufa 03" })).getByText("43,8 °C")).toBeInTheDocument();
  });

  it("as estufas ficam só no Turno (26/10): o Início não tem a conferência", async () => {
    abrir("/");
    expect(await screen.findByRole("heading", { name: "Início" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Estufa 04" })).not.toBeInTheDocument();
  });

  it("o endereço antigo /estufas leva ao Turno, com a conferência no cartão Estufas", async () => {
    abrir("/estufas");
    const cartao = await screen.findByRole("region", { name: "Estufas agora" });
    expect(await within(cartao).findByRole("group", { name: "Painel da Estufa 04" })).toBeInTheDocument();
  });
});
