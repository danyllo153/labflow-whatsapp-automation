import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** Excluir desvio (vai para a Lixeira, com confirmação): na tabela Resultados > Desvios e no Histórico do app Desvios. Dados fictícios. */
const PODE = ["ver_paginas", "registrar_analise", "usar_lixeira"];

function linhaDeDesvio(desvio_id: number, tipo: "Drop" | "Tanque", tanque: string) {
  return {
    desvio_id, tipo, origem: "Terra", tanque, navio: null, data_coleta: "2026-12-01", analise: tipo === "Drop" ? "D10" : "C.T 48h", frasco: null,
    data_abertura: "2026-12-02", prazo: "2026-12-07", status: "Concluído", resultado: "Confirmado", contagem: null, temperaturas: "13 °C",
    aberto_por: "Ana (demo)", resultado_por: "Ana (demo)", data_resultado: "2026-12-05", situacao: "Concluído",
  };
}

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0], pode = PODE) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: { ...ANA, pode } }), ...rotas });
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

describe("excluir desvio", () => {
  it("Resultados > Desvios: o Excluir de cada linha pergunta e manda o tipo e o id certos para a Lixeira", async () => {
    let excluido = false;
    const lista = () => ({
      status: 200,
      corpo: { total: excluido ? 1 : 2, pagina: 1, por_pagina: 50, linhas: excluido ? [linhaDeDesvio(1000009, "Tanque", "9962")] : [linhaDeDesvio(7, "Drop", "9961"), linhaDeDesvio(1000009, "Tanque", "9962")] },
    });
    const api = abrir("/paginas/desvios", {
      "GET /paginas/desvios?pagina=1&por_pagina=50": lista,
      "GET /paginas/desvios?pagina=1&por_pagina=50&resumo=false": lista, // a recarga depois de excluir reaproveita o resumo
      "GET /lixeira/previa?tipo=desvios_drop&id=7": () => ({ status: 200, corpo: { rotulo: "Desvio de drop #7", junto: [] } }),
      "POST /lixeira/excluir": () => {
        excluido = true;
        return { status: 201, corpo: { lixeira_id: 3, rotulo: "Desvio de drop #7 · 02/12/2026", itens: 1 } };
      },
    });
    const botao = await screen.findByRole("button", { name: "Excluir o desvio de drop 9961" });
    expect(screen.getByRole("button", { name: "Excluir o desvio de tanque 9962" })).toBeInTheDocument();
    await userEvent.click(botao);
    const aviso = screen.getByRole("group", { name: /Confirmar exclusão: o desvio de drop 9961/ });
    expect(aviso).toHaveTextContent("restaurar por 30 dias");
    expect(api.vezes("POST /lixeira/excluir")).toBe(0); // só pergunta
    await userEvent.click(within(aviso).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "desvios_drop", id: 7 });
    await screen.findByText(/^1 registro/); // a lista recarregou sem o desvio
    expect(screen.queryByRole("button", { name: "Excluir o desvio de drop 9961" })).not.toBeInTheDocument();
  });

  it("Resultados > Desvios: o desvio de tanque tira o 1.000.000 do id e Cancelar não exclui", async () => {
    const api = abrir("/paginas/desvios", {
      "GET /paginas/desvios?pagina=1&por_pagina=50": () => ({ status: 200, corpo: { total: 1, pagina: 1, por_pagina: 50, linhas: [linhaDeDesvio(1000009, "Tanque", "9962")] } }),
      "GET /lixeira/previa?tipo=desvios_tanque&id=9": () => ({ status: 200, corpo: { rotulo: "x", junto: [] } }),
      "POST /lixeira/excluir": () => ({ status: 201, corpo: { lixeira_id: 4, rotulo: "x", itens: 1 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Excluir o desvio de tanque 9962" }));
    const aviso = await screen.findByRole("group", { name: /Confirmar exclusão/ });
    await userEvent.click(within(aviso).getByRole("button", { name: "Cancelar" }));
    expect(api.vezes("POST /lixeira/excluir")).toBe(0);
    await userEvent.click(screen.getByRole("button", { name: "Excluir o desvio de tanque 9962" }));
    await userEvent.click(within(await screen.findByRole("group", { name: /Confirmar exclusão/ })).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "desvios_tanque", id: 9 });
  });

  it("quem não tem acesso à Lixeira não vê o Excluir na tabela", async () => {
    abrir(
      "/paginas/desvios",
      { "GET /paginas/desvios?pagina=1&por_pagina=50": () => ({ status: 200, corpo: { total: 1, pagina: 1, por_pagina: 50, linhas: [linhaDeDesvio(7, "Drop", "9961")] } }) },
      ["ver_paginas"],
    );
    expect(await screen.findByText("9961")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Excluir/ })).not.toBeInTheDocument();
  });

  it("Histórico do app Desvios: o desvio concluído no app tem Laudo e Excluir; o importado só tem Laudo", async () => {
    const base = { fonte: "Desvio concluído no app", viagem: null, load: null, tanque_terra: "9961", produto: null, fabrica: null, tanque_navio: null, tanque_armazenado: null, destino: null, item: null, informado: null, acao_corretiva: "x", situacao: "Concluído" };
    const itens = [
      { ...base, id: 31, data_ocorrencia: "2026-12-05", navio: "Tank farm (terra)", ocorrencia: "Crescimento em D10.", origem_tipo: "drop", origem_id: 7 },
      { ...base, id: 12, fonte: "Desvio geral", data_ocorrencia: "2026-11-02", navio: "NAVIO TESTE 1", ocorrencia: "Colônia fictícia.", origem_tipo: null, origem_id: null },
    ];
    const api = abrir("/analises/desvios?aba=historico", {
      "GET /analises/desvios": () => ({ status: 200, corpo: { para_abrir: [], abertos: [], abertos_drop: [], dia_finalizado: false } }),
      "GET /paginas/desvios-historico": () => ({ status: 200, corpo: { total: 2, mostrando: 2, itens } }),
      "GET /paginas/desvios-historico/laudo/modelo": () => ({ status: 200, corpo: { modelo_enviado: false, modelo_enviado_em: null, pode_enviar_modelo: false } }),
      "GET /lixeira/previa?tipo=desvios_drop&id=7": () => ({ status: 200, corpo: { rotulo: "x", junto: [] } }),
      "POST /lixeira/excluir": () => ({ status: 201, corpo: { lixeira_id: 5, rotulo: "x", itens: 1 } }),
    });
    const laudos = await screen.findAllByRole("link", { name: /Laudo do desvio/ });
    expect(laudos).toHaveLength(2);
    expect(screen.getAllByRole("button", { name: /^Excluir o desvio/ })).toHaveLength(1);
    await userEvent.click(screen.getByRole("button", { name: /^Excluir o desvio de/ }));
    await userEvent.click(within(await screen.findByRole("group", { name: /Confirmar exclusão/ })).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "desvios_drop", id: 7 });
  });
});
