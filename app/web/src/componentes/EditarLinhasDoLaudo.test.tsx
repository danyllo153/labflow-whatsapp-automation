import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import LaudoEsterilizacao from "../paginas/LaudoEsterilizacao";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";

/** "Editar linhas" do laudo (11/12/2026): lista, mudar a data (PUT) e excluir (Lixeira). Dados fictícios. */
const CONFIG = { base: "/laudos/recebimento-nfc", titulo: "Laudo de Recebimento NFC", rotulo: "Laudo de Recebimento NFC", explicacao: "x", unidade: "linhas" };

const PAGINA = { id: 5, numero: 1, linhas: 2, capacidade: 15, cheia: false, impresso: false, impresso_por: null, impresso_em: null, de: "2026-11-26", ate: "2026-12-11" };
const COLUNAS = ["Load", "Fábrica", "Item", "Lote", "Data da análise", "C.T 48h", "B.L 72h", "B.L 120h", "Observação"];

function lista(linhas: { id: number; data: string; lote: string }[], editavel = true) {
  return {
    editavel, motivo: editavel ? null : 'A folha está finalizada. Use "Editar" para reabri-la.', tipo: "recebimento_nfc", colunas: COLUNAS,
    exclusao: "tira a linha do laudo e manda o lote NFC para a Lixeira",
    linhas: linhas.map((l) => ({
      id: l.id, data: l.data, rotulo: `o lote ${l.lote} do load 90001`,
      textos: ["90001", "ABC", "129", l.lote, l.data.split("-").reverse().join("/"), "12", "", "", "fresh 10^3"],
    })),
  };
}

