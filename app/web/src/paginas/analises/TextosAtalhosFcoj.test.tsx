import { render, screen, within, fireEvent, waitFor } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** CT-B2b: textos simples (S7), aviso da Lixeira (S6) e atalhos (S12) nas telas FCOJ, Embarque, Tanquinhos, TAB e Coliformes. */

const PODE = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const PAINEL = { atrasados: 0, para_hoje: 0, nao_ok_semana: 0, hoje: [], fabricas: [], pulados: [], pode_registrar: true };
const gravacao = (texto: string, previa: boolean) => ({ status: 200, corpo: { ok: true, previa, texto, dados: {} } });

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: PODE }),
    "GET /analises/recebimento-fcoj/painel": () => ({ status: 200, corpo: PAINEL }),
    "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [] }),
    "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo: { pode_lancar: true, tem_limites: true, coletas: [] } }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return { api, posts: (rota: string) => api.chamadas.filter((c) => c.rota === rota).map((c) => c.corpo) };
}

afterEach(() => vi.unstubAllGlobals());

describe("S7: nomes em português simples", () => {
  it("a aba que lança vira 'Lançar resultado' no Recebimento FCOJ e nos Tanquinhos (Coletas fica 'Registrar coleta')", async () => {
    abrir("/analises/recebimento-fcoj");
    const nav = await screen.findByRole("navigation", { name: "Partes do Recebimento FCOJ" });
    expect(within(nav).getByRole("button", { name: "Lançar resultado" })).toBeInTheDocument();
    expect(within(nav).queryByRole("button", { name: "Registrar" })).toBeNull();
  });

  it("Embarque: a aba também vira 'Lançar resultado'", async () => {
    abrir("/analises/embarque-fcoj");
    expect(await screen.findByRole("button", { name: "Lançar resultado" })).toBeInTheDocument();
  });

  it("Tanquinhos: a aba é 'Lançar resultado' e o cartão continua 'Registrar coleta'", async () => {
    abrir("/analises/tanquinhos-fcoj?aba=registrar");
    expect(await screen.findByRole("heading", { name: "Registrar coleta" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Registrar" })).toBeNull();
  });
});

describe("S12: Enter confere, Esc não apaga e ?load= só preenche", () => {
  it("Recebimento FCOJ: ?load= preenche o campo e não grava sozinho; Enter confere uma vez só", async () => {
    const { posts } = abrir("/analises/recebimento-fcoj?aba=registrar&load=98704", {
      "POST /analises/recebimento-fcoj/registrar": (c: { previa: boolean }) => gravacao("2 lotes.", c.previa),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    expect(within(form).getByLabelText("Load")).toHaveValue("98704");
    expect(posts("POST /analises/recebimento-fcoj/registrar")).toHaveLength(0);
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "COL");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1-2{Enter}");
    const enviados = posts("POST /analises/recebimento-fcoj/registrar");
    expect(enviados).toHaveLength(1);
    expect(enviados[0]).toMatchObject({ load: "98704", item: "99902", previa: true });
  });

  it("Recebimento FCOJ: Esc nos campos não apaga o que foi digitado (nem na busca)", async () => {
    abrir("/analises/recebimento-fcoj?aba=registrar");
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    const item = within(form).getByLabelText("Item");
    await userEvent.type(item, "99902{Escape}");
    expect(item).toHaveValue("99902");
    const solto = fireEvent.keyDown(item, { key: "Escape" });
    expect(solto).toBe(false); // o navegador não faz a ação dele (limpar)
  });

  it("?load= com caracteres estranhos é limpo (só letras, números e barra)", async () => {
    abrir("/analises/recebimento-fcoj?aba=registrar&load=98<b>7");
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    expect(within(form).getByLabelText("Load")).toHaveValue("98b7");
  });

  it("TAB: ?load= preenche a busca da aba Para fazer", async () => {
    abrir("/analises/tab?aba=para-fazer&load=43865", {
      "GET /analises/testes/pendentes?busca=43865": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=TAB": () => ({ status: 200, corpo: [] }),
    });
    expect(await screen.findByPlaceholderText("Load, tanque ou nº da composta")).toHaveValue("43865");
  });

  it("Coliformes: Esc na busca não limpa", async () => {
    abrir("/analises/coliformes?aba=para-fazer", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=COLIFORMES": () => ({ status: 200, corpo: [] }),
    });
    const busca = await screen.findByPlaceholderText("Load, tanque ou nº da composta");
    await userEvent.type(busca, "123{Escape}");
    expect(busca).toHaveValue("123");
    expect(fireEvent.keyDown(busca, { key: "Escape" })).toBe(false);
  });

  it("Tanquinhos: completar a leitura: Enter salva uma vez só e aceita '<10'", async () => {
    const corpo = {
      pode_lancar: true, tem_limites: true,
      coletas: [{ id: 1, coletado_em: "2026-12-01", registrado_por: "Ana Souza", bombas: [{
        id: 11, bomba: 1, nome: "Bomba 1", lote: "B", swab: false, ct48: null, bl72: 2, bl120: 1,
        ct_situacao: "pendente", bl72_situacao: "ok", bl120_situacao: "ok", situacao: "ok", texto: "" }] }],
    };
    const { posts } = abrir("/analises/tanquinhos-fcoj?aba=resultados", {
      "GET /fcoj-micro/tanquinhos": () => ({ status: 200, corpo }),
      "PUT /fcoj-micro/tanquinhos/bombas/11": () => ({ status: 200, corpo: {} }),
    });
    const campo = await screen.findByRole("textbox", { name: "C.T 48h da Bomba 1" });
    await userEvent.type(campo, "<10");
    await userEvent.keyboard("{Enter}");
    await waitFor(() => expect(posts("PUT /fcoj-micro/tanquinhos/bombas/11")).toHaveLength(1));
    const envios = posts("PUT /fcoj-micro/tanquinhos/bombas/11");
    expect(envios[0]).toEqual({ ct48: "<10" }); // nunca vira 0
  });
});

describe("S6: o Excluir diz que vai para a Lixeira", () => {
  it("o botão tem a dica e a confirmação repete os 30 dias (TAB)", async () => {
    const testes = [{ teste_id: 5, teste: "Tab", alvo: "Load 98704", proxima: "espalhar", situacao: "Vence hoje", prevista: "2026-12-05", criada_em: "2026-12-01" }];
    abrir("/analises/tab?aba=para-fazer", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: testes }),
      "GET /analises/testes/compostas?tipo=TAB": () => ({ status: 200, corpo: [] }),
      "GET /lixeira/previa?tipo=testes&id=5": () => ({ status: 200, corpo: { junto: [] } }),
    });
    const excluir = await screen.findByRole("button", { name: /Excluir TAB Load 98704/ });
    expect(excluir).toHaveAccessibleDescription(/Vai para a Lixeira por 30 dias/);
    await userEvent.click(excluir);
    expect(await screen.findByText(/Vai para a Lixeira e dá para restaurar por 30 dias/)).toBeInTheDocument();
  });
});
