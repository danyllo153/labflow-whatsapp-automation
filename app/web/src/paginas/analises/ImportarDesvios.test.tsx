import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA } from "../../testes-servidor";
import type { PreviaDosDesvios } from "./ImportarDesvios";

// Dados FICTÍCIOS: nada de navio, fábrica ou pessoa de verdade.
const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise"] };
const CONSULTOR = { ...ANA, cargo: "Consultor", pode: ["ver_paginas"] };

const PREVIA: PreviaDosDesvios = {
  lidas: 5,
  novas: 3,
  ja_existem: 1,
  ja_importadas: 1,
  repetidas_no_arquivo: 0,
  com_erro: 1,
  erros: [{ aba: "Desvio geral", linha: 9, motivo: "Falta a ocorrência." }],
  mais_erros: 0,
  motivos: [],
  abas_lidas: ["Desvio geral", "Visão geral"],
  abas_ignoradas: [],
  periodo_de: "2023-03-10",
  periodo_ate: "2023-05-02",
  exemplos: [{ aba: "Desvio geral", linha: 6, data_ocorrencia: "2023-03-10", local: "Navio Teste 101", produto: "NFC", fabrica: "FAB A", ocorrencia: "<b>Levedura</b> nos drops" }],
  fabricas_a_conferir: [
    { como_veio: "FAB. B", chave: "FAB. B", linhas: 2, sugestao: "FAB B" },
    { como_veio: "ZZZ", chave: "ZZZ", linhas: 1, sugestao: null },
  ],
  fabricas_cadastro: ["FAB A", "FAB B"],
  sem_fabrica: 3,
};

const ITEM = {
  id: 41, fonte: "Desvio geral", data_ocorrencia: "2023-03-10", navio: "Navio Teste", viagem: "101", load: null, tanque_terra: "12", produto: "NFC",
  fabrica: "FAB A", tanque_navio: "3S", tanque_armazenado: "34", destino: "XYZ", item: null, informado: true,
  ocorrencia: "<img src=x onerror=alert(1)> Levedura", acao_corretiva: null, situacao: null,
};

const ABERTO = { desvio_id: 9, origem: "terra", tanque: "44", navio: null, analise: "C.T 48h", frasco: "Normal", aberto_em: "2026-12-01", prazo: "2026-12-04", repeticao_feita: false, situacao: "No prazo" };