function abrir(rotas: Parameters<typeof servidorFalso>[0], editar_linhas = true) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode: ["registrar_analise", "usar_lixeira"] } }),
    "GET /laudos/recebimento-nfc": () => ({
      status: 200, corpo: { pode_enviar_modelo: false, modelo_enviado: true, modelo_enviado_em: null, paginas: [PAGINA], editar_linhas },
    }),
    ...rotas,
  });
  render(
    <MemoryRouter future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <LaudoEsterilizacao versao={0} config={CONFIG} />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("Editar linhas do laudo", () => {
  it("o botão só aparece quando o laudo tem edição de linhas e abre a lista logo abaixo", async () => {
    abrir({ "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: lista([{ id: 1, data: "2026-11-26", lote: "1" }, { id: 2, data: "2026-12-07", lote: "2" }]) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    const regiao = await screen.findByRole("region", { name: "Linhas da folha" });
    expect(within(regiao).getByRole("columnheader", { name: "Data da análise" })).toBeInTheDocument();
    expect(within(regiao).getAllByRole("row")).toHaveLength(3); // cabeçalho + 2 linhas
    expect(regiao).toHaveTextContent("26/11/2026");
  });

  it("laudo sem edição de linhas não tem o botão", async () => {
    abrir({}, false);
    await screen.findByText("Página 1");
    expect(screen.queryByRole("button", { name: /Editar linhas/ })).not.toBeInTheDocument();
  });

  it("mudar a data manda o PUT com a data nova e mostra a ordem que o servidor devolveu", async () => {
    const api = abrir({
      "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: lista([{ id: 1, data: "2026-11-26", lote: "1" }, { id: 2, data: "2026-12-07", lote: "2" }]) }),
      "PUT /laudos/recebimento-nfc/5/linhas/1/data": () => ({ status: 200, corpo: lista([{ id: 2, data: "2026-12-07", lote: "2" }, { id: 1, data: "2026-12-11", lote: "1" }]) }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Mudar a data da análise de o lote 1 do load 90001" }));
    const campo = screen.getByRole("textbox", { name: /Nova data da análise/ });
    await userEvent.clear(campo);
    await userEvent.type(campo, "11122026");
    await userEvent.click(screen.getByRole("button", { name: "Salvar data" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /laudos/recebimento-nfc/5/linhas/1/data")?.corpo).toEqual({ data: "2026-12-11" });
    const linhas = within(await screen.findByRole("region", { name: "Linhas da folha" })).getAllByRole("row");
    expect(linhas[1]).toHaveTextContent("07/12/2026"); // a ordem nova: 07/12 antes de 11/12
    expect(linhas[2]).toHaveTextContent("11/12/2026");
  });

  it("excluir pergunta (com a frase da Lixeira) e só então manda o tipo e o id certos", async () => {
    const api = abrir({
      "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: lista([{ id: 3, data: "2026-11-26", lote: "4" }]) }),
      "GET /lixeira/previa?tipo=recebimento_nfc&id=3": () => ({ status: 200, corpo: { rotulo: "NFC", junto: [{ o_que: "leitura NFC", quantidade: 1 }] } }),
      "POST /lixeira/excluir": () => ({ status: 201, corpo: { lixeira_id: 9, rotulo: "NFC", itens: 3 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Excluir o lote 4 do load 90001" }));
    const aviso = await screen.findByRole("group", { name: /Confirmar exclusão/ });
    expect(aviso).toHaveTextContent("restaurar por 30 dias");
    expect(api.vezes("POST /lixeira/excluir")).toBe(0);
    await userEvent.click(within(aviso).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "recebimento_nfc", id: 3 });
  });

  it("texto vindo do servidor entra como texto, nunca como HTML", async () => {
    const l = lista([{ id: 1, data: "2026-11-26", lote: "1" }]);
    l.linhas[0].textos[8] = "<img src=x onerror=alert(1)>";
    abrir({ "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: l }) });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    const regiao = await screen.findByRole("region", { name: "Linhas da folha" });
    expect(regiao).toHaveTextContent("<img src=x onerror=alert(1)>");
    expect(regiao.querySelector("img")).toBeNull();
  });

  it("Editar abre os campos já preenchidos e manda só o que mudou (resultado vazio vai vazio)", async () => {
    const campos = [
      { chave: "numero", rotulo: "Load", coluna: 0, tipo: "texto" },
      { chave: "lote", rotulo: "Lote", coluna: 3, tipo: "texto" },
      { chave: "CT", rotulo: "C.T 48h", coluna: 5, tipo: "resultado" },
      { chave: "BL72", rotulo: "B.L 72h", coluna: 6, tipo: "resultado" },
    ];
    const base = lista([{ id: 1, data: "2026-11-26", lote: "1" }]);
    const depois = lista([{ id: 1, data: "2026-11-26", lote: "1" }]);
    depois.linhas[0].textos[5] = "<10";
    const api = abrir({
      "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: { ...base, campos } }),
      "PUT /laudos/recebimento-nfc/5/linhas/1": () => ({ status: 200, corpo: { ...depois, campos } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    await userEvent.click(await screen.findByRole("button", { name: "Editar os campos de o lote 1 do load 90001" }));
    const form = await screen.findByRole("form", { name: "Editar os campos de o lote 1 do load 90001" });
    expect(within(form).getByLabelText("Load")).toHaveValue("90001");
    expect(within(form).getByLabelText("C.T 48h")).toHaveValue("12");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar linha" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Nada mudou");
    expect(api.vezes("PUT /laudos/recebimento-nfc/5/linhas/1")).toBe(0);
    const ct = within(form).getByLabelText("C.T 48h");
    await userEvent.clear(ct);
    await userEvent.type(ct, "<10");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar linha" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /laudos/recebimento-nfc/5/linhas/1")?.corpo).toEqual({ campos: { CT: "<10" } });
    expect(within(await screen.findByRole("region", { name: "Linhas da folha" })).getAllByRole("row")[1]).toHaveTextContent("<10");
  });

  it("sem campos editáveis (outros laudos) o botão Editar não aparece", async () => {
    abrir({ "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: lista([{ id: 1, data: "2026-11-26", lote: "1" }]) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    await screen.findByRole("region", { name: "Linhas da folha" });
    expect(screen.queryByRole("button", { name: /Editar os campos/ })).not.toBeInTheDocument();
  });

  it("a Repetição FQ tem o mesmo número do lote: o tipo da linha vai na data, nos campos e no Excluir, e o Editar só abre os resultados", async () => {
    const campos = [
      { chave: "lote", rotulo: "Lote", coluna: 3, tipo: "texto" },
      { chave: "CT", rotulo: "C.T 48h", coluna: 5, tipo: "resultado" },
      { chave: "BL72", rotulo: "B.L 72h", coluna: 6, tipo: "resultado" },
    ];
    const l = lista([{ id: 1, data: "2026-11-26", lote: "2" }, { id: 1, data: "2026-11-26", lote: "2" }]);
    l.tipo = "recebimento_lotes";
    Object.assign(l.linhas[1], { tipo: "repeticoes_fcoj", campos: ["CT", "BL72"], rotulo: "a repetição FQ do lote 2 do load 90001" });
    l.linhas[1].textos[8] = "Repetição FQ";
    const depois = { ...l, linhas: [l.linhas[0], { ...l.linhas[1], data: "2026-12-01", textos: [...l.linhas[1].textos.slice(0, 4), "01/12/2026", ...l.linhas[1].textos.slice(5)] }] };
    const api = abrir({
      "GET /laudos/recebimento-nfc/5/linhas": () => ({ status: 200, corpo: { ...l, campos } }),
      "PUT /laudos/recebimento-nfc/5/linhas/1/data?tipo=repeticoes_fcoj": () => ({ status: 200, corpo: { ...depois, campos } }),
      "PUT /laudos/recebimento-nfc/5/linhas/1?tipo=repeticoes_fcoj": () => ({ status: 200, corpo: { ...depois, campos } }),
      "GET /lixeira/previa?tipo=repeticoes_fcoj&id=1": () => ({ status: 200, corpo: { rotulo: "Repetição FQ", junto: [] } }),
      "POST /lixeira/excluir": () => ({ status: 201, corpo: { lixeira_id: 9, rotulo: "Repetição FQ", itens: 1 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar linhas da página 1" }));
    const regiao = await screen.findByRole("region", { name: "Linhas da folha" });
    expect(within(regiao).getAllByRole("row")).toHaveLength(3); // as duas linhas têm o id 1 e aparecem as duas
    // Editar da repetição: só C.T e B.L 72h (o lote é do lote)
    await userEvent.click(screen.getByRole("button", { name: "Editar os campos de a repetição FQ do lote 2 do load 90001" }));
    const form = await screen.findByRole("form", { name: "Editar os campos de a repetição FQ do lote 2 do load 90001" });
    expect(within(form).queryByLabelText("Lote")).not.toBeInTheDocument();
    const ct = within(form).getByLabelText("C.T 48h");
    await userEvent.clear(ct);
    await userEvent.type(ct, "250");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar linha" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /laudos/recebimento-nfc/5/linhas/1?tipo=repeticoes_fcoj")?.corpo).toEqual({ campos: { CT: "250" } });
    // Mudar data da repetição
    await userEvent.click(await screen.findByRole("button", { name: "Mudar a data da análise de a repetição FQ do lote 2 do load 90001" }));
    await userEvent.click(screen.getByRole("button", { name: "Salvar data" }));
    expect(api.vezes("PUT /laudos/recebimento-nfc/5/linhas/1/data?tipo=repeticoes_fcoj")).toBe(1);
    // Excluir da repetição: manda o tipo dela, não o do lote
    await userEvent.click(await screen.findByRole("button", { name: "Excluir a repetição FQ do lote 2 do load 90001" }));
    const aviso = await screen.findByRole("group", { name: /Confirmar exclusão/ });
    await userEvent.click(within(aviso).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "repeticoes_fcoj", id: 1 });
  });
});
