import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { afterEach, describe, expect, it, vi } from "vitest";

import GraficoResultado, { coresDasSeries, estadoDo, faixaNormal, textoDoDia, type PontoResultado } from "./GraficoResultado";
import TabPositivos, { agruparPorReferencia, contarPorMes, fabricasDaContagem, mesPadrao, topoDoEixo, type TabPositivo } from "./TabPositivos";
import { corDaFabrica, indiceExtraDaFabrica, varDaFabrica } from "./definicoes";

function ponto(dia: number, valor: number, extra: Partial<PontoResultado> = {}): PontoResultado {
  return {
    data: `2026-10-${String(dia).padStart(2, "0")}`,
    analise: "C.T 48h",
    valor,
    menor: false,
    acima: false,
    load: `4350${dia}`,
    lote: "1",
    navio: null,
    lido: String(valor),
    diluicao: null,
    ...extra,
  };
}

function servir(rotas: Record<string, unknown>) {
  const urls: string[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string) => {
      urls.push(url);
      const corpo = rotas[url.split("?")[0]];
      return new Response(JSON.stringify(corpo ?? {}), { status: corpo ? 200 : 404, headers: { "Content-Type": "application/json" } });
    }),
  );
  return urls;
}

afterEach(() => vi.unstubAllGlobals());

describe("Faixa normal e estado do ponto", () => {
  it("a faixa é a média dos últimos 30 dias ± 2 desvios, sem os '<'", () => {
    const pontos = [ponto(1, 100), ponto(2, 100), ponto(3, 100), ponto(4, 5, { menor: true })];
    expect(faixaNormal(pontos)).toEqual({ de: 100, ate: 100 });
    expect(faixaNormal([ponto(1, 100), ponto(2, 100)])).toBeNull(); // poucos pontos: sem faixa
  });

  it("cada série tem a sua cor: C.T, B.L 72h e B.L 120h fixas, as outras sem repetir", () => {
    const cores = coresDasSeries(["B.L", "B.L pré", "C.T", "Psicrotróficos", "Psicrotróficos pré"]);
    expect(cores[0]).toBe("#db2777");
    expect(cores[2]).toBe("#2563eb");
    expect(new Set(cores).size).toBe(5);
  });

  it("acima do alerta vem antes de 'fora da faixa'; o '<' nunca fica fora", () => {
    const faixa = { de: 20, ate: 80 };
    expect(estadoDo(ponto(1, 300, { acima: true }), faixa)).toBe("acima");
    expect(estadoDo(ponto(1, 150), faixa)).toBe("fora");
    expect(estadoDo(ponto(1, 10, { menor: true }), faixa)).toBe("menor");
    expect(estadoDo(ponto(1, 50), faixa)).toBe("normal");
  });
});

