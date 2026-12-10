import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA } from "../../testes-servidor";
import type { PreviaDaImportacao } from "./ImportarResultados";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "imprimir_exportar"] };

const PREVIA: PreviaDaImportacao = {
  teste: "TAB",
  lidas: 6,
  novas: 3,
  ja_existem: 2,
  ja_importadas: 1,
  ja_no_app: 0,
  repetidas_no_arquivo: 1,
  com_erro: 1,
  erros: [{ linha: 5, motivo: "Origem inválida: escolha Recebimento, Embarque ou Tank farm." }],
  mais_erros: 0,
  positivas_novas: 1,
  periodo_de: "2024-03-12",
  periodo_ate: "2024-05-20",
  exemplos: [{ linha: 2, data_coleta: "2024-03-12", origem: "Recebimento", referencia: "90001", alvo: "Composta", fabrica: "FÁBRICA A", resultado: "Negativo" }],
  formato: "Modelo do app",
  a_partir_de: null,
  fora_do_periodo: 0,
  motivos: [],
  abas_lidas: 1,
  abas_puladas: 0,
  nomes_abas_puladas: [],
};

const PREVIA_LAB: PreviaDaImportacao = {
  ...PREVIA,
  formato: "Planilha de Análise de TAB do laboratório",
  a_partir_de: "2025-11-30",
  fora_do_periodo: 40,
  abas_lidas: 12,
  abas_puladas: 2,
  nomes_abas_puladas: ["RESUMO TESTE", "ABA AVULSA"],
  erros: [
    { linha: 8, motivo: "Sem resultado de TAB (ainda em branco).", aba: "Load 90001" },
    { linha: 9, motivo: "Resultado de TAB não reconhecido.", aba: "Load 90002" },
  ],
  com_erro: 2,
  motivos: [
    { motivo: "Sem resultado de TAB (ainda em branco).", quantidade: 5 },
    { motivo: "Resultado de TAB não reconhecido.", quantidade: 1 },
  ],
};

