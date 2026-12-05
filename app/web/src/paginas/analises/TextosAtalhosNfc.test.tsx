import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const gravacao = (texto: string, previa: boolean) => ({ status: 200, corpo: { ok: true, previa, texto, dados: {} } });

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0]) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANALISTA }), ...rotas });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { posts: (rota: string) => api.chamadas.filter((c) => c.rota === rota).map((c) => c.corpo) };
}

afterEach(() => vi.unstubAllGlobals());

const PENDENTE = { id: 5, load: "90001", fabrica: "Fábrica A", lote: 3, amostra: "fresh", diluicao: 1, analise: "CT", prevista: "2026-10-20", situacao: "Atrasado" };
const LEITURA = {
  analise_id: 7, etapa: "final", origem: "terra", tanque: "44", navio: null, frasco: "Normal", analise: "C.T 48h",
  prevista: "2026-10-20", situacao: "Atrasado", pode_placas: true,
};

describe("textos e atalhos (CT-B2a)", () => {
  it("NFC: a aba de lançar tem nome em português simples e ?load= só preenche o campo, sem gravar", async () => {
    const { posts } = abrir("/analises/recebimento-nfc?aba=registrar&load=90077", {
      "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [] }),
      "POST /analises/recebimento-nfc/registrar": (c) => gravacao("ok", c.previa),
    });
    expect(await screen.findByRole("button", { name: /Lançar resultado/ })).toBeInTheDocument();
    const form = await screen.findByRole("form", { name: "Registrar recebimento NFC" });
    expect(within(form).getByLabelText("Load")).toHaveValue("90077");
    expect(posts("POST /analises/recebimento-nfc/registrar")).toEqual([]);
  });

  it("NFC: Tab segue a ordem dos campos, Enter revisa uma vez só e Esc não apaga o digitado", async () => {
    const { posts } = abrir("/analises/recebimento-nfc?aba=registrar", {
      "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [] }),
      "POST /analises/recebimento-nfc/registrar": (c) => gravacao("2 lotes", c.previa),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento NFC" });
    const load = within(form).getByLabelText("Load");
    await userEvent.click(load);
    await userEvent.tab();
    expect(within(form).getByLabelText("Fábrica")).toHaveFocus();
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "Escolha".length ? within(form).getByLabelText("Fábrica").querySelectorAll("option")[1].textContent! : "");
    await userEvent.type(load, "90001");
    await userEvent.type(within(form).getByLabelText("Lote da linha 1"), "12");
    await userEvent.keyboard("{Escape}");
    expect(load).toHaveValue("90001");
    expect(within(form).getByLabelText("Lote da linha 1")).toHaveValue("12");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("status", { name: "O que vai ser criado" })).toBeInTheDocument();
    await userEvent.click(load);
    await userEvent.keyboard("{Enter}{Enter}");
    expect(posts("POST /analises/recebimento-nfc/registrar").filter((c) => (c as { previa: boolean }).previa)).toHaveLength(1);
  });

  it("NFC: resultado aceita <10, Enter manda a revisão e o botão chama Lançar resultado", async () => {
    const { posts } = abrir("/leituras?aba=recebimento-nfc", {
      "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [PENDENTE] }),
      "POST /analises/recebimento-nfc/lancar": (c) => gravacao("1 resultado", c.previa),
    });
    const campo = await screen.findByRole("textbox", { name: /C\.T 48h do load 90001 lote 3 fresh/ });
    await userEvent.type(campo, "<10");
    expect(screen.getByRole("button", { name: "Lançar resultado (1)" })).toBeInTheDocument();
    await userEvent.keyboard("{Enter}");
    expect(campo).toHaveValue("<10");
    expect(posts("POST /analises/recebimento-nfc/lancar")).toEqual([
      { itens: [{ id: 5, analise: "CT", resultado: "<10" }], previa: true },
    ]);
  });

  it("Excluir avisa da Lixeira antes mesmo do clique", async () => {
    abrir("/leituras?aba=recebimento-nfc", { "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [PENDENTE] }) });
    const botao = await screen.findByRole("button", { name: /Excluir o lote 3 fresh do load 90001/ });
    expect(botao).toHaveAttribute("title", expect.stringContaining("Lixeira por 30 dias"));
  });

  it("Tanques: Enter nas placas manda a prévia e Esc não apaga", async () => {
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [LEITURA] }),
      "POST /analises/tanques/placas": (c) => gravacao("Placas", c.previa),
    });
    const campo = await screen.findByRole("textbox", { name: "Placas de 44 Normal C.T 48h" });
    await userEvent.type(campo, "<1, <1, 2{Escape}");
    expect(campo).toHaveValue("<1, <1, 2");
    await userEvent.keyboard("{Enter}");
    expect(await screen.findByRole("status", { name: "O que vai ser gravado" })).toBeInTheDocument();
    await userEvent.keyboard("{Enter}");
    expect(posts("POST /analises/tanques/placas").filter((c) => (c as { previa: boolean }).previa)).toHaveLength(1);
  });
});