describe("Tendência do resultado", () => {
  it("monta uma série por análise com o filtro da página e conta o que pede atenção", async () => {
    const pontos = [
      ...[40, 45, 50, 42, 48, 44].map((v, i) => ponto(i + 1, v)),
      ponto(7, 250, { acima: true }),
      ponto(8, 12, { analise: "B.L 120h" }),
      ponto(9, 10, { analise: "B.L 120h", menor: true, lido: "<10" }),
    ];
    const urls = servir({ "/paginas/recebimento/resultados": { alertas: { "C.T 48h": 200, "B.L 120h": 50 }, pontos, cortado: false } });
    render(<GraficoResultado api="/paginas/recebimento" consulta="analise=C.T+48h" rotuloData="data da leitura" />);
    const grafico = await screen.findByRole("img", { name: /Tendência de B.L 120h, C.T 48h: 9 leituras/ });
    expect(JSON.parse(grafico.getAttribute("data-series")!)).toEqual([["B.L 120h", 2], ["C.T 48h", 7]]);
    expect(urls[0]).toBe("/paginas/recebimento/resultados?analise=C.T+48h");
    expect(screen.getByText(/9 leituras com o filtro da tela · 1 acima do alerta/)).toBeInTheDocument();
    expect(screen.getByText(/Acima do alerta \(linha tracejada\)/)).toBeInTheDocument();

    await userEvent.setup().click(screen.getByRole("button", { name: "Colunas" }));
    expect(screen.getByRole("img", { name: /Tendência/ })).toHaveAttribute("data-tipo", "bar");
  });

  it("V1: com formaInicial=bar (NFC e Howard) abre em colunas, troca para linha, e os dados são os mesmos", async () => {
    const pontos = [ponto(1, 40), ponto(2, 45), ponto(3, 50)];
    servir({ "/paginas/recebimento/resultados": { alertas: {}, pontos, cortado: false } });
    render(<GraficoResultado formaInicial="bar" api="/paginas/recebimento" consulta="" rotuloData="data da leitura" />);
    const grafico = await screen.findByRole("img", { name: /Tendência de C.T 48h: 3 leituras/ });
    expect(grafico).toHaveAttribute("data-tipo", "bar");
    expect(screen.getByRole("button", { name: "Colunas" })).toHaveAttribute("aria-pressed", "true");
    const series = grafico.getAttribute("data-series");
    await userEvent.setup().click(screen.getByRole("button", { name: "Linha" }));
    const linha = screen.getByRole("img", { name: /Tendência/ });
    expect(linha).toHaveAttribute("data-tipo", "line");
    expect(linha.getAttribute("data-series")).toBe(series);
  });

  it("compara as fábricas: uma série por fábrica, na análise escolhida (27/10)", async () => {
    const pontos = [
      ponto(1, 40, { fabrica: "AQA" }),
      ponto(2, 60, { fabrica: "CON" }),
      ponto(3, 30, { fabrica: "AQA" }),
      ponto(4, 12, { analise: "B.L 72h", fabrica: "CON" }),
    ];
    servir({ "/paginas/recebimento/resultados": { alertas: { "C.T 48h": 200 }, pontos, cortado: false } });
    render(<GraficoResultado api="/paginas/recebimento" consulta="" rotuloData="data da leitura" />);
    await screen.findByRole("img", { name: /Tendência/ });
    await userEvent.setup().click(screen.getByRole("button", { name: "Por fábrica" }));
    const grafico = screen.getByRole("img", { name: /Tendência de AQA, CON/ });
    expect(JSON.parse(grafico.getAttribute("data-series")!)).toEqual([["AQA", 2], ["CON", 1]]);
    await userEvent.setup().selectOptions(screen.getByRole("combobox", { name: "Análise" }), "B.L 72h");
    expect(JSON.parse(screen.getByRole("img", { name: /Tendência de CON/ }).getAttribute("data-series")!)).toEqual([["CON", 1]]);
  });

  it("Por fábrica mostra também as fábricas que vieram de importação (nome por extenso), em cinza, e não só as seis (30/11)", async () => {
    const pontos = [
      ponto(1, 14000, { fabrica: "AQA" }),
      ponto(2, 31000, { fabrica: "FABRICA ALFA" }),
      ponto(3, 5600, { fabrica: "FABRICA ALFA" }),
      ponto(4, 900, { fabrica: null }),
    ];
    servir({ "/paginas/recebimento-nfc/resultados": { alertas: {}, pontos, cortado: false } });
    render(<GraficoResultado api="/paginas/recebimento-nfc" consulta="" rotuloData="recebido em" />);
    await screen.findByRole("img", { name: /Tendência/ });
    await userEvent.setup().click(screen.getByRole("button", { name: "Por fábrica" }));
    const grafico = screen.getByRole("img", { name: /Tendência de AQA, Sem fábrica, FABRICA ALFA/ });
    expect(JSON.parse(grafico.getAttribute("data-series")!)).toEqual([["AQA", 1], ["Sem fábrica", 1], ["FABRICA ALFA", 2]]);
  });

  it("fábrica fora das seis tem cor própria e estável (pelo nome); as seis e a sem fábrica seguem a paleta (30/11)", () => {
    expect(varDaFabrica("AQA")).toContain("--fabrica-1");
    expect(varDaFabrica("TMG")).toContain("--fabrica-6");
    expect(varDaFabrica(null)).toContain("--fabrica-sem");
    expect(varDaFabrica("Sem fábrica")).toContain("--fabrica-sem");
    expect(varDaFabrica("FABRICA ALFA")).toMatch(/--fabrica-x[1-6]/);
    expect(varDaFabrica("FABRICA ALFA")).toBe(varDaFabrica("  fábrica  alfa "));
    expect(corDaFabrica("FABRICA ALFA")).toBe(corDaFabrica("FABRICA ALFA"));
    const usadas = new Set(["F1", "F2", "F3", "F4", "F5", "F6", "F7", "F8"].map(indiceExtraDaFabrica));
    expect(usadas.size).toBeGreaterThan(2); // nomes diferentes se espalham pelas cores extras
  });

  it("o eixo do tempo leva o ano (DD/MM/AA) quando o período passa de um ano", () => {
    const dia = Date.UTC(2018, 8, 24) / 86_400_000;
    expect(textoDoDia(dia)).toBe("24/09");
    expect(textoDoDia(dia, true)).toBe("24/09/18");
  });

  it("sem alerta (NFC) não mostra a legenda do alerta; sem leitura avisa", async () => {
    servir({ "/paginas/recebimento-nfc/resultados": { alertas: {}, pontos: [ponto(1, 14000, { diluicao: "10⁻³" })], cortado: false } });
    render(<GraficoResultado api="/paginas/recebimento-nfc" consulta="" rotuloData="recebido em" />);
    await screen.findByRole("img", { name: /Tendência de C.T 48h: 1 leituras/ });
    expect(screen.queryByText(/Acima do alerta/)).not.toBeInTheDocument();
  });
});

