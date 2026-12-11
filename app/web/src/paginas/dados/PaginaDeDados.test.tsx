import { act, cleanup, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter, useLocation } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

function coleta(n: number) {
  return {
    coleta_id: n,
    origem: n % 2 ? "Terra" : "Navio",
    tanque: `T${n}`,
    navio: n % 2 ? null : "NAVIO TESTE 1",
    data_coleta: "2026-10-17",
    coletado_por: "Ana (demo)",
    digitado_por: "Ana (demo)",
    registrado_em: "2026-10-17T13:05:00Z",
  };
}

function paginaDe(todas: unknown[], url: string) {
  const p = new URL(url, "http://x").searchParams;
  const pagina = Number(p.get("pagina") ?? 1);
  const por = Number(p.get("por_pagina") ?? 50);
  return { status: 200, corpo: { total: todas.length, pagina, por_pagina: por, linhas: todas.slice((pagina - 1) * por, pagina * por) } };
}

let endereco = "";
function Endereco() {
  const l = useLocation();
  endereco = l.pathname + l.search;
  return null;
}

function abrir(caminho: string, rotas: Record<string, (c: any) => any>, pessoa = ANA) {
  const urls: string[] = [];
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: pessoa }), ...rotas });
  const original = globalThis.fetch as any;
  vi.stubGlobal("fetch", vi.fn(async (url: string, init?: RequestInit) => {
    urls.push(url);
    const semConsulta = url.split("?")[0];
    const rota = rotas[`GET ${semConsulta}`];
    if ((init?.method ?? "GET") === "GET" && rota && url.includes("?")) {
      const r = await rota(url);
      return new Response(JSON.stringify(r.corpo), { status: r.status, headers: { "Content-Type": "application/json" } });
    }
    return original(url, init);
  }));
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
        <Endereco />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { api, urls };
}

const COLETAS = Array.from({ length: 120 }, (_, i) => coleta(i + 1));

afterEach(() => {
  vi.unstubAllGlobals();
  vi.restoreAllMocks();
});

