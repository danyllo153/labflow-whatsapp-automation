import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA } from "../../testes-servidor";
import type { DesvioDaFolha } from "./DesvioEmAnalise";

// Dados FICTÍCIOS: nada de empresa, fábrica, navio ou pessoa de verdade.
const ANALISTA = { ...ANA, nome: "Analista Teste", pode: ["ver_paginas", "registrar_analise"] };
const CONSULTOR = { ...ANA, cargo: "Consultor", pode: ["ver_paginas"] };
const PESSOAS = { eu: 1, pessoas: [{ id: 1, nome: "Analista Teste" }, { id: 2, nome: "Outra Analista" }] };
const DROP = { desvio_id: 31, drop: "D10", origem: "Terra", tanque: "44", navio: null, aberto_em: "2026-12-01", prazo: "2026-12-06", situacao: "No prazo" };

function folha(id: number, extra: Partial<DesvioDaFolha> = {}): DesvioDaFolha {
  return {
    id, local_ocorrencia: "NAVIO TESTE", load_batch: "L-1", lote: "", fabrica: "FÁBRICA X", tq_tmg: "", tq_navio: "3S", analista_id: 1, analista: "Analista Teste",
    analises: "C.T 48h", inicio: "2026-12-01", fim: null, ocorrencia: "<b>Colônia</b> fictícia", planejamento: "", conclusao: "", situacao: "em_analise",
    criado_em: "01/12/2026 10:00", atualizado_em: "01/12/2026 10:00", finalizado_em: null, ...extra,
  };
}

/** Um servidor falso com estado: o que se grava volta na lista, como na API. */
function abrir(pessoa: unknown = ANALISTA, caminho = "/analises/desvios?aba=analise", inicial: DesvioDaFolha[] = []) {
  const itens = [...inicial];
  const chamadas: { metodo: string; url: string; corpo: any }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const metodo = init?.method ?? "GET";
      const corpo = typeof init?.body === "string" ? JSON.parse(init.body) : undefined;
      chamadas.push({ metodo, url, corpo });
      const so = url.split("?")[0];
      const json = (c: unknown, status = 200) => new Response(JSON.stringify(c), { status, headers: { "Content-Type": "application/json" } });
      const quem = (id: number) => PESSOAS.pessoas.find((p) => p.id === (id ?? 1))?.nome ?? "";
      if (so === "/me") return json(pessoa);
      if (so === "/ambiente") return json({ demonstracao: false });
      if (so === "/turno/pessoas-ativas") return json(PESSOAS);
      if (so === "/analises/desvios") return json({ para_abrir: [], abertos: [], abertos_drop: [DROP], dia_finalizado: false });
      if (so === "/paginas/desvios-historico") return json({ total: 0, mostrando: 0, itens: [] });
      if (so === "/paginas/desvios-historico/laudo/modelo") return json({ modelo_enviado: false, modelo_enviado_em: null, pode_enviar_modelo: false });
      if (so === "/paginas/desvios-analise" && metodo === "GET")
        return json({ em_analise: itens.filter((i) => i.situacao === "em_analise"), finalizados: itens.filter((i) => i.situacao === "finalizado"), total_finalizados: 0 });
      if (so === "/paginas/desvios-analise" && metodo === "POST") {
        const novo = folha(itens.length + 10, { ...corpo, analista: quem(corpo.analista_id) });
        itens.push(novo);
        return json(novo, 201);
      }
      const m = so.match(/^\/paginas\/desvios-analise\/(\d+)(\/finalizar)?$/);
      if (m) {
        const i = itens.findIndex((x) => x.id === Number(m[1]));
        itens[i] = { ...itens[i], ...corpo, analista: quem(corpo.analista_id), ...(m[2] ? { situacao: "finalizado", finalizado_em: "03/12/2026 09:00" } : {}) };
        return json(itens[i]);
      }
      return json({ detail: "Not Found" }, 404);
    }),
  );
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return chamadas;
}

afterEach(() => vi.unstubAllGlobals());

