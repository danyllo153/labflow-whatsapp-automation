import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";
import type { Coleta } from "../dados/DetalheColeta";

/** N08 e N13: coleta de tanque do navio pela revisão, recomendado para analisar e tanque terra prévia × destino. Só dados fictícios. */

const PODE = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const gravacao = (texto: string, previa: boolean) => ({ status: 200, corpo: { ok: true, previa, texto, dados: {} } });

// "atracado" lista só navio com revisão (so_com_revisao); "vai embarcar" lista a frota inteira, inclusive desativado (GET /navios)
const NAVIOS = {
  "GET /navios?so_ativos=true&so_com_revisao=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
  "GET /navios": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }, { id: 2, nome: "NAVIO DESATIVADO", ativo: false }] }),
  "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
};
const VIAGEM = { id: 7, navio_id: 1, navio: "NAVIO EXEMPLO", navio_ativo: true, viagem: "999", destino: "DESTINO A", situacao: "em andamento", revisao: 2 };
const VIAGENS = {
  "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({ status: 200, corpo: [VIAGEM] }), // as outras telas: sem o parâmetro novo
  "GET /navios/viagens?navio_id=1&so_andamento=true&so_com_revisao=true": () => ({ status: 200, corpo: [VIAGEM] }), // tanque terra atracado
};

const tanque = (codigo: string, extra = {}) => ({
  codigo, produto: "NFC", item: "129", tt: null, destino: "DESTINO A", destino_cor: "#2e9e5b", coletado: false, data_coleta: null, ...extra,
});
const DISPONIVEIS = {
  viagem_id: 7, navio: "NAVIO EXEMPLO", viagem: "999", situacao: "em andamento", tem_revisao: true, revisao: { numero: 2, data: "2027-01-05" },
  tanques: [tanque("1C"), tanque("2P", { tt: "36" }), tanque("2S", { tt: "36" }), tanque("3P", { coletado: true, data_coleta: "2026-12-01" }), tanque("3S")],
  tt: { coletados: [], faltando: [{ tt: "36", tanques: ["2P", "2S"] }] },
};

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0]) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: PODE }), ...NAVIOS, ...VIAGENS, ...rotas });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { api, posts: (rota: string) => api.chamadas.filter((c) => c.rota === rota).map((c) => c.corpo) };
}

async function escolherViagem(escopo: ReturnType<typeof within>) {
  await userEvent.selectOptions(await escopo.findByLabelText("Navio"), "1");
  await userEvent.selectOptions(await escopo.findByLabelText("Viagem"), "7");
}

afterEach(() => vi.unstubAllGlobals());