describe("Páginas: Coletas e Recebimento (APP-015)", () => {
  it("a lista de páginas mostra Coletas e Recebimento", async () => {
    abrir("/paginas", {});
    expect(await screen.findByRole("link", { name: /^Coletas/ })).toHaveAttribute("href", "/paginas/coletas");
    expect(screen.getByRole("link", { name: /^Recebimento FCOJ/ })).toBeInTheDocument();
  });

  it("o Coletor não abre o Recebimento: cai nas coletas dele, sem o gráfico (01/11)", async () => {
    abrir("/paginas/recebimento?aba=lista", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) }, { ...ANA, cargo: "Coletor" });
    expect(await screen.findByRole("heading", { level: 1, name: "Coletas" })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /Recebimento/ })).not.toBeInTheDocument();
  });

  it("Coletas mostra o total, a página e as linhas formatadas", async () => {
    abrir("/paginas/coletas", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    expect(await screen.findByText("120 registros · página 1 de 3")).toBeInTheDocument();
    const linhas = screen.getAllByRole("row");
    expect(linhas).toHaveLength(51); // cabeçalho + 50
    expect(within(linhas[1]).getByText("17/10/2026")).toBeInTheDocument();
    expect(within(linhas[1]).getByText("17/10/2026 10:05")).toBeInTheDocument(); // hora de Brasília
  });

  it("filtrar põe o filtro no endereço, manda para a API e mostra a etiqueta removível", async () => {
    const { urls } = abrir("/paginas/coletas", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    const u = userEvent.setup();
    await screen.findByText(/120 registros/);
    await u.click(screen.getByRole("button", { name: "Filtros" }));
    const form = screen.getByRole("form", { name: "Filtros" });
    await u.selectOptions(within(form).getByLabelText("Origem"), "Navio");
    await u.type(within(form).getByLabelText("Tanque"), "1c");
    await u.click(within(form).getByRole("button", { name: "Filtrar" }));
    expect(endereco).toBe("/paginas/coletas?origem=Navio&tanque=1c");
    expect(urls.filter((x) => !x.includes("tudo=true")).slice(-1)[0]).toBe("/paginas/coletas?origem=Navio&tanque=1c&pagina=1&por_pagina=50");
    const etiquetas = screen.getByRole("list", { name: "Filtros usados" });
    expect(within(etiquetas).getByText("Navio")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Limpar filtro Origem" }));
    expect(endereco).toBe("/paginas/coletas?tanque=1c");
  });

  it("a busca procura em todos os registros (a API) e segue com os filtros e o Excel", async () => {
    const { urls } = abrir("/paginas/coletas?origem=Navio", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    const u = userEvent.setup();
    await u.type(await screen.findByRole("searchbox", { name: "Pesquisar em Coletas" }), "NAVIO");
    await waitFor(() => expect(endereco).toBe("/paginas/coletas?origem=Navio&busca=NAVIO"));
    await waitFor(() => expect(urls.filter((x) => !x.includes("tudo=true")).slice(-1)[0]).toBe("/paginas/coletas?origem=Navio&busca=NAVIO&pagina=1&por_pagina=50"));
    expect(screen.getByRole("link", { name: "Exportar Excel" })).toHaveAttribute("href", "/paginas/coletas/excel?origem=Navio&busca=NAVIO");
    await u.click(screen.getByRole("button", { name: "Limpar filtro Origem" }));
    expect(endereco).toBe("/paginas/coletas?busca=NAVIO"); // tirar um filtro não apaga a busca
  });

  it("o Excel leva os mesmos filtros", async () => {
    abrir("/paginas/coletas?origem=Terra&data_de=2026-10-01", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    expect(await screen.findByRole("link", { name: "Exportar Excel" })).toHaveAttribute(
      "href",
      "/paginas/coletas/excel?data_de=2026-10-01&origem=Terra",
    );
    expect(screen.getByText("01/10/2026")).toBeInTheDocument(); // a etiqueta mostra a data em dd/mm/aaaa
  });

  it("trocar de página não pede o resumo de novo (resumo=false) e o resumo da tela continua o mesmo (leva 3)", async () => {
    const resumo = [{ rotulo: "Ok", total: 120 }];
    const { urls } = abrir("/paginas/coletas", {
      "GET /paginas/coletas": (url: string) => {
        const r = paginaDe(COLETAS, url);
        return { ...r, corpo: { ...r.corpo, resumo: new URL(url, "http://x").searchParams.get("resumo") === "false" ? null : resumo, resumo_coluna: "situacao" } };
      },
    });
    const u = userEvent.setup();
    await screen.findByText("120 registros · página 1 de 3");
    await u.click(screen.getByRole("button", { name: "Próxima" }));
    await screen.findByText("120 registros · página 2 de 3");
    const paginadas = urls.filter((x) => x.startsWith("/paginas/coletas?") && !x.includes("tudo=true"));
    expect(paginadas[0]).toBe("/paginas/coletas?pagina=1&por_pagina=50"); // a primeira traz o resumo
    expect(paginadas.some((x) => x.includes("pagina=2") && x.includes("resumo=false"))).toBe(true); // a segunda, só a página
  });

  it("o Dashboard e a impressão leem todas as linhas numa chamada só, nunca página por página (leva 3)", async () => {
    const { urls } = abrir("/paginas/coletas", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    await screen.findByText("120 registros · página 1 de 3");
    await waitFor(() => expect(urls.some((x) => x.includes("tudo=true"))).toBe(true)); // o Dashboard de Coletas abre sozinho
    const todas = urls.filter((x) => x.includes("tudo=true"));
    expect(todas).toEqual(["/paginas/coletas?tudo=true&por_pagina=2000"]);
    expect(urls.some((x) => x.includes("por_pagina=200&") || x.endsWith("por_pagina=200"))).toBe(false);
  });

  it("Próxima e Anterior mudam a página", async () => {
    abrir("/paginas/coletas", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    const u = userEvent.setup();
    await screen.findByText(/página 1 de 3/);
    await u.click(screen.getByRole("button", { name: "Próxima" }));
    expect(await screen.findByText(/página 2 de 3/)).toBeInTheDocument();
    expect(endereco).toBe("/paginas/coletas?pagina=2");
    await u.click(screen.getByRole("button", { name: "Anterior" }));
    expect(await screen.findByText(/página 1 de 3/)).toBeInTheDocument();
  });

  it("Imprimir busca TODAS as linhas filtradas, não só a página da tela", async () => {
    const imprimir = vi.spyOn(window, "print").mockImplementation(() => {});
    const { urls } = abrir("/paginas/coletas?origem=Terra", { "GET /paginas/coletas": (url: string) => paginaDe(COLETAS, url) });
    const u = userEvent.setup();
    await screen.findByText(/120 registros/);
    await u.click(screen.getByRole("button", { name: "Imprimir" })); // o papel fica dentro do botão (25/10)
    await u.click(screen.getByRole("button", { name: "A4 deitado" }));
    const folha = await screen.findByTestId("impressao");
    expect(imprimir).toHaveBeenCalledTimes(1);
    expect(within(folha).getAllByRole("row")).toHaveLength(121);
    expect(within(folha).getByText(/Origem: Terra/)).toBeInTheDocument();
    expect(folha.querySelector("style")?.textContent).toContain("A4 landscape");
    expect(urls.filter((x) => x.includes("tudo=true")).length).toBeGreaterThanOrEqual(1); // a impressão (e o Dashboard da página, aberto em Coletas)
    await act(async () => {
      window.dispatchEvent(new Event("afterprint"));
    });
    expect(screen.queryByTestId("impressao")).not.toBeInTheDocument();
  });

  it("muitas linhas: Imprimir pede filtro ou Excel", async () => {
    const imprimir = vi.spyOn(window, "print").mockImplementation(() => {});
    const muitas = Array.from({ length: 2001 }, (_, i) => coleta(i + 1));
    abrir("/paginas/coletas", { "GET /paginas/coletas": (url: string) => paginaDe(muitas, url) });
    const u = userEvent.setup();
    await screen.findByText(/2001 registros/);
    await u.click(screen.getByRole("button", { name: "Imprimir" }));
    await u.click(screen.getByRole("button", { name: "A4 em pé" }));
    expect(screen.getByRole("alert")).toHaveTextContent("use o Excel");
    expect(imprimir).not.toHaveBeenCalled();
  });

  it("Recebimento mostra a situação como etiqueta de texto", async () => {
    abrir("/paginas/recebimento", {
      "GET /paginas/recebimento": (url: string) =>
        paginaDe(
          [
            { load: "90008", lote: 4, fabrica: "AQA", item: "2549", analise: "B.L 72h", prevista: "2026-10-14", resultado: "20", situacao: "Não ok", lido_por: "Ana", data_leitura: "2026-10-14" },
            { load: "90008", lote: 5, fabrica: "AQA", item: "2549", analise: "B.L 72h", prevista: "2026-10-14", resultado: "<10", situacao: "Ok", lido_por: "Ana", data_leitura: "2026-10-14" },
          ],
          url,
        ),
    });
    expect(await screen.findByText("Não ok")).toHaveClass("etiqueta-nao-ok");
    expect(screen.getByText("Ok")).toHaveClass("etiqueta-ok");
  });

  it("Recebimento: uma linha por lote, com C.T, B.L 72h e B.L 120h lado a lado e o Não ok em vermelho (27/10)", async () => {
    abrir("/paginas/recebimento", {
      "GET /paginas/recebimento": (url: string) =>
        paginaDe(
          [
            {
              load: "90008", lote: 4, fabrica: "AQA", item: "2549", prevista: "2026-10-14", ct_48: "250", situacao_ct_48: "Não ok",
              bl_72: "<10", situacao_bl_72: "Ok", bl_120: null, situacao_bl_120: "No prazo", situacao: "Não ok", lido_por: "Ana", data_leitura: "2026-10-14",
            },
          ],
          url,
        ),
    });
    for (const titulo of ["C.T 48h", "B.L 72h", "B.L 120h"]) expect(await screen.findByRole("columnheader", { name: titulo })).toBeInTheDocument();
    expect(screen.queryByRole("columnheader", { name: "Análise" })).toBeNull();
    expect(screen.getByText("250")).toHaveClass("contagem-nao-ok");
    expect(screen.getByText("<10")).not.toHaveClass("contagem-nao-ok");
    expect(screen.getByTitle("No prazo")).toHaveTextContent("…"); // o B.L 120h ainda não lido
  });

  it("página sem permissão mostra a mensagem da API", async () => {
    abrir("/paginas/recebimento", {
      "GET /paginas/recebimento": () => ({ status: 403, corpo: { detail: "Seu cargo não permite esta página." } }),
    });
    expect(await screen.findByText("Seu cargo não permite esta página.")).toBeInTheDocument();
  });

  it("nenhum registro com esses filtros", async () => {
    abrir("/paginas/coletas?tanque=ZZ", { "GET /paginas/coletas": (url: string) => paginaDe([], url) });
    expect(await screen.findByText("Nenhum registro com esses filtros.")).toBeInTheDocument();
  });
});

describe("Tanques lado a lado (27/11)", () => {
  it("3 análises do mesmo tanque aparecem numa linha só, com a leitura prevista nas pendentes", async () => {
    const t = { data_coleta: "2026-11-20", origem: "Terra", navio: null, tanque: "T99", frasco: "Normal", lida_por: null, repeticao: false, etapa: "Leitura final" };
    const todas = [
      { ...t, analise: "C.T", prevista: "2026-11-22", contagem: "12", resultado: "Ok", situacao: "Lido" },
      { ...t, analise: "B.L", prevista: "2026-11-25", contagem: null, resultado: "Pendente", situacao: "No prazo" },
      { ...t, analise: "Psicrotróficos", prevista: "2026-11-30", contagem: null, resultado: "Pendente", situacao: "No prazo" },
    ];
    abrir("/paginas/tanques", { "GET /paginas/tanques": (url: string) => paginaDe(todas, url) });
    expect(await screen.findByText(/^1 registro/)).toBeInTheDocument();
    for (const nome of ["C.T", "B.L", "Psicrotróficos"]) expect(screen.getAllByRole("columnheader", { name: nome })).toHaveLength(2); // Normal e Stress
    expect(screen.getByRole("columnheader", { name: "Normal" })).toBeInTheDocument();
    expect(screen.getByRole("columnheader", { name: "Stress" })).toBeInTheDocument();
    expect(screen.getAllByRole("row")).toHaveLength(3); // 2 linhas de cabeçalho + 1 linha
    expect(screen.getByText("Para ler · 25/11")).toBeInTheDocument();
    expect(screen.getByText("Para ler · 30/11")).toBeInTheDocument();
    // sem gráfico (28/11): nem o botão nem a tendência do resultado
    expect(screen.queryByRole("button", { name: /Gráfico/ })).not.toBeInTheDocument();
    expect(screen.queryByText("Tendência do resultado")).not.toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Por situação" })).not.toBeInTheDocument(); // nem o cartão de barras
  });
});

describe("Drops lado a lado (02/12)", () => {
  it("o drop que ainda vai ser analisado diz 'Para analisar', nunca 'Para ler'", async () => {
    const t = { data_coleta: "2026-11-20", origem: "Terra", navio: null, tanque: "T98", concluido_por: null, desvio_resultado: null };
    const todas = [
      { ...t, drop: "D5", prevista: "2026-12-25", situacao: "No prazo" },
      { ...t, drop: "D10", prevista: "2026-12-30", situacao: "Vence hoje" },
    ];
    abrir("/paginas/drops", { "GET /paginas/drops": (url: string) => paginaDe(todas, url) });
    expect(await screen.findByText("Para analisar")).toBeInTheDocument();
    expect(screen.getByText("Em análise")).toBeInTheDocument();
    expect(screen.queryByText("Para ler")).not.toBeInTheDocument();
  });
});


describe("TAB e Coliformes: filtro por navio e viagem (N12)", () => {
  const lista = [{ teste_id: 1, teste: "TAB", origem: "Embarque", referencia: "NAVIO EXEMPLO 190 L1 F1", alvo: "Composta #1", status: "Concluído", resultado: "Negativo", situacao: "Concluído", fonte: "App" }];
  const navios = { "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 3, nome: "NAVIO EXEMPLO", ativo: true }] }) };
  const viagens = {
    "GET /navios/viagens?navio_id=3": () => ({ status: 200, corpo: [{ id: 11, navio_id: 3, navio: "NAVIO EXEMPLO", viagem: "190", destino: null }] }),
  };

  it("escolher navio e viagem manda os números para a API, mostra os nomes na etiqueta e tira os dois juntos", async () => {
    const { urls } = abrir("/paginas/tab", { ...navios, ...viagens, "GET /paginas/testes": (url: string) => paginaDe(lista, url) });
    const u = userEvent.setup();
    await screen.findByRole("heading", { level: 1, name: "TAB" });
    await u.click(screen.getByRole("button", { name: "Filtros" }));
    const form = screen.getByRole("form", { name: "Filtros" });
    await u.selectOptions(await within(form).findByLabelText("Navio"), "NAVIO EXEMPLO");
    await u.selectOptions(await within(form).findByRole("combobox", { name: "Viagem" }), "190");
    await u.click(within(form).getByRole("button", { name: "Filtrar" }));
    expect(endereco).toContain("navio_id=3");
    expect(endereco).toContain("viagem_id=11");
    expect(urls.filter((x) => x.startsWith("/paginas/testes?") && x.includes("viagem_id=11"))[0]).toContain("navio_id=3");
    const etiquetas = await screen.findByRole("list", { name: "Filtros usados" });
    expect(within(etiquetas).getByText("NAVIO EXEMPLO")).toBeInTheDocument();
    expect(within(etiquetas).getByText("190")).toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Limpar filtro Viagem" }));
    expect(endereco).toContain("navio_id=3");
    expect(endereco).not.toContain("viagem_id");
    await u.click(screen.getByRole("button", { name: "Limpar filtro Navio" }));
    expect(endereco).not.toContain("navio");
  });

  it("só o navio (sem viagem) também filtra", async () => {
    const { urls } = abrir("/paginas/coliformes", { ...navios, ...viagens, "GET /paginas/testes": (url: string) => paginaDe(lista, url) });
    const u = userEvent.setup();
    await screen.findByRole("heading", { level: 1, name: "Coliformes" });
    await u.click(screen.getByRole("button", { name: "Filtros" }));
    const form = screen.getByRole("form", { name: "Filtros" });
    await u.selectOptions(await within(form).findByLabelText("Navio"), "NAVIO EXEMPLO");
    await u.click(within(form).getByRole("button", { name: "Filtrar" }));
    expect(endereco).toContain("navio_id=3");
    expect(urls.some((x) => x.startsWith("/paginas/testes?") && x.includes("navio_id=3") && !x.includes("viagem_id"))).toBe(true);
  });
});

describe("Recebimento FCOJ: Digitados hoje, De hoje e datas dd/mm/aaaa", () => {
  const lote = (n: number, extra: Record<string, unknown> = {}) => ({
    load: `L${n}`, lote: n, fabrica: "AQA", item: "X", prevista: "2026-12-10", ct_48: "10", bl_72: null, bl_120: null,
    situacao: "No prazo", lido_por: "Ana (demo)", data_leitura: "2026-12-10", ...extra,
  });
  const lotes = [lote(1), lote(2, { situacao: "Vence hoje" })];

  it("a pílula liga e desliga o filtro, vai ao endereço, à API (lista e Excel) e à etiqueta", async () => {
    const { urls } = abrir("/paginas/recebimento", { "GET /paginas/recebimento": (url: string) => paginaDe(lotes, url) });
    const u = userEvent.setup();
    await screen.findByText(/2 registros/);
    const pilula = screen.getByRole("button", { name: "Digitados hoje" });
    expect(pilula).toHaveAttribute("aria-pressed", "false");
    await u.click(pilula);
    expect(endereco).toBe("/paginas/recebimento?digitados_hoje=true");
    await waitFor(() => expect(urls.some((x) => x.startsWith("/paginas/recebimento?") && x.includes("digitados_hoje=true") && x.includes("por_pagina=50"))).toBe(true));
    expect(screen.getByRole("button", { name: "Digitados hoje" })).toHaveAttribute("aria-pressed", "true");
    expect(screen.getByRole("link", { name: "Exportar Excel" })).toHaveAttribute("href", "/paginas/recebimento/excel?digitados_hoje=true");
    expect(within(screen.getByRole("list", { name: "Filtros usados" })).getByText("Sim")).toBeInTheDocument();
    // combina com os outros filtros
    await u.click(screen.getByRole("button", { name: "AQA" }));
    expect(endereco).toContain("digitados_hoje=true");
    expect(endereco).toContain("fabrica=AQA");
    await u.click(screen.getByRole("button", { name: "Digitados hoje" }));
    expect(endereco).not.toContain("digitados_hoje");
  });

  it("a impressão com o filtro ligado traz todas as linhas numa chamada só (tudo=true), não só a página 1", async () => {
    const muitos = Array.from({ length: 120 }, (_, i) => lote(i + 1));
    const { urls } = abrir("/paginas/recebimento?digitados_hoje=true", { "GET /paginas/recebimento": (url: string) => paginaDe(muitos, url) });
    window.print = vi.fn();
    const u = userEvent.setup();
    await screen.findByText("120 registros · página 1 de 3");
    await u.click(screen.getByRole("button", { name: "Imprimir" }));
    await u.click(await screen.findByRole("button", { name: "A4 deitado" }));
    const impressao = await screen.findByTestId("impressao");
    expect(within(impressao).getAllByRole("row")).toHaveLength(121); // cabeçalho + as 120
    expect(urls.some((x) => x.includes("tudo=true") && x.includes("digitados_hoje=true"))).toBe(true);
    expect(within(impressao).getByText(/Digitados hoje: Sim/)).toBeInTheDocument();
  });

  it('o filtro e a etiqueta de Situação mostram "De hoje", mas o valor enviado continua "Vence hoje"', async () => {
    const { urls } = abrir("/paginas/recebimento", { "GET /paginas/recebimento": (url: string) => paginaDe(lotes, url) });
    const u = userEvent.setup();
    await screen.findByText(/2 registros/);
    expect(within(screen.getAllByRole("row")[2]).getByText("De hoje")).toBeInTheDocument();
    expect(screen.queryByText("Vence hoje")).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Filtros" }));
    const form = screen.getByRole("form", { name: "Filtros" });
    const opcao = within(form).getByRole("option", { name: "De hoje" }) as HTMLOptionElement;
    expect(opcao.value).toBe("Vence hoje");
    await u.selectOptions(within(form).getByLabelText("Situação"), "Vence hoje");
    await u.click(within(form).getByRole("button", { name: "Filtrar" }));
    expect(endereco).toBe("/paginas/recebimento?situacao=Vence+hoje");
    expect(urls.some((x) => x.includes("situacao=Vence+hoje"))).toBe(true);
    expect(within(screen.getByRole("list", { name: "Filtros usados" })).getByText("De hoje")).toBeInTheDocument();
  });

  it("Prevista de e Prevista até são campos dd/mm/aaaa e a API recebe a data em ISO", async () => {
    abrir("/paginas/recebimento", { "GET /paginas/recebimento": (url: string) => paginaDe(lotes, url) });
    const u = userEvent.setup();
    await screen.findByText(/2 registros/);
    await u.click(screen.getByRole("button", { name: "Filtros" }));
    const form = screen.getByRole("form", { name: "Filtros" });
    const de = within(form).getByLabelText("Prevista de") as HTMLInputElement;
    expect(de.type).toBe("text");
    expect(de.placeholder).toBe("DD/MM/AAAA");
    await u.type(de, "10/12/2026");
    expect(de.value).toBe("10/12/2026");
    await u.click(within(form).getByRole("button", { name: "Filtrar" }));
    expect(endereco).toBe("/paginas/recebimento?data_de=2026-12-10");
    expect(screen.getByText("10/12/2026", { selector: "strong" })).toBeInTheDocument();
  });

  it("Recebimento NFC, Embarque e TAB também têm a pílula, que vai à API e ao Excel", async () => {
    for (const caminho of ["recebimento-nfc", "embarque", "tab"]) {
      const api = caminho === "tab" ? "/paginas/testes" : `/paginas/${caminho}`;
      const { urls } = abrir(`/paginas/${caminho}`, { [`GET ${api}`]: (url: string) => paginaDe(lotes, url) });
      const u = userEvent.setup();
      await screen.findByText(/2 registros/);
      await u.click(screen.getByRole("button", { name: "Digitados hoje" }));
      expect(endereco).toBe(`/paginas/${caminho}?digitados_hoje=true`);
      await waitFor(() => expect(urls.some((x) => x.startsWith(`${api}?`) && x.includes("digitados_hoje=true"))).toBe(true));
      expect(screen.getByRole("link", { name: "Exportar Excel" }).getAttribute("href")).toContain("digitados_hoje=true");
      cleanup();
      vi.unstubAllGlobals();
    }
  });

  it("Tanques terra e Tanques navio (Navios) também têm a pílula, que vai à API e ao Excel e combina com os outros filtros", async () => {
    for (const [caminho, filtro] of [["tanques-terra", "tanque=T1"], ["navios", "navio=TESTE"]]) {
      const api = `/paginas/${caminho}`;
      const { urls } = abrir(`/paginas/${caminho}?${filtro}`, { [`GET ${api}`]: (url: string) => paginaDe(lotes, url) });
      const u = userEvent.setup();
      await screen.findByText(/2 registros/);
      const pilula = screen.getByRole("button", { name: "Digitados hoje" });
      expect(pilula).toHaveAttribute("aria-pressed", "false");
      await u.click(pilula);
      expect(endereco).toContain("digitados_hoje=true");
      expect(endereco).toContain(filtro);
      await waitFor(() => expect(urls.some((x) => x.startsWith(`${api}?`) && x.includes("digitados_hoje=true") && x.includes(filtro))).toBe(true));
      expect(screen.getByRole("button", { name: "Digitados hoje" })).toHaveAttribute("aria-pressed", "true");
      expect(screen.getByRole("link", { name: "Exportar Excel" }).getAttribute("href")).toContain("digitados_hoje=true");
      await u.click(screen.getByRole("button", { name: "Digitados hoje" }));
      expect(endereco).not.toContain("digitados_hoje");
      cleanup();
      vi.unstubAllGlobals();
    }
  });

  it("a impressão de Tanques terra com a pílula ligada traz todas as linhas (tudo=true)", async () => {
    const muitos = Array.from({ length: 120 }, (_, i) => ({ coleta_id: i + 1, tanque: `T${i + 1}`, data_coleta: "2026-12-10", status: "Em andamento" }));
    const { urls } = abrir("/paginas/tanques-terra?digitados_hoje=true", { "GET /paginas/tanques-terra": (url: string) => paginaDe(muitos, url) });
    window.print = vi.fn();
    const u = userEvent.setup();
    await screen.findByText("120 registros · página 1 de 3");
    await u.click(screen.getByRole("button", { name: "Imprimir" }));
    await u.click(await screen.findByRole("button", { name: "A4 deitado" }));
    const impressao = await screen.findByTestId("impressao");
    expect(within(impressao).getAllByRole("row")).toHaveLength(121);
    expect(urls.some((x) => x.includes("tudo=true") && x.includes("digitados_hoje=true"))).toBe(true);
    expect(within(impressao).getByText(/Digitados hoje: Sim/)).toBeInTheDocument();
  });
});