describe("Limite das tabelas com vigência (tanques, Howard)", () => {
  it("a linha é o Limite (vermelho), não o alerta; Howard em % na escala comum", async () => {
    servir({
      "/paginas/howard/resultados": {
        alertas: { Howard: 24 },
        rotulo_limite: "Limite",
        escala: "linear",
        unidade: "Howard (%)",
        pontos: [ponto(1, 32, { analise: "Howard", acima: true, ref: "NAVIO EXEMPLO L1 F2" }), ponto(2, 10, { analise: "Howard" })],
        cortado: false,
      },
    });
    render(<GraficoResultado api="/paginas/howard" consulta="teste=Howard" rotuloData="feito em" />);
    expect(await screen.findByText(/2 leituras com o filtro da tela · 1 acima do limite/)).toBeInTheDocument();
    expect(screen.getByText(/Acima do limite \(linha tracejada\)/)).toBeInTheDocument();
  });
});

describe("TAB positivos no ano", () => {
  const POSITIVOS: TabPositivo[] = [
    { data: "2026-03-04", fabrica: "AQA", origem: "Recebimento", referencia: "43100" },
    { data: "2026-03-20", fabrica: "CON", origem: "Embarque", referencia: "NAVIO EXEMPLO 1 F2" },
    { data: "2026-07-02", fabrica: null, origem: "Tank farm", referencia: "T5" },
  ];

  it("conta por mês e fábrica", () => {
    const c = contarPorMes(POSITIVOS);
    expect(c.get("AQA")![2]).toBe(1);
    expect(c.get("Sem fábrica")![6]).toBe(1);
  });

  it("o mesmo load aparece uma vez na lista do mês, com quantas vezes deu positivo", () => {
    const mesmo = { fabrica: "AQA", origem: "Recebimento", referencia: "43100" };
    const g = agruparPorReferencia([
      { ...mesmo, data: "2026-03-09" },
      { ...mesmo, data: "2026-03-04" },
      { data: "2026-03-20", fabrica: "CON", origem: "Embarque", referencia: "NAVIO EXEMPLO 1 F2" },
    ]);
    expect(g.map((p) => [p.referencia, p.vezes, p.data, p.ultima])).toEqual([
      ["43100", 2, "2026-03-04", "2026-03-09"],
      ["NAVIO EXEMPLO 1 F2", 1, "2026-03-20", "2026-03-20"],
    ]);
  });

  it("empilha por fábrica, filtra por fábrica e lista os positivos do mês", async () => {
    const urls = servir({ "/paginas/testes/positivos": POSITIVOS });
    render(<TabPositivos />);
    const grafico = await screen.findByRole("img", { name: /TAB positivos por mês/ });
    expect(JSON.parse(grafico.getAttribute("data-series")!)).toEqual([["AQA", 12], ["CON", 12], ["Sem fábrica", 12]]);
    const u = userEvent.setup();
    await u.selectOptions(screen.getByLabelText("Mês"), "2");
    const lista = screen.getByRole("heading", { name: "Março · 2 positivos" }).parentElement!;
    expect(within(lista).getByText("NAVIO EXEMPLO 1 F2")).toBeInTheDocument();
    await u.selectOptions(screen.getByLabelText("Fábrica"), "AQA");
    expect(urls[urls.length - 1]).toMatch(/\/paginas\/testes\/positivos\?teste=TAB&ano=\d{4}&fabrica=AQA$/);
  });
});

