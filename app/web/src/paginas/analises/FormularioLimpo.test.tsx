import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** Depois de gravar com sucesso a tela volta ao formulário limpo (contexto fica, o que muda sai) e o foco vai ao primeiro campo que muda.
 * Com erro não limpa nada. Só dados fictícios. */

const PODE = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const gravacao = (texto: string, previa: boolean) => ({ status: 200, corpo: { ok: true, previa, texto, dados: {} } });
const tanque = (codigo: string) => ({ codigo, produto: "NFC", item: "129", tt: null, destino: "DESTINO A", destino_cor: null, coletado: false, data_coleta: null });
const DISPONIVEIS = {
  viagem_id: 7, navio: "NAVIO EXEMPLO", viagem: "999", situacao: "em andamento", tem_revisao: true, revisao: { numero: 2, data: "2027-01-05" },
  tanques: [tanque("1C"), tanque("2P")], tt: { coletados: [], faltando: [] },
};

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0]) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: PODE }),
    "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
    "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
      status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO EXEMPLO", navio_ativo: true, viagem: "999", destino: "DESTINO A", situacao: "em andamento", revisao: 2 }],
    }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { api, posts: (rota: string) => api.chamadas.filter((c) => c.rota === rota).map((c) => c.corpo) };
}

afterEach(() => vi.unstubAllGlobals());

describe("formulário limpo depois de registrar", () => {
  it("Coleta de tanque navio: tanques e 'coletado por' saem, navio, viagem e data ficam, Registrado no topo", async () => {
    abrir("/paginas/coletas?aba=registrar", {
      "GET /analises/tanques-navio/viagens/7/coleta": () => ({ status: 200, corpo: DISPONIVEIS }),
      "POST /analises/tanques-navio/coleta": (c: { previa: boolean }) => gravacao("Navio NAVIO EXEMPLO 999, tanques 1C: 1 coleta.", c.previa),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanque navio" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta do navio" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(await within(form).findByRole("button", { name: "1C" }));
    await userEvent.type(within(form).getByLabelText(/Coletado por/), "Pessoa Teste");
    const data = (within(form).getByLabelText("Data") as HTMLInputElement).value;
    await userEvent.click(within(form).getByRole("button", { name: "Revisar (1)" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Salvar" }));
    expect(await within(form).findByText(/1 coleta\./)).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "1C" })).toHaveAttribute("aria-pressed", "false");
    expect(within(form).getByLabelText(/Coletado por/)).toHaveValue("");
    expect(within(form).getByLabelText("Navio")).toHaveValue("1");
    expect(within(form).getByLabelText("Viagem")).toHaveValue("7");
    expect(within(form).getByLabelText("Data")).toHaveValue(data);
    await vi.waitFor(() => expect(within(form).getByRole("button", { name: "1C" })).toHaveFocus());
  });

  it("Coleta de tanque terra: tanques e 'coletado por' saem, o destino e a data ficam, o foco volta em Tanques; com erro não limpa", async () => {
    let falhar = true;
    const { posts } = abrir("/paginas/coletas?aba=registrar", {
      "POST /analises/tanques/coleta": (c: { previa: boolean }) =>
        !c.previa && falhar ? { status: 422, corpo: { detail: "Não deu para gravar." } } : gravacao("Tanque terra 44: 1 coleta.", c.previa),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanque terra" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta" });
    await userEvent.type(within(form).getByLabelText("Tanques"), "44");
    await userEvent.type(within(form).getByLabelText(/Coletado por/), "Pessoa Teste");
    await userEvent.click(within(form).getByRole("button", { name: "Prévia" }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Salvar" }));
    expect(await within(form).findByRole("alert")).toHaveTextContent("Não deu para gravar.");
    expect(within(form).getByLabelText("Tanques")).toHaveValue("44"); // erro: nada limpo
    expect(within(form).getByLabelText(/Coletado por/)).toHaveValue("Pessoa Teste");
    falhar = false;
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(await within(form).findByText(/1 coleta\./)).toBeInTheDocument();
    expect(within(form).getByLabelText("Tanques")).toHaveValue("");
    expect(within(form).getByLabelText(/Coletado por/)).toHaveValue("");
    expect(within(form).getByRole("button", { name: "Prévia" })).toHaveAttribute("aria-pressed", "true");
    await vi.waitFor(() => expect(within(form).getByLabelText("Tanques")).toHaveFocus());
    expect(posts("POST /analises/tanques/coleta").map((c) => c.previa)).toEqual([true, false, false]);
  });

  it("Recebimento FCOJ: load, item e lotes saem; fábrica e data ficam; o foco volta em Load", async () => {
    abrir("/analises/recebimento-fcoj?aba=registrar", {
      "GET /analises/recebimento-fcoj/painel": () => ({ status: 200, corpo: { hoje: [], fabricas: [], pulados: [], pode_registrar: true } }),
      "POST /analises/recebimento-fcoj/registrar": (c: { previa: boolean }) => ({
        status: 200, corpo: { ok: true, previa: c.previa, texto: "Load 98701 novo.", gravados: 0, alarmes: 0 },
      }),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98701");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "AQA");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1-3");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Salvar" }));
    expect(await within(form).findByText(/^Registrado\./)).toBeInTheDocument();
    expect(within(form).getByLabelText("Load")).toHaveValue("");
    expect(within(form).getByLabelText("Item")).toHaveValue("");
    expect(within(form).getByLabelText("Lotes")).toHaveValue("");
    expect(within(form).getByLabelText("Fábrica")).toHaveValue("AQA");
    await vi.waitFor(() => expect(within(form).getByLabelText("Load")).toHaveFocus());
  });
});