describe("Desvios: aba Desvio em análise", () => {
  it("tem os campos na ordem da folha e o Analista já vem com quem está logado, com a lista para trocar", async () => {
    abrir();
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    const rotulos = Array.from(form.querySelectorAll("label, .campo > label")).map((l) => l.textContent?.trim().replace(/\s+/g, " "));
    const esperados = ["Local da ocorrência", "Load / Batch", "Lote", "Fábrica", "TQ TMG", "TQ Navio", "Analista", "Análises", "Início (início da análise)", "Fim (prazo final da análise)", "Ocorrência (resumo)", "Planejamento (o que será feito)", "Conclusão"];
    let ultimo = -1;
    for (const r of esperados) {
      const pos = rotulos.findIndex((x) => x?.startsWith(r));
      expect(pos, r).toBeGreaterThan(ultimo);
      ultimo = pos;
    }
    // o select existe antes de a lista de pessoas chegar: espera as opções e o valor (a lista vem de outra chamada)
    const analista = await within(form).findByLabelText("Analista");
    await waitFor(() => expect(within(analista).getAllByRole("option")).toHaveLength(2));
    await waitFor(() => expect(analista).toHaveValue("1"));
    expect(within(analista).getAllByRole("option").map((o) => o.textContent)).toEqual(["Analista Teste", "Outra Analista"]);
  });

  it("sem trocar o Analista, o rascunho vai com quem está logado (mesmo com a lista chegando depois da tela)", async () => {
    const chamadas = abrir();
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    const analista = await within(form).findByLabelText("Analista");
    await waitFor(() => expect(analista).toHaveValue("1"));
    await userEvent.click(within(form).getByRole("button", { name: "Salvar rascunho" }));
    await screen.findByText(/Rascunho salvo/);
    const post = chamadas.find((c) => c.metodo === "POST" && c.url === "/paginas/desvios-analise");
    expect(post?.corpo.analista_id).toBe(1);
  });

  it("salva como rascunho, volta a editar e a lista mostra o texto como texto", async () => {
    const chamadas = abrir();
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    await userEvent.type(within(form).getByLabelText("Local da ocorrência"), "NAVIO TESTE");
    await userEvent.type(within(form).getByLabelText("Ocorrência (resumo)"), "<b>Colônia</b> fictícia");
    const sel = await within(form).findByLabelText("Analista");
    await waitFor(() => expect(within(sel).getAllByRole("option")).toHaveLength(2));
    await userEvent.selectOptions(sel, "2");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar rascunho" }));
    expect(await screen.findByText(/Rascunho salvo/)).toBeInTheDocument();
    const post = chamadas.find((c) => c.metodo === "POST" && c.url === "/paginas/desvios-analise");
    expect(post?.corpo).toMatchObject({ local_ocorrencia: "NAVIO TESTE", analista_id: 2, ocorrencia: "<b>Colônia</b> fictícia", fim: null });
    expect(within(form).getByLabelText("Ocorrência (resumo)")).toHaveValue("<b>Colônia</b> fictícia"); // texto, nunca HTML
    expect(form.querySelector("b")).toBeNull();
    // editar: carrega o rascunho no formulário e o salvar vira PUT
    await userEvent.click(await screen.findByRole("button", { name: /Editar o desvio NAVIO TESTE/ }));
    expect(within(form).getByLabelText("Local da ocorrência")).toHaveValue("NAVIO TESTE");
    await userEvent.type(within(form).getByLabelText("Load / Batch"), "L-9");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar rascunho" }));
    await screen.findAllByText(/Rascunho salvo/);
    expect(chamadas.some((c) => c.metodo === "PUT" && /\/paginas\/desvios-analise\/\d+$/.test(c.url) && c.corpo.load_batch === "L-9")).toBe(true);
  });

  it("finalizar exige Conclusão e Fim e só grava depois da confirmação; o laudo aparece na aba Laudo", async () => {
    const chamadas = abrir();
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    await userEvent.type(within(form).getByLabelText("Local da ocorrência"), "NAVIO TESTE");
    await userEvent.click(within(form).getByRole("button", { name: "Finalizar" }));
    expect(await screen.findByText(/preencha a Conclusão e o Fim/)).toBeInTheDocument();
    expect(chamadas.filter((c) => c.metodo !== "GET")).toEqual([]);
    await userEvent.type(within(form).getByLabelText("Conclusão"), "Sem crescimento na repetição.");
    await userEvent.type(within(form).getByLabelText("Fim (prazo final da análise)"), "06122026");
    await userEvent.click(within(form).getByRole("button", { name: "Finalizar" }));
    expect(chamadas.filter((c) => c.metodo !== "GET")).toEqual([]); // ainda só perguntou
    await userEvent.click(within(await screen.findByRole("status", { name: "Finalizar o desvio" })).getByRole("button", { name: "Finalizar" })); // a confirmação, não o botão do formulário
    expect(await screen.findByText(/Desvio finalizado/)).toBeInTheDocument();
    const finais = chamadas.filter((c) => c.metodo !== "GET");
    expect(finais.map((c) => c.metodo + " " + c.url.replace(/\d+/, "N"))).toEqual(["POST /paginas/desvios-analise", "POST /paginas/desvios-analise/N/finalizar"]);
    expect(finais[1].corpo).toMatchObject({ conclusao: "Sem crescimento na repetição.", fim: "2026-12-06" });
    await userEvent.click(screen.getByRole("button", { name: "Laudo" }));
    const link = await screen.findByRole("link", { name: /Laudo do desvio NAVIO TESTE/ });
    expect(link).toHaveAttribute("href", expect.stringMatching(/^\/paginas\/desvios-analise\/\d+\/pdf$/));
  });

  it("aba Laudo: filtros por navio, análise, recebimento e período vão como parâmetros e o Limpar filtros volta tudo", async () => {
    const chamadas = abrir(ANALISTA, "/analises/desvios?aba=laudo", [folha(5, { situacao: "finalizado", finalizado_em: "03/12/2026 09:00", conclusao: "Ok" })]);
    await screen.findByRole("link", { name: /Laudo do desvio NAVIO TESTE/ });
    const filtros = screen.getByRole("form", { name: "Filtros dos desvios" });
    const limpar = within(filtros).getByRole("button", { name: "Limpar filtros" });
    expect(limpar).toBeDisabled();
    await userEvent.type(within(filtros).getByLabelText("Navio"), "3S");
    await userEvent.type(within(filtros).getByLabelText("Análise"), "C.T");
    await userEvent.type(within(filtros).getByLabelText("Recebimento"), "Embarque");
    await userEvent.type(within(filtros).getByLabelText("Data de"), "01112026");
    await userEvent.type(within(filtros).getByLabelText("Data até"), "30112026");
    await vi.waitFor(() => {
      const u = chamadas.filter((c) => c.metodo === "GET" && c.url.startsWith("/paginas/desvios-analise?")).slice(-1)[0]?.url ?? "";
      const q = new URLSearchParams(u.split("?")[1]);
      expect(Object.fromEntries(q)).toEqual({ navio: "3S", analise: "C.T", recebimento: "Embarque", de: "2026-11-01", ate: "2026-11-30" });
    });
    await userEvent.click(limpar);
    expect(within(filtros).getByLabelText("Navio")).toHaveValue("");
    await vi.waitFor(() => expect(chamadas.filter((c) => c.metodo === "GET").slice(-1)[0]?.url).toBe("/paginas/desvios-analise"));
  });

  it("aba Laudo: os campos de texto dos filtros têm o mesmo limite de 60 caracteres da API", async () => {
    abrir(ANALISTA, "/analises/desvios?aba=laudo");
    const filtros = await screen.findByRole("form", { name: "Filtros dos desvios" });
    for (const nome of ["Navio", "Análise", "Recebimento"]) expect(within(filtros).getByLabelText(nome)).toHaveAttribute("maxlength", "60");
  });

  it("liberado para todos: até o Consultor vê o formulário e o botão Finalizar", async () => {
    abrir(CONSULTOR);
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    expect(within(form).getByRole("button", { name: "Finalizar" })).toBeInTheDocument();
  });
});

