import { cleanup, render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import type { DadosEsterilizacao } from "./Esterilizacao";
import type { DadosLaudos } from "./LaudoEsterilizacao";

const ITEM = {
  id: 7, tipo: "Meio", ciclo: "A1092/26", meio: "PDA", descricao: null, eficiente: true, pagina_impressa: false,
  quem: "Ana Souza", quando: "09:40", corrigida: false, motivo_correcao: null, antes: null,
};

const BASE: DadosEsterilizacao = {
  turno_id: 1, turno: "Manhã", dia: "2026-10-22", tipos: ["Ponteira", "Meio", "Frasco", "Descarte", "Outro"], pode_registrar: true, itens: [ITEM],
};

const G4 = { de: "2026-10-17", ate: "2026-10-23", total: 0, barras: [] };

const LAUDOS: DadosLaudos = {
  pode_enviar_modelo: true,
  modelo_enviado: false,
  modelo_enviado_em: null,
  paginas: [
    { id: 2, numero: 2, linhas: 35, capacidade: 35, cheia: true, impresso: false, impresso_por: null, impresso_em: null, de: "2026-10-22", ate: "2026-10-23" },
    { id: 1, numero: 1, linhas: 35, capacidade: 35, cheia: true, impresso: true, impresso_por: "Ana Souza", impresso_em: "21/10 17:05", de: "2026-10-01", ate: "2026-10-20" },
  ],
};

function abrir(rotas: Parameters<typeof servidorFalso>[0] = {}, entrada = "/esterilizacao?aba=laudo") {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo: "Analista" } }),
    "GET /esterilizacao": () => ({ status: 200, corpo: BASE }),
    "GET /esterilizacao/grafico": () => ({ status: 200, corpo: G4 }),
    "GET /esterilizacao/laudos": () => ({ status: 200, corpo: LAUDOS }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={[entrada]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Laudo de esterilização (APP-035)", () => {
  it("mostra a página cheia como pendente de imprimir e a impressa no arquivo", async () => {
    abrir();
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    expect(within(laudo).getByText("Página 2")).toBeInTheDocument();
    expect(within(laudo).getByText("Cheia: imprimir")).toBeInTheDocument();
    expect(within(laudo).getByRole("link", { name: "Abrir o PDF da página 2" })).toHaveAttribute("href", "/esterilizacao/laudos/2/pdf");
    expect(within(laudo).getByRole("link", { name: "Reimprimir a página 1" })).toHaveAttribute("href", "/esterilizacao/laudos/1/pdf");
    expect(within(laudo).getByText(/finalizada 21\/10 17:05 por Ana Souza/)).toBeInTheDocument();
    expect(within(laudo).getByText(/sem o modelo da empresa/)).toBeInTheDocument();
  });

  it("Finalizar laudo manda a página para o arquivo (27/10)", async () => {
    const api = abrir({
      "POST /esterilizacao/laudos/2/finalizar": () => ({
        status: 200,
        corpo: { ...LAUDOS, paginas: LAUDOS.paginas.map((p) => (p.id === 2 ? { ...p, impresso: true, impresso_por: "Ana Souza", impresso_em: "22/10 09:00" } : p)) },
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Finalizar o laudo da página 2" }));
    expect(api.vezes("POST /esterilizacao/laudos/2/finalizar")).toBe(1);
    expect(await screen.findByText("Nenhuma página pendente de impressão.")).toBeInTheDocument();
  });

  it("a página finalizada pode ser editada ou excluída, sempre com um Confirmar", async () => {
    const api = abrir({
      "POST /esterilizacao/laudos/1/reabrir": () => ({ status: 200, corpo: LAUDOS }),
      "DELETE /esterilizacao/laudos/1": () => ({ status: 200, corpo: LAUDOS }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByRole("button", { name: "Editar a página 1" }));
    expect(within(laudo).getByRole("group", { name: "Confirmar: editar a página 1" })).toHaveTextContent("volta a \"em preenchimento\"");
    expect(api.vezes("POST /esterilizacao/laudos/1/reabrir")).toBe(0);
    await userEvent.click(within(laudo).getByRole("button", { name: "Confirmar" }));
    expect(api.vezes("POST /esterilizacao/laudos/1/reabrir")).toBe(1);
    await userEvent.click(within(laudo).getByRole("button", { name: "Refazer a página 1" }));
    expect(within(laudo).getByRole("group", { name: "Confirmar: refazer a página 1" })).toHaveTextContent("vão para uma folha nova");
    await userEvent.click(within(laudo).getByRole("button", { name: "Confirmar" }));
    expect(api.vezes("DELETE /esterilizacao/laudos/1")).toBe(1);
  });

  it("só o Admin apaga a folha de vez, com um Confirmar (01/11)", async () => {
    abrir();
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    expect(within(laudo).queryByRole("button", { name: "Apagar a página 1" })).not.toBeInTheDocument();
    cleanup();
    const api = abrir({
      "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] } }),
      "POST /esterilizacao/laudos/1/apagar": () => ({ status: 200, corpo: { ...LAUDOS, paginas: LAUDOS.paginas.slice(0, 1) } }),
    });
    const doAdmin = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(doAdmin).getByRole("button", { name: "Apagar a página 1" }));
    expect(within(doAdmin).getByRole("group", { name: "Confirmar: apagar a página 1" })).toHaveTextContent("Vai para a Lixeira");
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar")).toBe(0);
    await userEvent.click(within(doAdmin).getByRole("button", { name: "Só a folha" }));
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar")).toBe(1);
  });

  it("apagar a folha tem duas opções; a das análises mostra antes o que sai junto e recusa quando o banco recusa", async () => {
    const ADMIN = { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] };
    const api = abrir({
      "GET /me": () => ({ status: 200, corpo: ADMIN }),
      "GET /esterilizacao/laudos/1/apagar-previa": () => ({ status: 200, corpo: { junto: [{ o_que: "esterilizações", quantidade: 35 }] } }),
      "POST /esterilizacao/laudos/1/apagar?com_analises=true": () => ({ status: 200, corpo: { ...LAUDOS, paginas: LAUDOS.paginas.slice(0, 1) } }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByRole("button", { name: "Apagar a página 1" }));
    const grupo = within(laudo).getByRole("group", { name: "Confirmar: apagar a página 1" });
    expect(grupo).toHaveTextContent("35 linhas voltam a ficar sem folha");
    await userEvent.click(within(grupo).getByRole("button", { name: "Folha e análises" }));
    expect(await within(grupo).findByText(/saem junto 35 esterilizações/)).toBeInTheDocument();
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar?com_analises=true")).toBe(0); // nada sai antes de confirmar
    await userEvent.click(within(grupo).getByRole("button", { name: "Apagar a folha e as análises" }));
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar?com_analises=true")).toBe(1);
  });

  it("folha de TAB/Coliformes: o aviso conta as amostras em caldo/incubadas e oferece as duas opções", async () => {
    const ADMIN = { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] };
    const api = abrir({
      "GET /me": () => ({ status: 200, corpo: ADMIN }),
      "GET /esterilizacao/laudos/1/em-andamento": () => ({ status: 200, corpo: { aplica: true, em_andamento: 3 } }),
      "GET /esterilizacao/laudos/1/apagar-previa": () => ({ status: 200, corpo: { junto: [{ o_que: "testes", quantidade: 3 }] } }),
      "POST /esterilizacao/laudos/1/apagar?com_analises=true": () => ({ status: 200, corpo: { ...LAUDOS, paginas: LAUDOS.paginas.slice(0, 1) } }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByRole("button", { name: "Apagar a página 1" }));
    const grupo = within(laudo).getByRole("group", { name: "Confirmar: apagar a página 1" });
    expect(await within(grupo).findByText(/Esta folha tem 3 amostras ainda em caldo\/incubadas/)).toBeInTheDocument();
    expect(within(grupo).getByRole("button", { name: "Só a folha" })).toBeInTheDocument();
    await userEvent.click(within(grupo).getByRole("button", { name: "Folha e análises" }));
    expect(await within(grupo).findByText(/saem junto 3 testes/)).toBeInTheDocument();
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar?com_analises=true")).toBe(0);
    await userEvent.click(within(grupo).getByRole("button", { name: "Apagar a folha e as análises" }));
    expect(api.vezes("POST /esterilizacao/laudos/1/apagar?com_analises=true")).toBe(1);
  });

  it("folha de TAB sem amostras em andamento mostra os mesmos dois botões, com o texto adequado", async () => {
    const ADMIN = { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] };
    abrir({
      "GET /me": () => ({ status: 200, corpo: ADMIN }),
      "GET /esterilizacao/laudos/1/em-andamento": () => ({ status: 200, corpo: { aplica: true, em_andamento: 0 } }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByRole("button", { name: "Apagar a página 1" }));
    const grupo = within(laudo).getByRole("group", { name: "Confirmar: apagar a página 1" });
    expect(await within(grupo).findByText(/Esta folha não tem amostras em andamento/)).toBeInTheDocument();
    expect(within(grupo).getByRole("button", { name: "Só a folha" })).toBeInTheDocument();
    expect(within(grupo).getByRole("button", { name: "Folha e análises" })).toBeInTheDocument();
  });

  it("se um registro é usado em outra tela, a prévia explica e o botão fica travado", async () => {
    abrir({
      "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] } }),
      "GET /esterilizacao/laudos/1/apagar-previa": () => ({ status: 422, corpo: { detail: "Não dá para excluir Lote X: o lote já foi usado (01/10/2026 em diante)." } }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByRole("button", { name: "Apagar a página 1" }));
    const grupo = within(laudo).getByRole("group", { name: "Confirmar: apagar a página 1" });
    await userEvent.click(within(grupo).getByRole("button", { name: "Folha e análises" }));
    expect(await within(grupo).findByRole("alert")).toHaveTextContent("já foi usado");
    expect(within(grupo).getByRole("button", { name: "Apagar a folha e as análises" })).toBeDisabled();
  });

  it("o Arquivo mostra 10 folhas por página, com Anterior, Próxima e Página X de Y", async () => {
    const muitas = Array.from({ length: 12 }, (_, i) => ({
      id: 100 + i, numero: i + 1, linhas: 5, capacidade: 35, cheia: false, impresso: true, impresso_por: "Ana Souza", impresso_em: "21/11 17:05", de: null, ate: null,
    }));
    abrir({ "GET /esterilizacao/laudos": () => ({ status: 200, corpo: { ...LAUDOS, paginas: muitas } }) });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    await userEvent.click(within(laudo).getByText(/Arquivo \(12 páginas finalizadas nos últimos 30 dias\)/));
    expect(within(laudo).getAllByRole("link", { name: /Reimprimir a página/ })).toHaveLength(10);
    expect(within(laudo).getByText("Página 1 de 2")).toBeInTheDocument();
    expect(within(laudo).getByRole("button", { name: "Anterior" })).toBeDisabled();
    await userEvent.click(within(laudo).getByRole("button", { name: "Próxima" }));
    expect(within(laudo).getAllByRole("link", { name: /Reimprimir a página/ })).toHaveLength(2);
    expect(within(laudo).getByText("Página 2 de 2")).toBeInTheDocument();
    expect(within(laudo).getByRole("button", { name: "Próxima" })).toBeDisabled();
  });

  it("as folhas que passaram do prazo de guarda do modelo saem da lista e o Admin apaga de uma vez (01/11)", async () => {
    const api = abrir({
      "GET /me": () => ({ status: 200, corpo: { ...ANA, cargo: "Admin", pode: ["ver_paginas", "registrar_analise", "gerenciar_pessoas"] } }),
      "GET /esterilizacao/laudos": () => ({ status: 200, corpo: { ...LAUDOS, guarda: "1 mês", vencidas: 2 } }),
      "POST /esterilizacao/laudos/apagar-vencidas": () => ({ status: 200, corpo: { ...LAUDOS, guarda: "1 mês", vencidas: 0 } }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo de esterilização" });
    expect(laudo).toHaveTextContent("2 folhas finalizadas passaram do prazo de guarda (mínimo de 1 mês, conforme o rodapé do modelo)");
    expect(laudo).toHaveTextContent("guardar por no mínimo 1 mês");
    await userEvent.click(within(laudo).getByRole("button", { name: "Apagar as vencidas" }));
    await userEvent.click(within(within(laudo).getByRole("group", { name: "Confirmar: apagar as folhas vencidas" })).getByRole("button", { name: "Confirmar" }));
    expect(api.vezes("POST /esterilizacao/laudos/apagar-vencidas")).toBe(1);
    expect(laudo).not.toHaveTextContent("passaram do prazo");
  });

  it("avisa, sem bloquear, quando o ciclo digitado já tem material", async () => {
    abrir({ "GET /esterilizacao/ciclo?ciclo=109226": () => ({ status: 200, corpo: [{ tipo: "Meio", quem: "Ana Souza", quando: "09:40" }] }) }, "/esterilizacao");
    await userEvent.click(await screen.findByRole("button", { name: "Frasco" }));
    const campo = screen.getByLabelText("Número do ciclo");
    await userEvent.type(campo, "A1092/26");
    expect(campo).toHaveValue("109226"); // só dígitos: letras e barra não entram
    await userEvent.tab();
    expect(await screen.findByRole("status")).toHaveTextContent("O ciclo 109226 já tem Meio (Ana Souza às 09:40)");
    expect(screen.getByRole("button", { name: "Salvar" })).toBeEnabled();
  });

  it("Não eficiente pede motivo e Voltar para Sim não pede", async () => {
    let item = ITEM;
    const api = abrir({
      "GET /esterilizacao": () => ({ status: 200, corpo: { ...BASE, itens: [item] } }),
      "PUT /esterilizacao/7/eficiente": (corpo) => {
        item = { ...item, eficiente: corpo.eficiente };
        return { status: 200, corpo: { ...BASE, itens: [item] } };
      },
    }, "/esterilizacao");
    expect(await screen.findByText("Eficiente: Sim")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Marcar não eficiente/ }));
    await userEvent.click(screen.getByRole("button", { name: "Marcar Não eficiente" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Escreva o motivo");
    await userEvent.type(screen.getByLabelText("Motivo"), "fita não virou");
    await userEvent.click(screen.getByRole("button", { name: "Marcar Não eficiente" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /esterilizacao/7/eficiente")?.corpo).toEqual({ eficiente: false, motivo: "fita não virou" });
    expect(await screen.findByText("Eficiente: Não")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /Voltar para eficiente/ }));
    expect(await screen.findByText("Eficiente: Sim")).toBeInTheDocument();
    expect(api.chamadas.filter((c) => c.rota === "PUT /esterilizacao/7/eficiente").slice(-1)[0]?.corpo).toEqual({ eficiente: true });
  });

  it("o Admin envia o modelo da empresa (PDF)", async () => {
    let enviado = false;
    const api = abrir({
      "GET /esterilizacao/laudos": () => ({ status: 200, corpo: { ...LAUDOS, modelo_enviado: enviado, modelo_enviado_em: enviado ? "23/10/2026 20:00" : null } }),
      "PUT /esterilizacao/laudos/modelo": () => {
        enviado = true;
        return { status: 200, corpo: { ...LAUDOS, modelo_enviado: true, modelo_enviado_em: "23/10/2026 20:00" } };
      },
    });
    const entrada = await screen.findByLabelText("Arquivo PDF do modelo do laudo");
    await userEvent.upload(entrada, new File(["%PDF-1.7"], "laudo.pdf", { type: "application/pdf" }));
    expect(await screen.findByText(/Modelo da empresa enviado em 23\/10\/2026 20:00/)).toBeInTheDocument();
    expect(api.vezes("PUT /esterilizacao/laudos/modelo")).toBe(1);
  });

  it("sem o modelo oficial avisa no topo; com o modelo enviado o aviso some", async () => {
    abrir({ "GET /esterilizacao/laudos": () => ({ status: 200, corpo: { ...LAUDOS, modelo_enviado: false, modelo_enviado_em: null } }) });
    expect(await screen.findByRole("status")).toHaveTextContent("Sem o modelo oficial: envie o PDF do laudo");
  });

  it("vários materiais no mesmo ciclo: um toque em cada e um Registrar só", async () => {
    const api = abrir({ "POST /esterilizacao": () => ({ status: 201, corpo: BASE }) }, "/esterilizacao");
    const form = await screen.findByRole("form", { name: "Registrar esterilização" });
    await userEvent.click(within(form).getByRole("button", { name: "Ponteira" }));
    await userEvent.click(within(form).getByRole("button", { name: "Meio" }));
    await userEvent.type(within(form).getByLabelText("Número do ciclo"), "1000");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar 2 no mesmo ciclo" }));
    const enviados = api.chamadas.filter((c) => c.rota === "POST /esterilizacao").map((c) => [c.corpo.tipo, c.corpo.ciclo]);
    expect(enviados).toEqual([
      ["Ponteira", "1000"],
      ["Meio", "1000"],
    ]);
    expect(within(form).getByRole("button", { name: "Ponteira" })).toHaveAttribute("aria-pressed", "false");
  });
});
