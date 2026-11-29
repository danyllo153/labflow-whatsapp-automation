import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";

const ITEM = {
  id: 12,
  tipo: "loads",
  tela: "Recebimento",
  rotulo: "Load 90001 · 9100",
  itens: 62,
  excluido_por: "Ana Souza",
  excluido_em: "29/11/2026 10:15",
  dias_restantes: 28,
};

function abrir(lista: unknown[] = [ITEM], rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode: ["ver_paginas", "usar_lixeira"] } }),
    "GET /lixeira": () => ({ status: 200, corpo: { dias: 30, itens: lista } }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/admin/lixeira"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Lixeira", () => {
  it("lista o que foi excluído, quem excluiu, quando e quantos dias faltam", async () => {
    abrir();
    const cartao = await screen.findByRole("region", { name: "Load 90001 · 9100" });
    expect(cartao).toHaveTextContent("Recebimento · excluído por Ana Souza em 29/11/2026 10:15");
    expect(cartao).toHaveTextContent("62 registros foram junto");
    expect(cartao).toHaveTextContent("Some de vez em 28 dias.");
  });

  it("restaurar chama a API, avisa e atualiza a lista", async () => {
    let restaurado = false;
    const api = abrir([ITEM], {
      "GET /lixeira": () => ({ status: 200, corpo: { dias: 30, itens: restaurado ? [] : [ITEM] } }),
      "POST /lixeira/12/restaurar": () => ((restaurado = true), { status: 200, corpo: { rotulo: "Load 90001 · 9100", tela: "Recebimento" } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Restaurar Load 90001 · 9100" }));
    expect(api.vezes("POST /lixeira/12/restaurar")).toBe(1);
    expect(await screen.findByText("Load 90001 · 9100 voltou para Recebimento.")).toBeInTheDocument();
    expect(await screen.findByText("A Lixeira está vazia.")).toBeInTheDocument();
  });

  it("mostra a recusa de restaurar como veio do servidor", async () => {
    abrir([ITEM], {
      "POST /lixeira/12/restaurar": () => ({ status: 409, corpo: { detail: "Não dá para restaurar: já existe outro registro igual (mesmo número ou mesma chave)." } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Restaurar Load 90001 · 9100" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Não dá para restaurar");
    expect(screen.getByRole("region", { name: "Load 90001 · 9100" })).toBeInTheDocument(); // continua na Lixeira
  });

  it("vazia, diz que está vazia; o atalho fica ao lado da engrenagem das Configurações", async () => {
    abrir([]);
    expect(await screen.findByText("A Lixeira está vazia.")).toBeInTheDocument();
    const topo = screen.getByRole("link", { name: "Configurações" }).parentElement as HTMLElement;
    expect(within(topo).getByRole("link", { name: "Lixeira" })).toHaveAttribute("href", "/admin/lixeira");
  });
});
