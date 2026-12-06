import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const pontos = (n: number) => Array.from({ length: n }, (_, i) => ({ id: i + 1, nome: `Ponto ${i + 1}`, ordem: i + 1, ativo: true }));
const vazio = (ordem: number) => ({ ordem, ponto: `Ponto ${ordem}`, ct: null, bl: null, coliformes: null, ecoli: null, ph: null, cloro: null, observacao: null, fora: [] });
const COLETA = {
  id: 9, unidade: "TMG", tipo: "mensal", navio: null, dia: "2026-10-26", hora: "08:30", quem: "Ana Souza", analisada_em: null,
  analisada_por: null, resultados: [vazio(1), vazio(2)], faltas: ["Coliformes e E.coli (27/10)"], situacao: "Vence hoje: Coliformes e E.coli", nao_ok: 0,
};
const AGUA = {
  pode_coletar: true, pode_lancar: true, pode_configurar: false,
  pontos: { Santos: { mensal: pontos(2), semanal: pontos(2) }, TMG: { mensal: pontos(8), semanal: pontos(8) } },
  pontos_do_navio: { TEC: "Água técnica", COZ: "Água da cozinha" },
  limites: { ct: 500, bl: 50, ph_min: 6, ph_max: 9.5, cloro_min: 0.2, cloro_max: 5 },
  coletas: [COLETA], navios: [], pessoas: ["Ana Souza", "Bia Souza"],
};
const QUEM_LANCA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: QUEM_LANCA }),
    "GET /aguas/consumo": () => ({ status: 200, corpo: AGUA }),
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