describe("N08: coleta de tanque do navio", () => {
  const rotas = {
    "GET /analises/tanques-navio/viagens/7/coleta": () => ({ status: 200, corpo: DISPONIVEIS }),
    "POST /analises/tanques-navio/coleta": (c: { previa: boolean }) => gravacao("Navio NAVIO EXEMPLO 999, tanques 1C, 2S: 2 coletas.", c.previa),
  };

  it("tanques da revisão viram botões; Registrar todos marca os livres e desmarcar tira; só grava depois do Confirmar", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    await userEvent.click(await screen.findByRole("button", { name: "Tanque navio" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta do navio" });
    await escolherViagem(within(form));
    const grupo = await within(form).findByRole("group", { name: "Tanques do navio" });
    const botoes = within(grupo).getAllByRole("button");
    expect(botoes.map((b) => b.textContent)).toEqual(["1C", "2P · TT 36", "2S · TT 36", "3P", "3S"]); // TT só como informação
    expect(within(grupo).getByRole("button", { name: "3P" })).toBeDisabled(); // já coletado
    await userEvent.click(within(form).getByRole("button", { name: "Registrar todos" }));
    expect(botoes.filter((b) => b.getAttribute("aria-pressed") === "true").map((b) => b.textContent)).toEqual(["1C", "2P · TT 36", "2S · TT 36", "3S"]);
    await userEvent.click(within(grupo).getByRole("button", { name: /^2P/ })); // desmarca um
    await userEvent.click(within(grupo).getByRole("button", { name: "3S" })); // e outro
    await userEvent.click(within(form).getByRole("button", { name: "Revisar (2)" }));
    expect(await within(form).findByText(/2 coletas/)).toBeInTheDocument();
    expect(posts("POST /analises/tanques-navio/coleta")).toHaveLength(1); // a prévia não grava
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    const corpos = posts("POST /analises/tanques-navio/coleta") as { viagem_id: number; tanques: string[]; previa: boolean }[];
    expect(corpos.map((c) => [c.viagem_id, c.tanques, c.previa])).toEqual([
      [7, ["1C", "2S"], true],
      [7, ["1C", "2S"], false],
    ]);
  });

  it("mostra os TT coletados e os que faltam, só leitura", async () => {
    abrir("/paginas/coletas?aba=registrar", rotas);
    await userEvent.click(await screen.findByRole("button", { name: "Tanque navio" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta do navio" });
    await escolherViagem(within(form));
    const quadro = await within(form).findByRole("region", { name: "Tanques terra da revisão" });
    expect(quadro).toHaveTextContent("TT 36 falta coletar");
    expect(quadro).toHaveTextContent("enche 2P, 2S");
  });

  it("revisão sem nenhum 129: mostra a mensagem e não oferece tanque", async () => {
    abrir("/paginas/coletas?aba=registrar", {
      "GET /analises/tanques-navio/viagens/7/coleta": () => ({
        status: 200,
        corpo: { ...DISPONIVEIS, tanques: [], sem_nfc: true, mensagem: "Esta revisão não tem tanques NFC (129).", tt: { coletados: [], faltando: [] } },
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanque navio" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta do navio" });
    await escolherViagem(within(form));
    expect(await within(form).findByRole("alert")).toHaveTextContent("Esta revisão não tem tanques NFC (129).");
    expect(within(form).queryByRole("group", { name: "Tanques do navio" })).not.toBeInTheDocument();
  });

  it("viagem sem revisão: avisa e não oferece tanque", async () => {
    abrir("/paginas/coletas?aba=registrar", {
      "GET /analises/tanques-navio/viagens/7/coleta": () => ({
        status: 200, corpo: { ...DISPONIVEIS, tem_revisao: false, revisao: null, tanques: [], tt: { coletados: [], faltando: [] } },
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanque navio" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta do navio" });
    await escolherViagem(within(form));
    expect(await within(form).findByRole("alert")).toHaveTextContent("ainda não tem revisão");
    expect(within(form).queryByRole("group", { name: "Tanques do navio" })).not.toBeInTheDocument();
  });
});

describe("N08: recomendado para analisar (aba Painel de Tanques navio)", () => {
  it("lista o coletado ainda não analisado, com Normal/Stress e as análises do destino", async () => {
    abrir("/analises/tanques-navio?aba=painel", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [] }),
      "GET /analises/tanques/coletas?origem=navio": () => ({ status: 200, corpo: [] }),
      "GET /analises/tanques/navios": () => ({ status: 200, corpo: { navios: [], total: 0 } }),
      "GET /analises/tanques-navio/viagens/7/recomendado": () => ({
        status: 200,
        corpo: {
          viagem_id: 7, navio: "NAVIO EXEMPLO", viagem: "999",
          tanques: [
            { codigo: "2P", produto: "NFC", item: "129", destino: "DESTINO A", destino_cor: "#2e9e5b", data_coleta: "2026-12-01", nfc: true, recomendado: ["Stress"], stress_a_partir: "2026-12-03", extras: [] },
            { codigo: "9C", produto: "FCOJ", item: "2001", destino: "DESTINO A", destino_cor: null, data_coleta: "2026-12-01", nfc: false, recomendado: ["Normal"], stress_a_partir: null, extras: ["Coliformes", "Howard"] },
          ],
        },
      }),
    });
    const cartao = await screen.findByLabelText("Recomendado para analisar");
    await escolherViagem(within(cartao));
    expect(await within(cartao).findByText("2P")).toBeInTheDocument();
    expect(cartao).toHaveTextContent("Stress a partir de 03/12/2026");
    expect(cartao).toHaveTextContent("Também: Coliformes, Howard");
    const stress = within(cartao).getByRole("link", { name: "Stress" });
    expect(stress.getAttribute("href")).toContain("frasco=Stress");
    expect(stress.getAttribute("href")).toContain("tanques=2P");
  });
});

describe("N13: tanque terra, prévia ou navio de destino", () => {
  const rotas = { "POST /analises/tanques/coleta": (c: { previa: boolean }) => gravacao("Tanque terra 44: 1 coleta.", c.previa) };

  async function preencher() {
    await userEvent.click(await screen.findByRole("button", { name: "Tanque terra" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta" });
    await userEvent.type(within(form).getByLabelText("Tanques"), "44");
    return form;
  }

  it("sem escolher prévia nem destino, não deixa revisar", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    expect(posts("POST /analises/tanques/coleta")).toHaveLength(0);
  });

  it("Prévia grava com tipo_tt previa e sem viagem", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    await userEvent.click(within(form).getByRole("button", { name: "Prévia" }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await within(form).findByText(/1 coleta/);
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    const c = posts("POST /analises/tanques/coleta") as { tipo_tt: string; viagem_id: number | null; previa: boolean }[];
    expect(c.map((x) => [x.tipo_tt, x.viagem_id, x.previa])).toEqual([["previa", null, true], ["previa", null, false]]);
  });

  it("Navio de destino exige escolher a viagem e manda o id dela", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    await userEvent.click(within(form).getByRole("button", { name: "Navio de destino" }));
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    await escolherViagem(within(form));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await within(form).findByText(/1 coleta/);
    expect(await within(form).findByText("Destino: NAVIO EXEMPLO · viagem 999")).toBeInTheDocument();
    const c = posts("POST /analises/tanques/coleta") as { tipo_tt: string; viagem_id: number }[];
    expect([c[0].tipo_tt, c[0].viagem_id]).toEqual(["definitivo", 7]);
  });

  it("Navio que vai embarcar: escolhe o navio, digita a viagem (até 20) e manda navio + viagem sem viagem_id", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    await userEvent.click(within(form).getByRole("button", { name: "Navio de destino" }));
    // as duas opções ficam dentro de "Navio de destino"; a de navio atracado é a que já existia
    expect(within(form).getByRole("button", { name: "Navio atracado (com revisão)" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(form).getByRole("button", { name: "Navio que vai embarcar (sem revisão ainda)" }));
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    await userEvent.selectOptions(await within(form).findByLabelText("Navio que vai embarcar"), "1");
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled(); // falta a viagem
    const viagem = within(form).getByLabelText("Viagem");
    expect(viagem).toHaveAttribute("maxlength", "20");
    await userEvent.type(viagem, "   ");
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled(); // só espaços não vale
    await userEvent.type(viagem, "V001");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await within(form).findByText(/1 coleta/);
    expect(await within(form).findByText("Destino: NAVIO EXEMPLO · viagem V001 (sem revisão)")).toBeInTheDocument();
    const c = posts("POST /analises/tanques/coleta") as { tipo_tt: string; viagem_id: number | null; destino_navio_id: number; destino_viagem: string }[];
    expect([c[0].tipo_tt, c[0].viagem_id, c[0].destino_navio_id, c[0].destino_viagem]).toEqual(["definitivo", null, 1, "V001"]);
  });

  it("Navio que vai embarcar lista a frota inteira (inclusive navio desativado) e Navio atracado só os com revisão", async () => {
    const { api } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    await userEvent.click(within(form).getByRole("button", { name: "Navio de destino" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Navio atracado (com revisão)" }));
    expect(await within(form).findByLabelText("Navio")).toBeInTheDocument();
    expect(api.chamadas.some((c) => c.rota === "GET /navios?so_ativos=true&so_com_revisao=true")).toBe(true);
    await userEvent.click(within(form).getByRole("button", { name: "Navio que vai embarcar (sem revisão ainda)" }));
    const lista = await within(form).findByLabelText("Navio que vai embarcar");
    expect(await within(lista).findByRole("option", { name: "NAVIO DESATIVADO (desativado)" })).toBeInTheDocument();
    expect(within(lista).getByRole("option", { name: "NAVIO EXEMPLO" })).toBeInTheDocument();
  });

  it("voltar para Navio atracado manda a viagem escolhida e nenhum campo do navio que vai embarcar", async () => {
    const { posts } = abrir("/paginas/coletas?aba=registrar", rotas);
    const form = await preencher();
    await userEvent.click(within(form).getByRole("button", { name: "Navio de destino" }));
    await userEvent.click(within(form).getByRole("button", { name: "Navio que vai embarcar (sem revisão ainda)" }));
    await userEvent.selectOptions(await within(form).findByLabelText("Navio que vai embarcar"), "1");
    await userEvent.type(within(form).getByLabelText("Viagem"), "V001");
    await userEvent.click(within(form).getByRole("button", { name: "Navio atracado (com revisão)" }));
    await escolherViagem(within(form));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await within(form).findByText(/1 coleta/);
    const c = posts("POST /analises/tanques/coleta") as Record<string, unknown>[];
    expect(c[0].viagem_id).toBe(7);
    expect(c[0]).not.toHaveProperty("destino_navio_id");
    expect(c[0]).not.toHaveProperty("destino_viagem");
  });

  it("detalhe: mostra 'NAVIO · viagem X (sem revisão)' como texto", async () => {
    abrir("/paginas/coletas/42", {
      "GET /coletas/42": () => ({
        status: 200,
        corpo: {
          coleta_id: 42, origem: "Terra", tanque: "44", navio_id: null, navio: null, data_coleta: "2026-12-01", coletado_por: null, digitado_por: "Ana",
          registrado_em: "2026-12-01T13:00:00+00:00", com_analise: false, com_drop_concluido: false, com_tab: false, navios: [], tipo_tt: "definitivo",
          destino: "NAVIO TESTE · viagem V001 (sem revisão)", destino_sem_revisao: true, virou_definitiva_por: null, virou_definitiva_em: null,
        },
      }),
      "GET /paginas/coletas": () => ({ status: 200, corpo: { total: 0, pagina: 1, por_pagina: 50, linhas: [] } }),
    });
    expect(await screen.findByText(/Definitivo · NAVIO TESTE · viagem V001 \(sem revisão\)/)).toBeInTheDocument();
  });

  it("editar: a prévia vira definitiva escolhendo o destino", async () => {
    const COLETA: Coleta = {
      coleta_id: 41, origem: "Terra", tanque: "44", navio_id: null, navio: null, data_coleta: "2026-12-01", coletado_por: null, digitado_por: "Ana",
      registrado_em: "2026-12-01T13:00:00+00:00", com_analise: false, com_drop_concluido: false, com_tab: false, navios: [], tipo_tt: "previa",
    };
    let atual: Coleta = COLETA;
    const { api } = abrir("/paginas/coletas/41", {
      "GET /coletas/41": () => ({ status: 200, corpo: atual }),
      "GET /paginas/coletas": () => ({ status: 200, corpo: { total: 0, pagina: 1, por_pagina: 50, linhas: [] } }),
      "POST /coletas/41/definitiva": () => {
        atual = { ...COLETA, tipo_tt: "definitivo", destino: "NAVIO EXEMPLO · viagem 999", virou_definitiva_por: "Ana", virou_definitiva_em: "2026-12-02T13:00:00+00:00" };
        return { status: 200, corpo: { coleta_id: 41, tipo_tt: "definitivo", viagem_id: 7, ligadas: 0 } };
      },
    });
    expect(await screen.findByText("Prévia")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Virar definitiva" }));
    const caixa = await screen.findByRole("group", { name: "Virar definitiva" });
    expect(within(caixa).getByRole("button", { name: "Confirmar" })).toBeDisabled();
    await escolherViagem(within(caixa));
    await userEvent.click(within(caixa).getByRole("button", { name: "Confirmar" }));
    expect(await screen.findByText("A prévia agora é definitiva.")).toBeInTheDocument();
    expect(screen.getByText(/Definitivo · NAVIO EXEMPLO · viagem 999/)).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /coletas/41/definitiva")?.corpo).toEqual({ viagem_id: 7 });
    expect(screen.queryByRole("button", { name: "Virar definitiva" })).not.toBeInTheDocument(); // só uma vez
  });

  it("editar: a prévia vira definitiva para o navio que vai embarcar (navio + viagem digitada)", async () => {
    const COLETA: Coleta = {
      coleta_id: 43, origem: "Terra", tanque: "44", navio_id: null, navio: null, data_coleta: "2026-12-01", coletado_por: null, digitado_por: "Ana",
      registrado_em: "2026-12-01T13:00:00+00:00", com_analise: false, com_drop_concluido: false, com_tab: false, navios: [], tipo_tt: "previa",
    };
    let atual: Coleta = COLETA;
    const { api } = abrir("/paginas/coletas/43", {
      "GET /coletas/43": () => ({ status: 200, corpo: atual }),
      "GET /paginas/coletas": () => ({ status: 200, corpo: { total: 0, pagina: 1, por_pagina: 50, linhas: [] } }),
      "POST /coletas/43/definitiva": () => {
        atual = { ...COLETA, tipo_tt: "definitivo", destino: "NAVIO EXEMPLO · viagem V001 (sem revisão)", virou_definitiva_por: "Ana", virou_definitiva_em: "2026-12-02T13:00:00+00:00" };
        return { status: 200, corpo: { coleta_id: 43, tipo_tt: "definitivo", viagem_id: null, sem_revisao: true, ligadas: 0 } };
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "Virar definitiva" }));
    const caixa = await screen.findByRole("group", { name: "Virar definitiva" });
    expect(within(caixa).getByRole("button", { name: "Navio atracado (com revisão)" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(caixa).getByRole("button", { name: "Navio que vai embarcar (sem revisão ainda)" }));
    expect(within(caixa).getByRole("button", { name: "Confirmar" })).toBeDisabled();
    await userEvent.selectOptions(await within(caixa).findByLabelText("Navio que vai embarcar"), "1");
    await userEvent.type(within(caixa).getByLabelText("Viagem"), "V001");
    await userEvent.click(within(caixa).getByRole("button", { name: "Confirmar" }));
    expect(await screen.findByText(/Definitivo · NAVIO EXEMPLO · viagem V001 \(sem revisão\)/)).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /coletas/43/definitiva")?.corpo).toEqual({ destino_navio_id: 1, destino_viagem: "V001" });
  });

  it("coleta antiga, sem tipo, abre sem pedir tipo nem oferecer Virar definitiva", async () => {
    abrir("/paginas/coletas/41", {
      "GET /coletas/41": () => ({
        status: 200,
        corpo: { coleta_id: 41, origem: "Terra", tanque: "44", navio_id: null, navio: null, data_coleta: "2026-10-01", coletado_por: null, digitado_por: "Ana",
          registrado_em: "2026-10-01T13:00:00+00:00", com_analise: false, com_drop_concluido: false, com_tab: false, navios: [] },
      }),
      "GET /paginas/coletas": () => ({ status: 200, corpo: { total: 0, pagina: 1, por_pagina: 50, linhas: [] } }),
    });
    expect(await screen.findByRole("heading", { level: 1 })).toHaveTextContent("Tanque 44");
    expect(screen.queryByRole("button", { name: "Virar definitiva" })).not.toBeInTheDocument();
    expect(screen.queryByText("Tanque terra")).not.toBeInTheDocument();
  });
});