function abrir(pessoa: unknown = ANALISTA, historico: unknown[] = [ITEM], caminho = "/analises/desvios?aba=historico", abertos: unknown[] = []) {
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
      if (so === "/analises/desvios") return json({ para_abrir: [], abertos, dia_finalizado: false });
      if (so === "/paginas/desvios-historico") return json({ total: historico.length, mostrando: historico.length, itens: historico });
      if (so === "/paginas/desvios-historico/laudo/modelo") return json({ modelo_enviado: false, modelo_enviado_em: null, pode_enviar_modelo: false });
      if (so === "/paginas/desvios-historico/previa") return json(PREVIA);
      if (so === "/paginas/desvios-historico/gravar")
        return json({ importacao_id: 7, importadas: 3, ja_existem: 1, com_erro: 1, texto: "3 desvio(s) importado(s)." }, 201);
      if (so === "/paginas/desvios-historico/importacoes")
        return json([{ id: 7, arquivo: "antigos.xlsx", linhas: 3, importado_por: "Ana Souza", importado_em: "02/12/2026 10:00" }]);
      if (so === "/lixeira/previa") return json({ rotulo: "Importação de desvios", junto: [{ o_que: "desvios importados", quantidade: 3 }] });
      if (so === "/lixeira/excluir") return json({ lixeira_id: 1, rotulo: "Importação de desvios", itens: 4 }, 201);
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

const planilha = () => new File(["x"], "desvios.xlsx", { type: "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet" });

afterEach(() => vi.unstubAllGlobals());

describe("Desvios: histórico importado e laudo", () => {
  it("lista o histórico, mostra o texto como texto e liga o laudo de cada linha", async () => {
    abrir();
    expect(await screen.findByText(/Levedura/)).toBeInTheDocument();
    expect(screen.getByText("<img src=x onerror=alert(1)> Levedura")).toBeInTheDocument(); // texto, nunca HTML
    expect(document.querySelector("img[src='x']")).toBeNull();
    const laudo = screen.getByRole("link", { name: "Laudo do desvio de 10/03/2023" });
    expect(laudo).toHaveAttribute("href", "/paginas/desvios-historico/laudo/historico/41");
    expect(laudo).toHaveAttribute("target", "_blank");
  });

  it("sem permissão de registrar, vê o histórico mas não importa nem baixa o laudo", async () => {
    abrir(CONSULTOR);
    expect(await screen.findByText(/Levedura/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Importar planilha" })).toBeNull();
    expect(screen.queryByRole("link", { name: /Laudo do desvio/ })).toBeNull();
  });

  it("histórico vazio explica como importar", async () => {
    abrir(ANALISTA, []);
    expect(await screen.findByText(/Nenhum desvio importado ainda/)).toBeInTheDocument();
  });

  it("importar: prévia com fábricas a conferir, sugestão já escolhida e só grava no botão Importar", async () => {
    const chamadas = abrir();
    await screen.findByText(/Levedura/);
    await userEvent.upload(screen.getByLabelText("Planilha de desvios"), planilha());
    expect(await screen.findByText(/desvios entram/)).toBeInTheDocument();
    expect(screen.getByText("Falta a ocorrência.")).toBeInTheDocument();
    expect(screen.getByText("<b>Levedura</b> nos drops")).toBeInTheDocument(); // texto da planilha entra como texto
    expect(chamadas.filter((c) => c.url.includes("/gravar"))).toHaveLength(0);

    const sugerida = screen.getByRole("combobox", { name: "Fábrica para FAB. B" });
    expect(sugerida).toHaveValue("FAB B"); // a mais parecida já vem escolhida
    const livre = screen.getByRole("combobox", { name: "Fábrica para ZZZ" });
    expect(livre).toHaveValue(""); // sem sugestão clara: sem fábrica até a pessoa escolher
    await userEvent.selectOptions(livre, "FAB A");

    await userEvent.click(screen.getByRole("button", { name: "Importar 3 desvios" }));
    await waitFor(() => expect(chamadas.some((c) => c.metodo === "POST" && c.url.startsWith("/paginas/desvios-historico/gravar"))).toBe(true));
    const gravar = chamadas.find((c) => c.url.startsWith("/paginas/desvios-historico/gravar"))!;
    const params = new URL(gravar.url, "http://x").searchParams;
    expect(params.get("arquivo")).toBe("desvios.xlsx");
    expect(JSON.parse(params.get("ajustes_fabricas")!)).toEqual({ "FAB. B": "FAB B", ZZZ: "FAB A" });
    expect(await screen.findByText(/3 desvio\(s\) importado\(s\)/)).toBeInTheDocument();
  });

  it("importações feitas: excluir manda o lote para a Lixeira", async () => {
    const chamadas = abrir();
    await screen.findByText(/Levedura/);
    await userEvent.click(screen.getByRole("button", { name: "Importações feitas" }));
    const lista = await screen.findByText(/antigos\.xlsx/);
    await userEvent.click(within(lista.closest("li")!).getByRole("button", { name: /Excluir/ }));
    await userEvent.click(await screen.findByRole("button", { name: /^Excluir$/ }));
    await waitFor(() => expect(chamadas.some((c) => c.url === "/lixeira/excluir")).toBe(true));
    const excluir = chamadas.find((c) => c.url === "/lixeira/excluir")!;
    expect(JSON.parse(excluir.corpo as string)).toEqual({ tipo: "importacoes_desvios", id: 7 });
  });

  it("desvio de tanque em repetição tem o botão Laudo", async () => {
    abrir(ANALISTA, [], "/analises/desvios?aba=abertos", [ABERTO]);
    const laudo = await screen.findByRole("link", { name: /Laudo do desvio/ });
    expect(laudo).toHaveAttribute("href", "/paginas/desvios-historico/laudo/tanque/9");
  });
});
