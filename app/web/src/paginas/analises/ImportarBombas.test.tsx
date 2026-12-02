import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise"] };
const lista = (extra: Record<string, unknown> = {}) => ({ pode_lancar: true, tem_limites: true, coletas: [], ...extra });

const PREVIA = {
  lidas: 6, novas: 4, ja_existem: 1, ja_importadas: 1, ja_no_app: 0, sem_resultado: 1, com_erro: 1,
  erros: [{ aba: "ABA 1", linha: 9, motivo: "<img src=x onerror=alert(1)> resultado inválido" }], mais_erros: 0,
  periodo_de: "2026-11-10", periodo_ate: "2026-11-17", coletas_novas: 2, com_swab: 1,
  exemplos: [{ aba: "ABA 1", linha: 5, data_coleta: "2026-11-10", nome: "Bomba 1", swab: true, resultado: "C.T 48h <10 · B.L 72h 4" }],
  abas_lidas: 1, abas_puladas: 0,
};

function abrir(rotas: Parameters<typeof servidorFalso>[0] = {}, usuario: unknown = ANALISTA) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: usuario }),
    "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: lista({ pode_lancar: (usuario as typeof ANALISTA).pode.includes("registrar_analise") }) }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/analises/tanquinhos-fcoj?aba=resultados"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

const planilha = () => new File(["x"], "bombas-fake.xlsx", { type: "application/octet-stream" });

afterEach(() => vi.unstubAllGlobals());

describe("Importar planilha das bombas (C34)", () => {
  it("mostra a prévia, não grava antes do Confirmar e depois recarrega a lista", async () => {
    const api = abrir({
      "POST /fcoj-micro/importar-bombas/previa": () => ({ status: 200, corpo: PREVIA }),
      "POST /fcoj-micro/importar-bombas/gravar?arquivo=bombas-fake.xlsx": () => ({
        status: 201, corpo: { importacao_id: 3, importadas: 4, ja_existem: 1, com_erro: 1, texto: "4 bomba(s) importada(s)." },
      }),
    });
    await screen.findByRole("button", { name: "Importar planilha" });
    await userEvent.upload(screen.getByLabelText("Planilha das bombas"), planilha());
    const previa = await screen.findByRole("group", { name: "Prévia da importação" });
    expect(previa).toHaveTextContent("4 entram");
    expect(previa).toHaveTextContent("1 já existem");
    expect(previa).toHaveTextContent("1 sem nenhum resultado lido");
    expect(within(previa).getByText("C.T 48h <10 · B.L 72h 4")).toBeInTheDocument();
    expect(api.chamadas.some((c) => c.rota.includes("/gravar"))).toBe(false); // a prévia nunca grava
    const antes = api.vezes("GET /fcoj-micro/tanquinhos");
    await userEvent.click(within(previa).getByRole("button", { name: "Confirmar" }));
    expect(await screen.findByRole("status")).toHaveTextContent("4 bomba(s) importada(s)");
    expect(api.chamadas.filter((c) => c.rota.includes("/gravar"))).toHaveLength(1);
    expect(api.vezes("GET /fcoj-micro/tanquinhos")).toBeGreaterThan(antes);
  });

  it("texto da planilha entra como texto, nunca como HTML", async () => {
    abrir({ "POST /fcoj-micro/importar-bombas/previa": () => ({ status: 200, corpo: PREVIA }) });
    await screen.findByRole("button", { name: "Importar planilha" });
    await userEvent.upload(screen.getByLabelText("Planilha das bombas"), planilha());
    const motivo = await screen.findByText(/resultado inválido/);
    expect(motivo.textContent).toContain("<img src=x onerror=alert(1)>");
    expect(document.querySelector("img[src='x']")).toBeNull();
  });

  it("sem nada novo, o Confirmar fica desligado", async () => {
    abrir({ "POST /fcoj-micro/importar-bombas/previa": () => ({ status: 200, corpo: { ...PREVIA, novas: 0, exemplos: [], com_erro: 0, erros: [] } }) });
    await screen.findByRole("button", { name: "Importar planilha" });
    await userEvent.upload(screen.getByLabelText("Planilha das bombas"), planilha());
    expect(await screen.findByRole("button", { name: "Nada novo para importar" })).toBeDisabled();
  });

  it("planilha recusada mostra a mensagem da API", async () => {
    abrir({ "POST /fcoj-micro/importar-bombas/previa": () => ({ status: 422, corpo: { detail: "Não achei bombas nessa planilha." } }) });
    await screen.findByRole("button", { name: "Importar planilha" });
    await userEvent.upload(screen.getByLabelText("Planilha das bombas"), planilha());
    expect(await screen.findByRole("alert")).toHaveTextContent("Não achei bombas");
  });

  it("lista as importações e oferece desfazer (Lixeira)", async () => {
    abrir({
      "GET /fcoj-micro/importar-bombas": () => ({
        status: 200, corpo: [{ id: 9, arquivo: "bombas-fake.xlsx", linhas: 4, importado_por: "Ana Souza", importado_em: "02/12/2026 10:00" }],
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Importações feitas" }));
    expect(await screen.findByText(/bombas-fake.xlsx/)).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /Excluir a importação de 4 bomba/ })).toBeInTheDocument();
  });

  it("quem só consulta não vê o botão de importar", async () => {
    abrir({}, { ...ANA, pode: ["ver_paginas"] });
    await screen.findByRole("heading", { name: "Tanquinhos de FCOJ" });
    expect(screen.queryByRole("button", { name: "Importar planilha" })).toBeNull();
  });

  it("mostra o menor que da planilha junto do número", async () => {
    const bomba = {
      id: 1, bomba: 0, nome: "Bomba 0", lote: "B", swab: false, ct48: 10, bl72: 2, bl120: null, ct48_sinal: "<", importada: true,
      ct_situacao: "ok", bl72_situacao: "ok", bl120_situacao: "pendente", situacao: "ok", texto: "Dentro do limite",
    };
    abrir({ "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: lista({ coletas: [{ id: 1, coletado_em: "2026-11-10", registrado_por: "Ana Souza", bombas: [bomba] }] }) }) });
    expect(await screen.findByText("<10")).toBeInTheDocument();
    expect(screen.getByText("Importada")).toBeInTheDocument();
  });

  it("tem Exportar Excel com o período escolhido, só para quem pode exportar", async () => {
    abrir({ "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: lista({ pode_exportar: true }) }) });
    const link = await screen.findByRole("link", { name: "Exportar Excel" });
    expect(link).toHaveAttribute("href", "/fcoj-micro/importar-bombas/exportar");
    await userEvent.type(screen.getByLabelText("De"), "01/11/2026");
    expect(screen.getByRole("link", { name: "Exportar Excel" }).getAttribute("href")).toContain("de=2026-11-01");
  });

  it("quem não exporta não vê o Exportar Excel", async () => {
    abrir();
    await screen.findByRole("button", { name: "Importar planilha" });
    expect(screen.queryByRole("link", { name: "Exportar Excel" })).toBeNull();
  });
});
