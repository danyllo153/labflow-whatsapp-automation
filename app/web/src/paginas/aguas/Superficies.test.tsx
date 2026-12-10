import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const QUEM = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };

function abrir(caminho: string, tipo: "Baia" | "Linha") {
  servidorFalso({
    "GET /me": () => ({ status: 200, corpo: QUEM }),
    "GET /aguas/superficies?tipo=Baia": () => ({ status: 200, corpo: { tipo, pode_coletar: true, pode_lancar: true, coletas: [] } }),
    "GET /aguas/superficies?tipo=Linha": () => ({ status: 200, corpo: { tipo, pode_coletar: true, pode_lancar: true, coletas: [] } }),
  });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
}

afterEach(() => vi.unstubAllGlobals());

describe("CIP: caixinhas de baia e linha marcadas ficam azuis (estilo do kit)", () => {
  it.each([
    ["/paginas/baias", "Baia", "Baia 7"],
    ["/paginas/linhas", "Linha", "Linha 3"],
  ] as const)("%s: marcar liga aria-pressed e a classe botao-tipo (azul do kit, claro e escuro)", async (caminho, tipo, nome) => {
    abrir(caminho, tipo);
    const form = await screen.findByRole("form", { name: /Nova coleta/ });
    const botao = within(form).getByRole("button", { name: nome });
    expect(botao).toHaveAttribute("aria-pressed", "false");
    expect(botao).toHaveClass("botao-tipo"); // o botao-tipo[aria-pressed=true] é o azul cheio do kit; só botao-secundario perdia para o kit-visual
    await userEvent.click(botao);
    expect(within(form).getByRole("button", { name: nome })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(form).getByRole("button", { name: nome }));
    expect(within(form).getByRole("button", { name: nome })).toHaveAttribute("aria-pressed", "false");
  });
});
