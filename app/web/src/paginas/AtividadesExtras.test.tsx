import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import { prazoPorExtenso, somarDias, type AtividadeExtra } from "./AtividadesExtras";

const ADMIN = { ...ANA, usuario: "admin.teste", nome: "Admin Teste", cargo: "Admin", pode: ["ver_paginas", "gerenciar_pessoas"] };
const HOJE = "2026-12-10";

const PESSOAS = [
  { id: 4, nome: "Admin Teste", cargo: "Admin", usuario: "admin.teste", situacao: "Ativo" },
  { id: 7, nome: "Pessoa Teste", cargo: "Analista", usuario: "pessoa.teste", situacao: "Ativo" },
];

function extra(sobre: Partial<AtividadeExtra> = {}): AtividadeExtra {
  return {
    id: 1, usuario_id: 7, nome: "Pessoa Teste", sou_eu: false, texto: "Organizar a câmara fria", inicio: "2026-12-10", prazo: "2027-01-10",
    dias_restantes: 31, vencida: false, estado: "aberta", sanada_em: null, feita_por: null, pode_concluir: true, ...sobre,
  };
}

function abrir(caminho: string, rotas: Record<string, (c: any) => any>, eu: any = ADMIN) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: eu }), ...rotas });
  render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("ajudas", () => {
  it("diz o prazo por extenso", () => {
    expect(prazoPorExtenso(30)).toBe("faltam 30 dias");
    expect(prazoPorExtenso(1)).toBe("falta 1 dia");
    expect(prazoPorExtenso(0)).toBe("vence hoje");
    expect(prazoPorExtenso(-3)).toBe("vencida há 3 dias");
  });
  it("soma dias atravessando o mês e o ano", () => {
    expect(somarDias("2026-12-10", 30)).toBe("2027-01-09");
    expect(somarDias("2026-12-10", 7)).toBe("2026-12-17");
    expect(somarDias("2028-02-28", 1)).toBe("2028-02-29");
  });
});

