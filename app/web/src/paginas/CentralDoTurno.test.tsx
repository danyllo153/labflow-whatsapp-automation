import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, ESTADO_TURNO, servidorFalso } from "../testes-servidor";

const NA_TARDE = {
  id: 41, turno_id: 2, turno: "Tarde", dia: "2026-10-22", entrada: "16:00", saida: null,
  entrada_registrada: "16:00", saida_registrada: null, motivo_correcao: null,
};

const EQUIPE = {
  turno: "Tarde",
  dia: "2026-10-22",
  no_turno: 2,
  pessoas: [
    { nome: "Ana Souza", entrada: "16:00", saida: null, sou_eu: true },
    { nome: "Bruno Lima", entrada: "16:10", saida: null, sou_eu: false },
    { nome: "Carla Dias", entrada: "16:00", saida: "18:00", sou_eu: false },
  ],
};

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }), ...rotas });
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

describe("Turno como central (APP-033)", () => {
  it("mostra a equipe do turno e o chip com quantas pessoas estão nele", async () => {
    abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, no_turno: NA_TARDE } }),
      "GET /turno/equipe": () => ({ status: 200, corpo: EQUIPE }),
    });
    const cartao = await screen.findByRole("region", { name: "Equipe do turno" });
    expect(await within(cartao).findByText("Bruno Lima")).toBeInTheDocument();
    expect(within(cartao).getByText("Você")).toBeInTheDocument();
    expect(within(cartao).getByText(/Já saíram: Carla Dias \(16:00–18:00\)/)).toBeInTheDocument();
    expect((await screen.findAllByRole("link", { name: "2 pessoas no turno, turno Tarde" })).length).toBeGreaterThan(0);
  });

  it("antes da entrada (check-in) mostra a equipe, mas não abre as atividades nem a linha do tempo", async () => {
    const api = abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, checkin_obrigatorio: true } }),
      "GET /turno/equipe": () => ({ status: 200, corpo: EQUIPE }),
    });
    expect(await screen.findByRole("region", { name: "Equipe do turno" })).toBeInTheDocument();
    expect(screen.queryByRole("region", { name: "Atividades realizadas" })).not.toBeInTheDocument();
    expect(api.vezes("GET /turno/registros")).toBe(0);
  });

  it("anota uma atividade realizada e mostra quem e a que horas; só quem escreveu exclui", async () => {
    let itens: any[] = [
      { tipo: "esterilizacao", texto: "Esterilização ponteira · ciclo 102", quem: "Bruno Lima", quando: "16:30", id: null, pode_excluir: false },
    ];
    const registros = () => ({ status: 200, corpo: { turno: "Tarde", dia: "2026-10-22", pode_escrever: true, itens } });
    const api = abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, no_turno: NA_TARDE } }),
      "GET /turno/registros": registros,
      "POST /turno/registros": (corpo) => {
        itens = [{ tipo: "livre", texto: corpo.texto, quem: "Ana Souza", quando: "17:05", id: 9, pode_excluir: true }, ...itens];
        return { ...registros(), status: 201 };
      },
      "GET /lixeira/previa?tipo=registros_turno&id=9": () => ({ status: 200, corpo: { rotulo: "x", junto: [] } }),
      "POST /lixeira/excluir": () => {
        itens = itens.filter((i) => i.id !== 9);
        return { status: 201, corpo: { lixeira_id: 2, rotulo: "Registro do turno", itens: 1 } };
      },
    });
    const cartao = await screen.findByRole("region", { name: "Atividades realizadas" });
    expect(await within(cartao).findByText("Bruno Lima")).toBeInTheDocument();
    expect(within(cartao).queryByRole("button", { name: /Excluir/ })).not.toBeInTheDocument();

    await userEvent.type(within(cartao).getByLabelText("O que foi feito"), "Limpeza da capela");
    await userEvent.click(within(cartao).getByRole("button", { name: "Anotar" }));
    expect(api.chamadas.find((c) => c.rota === "POST /turno/registros")?.corpo).toEqual({ texto: "Limpeza da capela" });
    expect(await within(cartao).findByText("Ana Souza")).toBeInTheDocument();
    expect(within(cartao).getByText("17:05")).toBeInTheDocument();

    // D5a: Corrigir e Excluir ficam no mesmo item, lado a lado (um só container), e Anotar usa o botão principal
    const corrigir = within(cartao).getByRole("button", { name: 'Corrigir a anotação "Limpeza da capela"' });
    const excluir = within(cartao).getByRole("button", { name: 'Excluir a anotação "Limpeza da capela"' });
    expect(corrigir.closest(".acoes-registro")).toBe(excluir.closest(".acoes-registro"));
    expect(corrigir.closest(".acoes-registro")).not.toBeNull();
    expect(within(cartao).getByRole("button", { name: "Anotar" })).toHaveClass("botao-principal");
    // CT-B2c (S6): o Excluir avisa da Lixeira já na dica, antes do clique
    expect(document.getElementById(excluir.getAttribute("aria-describedby") ?? "")).toHaveTextContent(/Lixeira por 30 dias/);
    await userEvent.click(excluir);
    await userEvent.click(within(within(cartao).getByRole("group", { name: /Confirmar exclusão/ })).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "registros_turno", id: 9 });
    expect(await within(cartao).findByText(/Nada registrado|Bruno Lima/)).toBeInTheDocument();
    expect(within(cartao).queryByText("Limpeza da capela")).not.toBeInTheDocument();
  });

  it("filtra quem fez o quê por pessoa", async () => {
    const itens = [
      { tipo: "livre", texto: "Limpeza da capela", quem: "Ana Souza", quando: "17:05", id: 9, pode_excluir: true },
      { tipo: "esterilizacao", texto: "Esterilização ponteira · ciclo 102", quem: "Bruno Lima", quando: "16:30", id: null, pode_excluir: false },
    ];
    abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, no_turno: NA_TARDE } }),
      "GET /turno/registros": () => ({ status: 200, corpo: { turno: "Tarde", dia: "2026-10-22", pode_escrever: true, itens } }),
    });
    const cartao = await screen.findByRole("region", { name: "Atividades realizadas" });
    await userEvent.click(within(cartao).getByRole("button", { name: "Bruno" }));
    expect(within(cartao).queryByText("Limpeza da capela")).not.toBeInTheDocument();
    expect(within(cartao).getByText("Esterilização ponteira · ciclo 102")).toBeInTheDocument();
    await userEvent.click(within(cartao).getByRole("button", { name: "Todos" }));
    expect(within(cartao).getByText("Limpeza da capela")).toBeInTheDocument();
  });

  it("mostra as leituras e as análises pendentes em dois blocos, com o atalho de cada número (27/10)", async () => {
    abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, no_turno: NA_TARDE } }),
      "GET /leituras/pendentes": () => ({
        status: 200,
        corpo: {
          leituras: [
            { grupo: "Recebimento concentrado", detalhe: "", itens: [{ rotulo: "C.T 48h", quantidade: 30, unidade: "placas", atrasadas: 0, caminho: "/leituras?aba=recebimento&analise=CT" }] },
            { grupo: "D.STAR 900", detalhe: "4 tanques", itens: [{ rotulo: "Wort 240h", quantidade: 12, unidade: "placas", atrasadas: 3, caminho: "/leituras?aba=tanques-navio&navio=D.STAR 900&leitura=Wort 240h" }] },
          ],
          analises: [{ grupo: "Drops", detalhe: "", itens: [{ rotulo: "Drop D5", quantidade: 2, unidade: "tanques", atrasadas: 0, caminho: "/analises/drops" }] }],
        },
      }),
    });
    const leituras = await screen.findByRole("region", { name: "Leituras pendentes" });
    expect(within(leituras).getByRole("link", { name: "Recebimento concentrado: 30 placas de C.T 48h" })).toHaveAttribute("href", "/leituras?aba=recebimento&analise=CT");
    expect(within(leituras).getByText("· 4 tanques")).toBeInTheDocument();
    expect(within(leituras).getByRole("link", { name: /D.STAR 900: 12 placas de Wort 240h, 3 atrasadas/ })).toBeInTheDocument();
    const analises = screen.getByRole("region", { name: "Análises pendentes" });
    expect(within(analises).getByRole("link", { name: "Drops: 2 tanques de Drop D5" })).toHaveAttribute("href", "/analises/drops");
    expect(screen.queryByText(/Análises a fazer hoje/)).not.toBeInTheDocument();
  });

  it("avisa a estufa que ficou Não ok no turno anterior, com o horário desde quando", async () => {
    abrir("/turno", {
      "GET /turno": () => ({ status: 200, corpo: { ...ESTADO_TURNO, no_turno: NA_TARDE } }),
      "GET /estufas": () => ({
        status: 200,
        corpo: {
          turno_id: 2, turno: "Tarde", dia: "2026-10-22", pode_registrar: true,
          resumo: { total: 11, conferidas: 0, nao_ok: 0, pendentes: 11 }, estufas: [],
          alertas: [{ estufa: 3, leitura: "Field chart", desde: "22/10 09:10", temperatura: "44.1", observacao: "porta aberta" }],
        },
      }),
    });
    const aviso = await screen.findByRole("alert", { name: "Estufas fora da faixa" });
    expect(aviso).toHaveClass("aviso-turno"); // V9: cartão de aviso do kit, não barra vermelha cheia
    expect(aviso).toHaveTextContent("Estufa 03 · field fora da faixa desde 22/10 09:10 (última: 44,1 °C) · porta aberta");
  });
});
