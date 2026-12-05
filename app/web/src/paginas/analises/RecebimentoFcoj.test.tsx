import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const PAINEL = {
  atrasados: 2,
  para_hoje: 1,
  nao_ok_semana: 1,
  hoje: [
    { analise: "C.T 48h", situacao: "Atrasado", n: 2, loads: "L 98704 (1-2)" },
    { analise: "B.L 72h", situacao: "Para hoje", n: 1, loads: "L 98705 (3)" },
  ],
  fabricas: [{ fabrica: "COL", nao_ok: 1, lidos: 12 }],
  pulados: [{ load: "98709", item: "99902", fabrica: "UCH", faltam: "33-34, 37-38" }],
  pode_registrar: true,
};

const leitura = (resultado: string | null, prevista = "2026-01-03", nao_ok = false, liberada = prevista) => ({ resultado, nao_ok, prevista, liberada });
const LOTES = [
  { id: 11, load: "98704", item: "99902", fabrica: "COL", lote: 1, recebido_em: "2026-01-01", ct: leitura(null), bl72: leitura(null, "2026-01-04"), bl120: leitura(null, "2026-01-06"), situacao: "Atrasado" },
  { id: 12, load: "98704", item: "99902", fabrica: "COL", lote: 2, recebido_em: "2026-01-01", ct: leitura(null), bl72: leitura(null, "2026-01-04"), bl120: leitura(null, "2026-01-06"), situacao: "Atrasado" },
];
const RESULTADOS = "GET /analises/recebimento-fcoj/resultados?busca=&fabrica=&dias=30";

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}, pessoa = ANA) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: pessoa }),
    "GET /analises/recebimento-fcoj/painel": () => ({ status: 200, corpo: PAINEL }),
    [RESULTADOS]: () => ({ status: 200, corpo: { lotes: LOTES, total: 2 } }),
    [`${RESULTADOS}&so_pendentes=true`]: () => ({ status: 200, corpo: { lotes: LOTES, total: 2 } }),
    ...rotas,
  });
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

const QUEM_LANCA = { ...ANA, pode: ["ver_paginas", "registrar_analise"] };

describe("Páginas como apps (Fase E, E1)", () => {
  it("cada análise é um app com o estado do dia, e a busca filtra pelo nome", async () => {
    abrir("/paginas", {
      "GET /pendencias-hoje": () => ({
        status: 200,
        corpo: {
          vence_hoje: 1, atrasados: 2, desvios_abertos: 0,
          itens: [
            { bloco: "FCOJ Recebimento", tipo: "C.T/B.L", situacao: "Atrasado" },
            { bloco: "FCOJ Recebimento", tipo: "C.T/B.L", situacao: "Atrasado" },
            { bloco: "Águas e superfícies", tipo: "Baia", situacao: "Vence hoje" },
          ],
        },
      }),
    });
    const recebimento = await screen.findByRole("link", { name: /^Recebimento FCOJ/ });
    expect(recebimento).toHaveAttribute("href", "/analises/recebimento-fcoj");
    expect(await within(recebimento).findByText("2 atrasados")).toBeInTheDocument();
    expect(within(screen.getByRole("link", { name: /^CIP baia/ })).getByText("1 para hoje")).toBeInTheDocument();
    expect(within(screen.getByRole("link", { name: /^CIP linha de embarque/ })).getByText("Em dia")).toBeInTheDocument();

    await userEvent.type(screen.getByRole("searchbox", { name: "Procurar análise" }), "água");
    expect(screen.getByRole("link", { name: /^Água do processo/ })).toBeInTheDocument();
    expect(screen.queryByRole("link", { name: /^Recebimento FCOJ/ })).toBeNull();
  });
});