describe("Admin → Pessoas → Atividade extra", () => {
  it("tem o botão em cada pessoa, ao lado do Editar, com o contador das abertas", async () => {
    abrir("/admin/pessoas", {
      "GET /admin/pessoas": () => ({ status: 200, corpo: PESSOAS }),
      "GET /atividades-extras": () => ({ status: 200, corpo: { hoje: HOJE, itens: [extra(), extra({ id: 2, texto: "Outra" })] } }),
    });
    const botao = await screen.findByRole("button", { name: "Atividade extra de Pessoa Teste" });
    expect(screen.getByRole("button", { name: "Atividade extra de Admin Teste" })).toBeInTheDocument();
    expect(within(botao).getByLabelText("em aberto")).toHaveTextContent("2");
    expect(botao.nextElementSibling).toBe(screen.getByRole("button", { name: "Editar Pessoa Teste" }));
  });

  it("abre o formulário, usa o atalho +30 dias e grava com o início de hoje", async () => {
    const api = abrir("/admin/pessoas", {
      "GET /admin/pessoas": () => ({ status: 200, corpo: PESSOAS }),
      "GET /atividades-extras": () => ({ status: 200, corpo: { hoje: HOJE, itens: [] } }),
      "POST /atividades-extras": () => ({ status: 201, corpo: { ok: true, id: 9 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Atividade extra de Pessoa Teste" }));
    const form = screen.getByRole("form", { name: "Nova atividade extra" });
    expect(within(form).getByRole("textbox", { name: "Data de início" })).toHaveValue("10/12/2026"); // padrão: hoje
    await userEvent.click(within(form).getByRole("button", { name: "+30 dias" }));
    expect(within(form).getByRole("textbox", { name: "Data limite" })).toHaveValue("09/01/2027");
    await userEvent.type(within(form).getByLabelText("O que fazer"), "Organizar a câmara fria");
    expect(within(form).getByText("23/300 letras")).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Dar atividade extra" }));
    await waitFor(() => expect(api.vezes("POST /atividades-extras")).toBe(1));
    expect(api.chamadas.find((c) => c.rota === "POST /atividades-extras")!.corpo).toEqual({
      usuario_id: 7, texto: "Organizar a câmara fria", inicio: "2026-12-10", prazo: "2027-01-09",
    });
  });

  it("não deixa gravar sem texto nem data limite", async () => {
    const api = abrir("/admin/pessoas", {
      "GET /admin/pessoas": () => ({ status: 200, corpo: PESSOAS }),
      "GET /atividades-extras": () => ({ status: 200, corpo: { hoje: HOJE, itens: [] } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Atividade extra de Pessoa Teste" }));
    const form = screen.getByRole("form", { name: "Nova atividade extra" });
    await userEvent.type(within(form).getByLabelText("O que fazer"), "Algo");
    await userEvent.click(within(form).getByRole("button", { name: "Dar atividade extra" }));
    expect(await screen.findByText("Diga a data limite (DD/MM/AAAA).")).toBeInTheDocument();
    expect(api.vezes("POST /atividades-extras")).toBe(0);
  }, 20000);

  it("lista as abertas da pessoa e deixa editar, excluir (com confirmação) e reabrir uma feita", async () => {
    const api = abrir("/admin/pessoas", {
      "GET /admin/pessoas": () => ({ status: 200, corpo: PESSOAS }),
      "GET /atividades-extras": () => ({
        status: 200,
        corpo: {
          hoje: HOJE,
          itens: [
            extra({ texto: "Organizar a câmara fria" }),
            extra({ id: 3, texto: "Já resolvida", estado: "feita", sanada_em: "2026-12-09", feita_por: "Admin Teste" }),
            extra({ id: 4, usuario_id: 4, nome: "Admin Teste", texto: "De outra pessoa" }),
          ],
        },
      }),
      "PUT /atividades-extras/1": () => ({ status: 200, corpo: { ok: true } }),
      "DELETE /atividades-extras/1": () => ({ status: 200, corpo: { ok: true } }),
      "POST /atividades-extras/3/desfazer": () => ({ status: 200, corpo: { ok: true } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Atividade extra de Pessoa Teste" }));
    const painel = screen.getByLabelText("Atividade extra de Pessoa Teste", { selector: "div" });
    expect(within(painel).getByText(/Organizar a câmara fria/)).toBeInTheDocument();
    expect(within(painel).queryByText(/De outra pessoa/)).toBeNull();
    expect(within(painel).getByText(/Feita em 09\/12\/2026 por Admin Teste/)).toBeInTheDocument();

    await userEvent.click(within(painel).getByRole("button", { name: "Reabrir a atividade: Já resolvida" }));
    await waitFor(() => expect(api.vezes("POST /atividades-extras/3/desfazer")).toBe(1));

    await userEvent.click(within(painel).getByRole("button", { name: "Editar a atividade: Organizar a câmara fria" }));
    const form = within(painel).getByRole("form", { name: "Editar atividade extra" });
    const campo = within(form).getByLabelText("O que fazer");
    await userEvent.clear(campo);
    await userEvent.type(campo, "Limpar a estufa");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar alterações" }));
    await waitFor(() => expect(api.vezes("PUT /atividades-extras/1")).toBe(1));
    expect(api.chamadas.find((c) => c.rota === "PUT /atividades-extras/1")!.corpo).toEqual({
      texto: "Limpar a estufa", inicio: "2026-12-10", prazo: "2027-01-10",
    });

    await userEvent.click(within(painel).getByRole("button", { name: "Excluir a atividade: Organizar a câmara fria" }));
    expect(api.vezes("DELETE /atividades-extras/1")).toBe(0); // pede confirmação antes
    await userEvent.click(within(within(painel).getByRole("dialog", { name: "Confirmar exclusão" })).getByRole("button", { name: "Excluir" }));
    await waitFor(() => expect(api.vezes("DELETE /atividades-extras/1")).toBe(1));
  });

  it("sem a rota (servidor antigo), Pessoas continua e não mostra o botão", async () => {
    abrir("/admin/pessoas", { "GET /admin/pessoas": () => ({ status: 200, corpo: PESSOAS }) });
    expect(await screen.findByRole("button", { name: "Editar Pessoa Teste" })).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Atividade extra de/ })).toBeNull();
  });
});

describe("Aviso vermelho no Turno e no Início", () => {
  const turno = (itens: AtividadeExtra[]) => ({ "GET /atividades-extras/turno": () => ({ status: 200, corpo: { turno: "Tarde", hoje: HOJE, itens } }) });

  it("aparece no Turno com uma linha por atividade, prazo e dias; a vencida em destaque", async () => {
    abrir("/turno", turno([extra(), extra({ id: 2, nome: "Colega Teste", texto: "Conferir os lotes", prazo: "2026-12-07", dias_restantes: -3, vencida: true })]), ANA);
    const bloco = await screen.findByRole("region", { name: "Atividades extras" });
    expect(within(bloco).getByRole("heading", { name: /Atividades extras/ })).toBeInTheDocument();
    const linhas = within(bloco).getAllByRole("listitem");
    expect(linhas).toHaveLength(2);
    expect(linhas[0]).toHaveTextContent("Atividade extra · Pessoa Teste: Organizar a câmara fria");
    expect(linhas[0]).toHaveTextContent("prazo 10/01/2027 (faltam 31 dias)");
    expect(linhas[1]).toHaveTextContent("prazo 07/12/2026 (vencida há 3 dias)");
    expect(linhas[1]).toHaveClass("atividade-extra-vencida");
  });

  it("aparece também no Início e some quando não há atividade", async () => {
    abrir("/", turno([extra()]), ANA);
    expect(await screen.findByRole("region", { name: "Atividades extras" })).toBeInTheDocument();
  });

  it("não mostra nada sem atividades", async () => {
    abrir("/", turno([]), ANA);
    await screen.findByText("Início", { selector: "h1" });
    await waitFor(() => expect(screen.queryByRole("region", { name: "Atividades extras" })).toBeNull());
  });

  it("Feito pede a data (padrão hoje, editável), grava e vira 'Feita em' com Desfazer", async () => {
    let feita = false;
    const api = abrir(
      "/turno",
      {
        "GET /atividades-extras/turno": () => ({
          status: 200,
          corpo: { turno: "Tarde", hoje: HOJE, itens: [feita ? extra({ inicio: "2026-12-05", estado: "feita", sanada_em: "2026-12-09", feita_por: "Ana Souza" }) : extra({ inicio: "2026-12-05" })] },
        }),
        "POST /atividades-extras/1/concluir": () => {
          feita = true;
          return { status: 200, corpo: { ok: true } };
        },
        "POST /atividades-extras/1/desfazer": () => {
          feita = false;
          return { status: 200, corpo: { ok: true } };
        },
      },
      ANA,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Feito: Organizar a câmara fria" }));
    const form = screen.getByRole("form", { name: "Confirmar atividade extra feita" });
    const data = within(form).getByRole("textbox", { name: "Data em que foi feita" });
    expect(data).toHaveValue("10/12/2026");
    await userEvent.clear(data);
    await userEvent.type(data, "09/12/2026");
    expect(api.vezes("POST /atividades-extras/1/concluir")).toBe(0); // só grava no OK
    await userEvent.click(within(form).getByRole("button", { name: "OK" }));
    await waitFor(() => expect(api.vezes("POST /atividades-extras/1/concluir")).toBe(1));
    expect(api.chamadas.find((c) => c.rota === "POST /atividades-extras/1/concluir")!.corpo).toEqual({ sanada_em: "2026-12-09" });

    expect(await screen.findByText("Feita em 09/12")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Desfazer: Organizar a câmara fria" }));
    await waitFor(() => expect(api.vezes("POST /atividades-extras/1/desfazer")).toBe(1));
    expect(await screen.findByRole("button", { name: "Feito: Organizar a câmara fria" })).toBeInTheDocument();
  }, 20000);

  it("quem não pode concluir (Coletor na atividade de outro) não vê o botão Feito", async () => {
    abrir("/turno", turno([extra({ pode_concluir: false })]), ANA);
    await screen.findByRole("region", { name: "Atividades extras" });
    expect(screen.queryByRole("button", { name: /Feito:/ })).toBeNull();
  });

  it("mostra o erro do servidor se o Feito for recusado", async () => {
    abrir(
      "/turno",
      { ...turno([extra()]), "POST /atividades-extras/1/concluir": () => ({ status: 422, corpo: { detail: "A data em que foi feita não pode ser no futuro." } }) },
      ANA,
    );
    await userEvent.click(await screen.findByRole("button", { name: "Feito: Organizar a câmara fria" }));
    await userEvent.click(screen.getByRole("button", { name: "OK" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A data em que foi feita não pode ser no futuro.");
  });
});