describe("Drops: a parte de desvios saiu e os desvios de drop estão em Desvios", () => {
  it("o menu de Drops não tem mais a aba de desvios de drop", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(async (url: string) => {
        const so = url.split("?")[0];
        const corpo = so === "/me" ? ANALISTA : so === "/ambiente" ? { demonstracao: false } : so === "/analises/drops" ? { pendentes: [], desvios: [DROP] } : { itens: [], total: 0 };
        return new Response(JSON.stringify(corpo), { status: 200, headers: { "Content-Type": "application/json" } });
      }),
    );
    render(
      <MemoryRouter initialEntries={["/analises/drops"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <ProvedorDeSessao>
          <App />
        </ProvedorDeSessao>
      </MemoryRouter>,
    );
    expect(await screen.findByRole("button", { name: /Para concluir/ })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Desvios de drop/ })).toBeNull();
    expect(screen.queryByText(/Desvios abertos/)).toBeNull();
  });

  it("um desvio de drop aberto aparece em Desvios > Em repetição, com Fechar o desvio", async () => {
    abrir(ANALISTA, "/analises/desvios?aba=abertos");
    const cartao = await screen.findByRole("region", { name: "Desvio de tanque 44 · D10" });
    expect(within(cartao).getByRole("button", { name: "Fechar o desvio" })).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Em repetição/ })).toBeInTheDocument();
  });

  it("CT-B2c: ?load= preenche o Load / Batch e não salva sozinho; Enter guarda o rascunho uma vez só", async () => {
    const chamadas = abrir(ANALISTA, "/analises/desvios?aba=analise&load=L-77");
    const form = await screen.findByRole("form", { name: "Desvio em análise" });
    const load = within(form).getByLabelText("Load / Batch");
    expect(load).toHaveValue("L-77");
    expect(chamadas.some((c) => c.metodo === "POST")).toBe(false);
    await userEvent.type(within(form).getByLabelText("Local da ocorrência"), "NAVIO TESTE{Enter}");
    await screen.findByText(/Rascunho salvo/);
    const posts = chamadas.filter((c) => c.metodo === "POST" && c.url === "/paginas/desvios-analise");
    expect(posts).toHaveLength(1);
    expect(posts[0].corpo.load_batch).toBe("L-77");
  });
});
