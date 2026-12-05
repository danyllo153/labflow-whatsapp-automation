import { configure, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** Aba Previsão de análise da página do navio. Só NAVIO EXEMPLO e dados fictícios (repositório público). */
configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 20000 });
afterEach(() => vi.unstubAllGlobals());

const CAB = {
  id: 7, navio: "NAVIO EXEMPLO", viagem: "999", destino: "DESTINO A", situacao: "em andamento", amostras: 3, coletadas: 1, analisadas: 0,
  revisao_atual: { id: 20, numero: 2, data_revisao: "2027-01-05", cadastrada_em: "2027-01-05T12:00:00Z", nome_arquivo: null, cadastrada_por: "Ana (teste)" },
};
const l = (chave: string, rotulo: string, unidade: string, valor: number | null) => ({ chave, rotulo, unidade, valor });
const PREVISAO = {
  tem_revisao: true, revisao: 2, n_fcoj: 10, t_nfc: 2,
  marcas: { FCOJ: true, NFC: true, Coliforme: true, Howard: true, TAB: false },
  fcoj: [l("osa", "OSA", "ml", 50), { ...l("caldo_bat", "Caldo BAT", "frascos", 5), detalhe: "450 ml" }],
  nfc: [l("osa", "OSA", "ml", 400)],
  total: [l("osa", "OSA", "ml", 450), { ...l("caldo_bat", "Caldo BAT", "frascos", 5), detalhe: "450 ml" }],
  tanques_por_analise: { Coliforme: ["4P", "<b>4S</b>"], Howard: ["4P"], TAB: [] },
};

async function abrir(corpo: unknown) {
  servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode: ["ver_paginas"] } }),
    "GET /navios/viagens/7": () => ({ status: 200, corpo: CAB }),
    "GET /navios/viagens/7/amostras": () => ({ status: 200, corpo: { amostras: [], tt: { coletados: [], faltando: [] } } }),
    "GET /navios/viagens/7/previsao-analise": () => ({ status: 200, corpo }),
  });
  render(
    <MemoryRouter initialEntries={["/navios/viagem/7"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("tab", { name: "Previsão de análise" }));
}

describe("Aba Previsão de análise", () => {
  it("mostra marcas, totais, blocos e tanques por análise; texto como texto, nunca HTML; BAT com volume", async () => {
    await abrir(PREVISAO);
    expect(within(await screen.findByLabelText("Marcas da previsão")).getByText("FCOJ")).toBeInTheDocument();
    expect(screen.getByText("TAB: não")).toBeInTheDocument();
    const total = screen.getByRole("region", { name: "Quantidade total" });
    expect(within(total).getByText("450")).toBeInTheDocument();
    expect(within(total).getByText("Caldo BAT (frascos)")).toBeInTheDocument();
    expect(within(total).getByText("450 ml")).toBeInTheDocument();
    expect(within(screen.getByRole("region", { name: "FCOJ" })).getByText("(450 ml)")).toBeInTheDocument();
    const tabela = screen.getByRole("table", { name: "Tanques por análise" });
    expect(within(tabela).getByText("4P / <b>4S</b>")).toBeInTheDocument();
    expect(tabela.querySelector("b")).toBeNull();
  });

  it("sem revisão: mensagem simples", async () => {
    await abrir({ tem_revisao: false });
    expect(await screen.findByText("Sem revisão ainda")).toBeInTheDocument();
  });
});
