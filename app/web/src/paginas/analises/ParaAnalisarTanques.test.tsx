import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { resumoDos, type Pendencia } from "../../componentes/BlocosDePendencias";
import { caminhoDaAnaliseDeTanque, destinoDe, destaquesDoDia } from "../../componentes/CartaoAgora";
import { linhasDa, tipoDa } from "../../componentes/TabelaDePendencias";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };

function tanque(bloco: string, referencia: string, tipo: string, situacao: Pendencia["situacao"] = "Vence hoje"): Pendencia {
  const frasco = tipo === "Análise Stress" ? "Stress" : "Normal";
  return {
    bloco, tipo, referencia, analise: `${frasco} · para analisar`, prevista: "2026-11-30", situacao,
    grupo: bloco === "NFC Navio" ? `${referencia.split(" · ")[0]} · ${frasco}` : `${frasco} · para analisar`,
    item: bloco === "NFC Navio" ? referencia.split(" · ")[1] : referencia,
  };
}

afterEach(() => vi.unstubAllGlobals());

describe("Para analisar: tanques terra e navio", () => {
  it("o Normal e o Stress de tanque caem em Para analisar", () => {
    expect(tipoDa(tanque("NFC Tank farm", "Tanque 44 (coleta 30/11)", "Análise Normal"))).toBe("analisar");
    expect(tipoDa(tanque("NFC Navio", "NAVIO TESTE 1 · tanque 1C (coleta 30/11)", "Análise Stress"))).toBe("analisar");
  });

  it("Abrir de tanque terra leva à análise com o frasco e todos os tanques do grupo", () => {
    const itens = [
      tanque("NFC Tank farm", "Tanque 44 (coleta 30/11)", "Análise Normal"),
      tanque("NFC Tank farm", "Tanque 45 (coleta 30/11)", "Análise Normal"),
    ];
    const [linha] = linhasDa(itens);
    expect(linha.itens).toHaveLength(2);
    const caminho = destinoDe(linha.itens[0], linha.itens).caminho;
    const [rota, consulta] = caminho.split("?");
    expect(rota).toBe("/analises/tanques-terra");
    const p = new URLSearchParams(consulta);
    expect([p.get("aba"), p.get("frasco"), p.get("tanques")]).toEqual(["analise", "Normal", "44, 45"]);
  });

  it("Abrir de navio leva ao app de navio com o navio e o Stress", () => {
    const itens = [tanque("NFC Navio", "NAVIO TESTE 1 · tanque 1C (coleta 29/11)", "Análise Stress", "Atrasado")];
    const p = new URLSearchParams(caminhoDaAnaliseDeTanque(itens).split("?")[1]);
    expect(caminhoDaAnaliseDeTanque(itens).startsWith("/analises/tanques-navio?")).toBe(true);
    expect([p.get("frasco"), p.get("navio"), p.get("tanques")]).toEqual(["Stress", "NAVIO TESTE 1", "1C"]);
  });

  it("o cartão Agora também abre a análise do tanque", () => {
    const [d] = destaquesDoDia([tanque("NFC Tank farm", "Tanque 44 (coleta 30/11)", "Análise Normal")]);
    expect(d.caminho).toContain("/analises/tanques-terra?aba=analise");
  });

  it("mostra o prazo em DD/MM/AAAA", () => {
    expect(resumoDos([tanque("NFC Tank farm", "Tanque 44 (coleta 30/11)", "Análise Normal")])).toBe("Tanque 44 (coleta 30/11) · prazo 30/11/2026");
  });
});

