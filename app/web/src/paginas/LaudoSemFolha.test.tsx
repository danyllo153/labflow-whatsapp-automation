import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import LaudoEsterilizacao from "./LaudoEsterilizacao";

const CONFIG = { base: "/laudos/recebimento-fcoj", titulo: "Laudo do recebimento de FCOJ", rotulo: "Laudo FCOJ", explicacao: "x", unidade: "lotes", semFolha: true };
const LAUDOS = { pode_enviar_modelo: false, modelo_enviado: true, modelo_enviado_em: null, paginas: [] };

function abrir(quantidade: () => number, distribuir: () => void, config = CONFIG) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo: "Analista" } }),
    "GET /laudos/recebimento-fcoj": () => ({ status: 200, corpo: LAUDOS }),
    "GET /laudos/recebimento-fcoj/sem-folha": () => ({ status: 200, corpo: { quantidade: quantidade() } }),
    "POST /laudos/recebimento-fcoj/distribuir-sem-folha": () => {
      distribuir();
      return { status: 200, corpo: { distribuidos: 3 } };
    },
  });
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <LaudoEsterilizacao versao={0} config={config} />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => {
  cleanup();
  vi.unstubAllGlobals();
});

describe("Lotes sem folha (15/12)", () => {
  it("avisa quantos estão sem folha e só distribui depois do Confirmar", async () => {
    let n = 3;
    abrir(() => n, () => { n = 0; });
    const laudo = await screen.findByRole("region", { name: "Laudo FCOJ" });
    expect(await within(laudo).findByText(/3 lotes registrados estão sem folha/)).toBeInTheDocument();
    await userEvent.click(within(laudo).getByRole("button", { name: "Distribuir lotes sem folha" }));
    const grupo = within(laudo).getByRole("group", { name: "Confirmar: distribuir lotes sem folha" });
    expect(grupo).toHaveTextContent("Distribuir 3 lotes em folhas, do mais antigo para o mais novo");
    await userEvent.click(within(grupo).getByRole("button", { name: "Distribuir 3 lotes" }));
    await vi.waitFor(() => expect(within(laudo).queryByText(/sem folha/)).not.toBeInTheDocument());
  });

  it("Voltar não distribui nada e sem lotes sem folha o aviso some", async () => {
    const distribuir = vi.fn();
    abrir(() => 1, distribuir);
    const laudo = await screen.findByRole("region", { name: "Laudo FCOJ" });
    await userEvent.click(await within(laudo).findByRole("button", { name: "Distribuir lotes sem folha" }));
    await userEvent.click(within(laudo).getByRole("button", { name: "Voltar" }));
    expect(distribuir).not.toHaveBeenCalled();
    cleanup();
    abrir(() => 0, distribuir);
    await screen.findByRole("region", { name: "Laudo FCOJ" });
    expect(screen.queryByText(/sem folha/)).not.toBeInTheDocument();
  });
});