describe("Água de consumo (27/10)", () => {
  it("cartões de Santos e TMG com mensal e semanal; a coleta leva os pontos marcados", async () => {
    const api = abrir("/paginas/agua-consumo", {
      "POST /aguas/consumo/coletas": () => ({ status: 201, corpo: AGUA }),
    });
    expect(await screen.findByRole("button", { name: "TMG (Guarujá) mensal" })).toHaveAttribute("aria-pressed", "true");
    const form = await screen.findByRole("form", { name: "Nova coleta da água de consumo" });
    expect(within(form).getAllByRole("button", { pressed: true })).toHaveLength(8);
    await userEvent.click(within(form).getByRole("button", { name: "Ponto 8" }));
    await userEvent.click(within(form).getByRole("button", { name: "Salvar (7)" }));
    expect(await screen.findByText(/Coleta registrada: 7 pontos/)).toBeInTheDocument();
    const enviado = api.chamadas.find((c) => c.rota === "POST /aguas/consumo/coletas")?.corpo;
    expect(enviado).toMatchObject({ unidade: "TMG", tipo: "mensal", pontos: [1, 2, 3, 4, 5, 6, 7] });
    await userEvent.click(screen.getByRole("button", { name: "Santos semanal" }));
    expect(within(screen.getByRole("form", { name: "Nova coleta da água de consumo" })).getAllByRole("button", { pressed: true })).toHaveLength(2);
    await userEvent.click(screen.getByRole("button", { name: "Registrar água do navio" }));
    expect(screen.getByLabelText("Navio")).toBeInTheDocument();
    expect(screen.getByText("Histórico dos navios")).toBeInTheDocument();
  });

  it("água do navio: escolhe navio e viagem na lista e grava o navio_viagem_id", async () => {
    const api = abrir("/paginas/agua-consumo?unidade=Navio&tipo=mensal", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
        status: 200,
        corpo: [{ id: 9, navio_id: 1, navio: "NAVIO EXEMPLO", navio_ativo: true, viagem: "5", destino: null, situacao: "em andamento", revisao: null, data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
      }),
      "POST /aguas/consumo/coletas": () => ({ status: 201, corpo: AGUA }),
    });
    const form = await screen.findByRole("form", { name: "Nova coleta da água de consumo" });
    expect(within(form).getByRole("button", { name: /Salvar/ })).toBeDisabled();
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "9");
    await userEvent.click(within(form).getByRole("button", { name: /Salvar/ }));
    expect(await screen.findByText(/Coleta registrada/)).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/consumo/coletas")?.corpo).toMatchObject({ unidade: "Navio", navio_viagem_id: 9 });
  });

  it("trocar de aba fica na água do navio (antes voltava para o TMG)", async () => {
    abrir("/paginas/agua-consumo?unidade=Navio&tipo=mensal");
    expect(await screen.findByLabelText("Navio")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Coletas" }));
    expect(screen.getByRole("button", { name: "Registrar água do navio" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("heading", { name: "Navios" })).toBeInTheDocument();
  });

  it("pontos: o disquete salva o nome limpo e some a mudança pendente", async () => {
    const renomeado = { ...AGUA, pode_configurar: true, pontos: { ...AGUA.pontos, TMG: { ...AGUA.pontos.TMG, mensal: [{ ...pontos(8)[0], nome: "Cavalete" }, ...pontos(8).slice(1)] } } };
    const api = servidorFalso({
      "GET /me": () => ({ status: 200, corpo: { ...ANA, pode: [...QUEM_LANCA.pode, "configurar_turnos"] } }),
      "GET /aguas/consumo": () => ({ status: 200, corpo: { ...AGUA, pode_configurar: true } }),
      "PUT /aguas/consumo/pontos/1": () => ({ status: 200, corpo: renomeado }),
    });
    render(
      <MemoryRouter initialEntries={["/paginas/agua-consumo?aba=pontos"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <ProvedorDeSessao>
          <App />
        </ProvedorDeSessao>
      </MemoryRouter>,
    );
    const salvar = await screen.findByRole("button", { name: "Salvar o nome do ponto 1" });
    expect(salvar).toHaveAttribute("aria-disabled", "true");
    const nome = screen.getByRole("textbox", { name: "Nome do ponto 1" });
    await userEvent.clear(nome);
    await userEvent.type(nome, "  Cavalete  ");
    await userEvent.click(salvar);
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/consumo/pontos/1")?.corpo).toEqual({ nome: "Cavalete" });
    expect(await screen.findByRole("textbox", { name: "Nome do ponto 1" })).toHaveValue("Cavalete");
    expect(screen.getByRole("button", { name: "Salvar o nome do ponto 1" })).toHaveAttribute("aria-disabled", "true");
  });

  it("mensal com pontos do semanal: pH e cloro só neles, na leitura (080)", async () => {
    const linha = (ordem: number, semanal: boolean) => ({ ...vazio(ordem), semanal });
    const mensal = { ...COLETA, resultados: [linha(1, true), linha(2, false)], situacao: "Vence hoje: pH e cloro" };
    const api = abrir("/leituras?aba=agua-consumo", {
      "GET /aguas/consumo": () => ({ status: 200, corpo: { ...AGUA, coletas: [mensal] } }),
      "PUT /aguas/consumo/coletas/9/resultados": () => ({ status: 200, corpo: { previa: true, texto: "Ponto 1: pH 7,00", fora: [] } }),
    });
    const cartao = await screen.findByRole("region", { name: /TMG \(Guarujá\) mensal/ });
    expect(within(cartao).getByRole("textbox", { name: "pH de Ponto 1" })).toBeInTheDocument();
    expect(within(cartao).queryByRole("textbox", { name: "pH de Ponto 2" })).toBeNull();
    expect(within(cartao).getByRole("textbox", { name: "C.T 48h de Ponto 2" })).toBeInTheDocument();
    await userEvent.type(within(cartao).getByRole("textbox", { name: "pH de Ponto 1" }), "7");
    await userEvent.click(within(cartao).getByRole("button", { name: "Revisar (1)" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/consumo/coletas/9/resultados")?.corpo).toMatchObject({ previa: true, itens: [{ ordem: 1, ph: "7" }] });
  });

  it("na aba Leituras: Ausente em todos, a prévia com o que passou do limite e o Confirmar", async () => {
    const api = abrir("/leituras?aba=agua-consumo", {
      "PUT /aguas/consumo/coletas/9/resultados": (c) => ({
        status: 200,
        corpo: { previa: c.previa, texto: "Ponto 1: Coliformes A, E.coli A\nPonto 2: Coliformes P, E.coli A", fora: ["Ponto 2: Coliformes fora do limite"], agua: c.previa ? null : { ...AGUA, coletas: [] } },
      }),
    });
    const cartao = await screen.findByRole("region", { name: /TMG \(Guarujá\) mensal · coleta 26\/10\/2026 08:30/ });
    await userEvent.click(within(cartao).getByRole("button", { name: /Ausente em todos/ }));
    await userEvent.type(within(cartao).getByRole("combobox", { name: "Analisado por" }), "Bia Souza");
    const coli2 = within(cartao).getByRole("textbox", { name: "Coliformes (P/A) de Ponto 2" });
    await userEvent.clear(coli2);
    await userEvent.type(coli2, "P");
    await userEvent.click(within(cartao).getByRole("button", { name: "Revisar (2)" }));
    expect(await within(cartao).findByText("Ponto 2: Coliformes fora do limite")).toBeInTheDocument();
    await userEvent.click(within(cartao).getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText("Nenhuma leitura pendente.")).toBeInTheDocument();
    const enviados = api.chamadas.filter((c) => c.rota === "PUT /aguas/consumo/coletas/9/resultados").map((c) => c.corpo);
    expect(enviados[0]).toMatchObject({
      previa: true,
      itens: [{ ordem: 1, coliformes: "A", ecoli: "A" }, { ordem: 2, coliformes: "P", ecoli: "A" }],
      coletado_por: "", // não mudou: fica quem registrou a coleta
      analisado_por: "Bia Souza",
    });
    expect(enviados[1].previa).toBe(false);
  });
});