describe("Registrar coleta com data no futuro", () => {
  function abrir() {
    const api = servidorFalso({
      "GET /me": () => ({ status: 200, corpo: ANALISTA }),
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [] }),
      "POST /analises/tanques/coleta": (c) => ({ status: 200, corpo: { ok: true, previa: c.previa, texto: "Coleta registrada.", dados: {} } }),
    });
    render(
      <MemoryRouter initialEntries={["/paginas/coletas?aba=registrar"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
        <ProvedorDeSessao>
          <App />
        </ProvedorDeSessao>
      </MemoryRouter>,
    );
    return api;
  }

  it("avisa na tela, pergunta se confirma e só libera o Revisar depois do sim", async () => {
    abrir();
    await userEvent.click(await screen.findByRole("button", { name: "Tanque terra" }));
    const form = await screen.findByRole("form", { name: "Registrar coleta" });
    await userEvent.type(within(form).getByLabelText("Tanques"), "44");
    await userEvent.click(within(form).getByRole("button", { name: "Prévia" })); // N13: prévia ou destino é obrigatório
    expect(within(form).queryByText(/Data no futuro, confirma\?/)).not.toBeInTheDocument();
    const data = within(form).getByPlaceholderText("DD/MM/AAAA");
    await userEvent.clear(data);
    await userEvent.type(data, "30/12/2099");
    expect(await within(form).findByText(/Data no futuro, confirma\?/)).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    await userEvent.click(within(form).getByRole("button", { name: "Sim, a data está certa" }));
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeEnabled();
  });
});

describe("Análise aberta pelo Início", () => {
  it("vem com o frasco, o navio e os tanques já preenchidos", async () => {
    servidorFalso({
      "GET /me": () => ({ status: 200, corpo: ANALISTA }),
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [] }),
    });
    render(
      <MemoryRouter
        initialEntries={["/analises/tanques-navio?aba=analise&frasco=Stress&navio=NAVIO%20TESTE%201&tanques=1C%2C%202P"]}
        future={{ v7_startTransition: true, v7_relativeSplatPath: true }}
      >
        <ProvedorDeSessao>
          <App />
        </ProvedorDeSessao>
      </MemoryRouter>,
    );
    const form = await screen.findByRole("form", { name: "Registrar análise" });
    expect(within(form).getByLabelText("Navio e viagem")).toHaveValue("NAVIO TESTE 1");
    expect(within(form).getByLabelText("Tanques")).toHaveValue("1C, 2P");
    expect(within(form).getByLabelText("Frasco")).toHaveValue("Stress");
  });
});

describe("Leituras do dia: o que falta ler", () => {
  const base = { analise: "C.T 48h", tipo: "C.T/B.L", grupo: "C.T 48h" };
  it("só entra placa com leitura hoje ou atrasada; o que é por fazer ou sai depois fica de fora", async () => {
    const { faltaLer } = await import("../RelatorioDoDia");
    const itens: Pendencia[] = [
      { ...base, bloco: "FCOJ Recebimento", referencia: "Load 90001 · lote 1", prevista: "2026-11-30", situacao: "Vence hoje" },
      { ...base, bloco: "FCOJ Recebimento", referencia: "Load 90002 · lote 1", prevista: "2026-11-28", situacao: "Atrasado" },
      { ...base, bloco: "FCOJ Recebimento", referencia: "Load 90003 · lote 1", prevista: "2026-12-01", situacao: "Vence hoje" }, // amanhã
      { bloco: "FCOJ Recebimento", tipo: "Composta", referencia: "#18 lotes 1-3", analise: "TAB por fazer", prevista: "2026-11-30", situacao: "Vence hoje" },
      { bloco: "NFC Tank farm", tipo: "Análise Stress", referencia: "Tanque 34 (coleta 30/11)", analise: "Stress · para analisar", prevista: "2026-11-30", situacao: "Vence hoje" },
      { bloco: "NFC Tank farm", tipo: "TAB", referencia: "Tanque 5", analise: "TAB · para espalhar", prevista: "2026-11-30", situacao: "Vence hoje" },
    ];
    expect(faltaLer(itens, "2026-11-30").map((i) => i.referencia)).toEqual(["Load 90001 · lote 1", "Load 90002 · lote 1"]);
  });
});