describe("Recebimento FCOJ como app (Fase E, E2)", () => {
  it("o painel mostra atrasados, o que fazer agora e o não ok por fábrica", async () => {
    abrir("/analises/recebimento-fcoj");
    expect(await screen.findByRole("heading", { level: 1, name: "Recebimento FCOJ" })).toBeInTheDocument();
    expect(await screen.findByText("L 98704 (1-2)")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /2\s*Atrasados/ })).toBeInTheDocument();
    expect(screen.getByText("1 de 12")).toBeInTheDocument();
    expect(screen.queryByRole("status", { name: "Amostras puladas" })).toBeNull(); // sem o quadro grande (25/10)
    await userEvent.click(screen.getByRole("button", { name: "Em observação: 1 aviso" })); // o sininho ao lado do título
    const pulos = screen.getByRole("status", { name: "Amostras puladas" });
    expect(within(pulos).getByText("33-34, 37-38")).toBeInTheDocument();
    const abas = screen.getByRole("navigation", { name: "Partes do Recebimento FCOJ" });
    expect(within(abas).getAllByRole("button").map((b) => b.textContent?.replace(/\d+$/, ""))).toEqual([
      "Painel", "Lançar resultado", "Resultados", "Laudo", "IT", "Vídeo",
    ]);
  });

  it("registrar mostra a prévia do banco e só grava no Confirmar", async () => {
    const api = abrir("/analises/recebimento-fcoj?aba=registrar", {
      "POST /analises/recebimento-fcoj/registrar": (corpo) => ({
        status: 200,
        corpo: {
          ok: true, previa: corpo.previa, texto: "Load 98701 novo (item 99902, fábrica AQA): lotes 1-3 (3), recebidos em 24/10/2026.",
          gravados: corpo.previa ? 0 : 3, alarmes: 0, pulados: [4],
          compostas: corpo.compostas ?? "(1-3)", texto_compostas: `1 composta no load 98701: lotes ${(corpo.compostas ?? "(1-3)").replace(/[()]/g, "")}.`,
        },
      }),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98701");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "AQA");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1-3");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(await within(form).findByText(/Load 98701 novo/)).toBeInTheDocument();
    expect(within(form).getByText(/O lote 4 ainda não chegou e já vieram lotes depois/)).toBeInTheDocument();
    expect(api.chamadas.filter((c) => c.rota.startsWith("POST")).map((c) => c.corpo.previa)).toEqual([true]);
    // a composta recomendada já aparece ao lado, no campo, e na prévia (25/10: sem a aba Compostas)
    expect(within(form).getByLabelText("Compostas")).toHaveValue("(1-3)");
    expect(within(form).getByText("1 composta no load 98701: lotes 1-3.")).toBeInTheDocument();

    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(await within(form).findByText(/^Registrado\./)).toBeInTheDocument();
    const enviado = api.chamadas.filter((c) => c.rota.startsWith("POST")).slice(-1)[0]?.corpo;
    expect(enviado).toMatchObject({ load: "98701", item: "99902", fabrica: "AQA", lotes: "1-3", compostas: "(1-3)", previa: false });
  });

  it("S3: o lote registrado aparece em \"Recebido hoje\", embaixo do formulário, sem trocar de aba", async () => {
    const hoje = new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
    let gravou = false;
    abrir("/analises/recebimento-fcoj?aba=registrar", {
      "GET /analises/recebimento-fcoj/resultados?busca=&fabrica=&dias=1": () => ({
        status: 200,
        corpo: { total: gravou ? 1 : 0, lotes: gravou ? [{ id: 1, load: "98701", item: "99902", fabrica: "AQA", lote: 1, recebido_em: hoje, situacao: "No prazo" }] : [] },
      }),
      "POST /analises/recebimento-fcoj/registrar": (corpo) => {
        if (!corpo.previa) gravou = true;
        return { status: 200, corpo: { ok: true, previa: corpo.previa, texto: "Load 98701 novo.", gravados: corpo.previa ? 0 : 1, alarmes: 0, compostas: "(1)" } };
      },
    });
    const lista = await screen.findByRole("region", { name: "Recebido hoje" });
    expect(await within(lista).findByText("Nada registrado hoje ainda.")).toBeInTheDocument();
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98701");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "AQA");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Salvar" }));
    expect(await within(lista).findByText("98701")).toBeInTheDocument();
    expect(screen.getByRole("form", { name: "Registrar recebimento" })).toBeInTheDocument();
  });

  it("Caixa: campo ao lado de Compostas, vai no registro e a prévia mostra o arquivamento", async () => {
    const api = abrir("/analises/recebimento-fcoj?aba=registrar", {
      "POST /analises/recebimento-fcoj/registrar": (corpo) => ({
        status: 200,
        corpo: { ok: true, previa: corpo.previa, texto: "Load 98701 novo.", gravados: 0, alarmes: 0, texto_caixa: "Caixa 121 (recebimento): load 98701 lotes 1-3." },
      }),
    });
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Load"), "98701");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.selectOptions(within(form).getByLabelText("Fábrica"), "AQA");
    await userEvent.type(within(form).getByLabelText("Lotes"), "1-3");
    await userEvent.type(within(form).getByLabelText("Caixa"), "121");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(await within(form).findByText(/Caixa 121 \(recebimento\)/)).toBeInTheDocument();
    expect(api.chamadas.filter((c) => c.rota.startsWith("POST")).slice(-1)[0]?.corpo).toMatchObject({ caixa: 121, previa: true });
  });

  it("a leitura (aba Leituras): <10 em todos os vazios, prévia com o alarme e Confirmar", async () => {
    const api = abrir("/leituras?aba=recebimento&analise=CT", {
      "POST /analises/recebimento-fcoj/lancar": (corpo) => ({
        status: 200,
        corpo: { ok: true, previa: corpo.previa, texto: "C.T 48h:\nload 98704 lote 1 = <1\nload 98704 lote 2 = 210\n🚨 Acima do limite", gravados: corpo.previa ? 0 : 2, alarmes: 1 },
      }),
    }, QUEM_LANCA);
    expect(await screen.findByRole("textbox", { name: "C.T 48h do load 98704 lote 1" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "<10 em todos os vazios (2)" }));
    const lote2 = screen.getByRole("textbox", { name: "C.T 48h do load 98704 lote 2" });
    await userEvent.clear(lote2);
    await userEvent.type(lote2, "210");
    await userEvent.click(screen.getByRole("button", { name: "Revisar (2)" }));
    expect(await screen.findByText(/Acima do limite/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText("2 resultados de C.T 48h gravados.")).toBeInTheDocument();
    const lancados = api.chamadas.filter((c) => c.rota === "POST /analises/recebimento-fcoj/lancar").map((c) => c.corpo);
    expect(lancados).toEqual([
      { analise: "CT", previa: true, itens: [{ recebimento_lote_id: 11, resultado: "<10" }, { recebimento_lote_id: 12, resultado: "210" }] },
      { analise: "CT", previa: false, itens: [{ recebimento_lote_id: 11, resultado: "<10" }, { recebimento_lote_id: 12, resultado: "210" }] },
    ]);
  });

  it("P33: o B.L 72h aceita a digitação já nos 48h (liberada), com o nome B.L 72h, e ainda não está atrasado", async () => {
    const lote = {
      id: 21, load: "98710", item: "99902", fabrica: "COL", lote: 1, recebido_em: "2026-01-01",
      ct: leitura("<1"), bl72: leitura(null, "2999-01-04", false, "2026-01-03"), bl120: leitura(null, "2999-01-06"), situacao: "Para hoje",
    };
    abrir("/leituras?aba=recebimento&analise=BL72", {
      [RESULTADOS]: () => ({ status: 200, corpo: { lotes: [lote], total: 1 } }),
      [`${RESULTADOS}&so_pendentes=true`]: () => ({ status: 200, corpo: { lotes: [lote], total: 1 } }),
    }, QUEM_LANCA);
    const campo = await screen.findByRole("textbox", { name: "B.L 72h do load 98710 lote 1" });
    expect(campo).toHaveAttribute("placeholder", "hoje");
  });

  it("a aba Resultados é a tabela com os filtros completos, e o painel leva o que é para ler à aba Leituras", async () => {
    const api = abrir("/analises/recebimento-fcoj?aba=resultados", {
      "GET /paginas/recebimento?pagina=1&por_pagina=50": () => ({
        status: 200,
        corpo: { total: 1, pagina: 1, por_pagina: 50, linhas: [{ load: "98704", lote: 1, fabrica: "COL", analise: "C.T 48h", situacao: "Ok" }] },
      }),
    }, QUEM_LANCA);
    expect(await screen.findByText("98704")).toBeInTheDocument();
    expect(screen.getByRole("group", { name: "Fábrica" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: /C.T 48h do load/ })).toBeNull();
    await userEvent.click(screen.getByRole("button", { name: /^Painel/ }));
    await userEvent.click(await screen.findByRole("button", { name: /Atrasados/ }));
    expect(await screen.findByRole("textbox", { name: "C.T 48h do load 98704 lote 1" })).toBeInTheDocument();
    expect(api.chamadas.some((c) => c.rota.startsWith("GET /analises/recebimento-fcoj/resultados"))).toBe(true);
  });

  it("compostas de load antigo (dentro do Registrar): usa o recomendado, mostra a prévia e cria no Confirmar", async () => {
    let criadas = false;
    const api = abrir("/analises/recebimento-fcoj?aba=registrar&busca=98706", {
      "GET /analises/recebimento-fcoj/compostas?busca=98706": () => ({
        status: 200,
        corpo: criadas
          ? [{ load: "98706", item: "99902", fabrica: "UCH", recebido_em: "2026-10-24", livres: "", n_livres: 0, compostas: [{ id: 90, lotes: "1-5" }], recomendado: "" }]
          : [{ load: "98706", item: "99902", fabrica: "UCH", recebido_em: "2026-10-24", livres: "1-20", n_livres: 20, compostas: [], recomendado: "(1-5)(6-10)(11-15)(16-20)" }],
      }),
      "POST /analises/recebimento-fcoj/compostas": (corpo) => ((criadas = !corpo.previa), {
        status: 200,
        corpo: { ok: true, previa: corpo.previa, texto: corpo.previa ? "4 compostas no load 98706: lotes 1-5; lotes 6-10; lotes 11-15; lotes 16-20." : "4 compostas no load 98706: #90 lotes 1-5; #91 lotes 6-10; #92 lotes 11-15; #93 lotes 16-20.", criadas: corpo.previa ? 0 : 4 },
      }),
    });
    const load = await screen.findByRole("region", { name: "Load 98706" });
    expect(within(load).getByText("1-20")).toBeInTheDocument();
    await userEvent.click(within(load).getByRole("button", { name: "Usar o recomendado (1-5)(6-10)(11-15)(16-20)" }));
    expect(within(load).getByLabelText("Compostas")).toHaveValue("(1-5)(6-10)(11-15)(16-20)");
    await userEvent.click(within(load).getByRole("button", { name: "Revisar" }));
    expect(await within(load).findByText(/4 compostas no load 98706: lotes 1-5/)).toBeInTheDocument();
    await userEvent.click(within(load).getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText(/^Criado\. 4 compostas no load 98706: #90/)).toBeInTheDocument();
    expect(await screen.findByText(/já criadas: #90 \(1-5\)/)).toBeInTheDocument();
    expect(screen.getByText(/^Criado\. 4 compostas no load 98706: #90/)).toBeInTheDocument(); // a mensagem fica depois de recarregar
    const enviados = api.chamadas.filter((c) => c.rota === "POST /analises/recebimento-fcoj/compostas").map((c) => c.corpo);
    expect(enviados).toEqual([
      { load: "98706", item: "99902", grupos: "(1-5)(6-10)(11-15)(16-20)", previa: true },
      { load: "98706", item: "99902", grupos: "(1-5)(6-10)(11-15)(16-20)", previa: false },
    ]);
  });


  it("a aba Laudo traz as folhas e o envio do modelo, como os outros laudos", async () => {
    abrir("/analises/recebimento-fcoj?aba=laudo", {
      "GET /laudos/recebimento-fcoj": () => ({
        status: 200,
        corpo: {
          titulo: "Recebimento de FCOJ", pode_enviar_modelo: true, modelo_enviado: false, modelo_enviado_em: null,
          paginas: [{ id: 7, numero: 1, linhas: 3, capacidade: 15, cheia: false, impresso: false, impresso_por: null, impresso_em: null, de: "2026-10-20", ate: "2026-10-24" }],
        },
      }),
    });
    const laudo = await screen.findByRole("region", { name: "Laudo do recebimento de FCOJ" });
    expect(await within(laudo).findByText(/3 de 15 lotes/)).toBeInTheDocument();
    expect(within(laudo).getByRole("link", { name: "Abrir o PDF da página 1" })).toHaveAttribute("href", "/laudos/recebimento-fcoj/7/pdf");
    expect(within(laudo).getByText(/sem o modelo da empresa/)).toBeInTheDocument(); // o Admin envia o PDF da revisão em vigor
    expect(within(laudo).getByLabelText("Arquivo PDF do modelo: Laudo do recebimento de FCOJ")).toBeInTheDocument();
  });


  it("o Analista dispensa o aviso de amostra pulada, com o motivo", async () => {
    const api = abrir("/analises/recebimento-fcoj", {
      "POST /analises/recebimento-fcoj/pulados/dispensar": () => ({ status: 200, corpo: { ...PAINEL, pulados: [] } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: /Em observação/ }));
    const pulos = screen.getByRole("status", { name: "Amostras puladas" });
    await userEvent.click(within(pulos).getByRole("button", { name: "Dispensar aviso" }));
    await userEvent.type(within(pulos).getByLabelText("Motivo (opcional)"), "amostra perdida");
    await userEvent.click(within(pulos).getByRole("button", { name: "Dispensar aviso do load 98709" }));
    expect(api.chamadas.find((c) => c.rota === "POST /analises/recebimento-fcoj/pulados/dispensar")?.corpo).toEqual({
      load: "98709", item: "99902", lotes: "33-34, 37-38", motivo: "amostra perdida",
    });
    await screen.findByText("Para fazer agora");
    expect(screen.queryByRole("status", { name: "Amostras puladas" })).toBeNull();
  });

});

describe("compostas recomendadas ao digitar os lotes (25/10)", () => {
  it("segue a regra da API: ~5 por composta, até 6 vale", async () => {
    const { compostasRecomendadas, lotesDoTexto } = await import("./RecebimentoFcoj");
    const r = (t: string) => compostasRecomendadas(lotesDoTexto(t));
    expect(r("1-20")).toBe("(1-5)(6-10)(11-15)(16-20)");
    expect(r("1-6")).toBe("(1-6)");
    expect(r("1-7")).toBe("(1-3)(4-7)");
    expect(r("1-8")).toBe("(1-4)(5-8)");
    expect(r("1-12")).toBe("(1-6)(7-12)");
    expect(r("1-18")).toBe("(1-4)(5-8)(9-13)(14-18)");
    expect(r("1-3, 5")).toBe("(1-3, 5)");
    expect(r("")).toBe("");
  });

  it("o campo Compostas já mostra a sugestão enquanto digita", async () => {
    abrir("/analises/recebimento-fcoj?aba=registrar");
    const form = await screen.findByRole("form", { name: "Registrar recebimento" });
    await userEvent.type(within(form).getByLabelText("Lotes"), "1-10");
    expect(within(form).getByLabelText("Compostas")).toHaveValue("(1-5)(6-10)");
  });
});