describe("TAB positivos no ano: ajustes de 29/11", () => {
  const ano = new Date().getFullYear();
  const p = (data: string, extra: Partial<TabPositivo> = {}): TabPositivo => ({ data, fabrica: "AQA", origem: "Recebimento", referencia: "90001", ...extra });

  it("abre no último mês com positivo do ano; sem nenhum, no mês de hoje", () => {
    expect(mesPadrao([p("2026-03-04"), p("2026-09-20"), p("2026-05-01")])).toBe(8);
    expect(mesPadrao([], new Date(2026, 10, 29))).toBe(10);
  });

  it("o eixo tem folga no topo: pico 8 vai até 10", () => {
    expect(topoDoEixo(8)).toBe(10);
    expect(topoDoEixo(3)).toBe(4);
    expect(topoDoEixo(0)).toBe(4);
  });

  it("fábrica fora das seis aparece, com o próprio nome e cor própria estável, antes de Sem fábrica", () => {
    const c = contarPorMes([p("2026-03-04"), p("2026-03-05", { fabrica: "FÁBRICA A" }), p("2026-03-06", { fabrica: null }), p("2026-03-07", { fabrica: "CON" })]);
    expect(fabricasDaContagem(c)).toEqual(["AQA", "CON", "FÁBRICA A", "Sem fábrica"]);
    expect(corDaFabrica("FÁBRICA A")).toBe(corDaFabrica("fábrica  a"));
    expect(corDaFabrica("FÁBRICA A")).not.toBe(corDaFabrica("AQA"));
    expect(varDaFabrica("AQA")).toMatch(/^var\(--fabrica-1,/);
    expect(varDaFabrica("FÁBRICA A")).toMatch(/^var\(--fabrica-x[1-6],/);
    expect(varDaFabrica(null)).toMatch(/^var\(--fabrica-sem,/);
  });

  it("ano sem dados mostra o aviso no lugar do gráfico", async () => {
    servir({ "/paginas/testes/positivos": [] as unknown as Record<string, unknown> });
    render(<TabPositivos />);
    expect(await screen.findByText(`Nenhum positivo em ${ano}.`)).toBeInTheDocument();
    expect(screen.queryByRole("img", { name: /TAB positivos por mês/ })).toBeNull();
  });

  it("o mês aberto é o último com positivo, e uma fábrica de fora das seis vira série e entra no filtro", async () => {
    servir({ "/paginas/testes/positivos": [p(`${ano}-02-04`), p(`${ano}-08-10`, { fabrica: "FÁBRICA A", referencia: "90002" })] });
    render(<TabPositivos />);
    const grafico = await screen.findByRole("img", { name: /TAB positivos por mês/ });
    expect(JSON.parse(grafico.getAttribute("data-series")!).map((s: [string, number]) => s[0])).toEqual(["AQA", "FÁBRICA A"]);
    expect(await screen.findByRole("heading", { name: "Agosto · 1 positivo" })).toBeInTheDocument();
    expect(screen.getByLabelText("Mês")).toHaveValue("7");
    expect(within(screen.getByLabelText("Fábrica")).getByRole("option", { name: "FÁBRICA A" })).toBeInTheDocument();
  });

  it("a lista do mês não corta: 8 positivos, 8 itens; o 2× explica o que é", async () => {
    const oito = Array.from({ length: 8 }, (_, i) => p(`${ano}-06-0${i + 1}`, { referencia: `9010${i}` }));
    servir({ "/paginas/testes/positivos": [...oito, p(`${ano}-06-09`, { referencia: "90100" })] });
    render(<TabPositivos />);
    const lista = (await screen.findByRole("heading", { name: "Junho · 9 positivos" })).parentElement!;
    expect(within(lista).getAllByRole("listitem")).toHaveLength(8); // 9 positivos, 8 loads (o 90100 repete)
    expect(within(lista).getByLabelText("2 compostas positivas do mesmo load")).toHaveTextContent("2×");
    expect(within(lista).getByText(/compostas positivas do mesmo load/, { selector: "p *, p" })).toBeInTheDocument();
  });

  it("lista muito longa mostra os primeiros e 'e mais N' abre o resto", async () => {
    const muitos = Array.from({ length: 34 }, (_, i) => p(`${ano}-06-10`, { referencia: `91${String(i).padStart(3, "0")}` }));
    servir({ "/paginas/testes/positivos": muitos });
    render(<TabPositivos />);
    const lista = (await screen.findByRole("heading", { name: "Junho · 34 positivos" })).parentElement!;
    expect(within(lista).getAllByRole("listitem")).toHaveLength(30);
    await userEvent.setup().click(within(lista).getByRole("button", { name: "e mais 4: mostrar todos" }));
    expect(within(lista).getAllByRole("listitem")).toHaveLength(34);
  });
});
