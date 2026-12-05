import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA } from "../../testes-servidor";
import type { PreviaFq } from "./ImportarAguaFq";

const QUEM_LANCA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const pontos = (n: number) => Array.from({ length: n }, (_, i) => ({ id: i + 1, nome: `Ponto ${i + 1}`, ordem: i + 1, ativo: true }));
const AGUA = {
  pode_coletar: true, pode_lancar: true, pode_configurar: false,
  pontos: { Santos: { mensal: pontos(2), semanal: pontos(2) }, TMG: { mensal: pontos(8), semanal: pontos(8) } },
  pontos_do_navio: { TEC: "Água técnica", COZ: "Água da cozinha" },
  limites: { ct: 500, bl: 50, ph_min: 6, ph_max: 9.5, cloro_min: 0.2, cloro_max: 5 },
  coletas: [], navios: [], pessoas: ["Ana Souza"],
};
const resultado = (ordem: number) => ({ ordem, ponto: `Ponto ${ordem}`, ct: null, bl: null, coliformes: null, ecoli: null, ph: 7.1, cloro: 1, observacao: null, fora: [] });
const COLETA_FILTRADA = {
  id: 31, unidade: "TMG", tipo: "semanal", navio: null, dia: "2026-10-05", hora: "08:00", quem: "Ana Souza", resultados: [resultado(1)],
  faltas: ["Coliformes e E.coli (06/10)"], situacao: "Atrasado: Coliformes e E.coli", nao_ok: 0,
};

const TEXTO_HTML = "<b>Nome da planilha</b>";
const PREVIA: PreviaFq = {
  blocos_lidos: 6, blocos_novos: 3, linhas_novas: 12, ja_existem: 2, ja_importados: 1, ja_no_app: 1, repetidos_no_arquivo: 0, fora_do_periodo: 1,
  com_erro: 1, erros: [{ linha: 9, motivo: "Ponto sem pH e sem CRL" }], mais_erros: 0, motivos: [{ motivo: "Ponto sem pH e sem CRL", quantidade: 1 }],
  linhas_ignoradas: 0, avisos: [{ linha: 4, motivo: "CRL '<0,1' entra como 0,1" }], com_aviso: 1, arredondadas: 1, por_unidade: { TMG: 2, Santos: 1 }, periodo_de: "2026-10-05", periodo_ate: "2026-10-19",
  exemplos: [{ unidade: "TMG", dia: "2026-10-05", linhas: 8, linha: 3 }],
  a_conferir: [{ chave: "Santos|1|NOME", unidade: "Santos", pt: 1, nome: TEXTO_HTML, blocos: 1, sugestao: 1 }],
  pontos_do_app: { TMG: pontos(8), Santos: pontos(2) },
};