function abrir(pessoa: unknown = ANALISTA, previa: unknown = PREVIA, previaStatus = 200) {
  const chamadas: { metodo: string; url: string; corpo: unknown }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const metodo = init?.method ?? "GET";
      chamadas.push({ metodo, url, corpo: init?.body });
      const so = url.split("?")[0];
      const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
      if (so === "/me") return json(pessoa);
      if (so === "/ambiente") return json({ demonstracao: false });
      if (so === "/paginas/testes") return json({ total: 0, pagina: 1, por_pagina: 50, linhas: [] });
      if (so === "/paginas/testes/positivos") return json([]);
      if (so === "/paginas/importar-resultados/tab/previa") return json(previaStatus === 200 ? previa : { detail: "O arquivo não é um .xlsx." }, previaStatus);
      if (so === "/paginas/importar-resultados/tab/fabricas-importadas" && metodo === "POST")
        return json({ importacao_id: null, importadas: 2, ja_existem: 0, com_erro: 0, texto: "2 resultado(s) ajustado(s)." });
      if (so === "/paginas/importar-resultados/tab/fabricas-importadas")
        return json({ a_conferir: [{ como_veio: "COM", linhas: 2, sugestao: "CON" }], fabricas_cadastro: ["AAA", "CON"] });
      if (so === "/paginas/importar-resultados/tab/gravar") return json({ importacao_id: 7, importadas: 3, ja_existem: 2, com_erro: 1, texto: "3 resultado(s) importado(s)." }, 201);
      if (so === "/paginas/importar-resultados/tab")
        return json([{ id: 7, arquivo: "antigos.xlsx", linhas: 3, importado_por: "Ana Souza", importado_em: "29/11/2026 10:00" }]);
      if (so === "/lixeira/previa") return json({ rotulo: "Importação de TAB", junto: [{ o_que: "resultados importados", quantidade: 3 }] });
      if (so === "/lixeira/excluir") return json({ lixeira_id: 1, rotulo: "Importação de TAB", itens: 4 }, 201);
      return json({ detail: "Not Found" }, 404);
    }),
  );
  render(
    <MemoryRouter initialEntries={["/paginas/tab"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return chamadas;
}

function planilha(nome = "antigos.xlsx") {
  return new File([new Uint8Array([0x50, 0x4b, 3, 4])], nome, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}

afterEach(() => vi.unstubAllGlobals());

describe("Importar resultados antigos de TAB e Coliformes", () => {
  it("quem registra resultado vê Baixar modelo (link para o modelo) e Importar resultados ao lado do Excel", async () => {
    abrir();
    const modelo = await screen.findByRole("link", { name: "Baixar modelo" });
    expect(modelo).toHaveAttribute("href", "/paginas/importar-resultados/tab/modelo");
    expect(screen.getByRole("button", { name: "Importar resultados" })).toHaveClass("botao-principal"); // D7: o principal em azul
    expect(screen.getByRole("link", { name: "Baixar modelo" })).toHaveClass("botao-secundario"); // o resto em contorno
    expect(screen.getByRole("link", { name: "Exportar Excel" })).toBeInTheDocument();
  });

  it("quem só consulta não vê os botões", async () => {
    abrir({ ...ANA, cargo: "Consultor", pode: ["ver_paginas", "imprimir_exportar"] });
    await screen.findByRole("link", { name: "Exportar Excel" });
    expect(screen.queryByRole("button", { name: "Importar resultados" })).toBeNull();
    expect(screen.queryByRole("link", { name: "Baixar modelo" })).toBeNull();
  });

  it("mostra a prévia (entram, ignoradas, erros com linha e motivo) e só grava ao confirmar", async () => {
    const chamadas = abrir();
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha());

    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    expect(await within(painel).findByText(/resultados entram/)).toBeInTheDocument();
    expect(within(painel).getByText(/já existem e serão ignorados/)).toBeInTheDocument();
    expect(within(painel).getByText(/1 já importados, 0 já no app, 1 repetidos no arquivo/)).toBeInTheDocument();
    expect(within(painel).getByText(/linha com erro \(não entra\)/)).toBeInTheDocument();
    const erro = within(painel).getByText(/Origem inválida/).closest("tr")!;
    expect(within(erro).getByText("5")).toBeInTheDocument();
    // a prévia não grava
    expect(chamadas.some((c) => c.url.includes("/gravar"))).toBe(false);
    expect(chamadas.find((c) => c.url.startsWith("/paginas/importar-resultados/tab/previa"))?.metodo).toBe("POST");

    await u.click(within(painel).getByRole("button", { name: "Importar 3 resultados" }));
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/paginas/importar-resultados/tab/gravar?arquivo=antigos.xlsx"))).toBe(true));
    expect(await screen.findByText(/3 resultado\(s\) importado\(s\)\. Os gráficos e a lista já mostram\./)).toBeInTheDocument();
    // depois de gravar, a lista e o gráfico recarregam
    await waitFor(() => expect(chamadas.filter((c) => c.url.startsWith("/paginas/testes/positivos")).length).toBeGreaterThan(1));
  });

  it("Cancelar na prévia não grava nada", async () => {
    const chamadas = abrir();
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha());
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    await u.click(await within(painel).findByRole("button", { name: "Cancelar" }));
    expect(screen.queryByRole("region", { name: "Importar resultados de TAB" })).toBeNull();
    expect(chamadas.some((c) => c.url.includes("/gravar"))).toBe(false);
  });

  it("arquivo recusado pela API mostra o motivo e não oferece importar", async () => {
    abrir(ANALISTA, null, 422);
    await screen.findByRole("link", { name: "Baixar modelo" });
    await userEvent.setup().upload(screen.getByLabelText("Planilha de resultados"), planilha("dados.csv"));
    expect(await screen.findByRole("alert")).toHaveTextContent("O arquivo não é um .xlsx.");
    expect(screen.queryByRole("button", { name: /^Importar \d/ })).toBeNull();
  });

  it("texto do arquivo entra como texto, nunca como HTML", async () => {
    const malicioso = { ...PREVIA, erros: [{ linha: 9, motivo: "<img src=x onerror=alert(1)>" }], exemplos: [] };
    abrir(ANALISTA, malicioso);
    await screen.findByRole("link", { name: "Baixar modelo" });
    await userEvent.setup().upload(screen.getByLabelText("Planilha de resultados"), planilha());
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("Importações feitas lista os lotes e excluir confirma na tela (Lixeira), sem janela do navegador", async () => {
    const chamadas = abrir();
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: "Importações feitas" }));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    expect(await within(painel).findByText(/antigos\.xlsx/)).toBeInTheDocument();
    await u.click(within(painel).getByRole("button", { name: /Excluir a importação de 3 resultado/ }));
    expect(await within(painel).findByText(/Vai para a Lixeira e dá para restaurar por 30 dias/)).toBeInTheDocument();
    expect(await within(painel).findByText(/3 resultados importados/)).toBeInTheDocument();
    await u.click(within(painel).getByRole("button", { name: "Excluir" }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/lixeira/excluir" && c.metodo === "POST")).toBe(true));
  });

  it("planilha do laboratório: mostra o formato, a data de corte (1 ano atrás), abas puladas e erros por motivo; mudar a data refaz a prévia", async () => {
    const chamadas = abrir(ANALISTA, PREVIA_LAB);
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha("lab.xlsx"));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    expect(await within(painel).findByText(/reconhecido: Planilha de Análise de TAB do laboratório/)).toBeInTheDocument();
    expect(within(painel).getByText(/linhas são de antes de 30\/11\/2025/)).toBeInTheDocument();
    expect(within(painel).getByText(/abas não seguem o formato e foram puladas/)).toBeInTheDocument();
    expect(within(painel).getByText(/RESUMO TESTE, ABA AVULSA/)).toBeInTheDocument();
    expect(within(painel).getByText(/5 × Sem resultado de TAB/)).toBeInTheDocument();
    expect(within(painel).getByText("Load 90001 · 8")).toBeInTheDocument();
    // o padrão é um ano atrás e vai na consulta
    const campo = within(painel).getByLabelText(/Importar a partir de/) as HTMLInputElement;
    const umAno = new Date();
    umAno.setFullYear(umAno.getFullYear() - 1);
    const iso = `${umAno.getFullYear()}-${String(umAno.getMonth() + 1).padStart(2, "0")}-${String(umAno.getDate()).padStart(2, "0")}`;
    // na tela é DD/MM/AAAA (datas-br); na consulta, o ISO que a API espera
    expect(campo.value).toBe(`${String(umAno.getDate()).padStart(2, "0")}/${String(umAno.getMonth() + 1).padStart(2, "0")}/${umAno.getFullYear()}`);
    expect(chamadas.find((c) => c.url.startsWith("/paginas/importar-resultados/tab/previa?a_partir_de=" + iso))).toBeTruthy();
    // mudar a data lê de novo, sem gravar
    await u.clear(campo);
    await u.type(campo, "01/01/2020");
    await waitFor(() => expect(chamadas.some((c) => c.url === "/paginas/importar-resultados/tab/previa?a_partir_de=2020-01-01")).toBe(true));
    expect(chamadas.some((c) => c.url.includes("/gravar"))).toBe(false);
    await u.click(await within(painel).findByRole("button", { name: "Importar 3 resultados" }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/paginas/importar-resultados/tab/gravar?arquivo=lab.xlsx&a_partir_de=2020-01-01")).toBe(true));
  });

  it("no modelo do app não aparece a data de corte", async () => {
    abrir();
    await screen.findByRole("link", { name: "Baixar modelo" });
    await userEvent.setup().upload(screen.getByLabelText("Planilha de resultados"), planilha());
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    await within(painel).findByText(/resultados entram/);
    expect(within(painel).queryByLabelText(/Importar a partir de/)).toBeNull();
  });

  it("fábrica fora do padrão: mostra a sugestão, trava o Importar até escolher e manda a escolha na gravação", async () => {
    const previa = {
      ...PREVIA_LAB,
      fabricas_cadastro: ["AAA", "CON"],
      fabricas_ajustadas: [{ como_veio: "COM", para: "CON", linhas: 4 }],
      fabricas_a_conferir: [
        { como_veio: "CONN", linhas: 2, sugestao: "CON" },
        { como_veio: "XYZW", linhas: 1, sugestao: null },
      ],
    };
    const chamadas = abrir(ANALISTA, previa);
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha("lab.xlsx"));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    expect(await within(painel).findByText(/4 × COM entra como CON/)).toBeInTheDocument();
    const sugerida = within(painel).getByLabelText("Fábrica para CONN") as HTMLSelectElement;
    expect(sugerida.value).toBe("CON"); // a sugestão já vem marcada, para confirmar
    const semSugestao = within(painel).getByLabelText("Fábrica para XYZW") as HTMLSelectElement;
    expect(semSugestao.value).toBe("");
    expect(within(painel).getByRole("button", { name: "Escolha as fábricas acima" })).toBeDisabled();
    await u.selectOptions(semSugestao, "Deixar sem fábrica");
    await u.click(within(painel).getByRole("button", { name: "Importar 3 resultados" }));
    const gravar = await waitFor(() => {
      const c = chamadas.find((x) => x.url.startsWith("/paginas/importar-resultados/tab/gravar"));
      expect(c).toBeTruthy();
      return c!;
    });
    expect(JSON.parse(decodeURIComponent(gravar.url.split("ajustes_fabricas=")[1]))).toEqual({ CONN: "CON", XYZW: null });
  });

  it("fábrica fora do padrão: o select oferece as 6 fábricas e a escolha manual (COL, UCH) vai na gravação", async () => {
    const seis = ["AQA", "CON", "COL", "UCH", "ITA", "TMG"];
    const previa = {
      ...PREVIA_LAB,
      fabricas_cadastro: seis,
      fabricas_ajustadas: [],
      fabricas_a_conferir: [
        { como_veio: "NOME A", linhas: 2, sugestao: null },
        { como_veio: "NOME B", linhas: 1, sugestao: "UCH" },
      ],
    };
    const chamadas = abrir(ANALISTA, previa);
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha("lab.xlsx"));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    const a = (await within(painel).findByLabelText("Fábrica para NOME A")) as HTMLSelectElement;
    const ofertas = Array.from(a.options).map((o) => o.textContent);
    for (const f of seis) expect(ofertas).toContain(f);
    expect(ofertas).toContain("Deixar sem fábrica");
    await u.selectOptions(a, "COL");
    await u.click(within(painel).getByRole("button", { name: /^Importar \d+ resultados?$/ }));
    const gravar = await waitFor(() => {
      const c = chamadas.find((x) => x.url.startsWith("/paginas/importar-resultados/tab/gravar"));
      expect(c).toBeTruthy();
      return c!;
    });
    expect(JSON.parse(decodeURIComponent(gravar.url.split("ajustes_fabricas=")[1]))).toEqual({ "NOME A": "COL", "NOME B": "UCH" });
  });

  it("Desde 2018 refaz a prévia a partir de 01/01/2018", async () => {
    const chamadas = abrir(ANALISTA, PREVIA_LAB);
    await screen.findByRole("link", { name: "Baixar modelo" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de resultados"), planilha("lab.xlsx"));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    await u.click(await within(painel).findByRole("button", { name: "Desde 2018" }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/paginas/importar-resultados/tab/previa?a_partir_de=2018-01-01")).toBe(true));
  });

  it("Ajustar fábricas dos importados: mostra a sugestão e só troca no Confirmar", async () => {
    const chamadas = abrir();
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Ajustar fábricas dos importados" }));
    const painel = await screen.findByRole("region", { name: "Importar resultados de TAB" });
    const seletor = (await within(painel).findByLabelText("Fábrica para COM")) as HTMLSelectElement;
    expect(seletor.value).toBe("CON");
    expect(chamadas.some((c) => c.metodo === "POST" && c.url.endsWith("/fabricas-importadas"))).toBe(false); // a prévia não grava
    await u.click(within(painel).getByRole("button", { name: "Confirmar ajuste" }));
    await waitFor(() => expect(chamadas.some((c) => c.metodo === "POST" && c.url.endsWith("/tab/fabricas-importadas"))).toBe(true));
    const envio = chamadas.find((c) => c.metodo === "POST" && c.url.endsWith("/tab/fabricas-importadas"))!;
    expect(JSON.parse(String(envio.corpo))).toEqual({ ajustes: { COM: "CON" } });
    expect(await screen.findByText(/2 resultado\(s\) com a fábrica ajustada/)).toBeInTheDocument();
  });
});
