import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, Route, Routes } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { servidorFalso } from "../testes-servidor";
import EquipeDoTurno from "./EquipeDoTurno";

/** Lembrete de fim de turno (S8). Dados fictícios. */
const EQUIPE = {
  turno: "Manhã",
  dia: "2026-10-22",
  no_turno: 1,
  pessoas: [{ usuario_id: 1, nome: "Ana Souza", entrada: "09:00", saida: null, sou_eu: true }],
  pode_colocar: false,
  disponiveis: [],
};
const ENTRADA = {
  id: 1, turno_id: 1, turno: "Manhã", dia: "2026-10-22", entrada: "09:00", saida: null,
  entrada_registrada: "09:00", saida_registrada: null, motivo_correcao: null,
};
const item = (tipo: string, referencia: string, analise: string, situacao = "Vence hoje") => ({
  bloco: "NFC Tank farm", tipo, referencia, analise, prevista: "2026-10-22", situacao,
});
const PENDENCIAS = {
  vence_hoje: 3, atrasados: 1, desvios_abertos: 0,
  itens: [
    item("C.T/B.L", "T1", "C.T/B.L", "Atrasado"),
    item("C.T/B.L", "T2", "C.T/B.L"),
    item("Análise Normal", "T3", "Normal"),
  ],
};

afterEach(() => vi.unstubAllGlobals());

async function abrirSaida(rotas: Record<string, () => { status: number; corpo?: unknown }>) {
  const api = servidorFalso({
    "GET /turno/equipe": () => ({ status: 200, corpo: EQUIPE }),
    "POST /turno/sair": () => ({ status: 200, corpo: {} }),
    ...rotas,
  });
  const aoMudar = vi.fn(async () => {});
  render(
    <MemoryRouter initialEntries={["/turno"]}>
      <Routes>
        <Route path="/turno" element={<EquipeDoTurno contarRegistros={false} entrada={ENTRADA} aoMudar={aoMudar} />} />
        <Route path="/" element={<p>Tela do Início</p>} />
      </Routes>
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("button", { name: "Sair do turno" }));
  await userEvent.click(screen.getByRole("button", { name: "Sair" }));
  return { api, aoMudar };
}

describe("Lembrete ao sair do turno", () => {
  it("com pendências mostra o aviso e ainda não sai", async () => {
    const { api } = await abrirSaida({ "GET /pendencias-hoje": () => ({ status: 200, corpo: PENDENCIAS }) });
    expect(await screen.findByRole("alertdialog")).toHaveTextContent("Ainda faltam: 2 leituras e 1 coleta ou análise.");
    expect(api.vezes("POST /turno/sair")).toBe(0);
  });

  it("'Sair mesmo assim' sai", async () => {
    const { api, aoMudar } = await abrirSaida({ "GET /pendencias-hoje": () => ({ status: 200, corpo: PENDENCIAS }) });
    await userEvent.click(await screen.findByRole("button", { name: "Sair mesmo assim" }));
    await vi.waitFor(() => expect(api.vezes("POST /turno/sair")).toBe(1));
    expect(aoMudar).toHaveBeenCalled();
  });

  it("'Ver no Início' leva ao Início sem sair do turno", async () => {
    const { api } = await abrirSaida({ "GET /pendencias-hoje": () => ({ status: 200, corpo: PENDENCIAS }) });
    await userEvent.click(await screen.findByRole("link", { name: "Ver no Início" }));
    expect(await screen.findByText("Tela do Início")).toBeInTheDocument();
    expect(api.vezes("POST /turno/sair")).toBe(0);
  });

  it("'Voltar ao turno' não sai", async () => {
    const { api } = await abrirSaida({ "GET /pendencias-hoje": () => ({ status: 200, corpo: PENDENCIAS }) });
    await userEvent.click(await screen.findByRole("button", { name: "Voltar ao turno" }));
    expect(screen.queryByText(/Ainda faltam:/)).not.toBeInTheDocument();
    expect(api.vezes("POST /turno/sair")).toBe(0);
  });

  it("sem pendências sai direto, sem aviso", async () => {
    const { api } = await abrirSaida({});
    await vi.waitFor(() => expect(api.vezes("POST /turno/sair")).toBe(1));
    expect(screen.queryByText(/Ainda faltam:/)).not.toBeInTheDocument();
  });

  it("se a leitura das pendências falhar, não trava a saída", async () => {
    const { api } = await abrirSaida({ "GET /pendencias-hoje": () => ({ status: 500, corpo: { detail: "erro" } }) });
    await vi.waitFor(() => expect(api.vezes("POST /turno/sair")).toBe(1));
  });
});
