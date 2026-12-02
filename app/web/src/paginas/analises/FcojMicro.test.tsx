import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise"] };

const linha = (extra: Record<string, unknown> = {}) => ({
  id: 1, identificacao: "Amostra A", coletado_em: "2026-12-01", diluicao: null, ct: 5, bl: 2,
  ct_situacao: "ok", bl_situacao: "ok", situacao: "ok", texto: "Dentro do limite", registrado_por: "Ana Souza", ...extra,
});
const lista = (extra: Record<string, unknown> = {}) => ({
  titulo: "Tanquinhos de FCOJ", nome_da_acao: "Ação", pode_lancar: true, tem_limites: true, itens: [linha()], ...extra,
});

function abrir(caminho: string, corpoDaLista: unknown, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: ANALISTA }),
    "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: corpoDaLista }),
    "GET /fcoj-micro/swab-srk": () => ({ status: 200, corpo: corpoDaLista }),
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

describe("Tanquinhos de FCOJ e Swab SRK (P18, P19)", () => {
  it("aparece no menu Análises FCOJ, junto dos outros apps do grupo", async () => {
    abrir("/paginas", lista());
    expect(await screen.findByRole("link", { name: /Tanquinhos de FCOJ/ })).toHaveAttribute("href", "/analises/tanquinhos-fcoj");
    expect(screen.getByRole("link", { name: /Swab SRK/ })).toHaveAttribute("href", "/analises/swab-srk");
  });

  it("mostra a situação com texto e cor: ação, alerta, ok", async () => {
    abrir("/analises/tanquinhos-fcoj", lista({ itens: [
      linha({ id: 3, identificacao: "C", ct: 900, ct_situacao: "acao", situacao: "acao", texto: "Passou da ação" }),
      linha({ id: 2, identificacao: "B", ct: 600, ct_situacao: "alerta", situacao: "alerta", texto: "Alerta" }),
      linha(),
    ] }));
    expect(await screen.findByText("Passou da ação")).toHaveClass("etiqueta-nao-ok");
    expect(screen.getByText("Alerta")).toHaveClass("etiqueta-pendente");
    expect(screen.getByText("Dentro do limite")).toHaveClass("etiqueta-ok");
  });

  it("sem limite cadastrado: avisa e não pinta de verde nem de vermelho", async () => {
    abrir("/analises/tanquinhos-fcoj", lista({ tem_limites: false, itens: [
      linha({ ct_situacao: "sem_limite", bl_situacao: "sem_limite", situacao: "sem_limite", texto: "Sem limite cadastrado" }),
    ] }));
    const etiqueta = await screen.findByText("Sem limite cadastrado", { selector: "span" });
    expect(etiqueta).toHaveClass("etiqueta-neutra");
    expect(etiqueta).not.toHaveClass("etiqueta-ok");
    expect(etiqueta).not.toHaveClass("etiqueta-nao-ok");
    expect(screen.getByText(/Ainda não há limite cadastrado/)).toBeInTheDocument();
  });

  it("registra pela prévia e só grava no Confirmar", async () => {
    const api = abrir("/analises/tanquinhos-fcoj", lista({ itens: [] }), {
      "POST /fcoj-micro/tanquinhos": (corpo) => ({ status: 200, corpo: linha({ id: corpo.previa ? null : 9, ct: corpo.ct, bl: corpo.bl }) }),
    });
    const form = await screen.findByRole("form", { name: /Registrar Tanquinhos/ });
    await userEvent.type(within(form).getByLabelText("Identificação da amostra"), "Tanque 1");
    await userEvent.type(within(form).getByLabelText("Contagem"), "12,5");
    await userEvent.type(within(form).getByLabelText("B.L"), "3");
    await userEvent.click(within(form).getByRole("button", { name: "Conferir" }));
    expect(await screen.findByRole("group", { name: /Prévia/ })).toBeInTheDocument();
    expect(api.chamadas.filter((c) => c.rota === "POST /fcoj-micro/tanquinhos")).toHaveLength(1);
    expect(api.chamadas.find((c) => c.rota === "POST /fcoj-micro/tanquinhos")?.corpo).toMatchObject({ previa: true, ct: 12.5, bl: 3, identificacao: "Tanque 1" });
    await userEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    const posts = api.chamadas.filter((c) => c.rota === "POST /fcoj-micro/tanquinhos");
    expect(posts).toHaveLength(2);
    expect(posts[1].corpo.previa).toBe(false);
    expect(await screen.findByText("Tanquinhos de FCOJ: resultado registrado.")).toBeInTheDocument();
  });

  it("recusa número negativo ou texto antes de falar com o servidor", async () => {
    const api = abrir("/analises/tanquinhos-fcoj", lista({ itens: [] }));
    const form = await screen.findByRole("form", { name: /Registrar Tanquinhos/ });
    await userEvent.type(within(form).getByLabelText("Identificação da amostra"), "Tanque 1");
    await userEvent.type(within(form).getByLabelText("Contagem"), "-4");
    await userEvent.click(within(form).getByRole("button", { name: "Conferir" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use só números");
    expect(api.chamadas.some((c) => c.rota.startsWith("POST"))).toBe(false);
  });

  it("Swab SRK: diluição começa em 1 e vai no pedido; o limite tem esse nome", async () => {
    const api = abrir("/analises/swab-srk", lista({ titulo: "Swab SRK", nome_da_acao: "Limite", itens: [] }), {
      "POST /fcoj-micro/swab-srk": (corpo) => ({ status: 200, corpo: linha({ id: null, diluicao: corpo.diluicao }) }),
    });
    const form = await screen.findByRole("form", { name: /Registrar Swab SRK/ });
    expect(within(form).getByLabelText("Diluição")).toHaveValue("1");
    await userEvent.type(within(form).getByLabelText("Identificação da amostra"), "Ponto 1");
    await userEvent.type(within(form).getByLabelText("C.T"), "4");
    await userEvent.click(within(form).getByRole("button", { name: "Conferir" }));
    await screen.findByRole("group", { name: /Prévia/ });
    expect(api.chamadas.find((c) => c.rota === "POST /fcoj-micro/swab-srk")?.corpo).toMatchObject({ diluicao: 1, ct: 4, bl: null });
  });

  it("texto de amostra vira texto, nunca HTML", async () => {
    abrir("/analises/tanquinhos-fcoj", lista({ itens: [linha({ identificacao: "<img src=x onerror=alert(1)>" })] }));
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("quem só consulta não vê o formulário", async () => {
    abrir("/analises/swab-srk", lista({ pode_lancar: false }));
    await screen.findByText("Resultados");
    expect(screen.queryByRole("form", { name: /Registrar/ })).toBeNull();
  });

  it("completa só o resultado que falta", async () => {
    const api = abrir("/analises/tanquinhos-fcoj", lista({ itens: [linha({ bl: null, bl_situacao: "pendente" })] }), {
      "PUT /fcoj-micro/tanquinhos/1": () => ({ status: 200, corpo: lista() }),
    });
    await userEvent.type(await screen.findByLabelText("B.L da amostra 1"), "4");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /fcoj-micro/tanquinhos/1")?.corpo).toEqual({ bl: 4 });
  });
});
