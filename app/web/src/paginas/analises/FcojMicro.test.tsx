import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise"] };

const bomba = (n: number, extra: Record<string, unknown> = {}) => ({
  id: 10 + n, bomba: n, nome: `Bomba ${n}`, lote: "B", swab: false, ct48: 5, bl72: 2, bl120: 1,
  ct_situacao: "ok", bl72_situacao: "ok", bl120_situacao: "ok", situacao: "ok", texto: "Dentro do limite", ...extra,
});
const lista = (coletas: unknown[] = [], extra: Record<string, unknown> = {}) => ({ pode_lancar: true, tem_limites: true, coletas, ...extra });
const coleta = (bombas: unknown[]) => ({ id: 1, coletado_em: "2026-12-01", registrado_por: "Ana Souza", bombas });

function abrir(caminho: string, corpoDaLista: unknown, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: ANALISTA }),
    "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: corpoDaLista }),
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

describe("Tanquinhos de FCOJ, com Swab dentro (P18, P19)", () => {
  it("aparece no menu Análises FCOJ e não existe tela separada do Swab SRK", async () => {
    abrir("/paginas", lista());
    expect(await screen.findByRole("link", { name: /Tanquinhos de FCOJ/ })).toHaveAttribute("href", "/analises/tanquinhos-fcoj");
    expect(screen.queryByRole("link", { name: /Swab SRK/ })).toBeNull();
  });

  it("tem os botões Bomba 0 a 5 e, embaixo de cada um, a opção Swab", async () => {
    abrir("/analises/tanquinhos-fcoj", lista());
    const grupo = await screen.findByRole("group", { name: "Bombas coletadas" });
    expect(within(grupo).getAllByRole("button").map((b) => b.textContent)).toEqual(["Bomba 0", "Bomba 1", "Bomba 2", "Bomba 3", "Bomba 4", "Bomba 5"]);
    expect(within(grupo).getAllByRole("checkbox")).toHaveLength(6);
    expect(within(grupo).getByLabelText("Swab da bomba 1")).toBeDisabled(); // sem a bomba marcada, sem Swab
  });

  it("registra as bombas marcadas com Swab pela prévia e só grava no Confirmar", async () => {
    const api = abrir("/analises/tanquinhos-fcoj", lista(), {
      "POST /fcoj-micro/tanquinhos": (corpo) => ({
        status: 200,
        corpo: { ...coleta(corpo.bombas.map((b: { bomba: number; swab: boolean }) => bomba(b.bomba, { swab: b.swab, id: corpo.previa ? null : 50 + b.bomba }))), id: corpo.previa ? null : 7 },
      }),
    });
    const grupo = await screen.findByRole("group", { name: "Bombas coletadas" });
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 0" }));
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 2" }));
    await userEvent.click(within(grupo).getByLabelText("Swab da bomba 2"));
    await userEvent.click(screen.getByRole("button", { name: "Conferir" }));
    const previa = await screen.findByRole("group", { name: /Prévia/ });
    expect(previa).toHaveTextContent("Bomba 0, Bomba 2 (Swab)");
    expect(api.chamadas.find((c) => c.rota === "POST /fcoj-micro/tanquinhos")?.corpo).toMatchObject({
      previa: true, bombas: [{ bomba: 0, swab: false }, { bomba: 2, swab: true }],
    });
    await userEvent.click(screen.getByRole("button", { name: "Confirmar" }));
    const posts = api.chamadas.filter((c) => c.rota === "POST /fcoj-micro/tanquinhos");
    expect(posts).toHaveLength(2);
    expect(posts[1].corpo.previa).toBe(false);
  });

  it("desmarcar a bomba tira o Swab dela", async () => {
    const api = abrir("/analises/tanquinhos-fcoj", lista(), {
      "POST /fcoj-micro/tanquinhos": (corpo) => ({ status: 200, corpo: { ...coleta(corpo.bombas.map((b: { bomba: number }) => bomba(b.bomba))), id: null } }),
    });
    const grupo = await screen.findByRole("group", { name: "Bombas coletadas" });
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 1" }));
    await userEvent.click(within(grupo).getByLabelText("Swab da bomba 1"));
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 1" })); // desmarca
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 4" }));
    await userEvent.click(screen.getByRole("button", { name: "Conferir" }));
    await screen.findByRole("group", { name: /Prévia/ });
    expect(api.chamadas.find((c) => c.rota === "POST /fcoj-micro/tanquinhos")?.corpo.bombas).toEqual([{ bomba: 4, swab: false }]);
  });

  it("mostra a situação com texto e cor: ação, alerta, ok", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([
      bomba(0, { ct48: 900, ct_situacao: "acao", situacao: "acao", texto: "Passou da ação" }),
      bomba(1, { ct48: 600, ct_situacao: "alerta", situacao: "alerta", texto: "Alerta" }),
      bomba(2),
    ])]));
    expect(await screen.findByText("Passou da ação")).toHaveClass("etiqueta-nao-ok");
    expect(screen.getByText("Alerta")).toHaveClass("etiqueta-pendente");
    expect(screen.getByText("Dentro do limite")).toHaveClass("etiqueta-ok");
  });

  it("valores: amarelo na atenção, vermelho acima do limite, sem cor no normal; com legenda", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([
      bomba(0, { ct48: 111, bl72: 222, bl120: 333, ct_situacao: "ok", bl72_situacao: "alerta", bl120_situacao: "acao", situacao: "acao", texto: "Passou da ação" }),
    ])]));
    const ok = await screen.findByText("111");
    expect(ok.className).toBe("");
    expect(screen.getByText("222")).toHaveClass("etiqueta-pendente");
    expect(screen.getByText("333")).toHaveClass("etiqueta-nao-ok");
    const legenda = screen.getByLabelText("Legenda das cores");
    expect(legenda).toHaveTextContent("Atenção");
    expect(legenda).toHaveTextContent("Acima do limite");
  });

  it("sem limite cadastrado: avisa e não pinta de verde nem de vermelho", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([
      bomba(0, { ct_situacao: "sem_limite", bl72_situacao: "sem_limite", bl120_situacao: "sem_limite", situacao: "sem_limite", texto: "Sem limite cadastrado" }),
    ])], { tem_limites: false }));
    const etiqueta = await screen.findByText("Sem limite cadastrado", { selector: "span" });
    expect(etiqueta).toHaveClass("etiqueta-neutra");
    expect(etiqueta).not.toHaveClass("etiqueta-ok");
    expect(etiqueta).not.toHaveClass("etiqueta-nao-ok");
    expect(screen.getByText(/Ainda não há limite cadastrado/)).toBeInTheDocument();
  });

  it("a bomba com Swab leva a marca na tabela", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([bomba(0), bomba(1, { swab: true })])]));
    const linha = (await screen.findByText("Bomba 1")).closest("tr") as HTMLElement;
    expect(linha).toHaveTextContent("Swab");
    expect((screen.getByText("Bomba 0").closest("tr") as HTMLElement).textContent).not.toContain("Swab");
  });

  it("completa só o resultado que falta, com número", async () => {
    const api = abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([bomba(0, { bl120: null, bl120_situacao: "pendente" })])]), {
      "PUT /fcoj-micro/tanquinhos/bombas/10": () => ({ status: 200, corpo: lista([coleta([bomba(0)])]) }),
    });
    await userEvent.type(await screen.findByLabelText("B.L 120h da Bomba 0"), "-4");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use só números");
    await userEvent.clear(screen.getByLabelText("B.L 120h da Bomba 0"));
    await userEvent.type(screen.getByLabelText("B.L 120h da Bomba 0"), "4,5");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /fcoj-micro/tanquinhos/bombas/10")?.corpo).toEqual({ bl120: "4.5" });
  });

  it.each([["<10", "<10"], ["< 10", "<10"], [">300", ">300"], ["10", "10"]])("aceita %s e envia %s", async (digitado, enviado) => {
    const api = abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([bomba(0, { ct48: null, ct_situacao: "pendente" })])]), {
      "PUT /fcoj-micro/tanquinhos/bombas/10": () => ({ status: 200, corpo: lista([coleta([bomba(0)])]) }),
    });
    await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), digitado);
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /fcoj-micro/tanquinhos/bombas/10")?.corpo).toEqual({ ct48: enviado });
  });

  it("recusa texto solto como abc", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=resultados", lista([coleta([bomba(0, { ct48: null, ct_situacao: "pendente" })])]));
    await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "abc");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Use só números");
  });

  it("quem só consulta não vê o registrar", async () => {
    abrir("/analises/tanquinhos-fcoj", lista([], { pode_lancar: false }));
    await screen.findByRole("heading", { name: "Tanquinhos de FCOJ" });
    expect(screen.queryByRole("form", { name: /Registrar/ })).toBeNull();
  });
});
