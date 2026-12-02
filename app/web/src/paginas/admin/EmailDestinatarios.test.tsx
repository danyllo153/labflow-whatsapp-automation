import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ADMIN = { ...ANA, cargo: "Admin", pode: ["ver_paginas", "configurar_turnos"] };
const ana = { id: 1, email: "ana@exemplo.com", nome: "Ana Teste", ativo: true, criado_por: "Admin Teste", criado_em: "2026-12-02T12:00:00+00:00" };

function abrir(lista: unknown[] = [], rotas: Parameters<typeof servidorFalso>[0] = {}, cargo = ADMIN) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: cargo }),
    "GET /admin/email-destinatarios": () => ({ status: 200, corpo: lista }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/admin/email-destinatarios"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Admin → Destinatários do e-mail (C40)", () => {
  it("nasce vazio e avisa", async () => {
    abrir();
    expect(await screen.findByText("Nenhum destinatário cadastrado ainda.")).toBeInTheDocument();
  });

  it("lista os cadastrados com a situação, e o texto entra como texto (sem HTML)", async () => {
    abrir([{ ...ana, nome: "<b>Ana</b>" }, { ...ana, id: 2, email: "bia@exemplo.com", nome: null, ativo: false }]);
    expect(await screen.findByText(/<b>Ana<\/b> · ana@exemplo.com/)).toBeInTheDocument();
    const lista = screen.getByRole("region", { name: "Destinatários cadastrados" });
    expect(lista.querySelector("b")).toBeNull();
    expect(within(lista).getByText("Desativado")).toBeInTheDocument();
  });

  it("cadastra e manda o e-mail e o nome para a API", async () => {
    const api = abrir([], { "POST /admin/email-destinatarios": () => ({ status: 201, corpo: [ana] }) });
    const form = await screen.findByRole("form", { name: "Novo destinatário" });
    await userEvent.type(within(form).getByLabelText("E-mail"), "ana@exemplo.com");
    await userEvent.type(within(form).getByLabelText("Nome (opcional)"), "Ana Teste");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar" }));
    expect(await screen.findByText("Destinatário cadastrado.")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /admin/email-destinatarios")?.corpo).toEqual({ email: "ana@exemplo.com", nome: "Ana Teste" });
  });

  it.each(["ana@exemplo.com;bia@exemplo.com", "ana@exemplo.com,bia@exemplo.com", "ana bia@exemplo.com", "sem-arroba"])(
    "recusa %s antes de chamar a API",
    async (ruim) => {
      const api = abrir();
      const form = await screen.findByRole("form", { name: "Novo destinatário" });
      await userEvent.type(within(form).getByLabelText("E-mail"), ruim);
      await userEvent.click(within(form).getByRole("button", { name: "Cadastrar" }));
      expect(await screen.findByRole("alert")).toHaveTextContent("único e-mail válido");
      expect(api.vezes("POST /admin/email-destinatarios")).toBe(0);
    },
  );

  it("mostra o erro da API (duplicado)", async () => {
    abrir([ana], { "POST /admin/email-destinatarios": () => ({ status: 409, corpo: { detail: "Esse e-mail já está cadastrado." } }) });
    const form = await screen.findByRole("form", { name: "Novo destinatário" });
    await userEvent.type(within(form).getByLabelText("E-mail"), "ana@exemplo.com");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("já está cadastrado");
  });

  it("desativa e reativa pelo botão", async () => {
    const api = abrir([ana], { "PUT /admin/email-destinatarios/1": (c) => ({ status: 200, corpo: [{ ...ana, ativo: c.ativo }] }) });
    await userEvent.click(await screen.findByRole("button", { name: "Desativar ana@exemplo.com" }));
    expect(await screen.findByText("Destinatário desativado.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Reativar ana@exemplo.com" }));
    expect(await screen.findByText("Destinatário reativado.")).toBeInTheDocument();
    expect(api.chamadas.filter((c) => c.rota === "PUT /admin/email-destinatarios/1").map((c) => c.corpo)).toEqual([{ ativo: false }, { ativo: true }]);
  });

  it("aparece no menu lateral só para quem pode configurar", async () => {
    abrir();
    expect(await screen.findAllByRole("link", { name: "Destinatários do e-mail" })).not.toHaveLength(0);
  });
});
