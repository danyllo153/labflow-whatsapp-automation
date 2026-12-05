import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** Enter pula para o mesmo campo da linha de baixo (como planilha); Shift+Enter volta; na última linha, o Enter faz o de sempre. */

const PODE = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: PODE }), "GET /leituras/pendentes": () => ({ status: 200, corpo: [] }), ...rotas });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { api, posts: (rota: string) => api.chamadas.filter((c) => c.rota === rota) };
}

afterEach(() => vi.unstubAllGlobals());

describe("Enter vai para a linha de baixo", () => {
  it("Embarque: Enter desce, Shift+Enter sobe, na última linha não grava nada e <10 segue aceito", async () => {
    const am = (id: number, n: number) => ({ id, embarque: "NAVIO TESTE 1 L1 F1", amostra: `A${n}`, load: "22232", data: "2026-11-01", ct: null, bl72: null, bl120: null, composta: null });
    const { posts } = abrir("/leituras?aba=embarque", {
      "GET /analises/embarque/amostras?so_pendentes=true": () => ({ status: 200, corpo: [am(1, 1), am(2, 2), am(3, 3)] }),
    });
    const a1 = await screen.findByLabelText("C.T 48h de NAVIO TESTE 1 L1 F1 A1");
    const a2 = screen.getByLabelText("C.T 48h de NAVIO TESTE 1 L1 F1 A2");
    const a3 = screen.getByLabelText("C.T 48h de NAVIO TESTE 1 L1 F1 A3");
    await userEvent.type(a1, "<10{Enter}");
    expect(a2).toHaveFocus();
    await userEvent.type(a2, ">300{Enter}");
    expect(a3).toHaveFocus();
    await userEvent.keyboard("{Shift>}{Enter}{/Shift}");
    expect(a2).toHaveFocus();
    await userEvent.keyboard("{Enter}{Enter}");
    expect(a3).toHaveFocus(); // última linha: o Enter não sai dela nem grava
    expect(a1).toHaveValue("<10");
    expect(a2).toHaveValue(">300");
    expect(posts("POST /analises/embarque/lancar")).toHaveLength(0);
  });

  it("Tanquinhos: Enter na coluna C.T da bomba de cima vai para a mesma coluna da bomba de baixo", async () => {
    const bomba = (n: number) => ({
      id: 10 + n, bomba: n, nome: `Bomba ${n}`, lote: "B", swab: false, ct48: null, bl72: null, bl120: null,
      ct_situacao: "pendente", bl72_situacao: "pendente", bl120_situacao: "pendente", situacao: "pendente", texto: "", importada: false,
    });
    const { posts } = abrir("/analises/tanquinhos-fcoj?aba=resultados", {
      "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: { pode_lancar: true, tem_limites: true, coletas: [{ id: 1, coletado_em: "2026-12-01", registrado_por: "Ana Souza", bombas: [bomba(0), bomba(1), bomba(2)] }] } }),
    });
    const ct0 = await screen.findByLabelText("C.T 48h da Bomba 0");
    const ct1 = screen.getByLabelText("C.T 48h da Bomba 1");
    await userEvent.type(ct0, "12{Enter}");
    expect(ct1).toHaveFocus();
    expect(screen.getByLabelText("B.L 72h da Bomba 0")).not.toHaveFocus();
    expect(posts("PUT /fcoj-micro/tanquinhos/bombas/10")).toHaveLength(0);
  });

  it("NFC: Enter desce pelos pendentes e, na última linha, abre a prévia uma vez só", async () => {
    const p = (id: number, lote: number) => ({ id, load: "90001", fabrica: "Fábrica A", lote, amostra: "fresh", diluicao: 1, analise: "CT", prevista: "2026-10-20", situacao: "Atrasado" });
    const { posts } = abrir("/leituras?aba=recebimento-nfc", {
      "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [p(5, 1), p(6, 2)] }),
      "POST /analises/recebimento-nfc/lancar": () => ({ status: 200, corpo: { ok: true, previa: true, texto: "2 resultados", dados: {} } }),
    });
    const l1 = await screen.findByLabelText("C.T 48h do load 90001 lote 1 fresh");
    const l2 = screen.getByLabelText("C.T 48h do load 90001 lote 2 fresh");
    await userEvent.type(l1, "<1{Enter}");
    expect(l2).toHaveFocus();
    expect(posts("POST /analises/recebimento-nfc/lancar")).toHaveLength(0);
    await userEvent.type(l2, "3{Enter}");
    expect(await screen.findByText("2 resultados")).toBeInTheDocument();
    expect(posts("POST /analises/recebimento-nfc/lancar")).toHaveLength(1);
  });
});
