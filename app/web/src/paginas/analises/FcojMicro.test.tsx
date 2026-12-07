import { render, screen, waitFor, within } from "@testing-library/react";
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
    await screen.findByRole("table");
    // a legenda também traz "Atenção" e "Acima do limite": a pílula é a que está dentro da tabela (D21)
    const pilula = (t: string) => screen.getAllByText(t).find((e) => e.closest("table"))!;
    expect(pilula("Acima do limite")).toHaveClass("etiqueta-nao-ok");
    expect(pilula("Atenção")).toHaveClass("etiqueta-pendente");
    expect(pilula("Ok")).toHaveClass("etiqueta-ok");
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
    expect(legenda).toHaveTextContent("Ok");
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

  describe("aviso antes de salvar fora do limite (S5, CT-C6)", () => {
    const LIMITES = { dia: "2026-12-01", tanquinho: { ct: { alerta: 15, acao: 20 }, bl: { alerta: null, acao: null } }, swab_srk: { ct: { alerta: null, acao: 2 }, bl: { alerta: null, acao: null } } };
    const pendente = () => lista([coleta([bomba(0, { ct48: null, ct_situacao: "pendente" })])]);
    const abrirCompletar = (limites: unknown = LIMITES) =>
      abrir("/analises/tanquinhos-fcoj?aba=resultados", pendente(), {
        "GET /fcoj-micro/limites-vigentes?dia=2026-12-01": () => ({ status: 200, corpo: limites }),
        "PUT /fcoj-micro/tanquinhos/bombas/10": () => ({ status: 200, corpo: lista([coleta([bomba(0)])]) }),
      });
    const gravacoes = (api: ReturnType<typeof abrir>) => api.chamadas.filter((c) => c.rota === "PUT /fcoj-micro/tanquinhos/bombas/10");

    it("acima da ação pergunta; cancelar não grava; confirmar grava uma vez", async () => {
      const api = abrirCompletar();
      await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "25");
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      expect(await screen.findByText("C.T 48h = 25: acima da ação (20). Salvar mesmo assim?")).toBeInTheDocument();
      expect(gravacoes(api)).toHaveLength(0);
      await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
      expect(screen.queryByText(/Salvar mesmo assim\?/)).toBeNull();
      expect(gravacoes(api)).toHaveLength(0);
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      await userEvent.click(await screen.findByRole("button", { name: "Salvar mesmo assim" }));
      await waitFor(() => expect(gravacoes(api)).toHaveLength(1));
      expect(gravacoes(api)[0].corpo).toEqual({ ct48: "25" });
    });

    it("D22: o aviso fica numa linha inteira abaixo da bomba, fora da célula", async () => {
      abrirCompletar();
      await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "25");
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      const aviso = await screen.findByRole("alertdialog", { name: "Resultado fora do limite" });
      const celula = aviso.closest("td");
      expect(celula).not.toBeNull();
      expect(celula).toHaveAttribute("colspan");
      expect(celula!.closest("tr")).toHaveClass("linha-aviso-limite");
      expect(within(screen.getByLabelText("Completar C.T 48h da Bomba 0")).queryByRole("alertdialog")).toBeNull();
      await userEvent.click(screen.getByRole("button", { name: "Cancelar" }));
      expect(document.querySelector(".linha-aviso-limite")).toBeNull();
    });

    it("acima só do alerta também pergunta", async () => {
      abrirCompletar();
      await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "17");
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      expect(await screen.findByText("C.T 48h = 17: acima do alerta (15). Salvar mesmo assim?")).toBeInTheDocument();
    });

    it('"<10" não pergunta e grava direto', async () => {
      const api = abrirCompletar({ ...LIMITES, tanquinho: { ...LIMITES.tanquinho, ct: { alerta: 1, acao: 2 } } });
      await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "<10");
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      await waitFor(() => expect(gravacoes(api)).toHaveLength(1));
      expect(screen.queryByText(/Salvar mesmo assim\?/)).toBeNull();
    });

    it("sem limite cadastrado não pergunta e grava direto", async () => {
      const vazio = { alerta: null, acao: null };
      const api = abrirCompletar({ ...LIMITES, tanquinho: { ct: vazio, bl: vazio } });
      await userEvent.type(await screen.findByLabelText("C.T 48h da Bomba 0"), "999");
      await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
      await waitFor(() => expect(gravacoes(api)).toHaveLength(1));
      expect(screen.queryByText(/Salvar mesmo assim\?/)).toBeNull();
    });
  });

  it("S3: a coleta registrada aparece embaixo do formulário, sem trocar de aba", async () => {
    const hoje = new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
    let gravada = false;
    abrir("/analises/tanquinhos-fcoj", lista(), {
      "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: lista(gravada ? [{ ...coleta([bomba(0, { ct48: null, ct_situacao: "pendente" })]), coletado_em: hoje }] : []) }),
      "POST /fcoj-micro/tanquinhos": (corpo) => {
        if (!corpo.previa) gravada = true;
        return { status: 200, corpo: { ...coleta([bomba(0, { id: corpo.previa ? null : 10 })]), coletado_em: hoje, id: corpo.previa ? null : 1 } };
      },
    });
    expect(await screen.findByText("Nada lançado hoje ainda.")).toBeInTheDocument();
    const grupo = await screen.findByRole("group", { name: "Bombas coletadas" });
    await userEvent.click(within(grupo).getByRole("button", { name: "Bomba 0" }));
    await userEvent.click(screen.getByRole("button", { name: "Conferir" }));
    await userEvent.click(await screen.findByRole("button", { name: "Confirmar" }));
    const lancado = await screen.findByRole("region", { name: "Lançado hoje" });
    expect(await within(lancado).findByText("Bomba 0")).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Registrar Tanquinhos de FCOJ" })).toBeInTheDocument(); // continua na mesma aba
  });

  it("quem só consulta não vê o registrar", async () => {
    abrir("/analises/tanquinhos-fcoj", lista([], { pode_lancar: false }));
    await screen.findByRole("heading", { name: "Tanquinhos de FCOJ" });
    expect(screen.queryByRole("form", { name: /Registrar/ })).toBeNull();
  });
});
