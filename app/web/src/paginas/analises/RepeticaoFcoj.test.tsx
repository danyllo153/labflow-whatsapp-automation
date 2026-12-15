import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** Repetição FQ (160): botão "Criar repetição" ao lado de Salvar e Cancelar e o lançamento do resultado da repetição. Dados fictícios. */

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0]) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANALISTA }), ...rotas });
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

const leitura = (resultado: string | null, prevista = "2026-01-03", nao_ok = false) => ({ resultado, nao_ok, prevista, liberada: prevista });
const lote = (extra = {}) => ({
  id: 11, load: "98704", item: "99902", fabrica: "COL", lote: 2, recebido_em: "2026-01-01", ct: leitura(null), bl72: leitura(null, "2026-01-04"),
  bl120: leitura(null, "2026-01-06"), situacao: "Atrasado", ...extra,
});
const PAINEL = { atrasados: 0, para_hoje: 0, nao_ok_semana: 0, hoje: [], fabricas: [], pulados: [], pode_registrar: true };

describe("Recebimento FCOJ: Criar repetição", () => {
  it("lote já recebido: a prévia mostra Criar repetição ao lado de Salvar e Cancelar, e ele cria só a repetição", async () => {
    const { posts } = abrir("/analises/recebimento-fcoj?aba=registrar", {
      "GET /analises/recebimento-fcoj/painel": () => ({ status: 200, corpo: PAINEL }),
      "POST /analises/recebimento-fcoj/registrar": (c) => ({
        status: 200,
        corpo: { ok: true, previa: c.previa, texto: "Load 98704 (item 99902, fábrica COL): todos esses lotes já tinham sido recebidos, nada novo.", novos: [], repetidos: [2], gravados: 0, alarmes: 0 },
      }),
      "POST /analises/recebimento-fcoj/repeticao": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Repetição do load 98704 (item 99902): lote 2 (repetição 1).", criadas: 1 } }),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98704");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "COL");
    await userEvent.type(within(form).getByLabelText("Lotes"), "2");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    const repetir = await within(form).findByRole("button", { name: "Criar repetição" });
    const botoes = within(form).getAllByRole("button").map((b) => b.textContent);
    expect(botoes.slice(-3)).toEqual(["Salvar", "Criar repetição", "Cancelar"]);
    expect(within(form).getByRole("button", { name: "Salvar" })).toBeDisabled(); // nada novo para salvar
    await userEvent.click(repetir);
    expect(await within(form).findByText(/lote 2 \(repetição 1\)/)).toBeInTheDocument();
    const enviado = posts("POST /analises/recebimento-fcoj/repeticao");
    expect(enviado).toHaveLength(1);
    expect(enviado[0]).toMatchObject({ load: "98704", item: "99902", lotes: "2", previa: false });
  });

  it("lote novo: sem lote repetido não aparece o botão", async () => {
    abrir("/analises/recebimento-fcoj?aba=registrar", {
      "GET /analises/recebimento-fcoj/painel": () => ({ status: 200, corpo: PAINEL }),
      "POST /analises/recebimento-fcoj/registrar": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Load 98704 novo: lotes 1 (1).", novos: [1], repetidos: [], gravados: 0, alarmes: 0 } }),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98704");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "COL");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await within(form).findByRole("button", { name: "Salvar" });
    expect(within(form).queryByRole("button", { name: "Criar repetição" })).toBeNull();
  });

  it("lançar: a repetição aparece como linha própria, sem Excluir, e o resultado vai com repeticao_id", async () => {
    const { posts } = abrir("/leituras?aba=recebimento", {
      "GET /analises/recebimento-fcoj/resultados?busca=&fabrica=&dias=30&so_pendentes=true": () => ({ status: 200, corpo: { lotes: [lote()], total: 1 } }),
      "GET /analises/recebimento-fcoj/repeticoes?busca=&fabrica=&dias=30&so_pendentes=true": () => ({
        status: 200, corpo: [lote({ repeticao: 1, repeticao_id: 5, recebido_em: "2026-01-02" })],
      }),
      "POST /analises/recebimento-fcoj/lancar": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Repetição: C.T 48h 250 (não ok)", gravados: 1, alarmes: 1 } }),
    });
    expect(await screen.findByText(/Repetição FQ/)).toBeInTheDocument();
    const campo = await screen.findByLabelText("C.T 48h do load 98704 lote 2 (repetição)");
    const linha = campo.closest("tr") as HTMLElement;
    expect(within(linha).queryByRole("button", { name: /Excluir/ })).toBeNull();
    await userEvent.type(campo, "250");
    await userEvent.click(screen.getByRole("button", { name: /^Revisar/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Salvar" }));
    await waitFor(() => expect(posts("POST /analises/recebimento-fcoj/lancar")).toHaveLength(2));
    expect(posts("POST /analises/recebimento-fcoj/lancar")[1]).toMatchObject({ analise: "CT", itens: [{ repeticao_id: 5, resultado: "250" }], previa: false });
    expect(posts("POST /analises/recebimento-fcoj/lancar")[1].itens[0]).not.toHaveProperty("recebimento_lote_id");
  });
});

describe("Embarque FCOJ: Criar repetição", () => {
  const amostra = (extra = {}) => ({
    id: 21, embarque: "NAVIO TESTE 1 L1 F1", amostra: "A2", load: "22232", data: "2026-01-01", ct: null, bl72: null, bl120: null, composta: null, situacao: "Atrasado", ...extra,
  });

  it("lançar: a repetição vai com repeticao_id e não tem Excluir", async () => {
    const { posts } = abrir("/leituras?aba=embarque", {
      "GET /analises/embarque/amostras?so_pendentes=true": () => ({ status: 200, corpo: [amostra()] }),
      "GET /analises/embarque/repeticoes?so_pendentes=true": () => ({ status: 200, corpo: [amostra({ repeticao: 1, repeticao_id: 9, data: "2026-01-02" })] }),
      "POST /analises/embarque/lancar": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Repetição: C.T 48h 300 (não ok)", dados: {} } }),
    });
    expect(await screen.findByText(/Repetição FQ/)).toBeInTheDocument();
    const campo = await screen.findByLabelText("C.T 48h de NAVIO TESTE 1 L1 F1 A2 (repetição)");
    expect(within(campo.closest("tr") as HTMLElement).queryByRole("button", { name: /Excluir/ })).toBeNull();
    await userEvent.type(campo, "300");
    await userEvent.click(screen.getByRole("button", { name: /^Revisar/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Salvar" }));
    await waitFor(() => expect(posts("POST /analises/embarque/lancar")).toHaveLength(2));
    expect(posts("POST /analises/embarque/lancar")[1]).toMatchObject({ analise: "CT", itens: [{ repeticao_id: 9, resultado: "300" }] });
  });

  it("registrar amostra já registrada: Criar repetição entre Salvar e Cancelar e cria só a repetição", async () => {
    const tq = { codigo: "8C", item: "2002", loads: ["90003"], fase: 1, linha: "L08", vazio: false };
    const { posts } = abrir("/analises/embarque-fcoj?aba=registrar", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
        status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO TESTE", navio_ativo: true, viagem: "1", destino: null, situacao: "em andamento", revisao: 1, data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
      }),
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: [{ atual: true, tanques: [tq] }] }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "POST /analises/embarque/registrar": (c) => ({
        status: 200, corpo: { ok: true, previa: c.previa, texto: "NAVIO TESTE 1 linha 8 fase 1, load 90003 (item 2002): todas essas amostras já estavam registradas, nada novo.", dados: { existentes: [{ numero: 2, load: "90003" }] } },
      }),
      "POST /analises/embarque/repeticao": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Repetição de NAVIO TESTE 1 linha 8 fase 1: A2 (repetição 1).", dados: {} } }),
    });
    const form = await screen.findByRole("form", { name: "Registrar embarque" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 8" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    await within(form).findByRole("button", { name: "Tanque 8C" });
    await userEvent.click(within(form).getByRole("button", { name: "Amostra A2" }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    const repetir = await within(form).findByRole("button", { name: "Criar repetição" });
    expect(within(form).getAllByRole("button").map((b) => b.textContent).slice(-3)).toEqual(["Salvar", "Criar repetição", "Cancelar"]);
    await userEvent.click(repetir);
    expect(await within(form).findByText(/A2 \(repetição 1\)/)).toBeInTheDocument();
    expect(posts("POST /analises/embarque/repeticao")[0]).toMatchObject({ navio: "NAVIO TESTE 1", linha: 8, fase: 1, amostras: "2", previa: false });
  });
});

