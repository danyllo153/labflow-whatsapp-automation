import { render, screen, within } from "@testing-library/react";
import { afterEach, describe, expect, it, vi } from "vitest";

import { classeDaSituacao as classeDaAgua } from "../aguas/comum";
import { ColetadoHoje } from "../aguas/AguaProcesso";
import { servidorFalso } from "../../testes-servidor";
import { EmbarcadosHoje, NfcRecebidosHoje } from "./ListasDeHoje";

// @ts-expect-error módulo do Node, sem tipos neste projeto
const { readFileSync } = (await import("node:fs")) as { readFileSync: (c: string, e: string) => string };

/** S14: as listas "hoje" do NFC, do Embarque e da Água do processo; e D4 (cores da Água de consumo). Só dados fictícios. */
const HOJE = "2026-10-22";

afterEach(() => vi.unstubAllGlobals());

describe("Recebimento NFC: Recebido hoje", () => {
  it("mostra só o recebido hoje, com a situação em palavra, e o texto não vira HTML", async () => {
    servidorFalso({
      "GET /analises/recebimento-nfc/hoje": () => ({
        status: 200,
        corpo: [
          { id: 1, load: "90001", fabrica: "UCH", lote: 5, amostra: "fresh", diluicao: 1, recebido_em: HOJE, situacao: "Em andamento" },
          { id: 2, load: "<b>90002</b>", fabrica: null, lote: 6, amostra: "past", diluicao: 0, recebido_em: "2026-10-21", situacao: "Concluído" },
          { id: 3, load: "90003", fabrica: "COL", lote: 7, amostra: "past", diluicao: 3, recebido_em: HOJE, situacao: "Concluído" },
        ],
      }),
    });
    render(<NfcRecebidosHoje versao={0} hoje={HOJE} />);
    const cartao = await screen.findByRole("region", { name: "Recebido hoje" });
    expect(await within(cartao).findByText("90001")).toBeInTheDocument();
    expect(within(cartao).getByText("5 fresh")).toBeInTheDocument();
    expect(within(cartao).getByText("Em andamento")).toHaveClass("etiqueta-pendente");
    expect(within(cartao).getByText("Concluído")).toHaveClass("etiqueta-ok");
    expect(within(cartao).queryByText(/90002/)).not.toBeInTheDocument(); // ontem fica de fora
  });

  it("sem nada hoje, avisa; com erro, mostra a mensagem", async () => {
    servidorFalso({ "GET /analises/recebimento-nfc/hoje": () => ({ status: 200, corpo: [] }) });
    const { unmount } = render(<NfcRecebidosHoje versao={0} hoje={HOJE} />);
    expect(await screen.findByText("Nada registrado hoje ainda.")).toBeInTheDocument();
    unmount();
    servidorFalso({ "GET /analises/recebimento-nfc/hoje": () => ({ status: 500, corpo: { detail: "x" } }) });
    render(<NfcRecebidosHoje versao={1} hoje={HOJE} />);
    expect(await screen.findByText("Não foi possível carregar a lista de hoje.")).toBeInTheDocument();
  });
});

describe("Embarque FCOJ: Registrado hoje", () => {
  it("lista as amostras de hoje (e usa a rota de leitura que já existia)", async () => {
    const api = servidorFalso({
      "GET /analises/embarque/amostras?dias=1": () => ({
        status: 200,
        corpo: [
          { id: 1, embarque: "NAVIO TESTE 1 L1 F2", amostra: "A1", load: "90010", data: HOJE, ct: null, bl72: null, bl120: null, composta: null, situacao: "No prazo" },
          { id: 2, embarque: "NAVIO TESTE 1 L1 F1", amostra: "A9", load: null, data: "2026-10-20", ct: null, bl72: null, bl120: null, composta: null, situacao: "Atrasado" },
        ],
      }),
    });
    render(<EmbarcadosHoje versao={0} hoje={HOJE} />);
    const cartao = await screen.findByRole("region", { name: "Registrado hoje" });
    expect(await within(cartao).findByText("NAVIO TESTE 1 L1 F2")).toBeInTheDocument();
    expect(within(cartao).getByText("No prazo")).toBeInTheDocument();
    expect(within(cartao).queryByText("A9")).not.toBeInTheDocument();
    expect(api.vezes("GET /analises/embarque/amostras?dias=1")).toBe(1);
  });
});