function abrir(previa: PreviaFq = PREVIA, previaStatus = 200) {
  const chamadas: { metodo: string; url: string }[] = [];
  vi.stubGlobal(
    "fetch",
    vi.fn(async (url: string, init?: RequestInit) => {
      const metodo = init?.method ?? "GET";
      chamadas.push({ metodo, url });
      const so = url.split("?")[0];
      const json = (corpo: unknown, status = 200) => new Response(JSON.stringify(corpo), { status, headers: { "Content-Type": "application/json" } });
      if (so === "/me") return json(QUEM_LANCA);
      if (so === "/ambiente") return json({ demonstracao: false });
      if (so === "/aguas/consumo") return json(AGUA);
      if (so === "/aguas/consumo/coletas") return json([COLETA_FILTRADA]);
      if (so === "/aguas/consumo/importar-fq/previa") return json(previaStatus === 200 ? previa : { detail: "Não achei a aba Coleta Semanal." }, previaStatus);
      if (so === "/aguas/consumo/importar-fq/gravar")
        return json({ importacao_id: 4, coletas: 3, linhas: 12, ja_existem: 2, com_erro: 1, texto: "3 coleta(s) semanal(is) criada(s), com 12 ponto(s) de pH e CRL." }, 201);
      if (so === "/aguas/consumo/importar-fq")
        return json([{ id: 4, arquivo: "monitoramento.xlsx", coletas: 3, importado_por: "Ana Souza", importado_em: "02/12/2026 10:00" }]);
      if (so === "/lixeira/previa") return json({ rotulo: "Importação", junto: [{ o_que: "coletas", quantidade: 3 }] });
      return json({ detail: "Not Found" }, 404);
    }),
  );
  render(
    <MemoryRouter initialEntries={["/paginas/agua-consumo?unidade=TMG&tipo=semanal&aba=coletas"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return chamadas;
}

function planilha(nome = "monitoramento.xlsx") {
  return new File([new Uint8Array([0x50, 0x4b, 3, 4])], nome, { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });
}

afterEach(() => vi.unstubAllGlobals());

describe("Importar pH e CRL da água de consumo semanal (P25)", () => {
  it("só aparece no semanal (não no mensal) e para quem lança", async () => {
    abrir();
    expect(await screen.findByRole("region", { name: "Importar pH e CRL da planilha" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "TMG (Guarujá) mensal" }));
    expect(screen.queryByRole("region", { name: "Importar pH e CRL da planilha" })).toBeNull();
  });

  it("mostra a prévia e exige escolher o ponto que não casou; só grava no Importar", async () => {
    const chamadas = abrir();
    const painel = await screen.findByRole("region", { name: "Importar pH e CRL da planilha" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de monitoramento da água de consumo"), planilha());
    expect(await within(painel).findByText(/coletas entram/)).toBeInTheDocument();
    expect(within(painel).getByText(/dias já existem e serão ignorados/)).toBeInTheDocument();
    expect(within(painel).getByText(/1 já importados, 1 já no app, 0 repetidos no arquivo/)).toBeInTheDocument();
    expect(within(painel).getByText(/linha com erro \(não entra\)/)).toBeInTheDocument();
    expect(within(painel).getByText(/1 valor tinha mais de 2 casas/)).toBeInTheDocument();
    expect(within(painel).getByText(/valor tinha sinal/)).toBeInTheDocument();
    expect(within(painel).getByText(/Linha 4: CRL '<0,1' entra como 0,1/)).toBeInTheDocument();
    // o texto da planilha aparece como texto, nunca como HTML
    expect(within(painel).getByText(TEXTO_HTML)).toBeInTheDocument();
    expect(painel.querySelector("td b")).toBeNull();
    expect(chamadas.some((c) => c.url.includes("/gravar"))).toBe(false);

    // a sugestão (mesmo número) já vem marcada; apagar a escolha trava o botão
    const escolha = within(painel).getByLabelText(`Ponto do app para ${TEXTO_HTML} (Santos)`);
    expect(escolha).toHaveValue("1");
    await u.selectOptions(escolha, "");
    expect(within(painel).getByRole("button", { name: "Escolha os pontos acima" })).toBeDisabled();
    await u.selectOptions(escolha, "0");
    await u.click(within(painel).getByRole("button", { name: "Importar 3 coletas" }));
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/aguas/consumo/importar-fq/gravar?arquivo=monitoramento.xlsx"))).toBe(true));
    const gravar = chamadas.find((c) => c.url.includes("/gravar"))!;
    expect(decodeURIComponent(gravar.url)).toContain('ajustes={"Santos|1|NOME":0}');
    expect(await screen.findByText(/3 coleta\(s\) semanal\(is\) criada\(s\)/)).toBeInTheDocument();
  });

  it("o filtro de período da prévia manda de para a API", async () => {
    const chamadas = abrir();
    const painel = await screen.findByRole("region", { name: "Importar pH e CRL da planilha" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de monitoramento da água de consumo"), planilha());
    await within(painel).findByText(/coletas entram/);
    await u.type(within(painel).getByLabelText("Importar a partir de"), "01102026");
    await waitFor(() => expect(chamadas.some((c) => c.url.includes("/previa?de=2026-10-01"))).toBe(true));
  });

  it("Cancelar não grava", async () => {
    const chamadas = abrir();
    const painel = await screen.findByRole("region", { name: "Importar pH e CRL da planilha" });
    const u = userEvent.setup();
    await u.upload(screen.getByLabelText("Planilha de monitoramento da água de consumo"), planilha());
    await u.click(await within(painel).findByRole("button", { name: "Cancelar" }));
    expect(chamadas.some((c) => c.url.includes("/gravar"))).toBe(false);
    expect(within(painel).queryByText(/coletas entram/)).toBeNull();
  });

  it("arquivo sem a aba mostra o motivo e não oferece importar", async () => {
    abrir(PREVIA, 422);
    const painel = await screen.findByRole("region", { name: "Importar pH e CRL da planilha" });
    await userEvent.upload(screen.getByLabelText("Planilha de monitoramento da água de consumo"), planilha("outra.xlsx"));
    expect(await within(painel).findByText(/Não achei a aba Coleta Semanal/)).toBeInTheDocument();
    expect(within(painel).queryByRole("button", { name: /^Importar \d/ })).toBeNull();
  });

  it("lista as importações feitas com o botão de excluir (Lixeira)", async () => {
    abrir();
    const painel = await screen.findByRole("region", { name: "Importar pH e CRL da planilha" });
    await userEvent.click(within(painel).getByRole("button", { name: "Importações feitas" }));
    expect(await within(painel).findByText(/monitoramento\.xlsx/)).toBeInTheDocument();
    expect(within(painel).getByRole("button", { name: /Excluir a importação de 3 coleta/ })).toBeInTheDocument();
  });
});

describe("Filtro de data nas coletas da água de consumo (P25)", () => {
  it("filtrar por data busca no servidor e Limpar volta aos últimos 60 dias", async () => {
    const chamadas = abrir();
    const u = userEvent.setup();
    const lista = await screen.findByLabelText("Coletas da água de consumo");
    expect(within(lista).getByText("Coletas dos últimos 60 dias")).toBeInTheDocument();
    await u.type(within(lista).getByLabelText("Coletas de"), "01102026");
    await waitFor(() => expect(chamadas.some((c) => c.url.startsWith("/aguas/consumo/coletas?unidade=TMG&tipo=semanal&de=2026-10-01"))).toBe(true));
    expect(await within(lista).findByText("Coletas do período")).toBeInTheDocument();
    expect(within(lista).getByText(/05\/10\/2026 08:00/)).toBeInTheDocument();
    await u.click(within(lista).getByRole("button", { name: "Limpar o filtro" }));
    expect(await within(lista).findByText("Coletas dos últimos 60 dias")).toBeInTheDocument();
  });
});