describe("Água do processo: Coletado hoje", () => {
  const ponto = (coletado: boolean) => ({ coletado, ct: null, bl: null });
  const coleta = (id: number, dia: string, quem: string, situacao: string) => ({
    id, dia, hora: "09:30", quem, resultado_por: null, observacao: null, situacao,
    pontos: { manifold: ponto(true), camara4: ponto(false), camara5: ponto(true), camara6: ponto(false) },
  });

  it("mostra só as coletas de hoje, com os nomes dos pontos coletados", () => {
    render(<ColetadoHoje hoje={HOJE} coletas={[coleta(1, HOJE, "Ana Souza", "Concluída"), coleta(2, "2026-10-21", "Bia Lima", "Concluída")]} />);
    const cartao = screen.getByRole("region", { name: "Coletado hoje" });
    expect(within(cartao).getByText("Manifold, Câmara 5")).toBeInTheDocument();
    expect(within(cartao).getByText("Ana Souza")).toBeInTheDocument();
    expect(within(cartao).getByText("Concluída")).toHaveClass("etiqueta-ok");
    expect(within(cartao).queryByText("Bia Lima")).not.toBeInTheDocument();
  });

  it("sem coleta hoje, avisa", () => {
    render(<ColetadoHoje hoje={HOJE} coletas={[coleta(2, "2026-10-21", "Bia Lima", "Concluída")]} />);
    expect(screen.getByText("Nada coletado hoje ainda.")).toBeInTheDocument();
  });
});

describe("Água de consumo (D4): grupos iguais e cor padrão do app", () => {
  const kit = readFileSync("src/kit-visual.css", "utf8");
  const bloco = (seletor: string) => kit.slice(kit.indexOf(seletor), kit.indexOf("}", kit.indexOf(seletor)));

  it("o grupo escolhido tem a mesma borda dos outros", () => {
    const b = bloco(":root .conteudo .cartoes-agua .cartao-agua,");
    expect(b).toContain(".cartao-agua.escolhido");
    expect(b).toContain("border: 1px solid var(--borda)");
    expect(b).toContain("outline: 0");
  });

  it("ponto coletado usa a cor do kit, não o verde", () => {
    const b = bloco(':root .coleta-agua-nova .botao-tipo[aria-pressed="true"] {');
    expect(b).toContain("var(--kit-acao)");
    expect(b).not.toContain("--ok");
    expect(bloco(':root .coleta-agua-nova .botao-tipo[aria-pressed="true"]::before')).toContain("var(--kit-acao)");
  });
});

describe("Acabamento das listas e pílulas (D25 a D29)", () => {
  const kit = readFileSync("src/kit-visual.css", "utf8");

  it("D28: Ok usa a cor de ok; Não ok continua de alerta", () => {
    expect(classeDaAgua("Ok")).toBe("etiqueta etiqueta-ok");
    expect(classeDaAgua("Concluída")).toBe("etiqueta etiqueta-ok");
    expect(classeDaAgua("Não ok")).toBe("etiqueta etiqueta-pendente");
    expect(classeDaAgua("Atrasado: C.T")).toBe("etiqueta etiqueta-nao-ok");
  });

  it("D25: link em forma de botão sem sublinhado", () => {
    expect(kit).toMatch(/:root a\.botao,[^}]*text-decoration: none/);
  });

  it("D26: a 1ª coluna fixa mantém a listra (zebra)", () => {
    expect(kit).toMatch(/tr:nth-child\(even\) td:first-child \{[^}]*--kit-zebra/);
  });

  it("D26: a 1ª célula do cabeçalho fixa leva o fundo do cabeçalho", () => {
    expect(kit).toMatch(/thead tr:first-child th:first-child \{[^}]*--cabecalho-tabela/);
  });

  it("D27: lista de hoje com a letra das tabelas maiores", () => {
    expect(kit).toMatch(/\.lista-de-hoje \.tabela-rolavel table\.tabela-dados td,[^}]*font-size: var\(--fs-corpo/);
  });

  it("D29: campo Completar com borda de campo", () => {
    expect(kit).toMatch(/:root \.campo-completar \{[^}]*var\(--campo-borda\)/);
  });
});
