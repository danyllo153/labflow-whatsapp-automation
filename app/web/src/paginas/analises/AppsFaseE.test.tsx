import { render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

const ANALISTA = { ...ANA, pode: ["ver_paginas", "registrar_analise", "registrar_coleta"] };
const gravacao = (texto: string, previa: boolean, dados = {}) => ({ status: 200, corpo: { ok: true, previa, texto, dados } });

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0], pessoa: object = ANALISTA) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: pessoa }), ...rotas });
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

const LEITURA = {
  analise_id: 7, etapa: "final", origem: "terra", tanque: "44", navio: null, frasco: "Normal", analise: "C.T 48h",
  prevista: "2026-10-20", situacao: "Atrasado", pode_placas: true,
};

describe("apps de análise da Fase E (E3 a E8)", () => {
  it("Tanques: digita as 3 placas, vê a prévia do banco e confirma", async () => {
    const { posts } = abrir("/leituras?aba=tanques-terra", { // a leitura fica só na página Leituras (27/10)
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [LEITURA] }),
      "POST /analises/tanques/placas": (c) => gravacao(c.previa ? "Placas:\ntanque 44 normal CT = <1,<1,2" : "Placas:\ntanque 44 normal CT = <1,<1,2", c.previa),
    });
    await userEvent.type(await screen.findByRole("textbox", { name: "Placas de 44 Normal C.T 48h" }), "<1, <1, 2");
    await userEvent.click(screen.getByRole("button", { name: "Lançar resultado (1)" }));
    expect(await screen.findByRole("status", { name: "O que vai ser gravado" })).toHaveTextContent("tanque 44 normal CT = <1,<1,2");
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/tanques/placas")).toEqual([
      { itens: [{ analise_id: 7, etapa: "final", placas: "<1, <1, 2" }], previa: true },
      { itens: [{ analise_id: 7, etapa: "final", placas: "<1, <1, 2" }], previa: false },
    ]);
  });

  it("Tanques: o Wort (profundidade e superfície) é uma linha só por frasco e <1 em todas grava as duas", async () => {
    const wort = { ...LEITURA, analise: "Psicrotróficos 240h", tanque: "41", situacao: "Vence hoje", prevista: "2026-10-25" };
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [{ ...wort, analise_id: 7 }, { ...wort, analise_id: 8 }] }),
      "POST /analises/tanques/placas": (c) => gravacao("Placas:\ntanque 41 normal Wort = <1,<1,<1", c.previa),
    });
    expect(await screen.findByRole("checkbox", { name: /Marcar todas de Terra/ })).toBeChecked(); // o grupo acompanha os itens
    expect(screen.getAllByText(/Normal \(Wort 240h\) · leitura final/)).toHaveLength(1);
    expect(screen.getByText("De hoje")).toBeInTheDocument(); // etiqueta curta, para o rótulo caber (07/12)
    expect(screen.queryByText("Vence hoje")).not.toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Feitas sem placas/ })).not.toBeInTheDocument(); // saiu (25/10)
    await userEvent.click(screen.getByRole("button", { name: "<1 em todas as leituras (1)" }));
    expect(screen.getByRole("textbox", { name: "Placas de 41 Normal Wort 240h" })).toHaveValue("<1, <1, <1");
    await userEvent.click(await screen.findByRole("button", { name: "Salvar" }));
    const itens = [
      { analise_id: 7, etapa: "final", placas: "<1, <1, <1" },
      { analise_id: 8, etapa: "final", placas: "<1, <1, <1" },
    ];
    expect(posts("POST /analises/tanques/placas")).toEqual([{ itens, previa: true }, { itens, previa: false }]);
  });

  it("Tanques: a pré-leitura de B.L e de Psicrotróficos grava só com OK, sem digitar número (11/12)", async () => {
    const pre = { ...LEITURA, etapa: "pre", analise: "B.L 72h", analise_id: 21, tanque: "52" };
    let pendentes = [pre, { ...LEITURA, analise_id: 22, etapa: "final", analise: "B.L 120h", tanque: "52" }];
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: pendentes }),
      "POST /analises/tanques/leituras/concluir": () => {
        pendentes = pendentes.filter((l) => l.etapa !== "pre");
        return gravacao("1 leitura marcada como feita.", false, { concluidas: 1 });
      },
    });
    await userEvent.click(await screen.findByRole("button", { name: "OK da pré-leitura de 52 Normal B.L 72h" }));
    await waitFor(() => expect(posts("POST /analises/tanques/leituras/concluir")).toEqual([{ itens: [{ analise_id: 21, etapa: "pre" }] }]));
    await waitFor(() => expect(screen.queryByRole("button", { name: /OK da pré-leitura/ })).not.toBeInTheDocument());
    // a leitura final continua pedindo o resultado: não tem botão OK, só o campo das placas
    expect(screen.getByRole("textbox", { name: "Placas de 52 Normal B.L 120h" })).toBeInTheDocument();
    expect(posts("POST /analises/tanques/placas")).toEqual([]);
  });

  it("Tanques: o Wort da pré manda as duas análises juntas no OK e a recusa do servidor aparece na tela", async () => {
    const wortPre = { ...LEITURA, etapa: "pre", analise: "Psicrotróficos 120h", tanque: "53" };
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [{ ...wortPre, analise_id: 31 }, { ...wortPre, analise_id: 32 }, { ...LEITURA, analise: "B.L 120h", analise_id: 33 }] }),
      "POST /analises/tanques/leituras/concluir": () => ({ status: 422, corpo: { detail: "Leitura recusada pelo servidor." } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "OK da pré-leitura de 53 Normal Wort 120h" }));
    await waitFor(() => expect(posts("POST /analises/tanques/leituras/concluir")).toEqual([
      { itens: [{ analise_id: 31, etapa: "pre" }, { analise_id: 32, etapa: "pre" }] },
    ]));
    expect(await screen.findByRole("alert")).toHaveTextContent("recusada");
    expect(screen.getAllByRole("button", { name: /OK da pré-leitura/ })).toHaveLength(2); // só a pré tem OK; a final (B.L 120h) não
  });

  it("Tanques navio: a pré-leitura também grava só com OK, e a final continua com o campo das placas", async () => {
    const base = { ...LEITURA, origem: "navio", navio: "NAVIO TESTE 1", tanque: "3C" };
    const { posts } = abrir("/leituras?aba=tanques-navio", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [{ ...base, etapa: "pre", analise: "B.L 72h", analise_id: 41 }, { ...base, analise_id: 42, analise: "B.L 120h" }] }),
      "POST /analises/tanques/leituras/concluir": () => gravacao("1 leitura marcada como feita.", false, { concluidas: 1 }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "OK da pré-leitura de 3C Normal B.L 72h" }));
    await waitFor(() => expect(posts("POST /analises/tanques/leituras/concluir")).toEqual([{ itens: [{ analise_id: 41, etapa: "pre" }] }]));
    expect(screen.getByRole("textbox", { name: "Placas de 3C Normal B.L 120h" })).toBeInTheDocument();
    expect(screen.getAllByRole("button", { name: /OK da pré-leitura/ })).toHaveLength(2);
  });

  it("Tanques: Não OK na pré-leitura manda nao_ok junto, sem número, e a final não tem os botões", async () => {
    const pre = { ...LEITURA, etapa: "pre", analise: "B.L 72h", analise_id: 61, tanque: "54" };
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [pre, { ...LEITURA, analise_id: 62, analise: "B.L 120h", tanque: "54" }] }),
      "POST /analises/tanques/leituras/concluir": () => gravacao("1 leitura marcada como feita.", false, { concluidas: 1 }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Não OK da pré-leitura de 54 Normal B.L 72h" }));
    await waitFor(() => expect(posts("POST /analises/tanques/leituras/concluir")).toEqual([{ itens: [{ analise_id: 61, etapa: "pre", nao_ok: true }] }]));
    expect(screen.getAllByRole("button", { name: /OK da pré-leitura/ })).toHaveLength(2); // só a pré tem OK e Não OK; a final não
    expect(posts("POST /analises/tanques/placas")).toEqual([]);
  });

  it("Tanques: a pré-leitura não tem caixa de resultado e <1 em todas conta e preenche só as finais", async () => {
    const pre = { ...LEITURA, etapa: "pre", analise: "B.L 72h", analise_id: 71, tanque: "55" };
    const { posts } = abrir("/leituras?aba=tanques-terra", {
      "GET /analises/tanques/leituras": () => ({ status: 200, corpo: [pre, { ...LEITURA, analise_id: 72, analise: "B.L 120h", tanque: "55" }, { ...LEITURA, analise_id: 73, tanque: "55" }] }),
      "POST /analises/tanques/placas": (c) => gravacao("Placas", c.previa),
    });
    expect(await screen.findByRole("button", { name: "OK da pré-leitura de 55 Normal B.L 72h" })).toBeInTheDocument();
    expect(screen.queryByRole("textbox", { name: "Placas de 55 Normal B.L 72h" })).not.toBeInTheDocument(); // pré: só OK / Não OK
    expect(screen.getByRole("textbox", { name: "Placas de 55 Normal B.L 120h" })).toBeInTheDocument(); // final e C.T: com a caixa
    expect(screen.getByRole("textbox", { name: "Placas de 55 Normal C.T 48h" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "<1 em todas as leituras (2)" })); // 3 marcadas, 1 é pré: conta 2
    expect(await screen.findByRole("status", { name: "O que vai ser gravado" })).toBeInTheDocument();
    expect((posts("POST /analises/tanques/placas")[0] as { itens: { analise_id: number }[] }).itens.map((i) => i.analise_id).sort()).toEqual([72, 73]);
  });

  it("Embarque: as amostras sem composta aparecem e preenchem o formulário (01/11)", async () => {
    const am = (id: number, n: number, composta: number | null) => ({
      id, embarque: "NAVIO TESTE 1 L1 F1", amostra: `A${n}`, load: "22232", data: "2026-11-01", ct: null, bl72: null, bl120: null, composta,
    });
    abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [am(1, 1, null), am(2, 2, null), am(3, 3, null), am(4, 5, null), am(5, 6, 9)] }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=1&fase=1": () => ({ status: 200, corpo: { grupos: ["1-3, 5"], texto: "(1-3, 5)" } }),
    });
    const pendentes = await screen.findByRole("region", { name: "Amostras sem composta" });
    expect(await within(pendentes).findByText(/A1 a A3, A5/)).toBeInTheDocument();
    await userEvent.click(within(pendentes).getByRole("button", { name: "Fazer as compostas de NAVIO TESTE 1 L1 F1" }));
    const form = screen.getByRole("form", { name: "Compostas do embarque" });
    expect(within(form).getByText("NAVIO TESTE 1")).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Linha 1" })).toHaveAttribute("aria-pressed", "true");
    expect(within(form).getByRole("button", { name: "Fase 1" })).toHaveAttribute("aria-pressed", "true");
    expect(await within(form).findByDisplayValue("(1-3, 5)")).toBeInTheDocument();
  });

  const tq = (codigo: string, item: string, loads: string[], fase: number, linha: string | null, vazio = false) => ({ codigo, item, loads, fase, linha, vazio });
  const REVISAO = [
    { atual: true, tanques: [
      tq("7C", "2001", ["90001"], 1, "L07"), tq("7P", "2001", ["90002"], 1, "L07"), tq("8C", "2002", ["90003"], 1, "L08"),
      tq("1C", "129", ["90010"], 1, null), tq("2P", "129", ["90011"], 1, null), tq("3S", "129", ["90012"], 2, null),
    ] },
  ];
  async function abrirRegistrar(revisao: unknown, extras: Parameters<typeof servidorFalso>[0] = {}) {
    const r = abrir("/analises/embarque-fcoj?aba=registrar", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
        status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO TESTE", navio_ativo: true, viagem: "1", destino: null, situacao: "em andamento", revisao: 1,
          data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
      }),
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: revisao }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "POST /analises/embarque/registrar": (c) => gravacao("3 amostras.", c.previa),
      ...extras,
    });
    const form = await screen.findByRole("form", { name: "Registrar embarque" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    return { ...r, form };
  }

  it("Embarque: FCOJ casa linha e fase da revisão, Load e Item vêm dos tanques e as amostras são botões", async () => {
    const { posts, form } = await abrirRegistrar(REVISAO);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    expect(await within(form).findByRole("button", { name: "Tanque 7C" })).toHaveAttribute("aria-pressed", "true");
    expect(within(form).getByRole("button", { name: "Tanque 7P" })).toBeInTheDocument();
    expect(within(form).queryByRole("button", { name: "Tanque 8C" })).toBeNull();
    expect(within(form).queryByRole("button", { name: "Tanque 1C" })).toBeNull();
    expect(within(form).getByLabelText("Load")).toHaveValue("90001/90002");
    expect(within(form).getByLabelText("Load")).toHaveAttribute("readonly");
    expect(within(form).getByLabelText("Item")).toHaveValue("2001");
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    await userEvent.click(within(form).getByRole("button", { name: "Tanque 7P" }));
    for (const n of [1, 2, 3]) await userEvent.click(within(form).getByRole("button", { name: `Amostra A${n}` }));
    expect(within(form).getByLabelText("Load")).toHaveValue("90001");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(posts("POST /analises/embarque/registrar")[0]).toMatchObject({ navio: "NAVIO TESTE 1", linha: 7, fase: 1, load: "90001", item: "2001", amostras: "1-3", previa: true });
  });

  it("Embarque: load e item com ponto de milhar da revisão chegam sem o ponto (43.865/43.866 vira 43865/43866)", async () => {
    const { posts, form } = await abrirRegistrar([
      { atual: true, tanques: [tq("8C", "2.796", ["43.865", "43.866"], 1, "L08")] },
    ]);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 8" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    expect(await within(form).findByRole("button", { name: "Tanque 8C" })).toHaveAttribute("aria-pressed", "true");
    expect(within(form).getByLabelText("Load")).toHaveValue("43865/43866");
    expect(within(form).getByLabelText("Item")).toHaveValue("2796");
    for (const n of [1, 2]) await userEvent.click(within(form).getByRole("button", { name: `Amostra A${n}` }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(posts("POST /analises/embarque/registrar")[0]).toMatchObject({ load: "43865/43866", item: "2796", previa: true });
  });

  it("Embarque: depois de gravar volta limpo (navio, viagem, linha, fase e data ficam) e mostra o Registrado no topo", async () => {
    const { posts, form } = await abrirRegistrar([{ atual: true, tanques: [tq("8C", "2.796", ["43.865", "43.866"], 1, "L08")] }]);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 8" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    await within(form).findByRole("button", { name: "Tanque 8C" });
    for (const n of [1, 2]) await userEvent.click(within(form).getByRole("button", { name: `Amostra A${n}` }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Salvar" }));
    expect(await within(form).findByRole("status")).toHaveTextContent("3 amostras.");
    expect(posts("POST /analises/embarque/registrar").map((c) => c.previa)).toEqual([true, false]);
    // o que muda a cada registro saiu; o contexto ficou
    expect(within(form).getByLabelText("Load")).toHaveValue("");
    expect(within(form).getByLabelText("Item")).toHaveValue("");
    expect(within(form).getByRole("button", { name: "Tanque 8C" })).toHaveAttribute("aria-pressed", "false");
    for (const n of [1, 2]) expect(within(form).getByRole("button", { name: `Amostra A${n}` })).toHaveAttribute("aria-pressed", "false");
    expect(within(form).getByLabelText("Navio")).toHaveValue("1");
    expect(within(form).getByLabelText("Viagem")).toHaveValue("7");
    expect(within(form).getByRole("button", { name: "Linha 8" })).toHaveAttribute("aria-pressed", "true");
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    // o foco vai para o primeiro campo que muda: o primeiro tanque
    await vi.waitFor(() => expect(within(form).getByRole("button", { name: "Tanque 8C" })).toHaveFocus());
  });

  it("Embarque: NFC casa só pela fase e o conflito com FCOJ pede escolha", async () => {
    const { form } = await abrirRegistrar(REVISAO);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 5" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    expect(await within(form).findByRole("button", { name: "Tanque 1C" })).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Tanque 2P" })).toBeInTheDocument();
    expect(within(form).queryByRole("button", { name: "Tanque 3S" })).toBeNull();
    expect(within(form).getByLabelText("Item")).toHaveValue("129");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    expect(within(form).getByRole("button", { name: "Tanque 7C" })).toBeInTheDocument(); // FCOJ direto, sem perguntar
    await userEvent.click(within(form).getByRole("button", { name: "ver NFC da fase 1" }));
    expect(within(form).getByRole("button", { name: "Tanque 1C" })).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "voltar ao FCOJ" }));
    expect(within(form).getByRole("button", { name: "Tanque 7C" })).toBeInTheDocument();
    expect(within(form).queryByRole("button", { name: "Tanque 1C" })).toBeNull();
  });

  it("Embarque: load montado com mais de 60 caracteres avisa e trava o Revisar", async () => {
    const muitos = Array.from({ length: 8 }, (_, i) => tq(`7${i}`, "2001", [`9000${i}1`, `9000${i}2`], 1, "L07"));
    const { form } = await abrirRegistrar([{ atual: true, tanques: muitos }]);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Amostra A1" }));
    expect(await within(form).findByText(/Muitos loads: desmarque tanques ou use Digitar à mão/)).toBeInTheDocument();
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeDisabled();
    for (const n of [0, 1, 2, 3, 4]) await userEvent.click(within(form).getByRole("button", { name: `Tanque 7${n}` }));
    expect(within(form).queryByText(/Muitos loads/)).toBeNull();
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeEnabled();
  });

  it("Embarque: sem revisão fica o formulário de hoje com aviso curto", async () => {
    const { form } = await abrirRegistrar([]);
    expect(await within(form).findByText(/não tem revisão cadastrada/)).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Linha 3" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 9" }));
    expect(within(form).getByLabelText("Amostras")).not.toHaveAttribute("readonly");
    expect(within(form).queryByRole("button", { name: "Amostra A1" })).toBeNull();
  });

  it("Embarque: nada casou, e Digitar à mão volta ao formulário de hoje", async () => {
    const { form } = await abrirRegistrar(REVISAO);
    await userEvent.click(within(form).getByRole("button", { name: "Linha 9" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 5" }));
    expect(await within(form).findByText(/Nenhum tanque da revisão casou/)).toBeInTheDocument();
    expect(within(form).getByLabelText("Load")).not.toHaveAttribute("readonly");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    await userEvent.click(await within(form).findByRole("button", { name: "Digitar à mão" }));
    expect(within(form).getByLabelText("Load")).not.toHaveAttribute("readonly");
    expect(within(form).getByLabelText("Amostras")).toBeInTheDocument();
  });

  it("Embarque: navio e viagem pelo seletor, Linha e Fase de 1 a 9 por botões, e a API recebe o texto de sempre (N09)", async () => {
    const { posts } = abrir("/analises/embarque-fcoj?aba=registrar", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
        status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO TESTE", navio_ativo: true, viagem: "1", destino: null, situacao: "em andamento", revisao: 1,
          data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
      }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "POST /analises/embarque/registrar": (c) => gravacao("4 amostras.", c.previa),
    });
    const form = await screen.findByRole("form", { name: "Registrar embarque" });
    expect(within(form).queryByRole("button", { name: "Linha 10" })).toBeNull();
    expect(within(form).queryByRole("button", { name: "Fase 0" })).toBeNull();
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 3" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 9" }));
    expect(within(form).getByRole("button", { name: "Fase 9" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.type(within(form).getByLabelText("Load"), "43783");
    await userEvent.type(within(form).getByLabelText("Item"), "99902");
    await userEvent.type(within(form).getByLabelText("Amostras"), "1-4");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    const [primeiro] = posts("POST /analises/embarque/registrar");
    expect(primeiro).toMatchObject({ navio: "NAVIO TESTE 1", linha: 3, fase: 9, load: "43783", item: "99902", amostras: "1-4", previa: true });
    expect(primeiro).not.toHaveProperty("viagemId");
  });

  it("Embarque: sugerir grupos de 5 preenche as compostas e a pessoa ainda pode digitar o que quiser (N10)", async () => {
    const am = (id: number, n: number) => ({
      id, embarque: "NAVIO TESTE 1 L2 F4", amostra: `A${n}`, load: "22232", data: "2026-11-01", ct: null, bl72: null, bl120: null, composta: null,
    });
    abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: Array.from({ length: 12 }, (_, i) => am(i + 1, i + 1)) }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=2&fase=4": () => ({
        status: 200, corpo: { grupos: ["1-5", "6-10", "11-12"], texto: "(1-5)(6-10)(11-12)" },
      }),
    });
    const pendentes = await screen.findByRole("region", { name: "Amostras sem composta" });
    await userEvent.click(await within(pendentes).findByRole("button", { name: "Fazer as compostas de NAVIO TESTE 1 L2 F4" }));
    const form = screen.getByRole("form", { name: "Compostas do embarque" });
    const campo = within(form).getByLabelText("Compostas");
    await within(form).findByDisplayValue("(1-5)(6-10)(11-12)");
    expect(within(form).getByText(/Sugeridos 3 grupos de 5/)).toBeInTheDocument();
    await userEvent.clear(campo);
    await userEvent.type(campo, "(1-3)(4-12)");
    expect(campo).toHaveValue("(1-3)(4-12)");
  });

  const SUGESTAO = { encontrada: true, tab: true, howard: true, tab_destinos: ["DESTINO X"], howard_destinos: ["DESTINO EUA"], texto: "Sugerido pela revisão: TAB (DESTINO X), Howard (DESTINO EUA)." };
  const VIAGEM_7 = {
    status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO TESTE", navio_ativo: true, viagem: "1", destino: null, situacao: "em andamento", revisao: 1,
      data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
  };

  const SUGESTAO_COMUM = { encontrada: true, tab: false, howard: true, tab_destinos: [], howard_destinos: ["DESTINO EUA"], texto: "Sugerido pela revisão: Howard (DESTINO EUA)." };
  const SUGESTAO_1X1 = {
    ...SUGESTAO, esperadas: 12, registradas: 12,
    tab_1x1: Array.from({ length: 12 }, (_, i) => String(i + 1)), texto_tab_1x1: "(1)(2)(3)(4)(5)(6)(7)(8)(9)(10)(11)(12)",
    grupos_coliformes_howard: ["1-5", "6-10", "11-12"], texto_grupos: "(1-5)(6-10)(11-12)",
  };
  const rotasLinha2Fase2 = (sugestao: unknown, extras: Parameters<typeof servidorFalso>[0] = {}) => ({
    "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
    "GET /navios/viagens?navio_id=1&so_andamento=true": () => VIAGEM_7,
    "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
    "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
    "GET /analises/embarque/sugestao-analises?navio=NAVIO+TESTE+1&linha=2&fase=2": () => ({ status: 200, corpo: sugestao }),
    "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=2&fase=2": () => ({ status: 200, corpo: { grupos: ["1-5", "6-7"], texto: "(1-5)(6-7)" } }),
    "POST /analises/embarque/compostas": (c: { previa: boolean }) => gravacao("1 composta.", c.previa),
    ...extras,
  } as Parameters<typeof servidorFalso>[0]);
  async function escolherLinha2Fase2() {
    const form = await screen.findByRole("form", { name: "Compostas do embarque" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 2" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 2" }));
    return form;
  }

  it("Embarque › Compostas: destino comum é como antes (Howard já marcado, um campo de grupos, sem TAB 1x1)", async () => {
    const { posts } = abrir("/analises/embarque-fcoj?aba=compostas", rotasLinha2Fase2(SUGESTAO_COMUM));
    const form = await escolherLinha2Fase2();
    expect(await within(form).findByText(/Sugerido pela revisão: Howard \(DESTINO EUA\)\. Já vem marcado/)).toBeInTheDocument();
    const marcas = within(form).getByRole("group", { name: "Análises das compostas novas" });
    expect(within(marcas).getByRole("button", { name: "TAB" })).toHaveAttribute("aria-pressed", "false");
    expect(within(marcas).getByRole("button", { name: "Howard" })).toHaveAttribute("aria-pressed", "true");
    expect(within(marcas).getByRole("button", { name: "Coliformes" })).toHaveAttribute("aria-pressed", "true");
    expect(within(form).getByLabelText("Compostas")).toHaveValue(""); // nenhum grupo é preenchido sozinho
    expect(within(form).queryByText(/TAB: uma composta por amostra/)).toBeNull();
    await userEvent.click(within(marcas).getByRole("button", { name: "Howard" })); // a pessoa desmarca
    await userEvent.click(within(form).getByRole("button", { name: "Sugerir grupos de 5" }));
    expect(await within(form).findByDisplayValue("(1-5)(6-7)")).toBeInTheDocument();
    expect(within(form).getByText("Sugeridos 2 grupos de 5 (a última pode ter menos). Ajuste se precisar.")).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    const corpo = posts("POST /analises/embarque/compostas")[0] as Record<string, unknown>;
    expect(corpo).toMatchObject({ navio: "NAVIO TESTE 1", linha: 2, fase: 2, grupos: "(1-5)(6-7)", tab: false, coliformes: true, howard: false });
    expect(corpo).not.toHaveProperty("tab_1x1");
  });

  it("Embarque › Compostas: TAB individual mostra os dois blocos, sem o aviso antigo, e um só Revisar manda tab_1x1 e grupos", async () => {
    const { posts } = abrir("/analises/embarque-fcoj?aba=compostas", rotasLinha2Fase2(SUGESTAO_1X1));
    const form = await escolherLinha2Fase2();
    expect(await within(form).findByText(/Sugerido pela revisão: TAB \(DESTINO X\), Howard \(DESTINO EUA\)\./)).toBeInTheDocument();
    expect(within(form).queryByText(/O TAB deste destino é por amostra/)).toBeNull();
    expect(await within(form).findByLabelText(/TAB: uma composta por amostra \(amostras 1 a 12\)/)).toHaveValue("1-12");
    expect(within(form).getByLabelText(/Coliformes e Howard em grupos/)).toHaveValue("(1-5)(6-10)(11-12)");
    expect(within(form).getByText(/Coliformes e Howard: grupos de 5 \(1-5, 6-10, 11-12\)/)).toBeInTheDocument();
    const marcas = within(form).getByRole("group", { name: "Análises das compostas novas" });
    expect(within(marcas).queryByRole("button", { name: "TAB" })).toBeNull();
    expect(within(marcas).getByRole("button", { name: "Howard" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(posts("POST /analises/embarque/compostas")[0]).toMatchObject({
      navio: "NAVIO TESTE 1", linha: 2, fase: 2, tab_1x1: "1-12", grupos: "(1-5)(6-10)(11-12)", tab: false, coliformes: true, howard: true, previa: true,
    });
  });

  it("Embarque › Compostas: TAB individual com os dois campos vazios avisa e não manda nada", async () => {
    const { posts } = abrir("/analises/embarque-fcoj?aba=compostas", rotasLinha2Fase2({ ...SUGESTAO_1X1, esperadas: 12, registradas: 3 }));
    const form = await escolherLinha2Fase2();
    await within(form).findByLabelText(/TAB: uma composta por amostra/);
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(await within(form).findByText("Preencha as amostras do TAB ou os grupos de Coliformes e Howard.")).toBeInTheDocument();
    expect(posts("POST /analises/embarque/compostas")).toHaveLength(0);
    await userEvent.type(within(form).getByLabelText(/TAB: uma composta por amostra/), "1-3");
    expect(within(form).queryByText("Preencha as amostras do TAB ou os grupos de Coliformes e Howard.")).toBeNull();
  });

  it("Embarque › Compostas: erro 422 do servidor aparece na prévia (mesma análise repetida na amostra)", async () => {
    abrir("/analises/embarque-fcoj?aba=compostas", rotasLinha2Fase2(SUGESTAO_1X1, {
      "POST /analises/embarque/compostas": () => ({ status: 422, corpo: { detail: "A amostra A3 já está em outra composta de TAB." } }),
    }));
    const form = await escolherLinha2Fase2();
    await within(form).findByDisplayValue("1-12");
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    expect(await screen.findByText(/A amostra A3 já está em outra composta de TAB\./)).toBeInTheDocument();
  });

  it("Embarque › Compostas: 409 ao marcar análise que a amostra já tem em outra composta mostra a mensagem do servidor", async () => {
    abrir("/analises/embarque-fcoj?aba=compostas", rotasLinha2Fase2(SUGESTAO_COMUM, {
      "GET /analises/embarque/compostas-recentes": () => ({
        status: 200, corpo: [{ composta_id: 5, alvo: "NAVIO TESTE 1 L2 F2 · #5 (1)", criada_em: "2026-12-01", tab: false, coliformes: true, howard: false, feitos: [] }],
      }),
      "PUT /analises/compostas/5/testes": () => ({ status: 409, corpo: { detail: "A amostra A1 já está em outra composta com TAB." } }),
    }));
    const lista = await screen.findByLabelText("Análises da composta 5");
    await userEvent.click(within(lista).getByRole("button", { name: "TAB" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A amostra A1 já está em outra composta com TAB.");
  });

  it("Embarque › Resultados: amostra com duas compostas mostra as duas", async () => {
    abrir("/leituras?aba=embarque", {
      "GET /analises/embarque/amostras?so_pendentes=true": () => ({
        status: 200, corpo: [{ id: 1, embarque: "NAVIO TESTE 1 L1 F1", amostra: "A1", load: "22232", data: "2026-12-01", ct: null, bl72: null, bl120: null, composta: 11, compostas: [11, 12] }],
      }),
    });
    expect(await screen.findByText("#11, #12")).toBeInTheDocument();
  });

  const COM_PREVISAO = (registradas: number | null, esperadas: number | null = 7) => ({
    status: 200, corpo: { encontrada: true, tab: false, howard: false, tab_destinos: [], howard_destinos: [], esperadas, registradas: registradas ?? 0, texto: "" },
  });
  const rotasCompostas = (sugestao: () => unknown) => ({
    "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
    "GET /navios/viagens?navio_id=1&so_andamento=true": () => VIAGEM_7,
    "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
    "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
    "GET /analises/embarque/sugestao-analises?navio=NAVIO+TESTE+1&linha=3&fase=1": sugestao,
    "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=3&fase=1": () => ({ status: 200, corpo: { grupos: ["1-5", "6-7"], texto: "(1-5)(6-7)" } }),
  } as Parameters<typeof servidorFalso>[0]);
  async function escolherLinha3Fase1() {
    const form = await screen.findByRole("form", { name: "Compostas do embarque" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 3" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    return form;
  }

  it("Embarque › Compostas: faltando amostras da revisão, diz quantas faltam e não sugere grupos (mas não trava)", async () => {
    const { api } = abrir("/analises/embarque-fcoj?aba=compostas", rotasCompostas(() => COM_PREVISAO(4)));
    const form = await escolherLinha3Fase1();
    expect(await within(form).findByText("4 de 7 amostras registradas nesta linha e fase: faltam 3.")).toBeInTheDocument();
    expect(within(form).getByLabelText("Compostas")).toHaveValue("");
    expect(api.chamadas.some((c) => c.rota.startsWith("GET /analises/embarque/compostas-sugeridas"))).toBe(false);
    await userEvent.type(within(form).getByLabelText("Compostas"), "(1-4)"); // criar antes continua valendo
    expect(within(form).getByRole("button", { name: "Revisar" })).toBeEnabled();
  });

  it("Embarque › Compostas: com todas registradas avisa que está pronto e já vem a sugestão de grupos de 5", async () => {
    abrir("/analises/embarque-fcoj?aba=compostas", rotasCompostas(() => COM_PREVISAO(7)));
    const form = await escolherLinha3Fase1();
    expect(await within(form).findByText("7 de 7 amostras registradas: pronto para criar as compostas.")).toBeInTheDocument();
    expect(await within(form).findByDisplayValue("(1-5)(6-7)")).toBeInTheDocument();
  });

  it("Embarque › Compostas: sem revisão (ou linha/fase fora dela) é como hoje, sem contagem", async () => {
    const { api } = abrir("/analises/embarque-fcoj?aba=compostas", rotasCompostas(() => ({ status: 200, corpo: { encontrada: false, tab: false, howard: false, esperadas: null, registradas: 0, texto: "" } })));
    const form = await escolherLinha3Fase1();
    await waitFor(() => expect(api.chamadas.some((c) => c.rota.startsWith("GET /analises/embarque/sugestao-analises"))).toBe(true));
    expect(within(form).queryByText(/amostras registradas/)).toBeNull();
    expect(within(form).getByLabelText("Compostas")).toHaveValue("");
  });

  it("Embarque › Registrar: gravou a última amostra da linha e fase: avisa que está completa e leva às Compostas já escolhidas", async () => {
    let registradas = 4;
    const sugestao = () => COM_PREVISAO(registradas, 5);
    const { form } = await abrirRegistrar(REVISAO, {
      "GET /analises/embarque/sugestao-analises?navio=NAVIO+TESTE+1&linha=7&fase=1": sugestao,
      "POST /analises/embarque/registrar": (c: { previa: boolean }) => ((registradas = c.previa ? registradas : 5), gravacao("1 amostra.", c.previa)),
    });
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    await within(form).findByRole("button", { name: "Tanque 7C" });
    expect(within(form).queryByText(/completa/)).toBeNull(); // 4 de 5: ainda não
    await userEvent.click(within(form).getByRole("button", { name: "Amostra A5" }));
    await userEvent.click(within(form).getByRole("button", { name: "Revisar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Salvar" }));
    expect(await screen.findByText(/Linha 7 fase 1 completa \(5 de 5 amostras\): crie as compostas\./)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ir para as compostas" }));
    const compostas = await screen.findByRole("form", { name: "Compostas do embarque" });
    expect(within(compostas).getByRole("button", { name: "Linha 7" })).toHaveAttribute("aria-pressed", "true");
    expect(within(compostas).getByRole("button", { name: "Fase 1" })).toHaveAttribute("aria-pressed", "true");
    expect(within(compostas).getByLabelText("Navio")).toHaveValue("1");
    await waitFor(() => expect(within(compostas).getByLabelText("Viagem")).toHaveValue("7"));
  });

  it("Embarque › Compostas: Fazer compostas mantém o navio e a viagem escolhidos no seletor", async () => {
    const am = (id: number, n: number) => ({ id, embarque: "NAVIO TESTE 1 L1 F1", amostra: `A${n}`, load: "22232", data: "2026-11-01", ct: null, bl72: null, bl120: null, composta: null });
    abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => VIAGEM_7,
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [am(1, 1), am(2, 2)] }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=1&fase=1": () => ({ status: 200, corpo: { grupos: ["1-2"], texto: "(1-2)" } }),
      "GET /analises/embarque/viagem-do-texto?navio=NAVIO+TESTE+1": () => ({ status: 200, corpo: { navio_id: 1, viagem_id: 7 } }),
    });
    const pendentes = await screen.findByRole("region", { name: "Amostras sem composta" });
    await userEvent.click(await within(pendentes).findByRole("button", { name: "Fazer as compostas de NAVIO TESTE 1 L1 F1" }));
    const form = screen.getByRole("form", { name: "Compostas do embarque" });
    await waitFor(() => expect(within(form).getByLabelText("Navio")).toHaveValue("1"));
    await waitFor(() => expect(within(form).getByLabelText("Viagem")).toHaveValue("7"));
  });

  it("Embarque › Registrar: mostra o aviso da sugestão da revisão e sem sugestão não mostra nada", async () => {
    const { form } = await abrirRegistrar(REVISAO, {
      "GET /analises/embarque/sugestao-analises?navio=NAVIO+TESTE+1&linha=7&fase=1": () => ({ status: 200, corpo: SUGESTAO }),
      "GET /analises/embarque/sugestao-analises?navio=NAVIO+TESTE+1&linha=8&fase=1": () => ({ status: 200, corpo: { encontrada: false, tab: false, howard: false, texto: "" } }),
    });
    await userEvent.click(within(form).getByRole("button", { name: "Linha 7" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 1" }));
    expect(await within(form).findByText(/Sugerido pela revisão: TAB \(DESTINO X\), Howard \(DESTINO EUA\)\./)).toBeInTheDocument();
    await userEvent.click(within(form).getByRole("button", { name: "Linha 8" }));
    await waitFor(() => expect(within(form).queryByText(/Sugerido pela revisão/)).toBeNull());
  });

  it("Embarque: sugerir grupos sem amostras na linha/fase avisa na tela (final14)", async () => {
    abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO TESTE", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({
        status: 200, corpo: [{ id: 7, navio_id: 1, navio: "NAVIO TESTE", navio_ativo: true, viagem: "1", destino: null, situacao: "em andamento", revisao: 1,
          data_revisao: null, amostras: 0, coletadas: 0, analisadas: 0 }],
      }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+TESTE+1&linha=3&fase=2": () => ({ status: 200, corpo: { grupos: [], texto: "" } }),
    });
    const form = await screen.findByRole("form", { name: "Compostas do embarque" });
    await userEvent.selectOptions(await within(form).findByLabelText("Navio"), "1");
    await userEvent.selectOptions(await within(form).findByLabelText("Viagem"), "7");
    await userEvent.click(within(form).getByRole("button", { name: "Linha 3" }));
    await userEvent.click(within(form).getByRole("button", { name: "Fase 2" }));
    await userEvent.click(within(form).getByRole("button", { name: "Sugerir grupos de 5" }));
    expect(await within(form).findByText("Este navio ainda não tem amostras nesta linha/fase.")).toBeInTheDocument();
  });

  it("Embarque: registro antigo com linha fora de 1–9 abre e mostra o valor (N09)", async () => {
    const am = { id: 1, embarque: "NAVIO ANTIGO L12 F1", amostra: "A1", load: "1", data: "2026-10-01", ct: null, bl72: null, bl120: null, composta: null };
    abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [am] }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-sugeridas?navio=NAVIO+ANTIGO&linha=12&fase=1": () => ({ status: 200, corpo: { grupos: ["1"], texto: "(1)" } }),
    });
    const pendentes = await screen.findByRole("region", { name: "Amostras sem composta" });
    await userEvent.click(await within(pendentes).findByRole("button", { name: "Fazer as compostas de NAVIO ANTIGO L12 F1" }));
    const form = screen.getByRole("form", { name: "Compostas do embarque" });
    expect(within(form).getByRole("button", { name: "Linha 12" })).toHaveAttribute("aria-pressed", "true");
  });

  it("Leituras do Embarque: de início só atrasados, para hoje e não ok, com a situação (01/11)", async () => {
    const am = (id: number, situacao: string) => ({
      id, embarque: "NAVIO TESTE 1 L1 F1", amostra: `A${id}`, load: "22232", data: "2026-11-01", ct: null, bl72: null, bl120: null, composta: null, situacao,
    });
    const { api } = abrir("/leituras?aba=embarque", {
      "GET /analises/embarque/amostras?so_pendentes=true": () => ({ status: 200, corpo: [am(1, "Para hoje")] }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [am(1, "Para hoje"), am(2, "Ok")] }),
    });
    expect(await screen.findByText("Para hoje")).toBeInTheDocument();
    expect(screen.queryByText("A2")).not.toBeInTheDocument();
    await userEvent.click(screen.getByRole("checkbox", { name: "Só atrasados, para hoje e não ok" }));
    expect(await screen.findByText("A2")).toBeInTheDocument();
    expect(api.chamadas.some((c) => c.rota === "GET /analises/embarque/amostras?so_pendentes=true")).toBe(true);
  });

  it("TAB: o grupo vem todo marcado e um Confirmar espalha todos", async () => {
    const tab = (id: number, alvo: string) => ({ teste_id: id, teste: "Tab", alvo, status: "No caldo", proxima: "espalhar", prevista: "2026-10-24", situacao: "Vence hoje", lote_aberto: false });
    const { posts } = abrir("/analises/tab", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [tab(1, "Load 43669 · #87 (1-5)"), tab(2, "Load 43669 · #88 (6-10)")] }),
      "POST /analises/testes/acao": () => gravacao("2 testes atualizados.", false),
    });
    const grupo = await screen.findByRole("region", { name: "TAB para espalhar" });
    await userEvent.click(within(grupo).getByRole("button", { name: "Espalhei (2)" }));
    expect(within(grupo).getByRole("status", { name: "Confirma?" })).toHaveTextContent("Load 43669 · #88 (6-10)");
    await userEvent.click(within(grupo).getByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/testes/acao")).toEqual([{ acao: "espalhar", tipo: "TAB", ids: [1, 2], resultado: null }]);
    expect(await screen.findByText(/2 testes atualizados/)).toBeInTheDocument();
  });

  it("P34: na leitura do TAB espalhado (qualquer dia) a pessoa marca os positivos; os outros viram negativos", async () => {
    const lido = (id: number, alvo: string) => ({ teste_id: id, teste: "Tab", alvo, status: "Incubada", proxima: "ler", prevista: "2999-10-24", situacao: "No prazo", lote_aberto: false });
    const { posts } = abrir("/leituras?aba=tab", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [lido(1, "Load 43669 · #87 (1-5)"), lido(2, "Load 43669 · #88 (6-10)")] }),
      "POST /analises/testes/acao": () => gravacao("1 teste atualizado.", false),
    });
    const grupo = await screen.findByRole("region", { name: "TAB para ler" });
    expect(within(grupo).getByRole("button", { name: "Positivos: confirmar no PCA (0)" })).toBeDisabled();
    await userEvent.click(within(grupo).getByRole("checkbox", { name: /#88/ }));
    await userEvent.click(within(grupo).getByRole("button", { name: "Positivos: confirmar no PCA (1)" }));
    await userEvent.click(within(grupo).getByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/testes/acao")).toEqual([{ acao: "confirmar", tipo: "TAB", ids: [2], resultado: null }]);
  });

  it("Coliformes: os atrasados são as compostas esperando o caldo; os cartões abrem Iniciar análise e No caldo e incubados (27/10)", async () => {
    const estriar = { teste_id: 4, teste: "Coliformes", alvo: "Load 43701 · #10 (1-4)", status: "No caldo", proxima: "espalhar", prevista: "2026-10-27", situacao: "Vence hoje", lote_aberto: false };
    const col = { teste_id: 3, teste: "Coliformes", alvo: "Load 43669 · #87 (1-5)", status: "Incubada", proxima: "ler", prevista: "2026-10-24", situacao: "Vence hoje", lote_aberto: false };
    abrir("/analises/coliformes", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [col, estriar] }),
      "GET /analises/testes/compostas?tipo=COLIFORMES": () => ({
        status: 200, corpo: [{ composta_id: 90, alvo: "Load 43700 · #90 (1-5)", criada_em: "2026-10-26", pede: true }],
      }),
    });
    expect(await screen.findByRole("region", { name: "Coliformes para estriar" })).toBeInTheDocument(); // o Coliformes se estria
    await userEvent.click(await screen.findByRole("button", { name: "Atrasados (esperando o caldo): 1" }));
    expect(await screen.findByRole("heading", { name: "Compostas que vão para o caldo" })).toBeInTheDocument();
    expect(await screen.findByRole("checkbox", { name: /Load 43700 · #90/ })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: /^Para fazer/ }));
    await userEvent.click(await screen.findByRole("button", { name: "Em andamento: 2" }));
    const estufa = await screen.findByRole("region", { name: "Incubada" });
    expect(within(estufa).getByText(/Load 43669 · #87/)).toBeInTheDocument();
  });

  it("Iniciar análise: Editar abre os lotes, Enter salva e a linha se atualiza; Esc cancela", async () => {
    let lotes = "17-21";
    const { posts } = abrir("/analises/coliformes?aba=iniciar", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=COLIFORMES": () => ({
        status: 200, corpo: [{ composta_id: 31, alvo: `Load 43982 · #31 (${lotes})`, criada_em: "2026-12-10", pede: true, editavel: true, lotes }],
      }),
      "POST /analises/recebimento-fcoj/compostas/31/lotes": (c: { lotes: string }) => {
        lotes = c.lotes;
        return { status: 200, corpo: { ok: true, gravado: true, composta_id: 31, antes: "17-21", depois: c.lotes, conflitos: [] } };
      },
    });
    expect(await screen.findByText(/Load 43982 · #31 \(17-21\)/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Editar os lotes da composta 31" }));
    const campo = screen.getByRole("textbox", { name: /Lotes da composta #31/ });
    expect(campo).toHaveValue("17-21");
    await userEvent.keyboard("{Escape}"); // Esc cancela
    expect(screen.queryByRole("textbox", { name: /Lotes da composta #31/ })).not.toBeInTheDocument();
    expect(posts("POST /analises/recebimento-fcoj/compostas/31/lotes")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Editar os lotes da composta 31" }));
    const novo = screen.getByRole("textbox", { name: /Lotes da composta #31/ });
    await userEvent.clear(novo);
    await userEvent.type(novo, "22-26{Enter}"); // Enter salva
    expect(await screen.findByText(/Load 43982 · #31 \(22-26\)/)).toBeInTheDocument();
    expect(posts("POST /analises/recebimento-fcoj/compostas/31/lotes")).toEqual([{ lotes: "22-26", confirmar: false }]);
    expect(screen.queryByRole("textbox", { name: /Lotes da composta #31/ })).not.toBeInTheDocument();
  });

  it("Iniciar análise: lote que já está em outra composta avisa, grava só no 'mesmo assim' e oferece editar a outra", async () => {
    const conflito = { composta_id: 30, lotes_tomados: "18", lotes_antes: "12-18", lotes_restantes: "12-17", aviso: "O lote 18 já está na composta #30 (12-18)." };
    const compostas = [
      { composta_id: 30, alvo: "Load 43982 · #30 (12-18)", criada_em: "2026-12-10", pede: true, editavel: true, lotes: "12-18" },
      { composta_id: 31, alvo: "Load 43982 · #31 (19-21)", criada_em: "2026-12-10", pede: true, editavel: true, lotes: "19-21" },
    ];
    const { posts } = abrir("/analises/coliformes?aba=iniciar", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=COLIFORMES": () => ({ status: 200, corpo: compostas }),
      "POST /analises/recebimento-fcoj/compostas/31/lotes": (c: { confirmar: boolean }) => ({
        status: 200, corpo: { ok: true, gravado: c.confirmar, composta_id: 31, antes: "19-21", depois: "18-21", conflitos: [conflito] },
      }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar os lotes da composta 31" }));
    const campo = screen.getByRole("textbox", { name: /Lotes da composta #31/ });
    await userEvent.clear(campo);
    await userEvent.type(campo, "18-21{Enter}");
    expect(await screen.findByText("O lote 18 já está na composta #30 (12-18).")).toBeInTheDocument(); // avisa antes de gravar
    expect(posts("POST /analises/recebimento-fcoj/compostas/31/lotes")).toEqual([{ lotes: "18-21", confirmar: false }]);
    await userEvent.click(screen.getByRole("button", { name: "Salvar mesmo assim" }));
    expect(posts("POST /analises/recebimento-fcoj/compostas/31/lotes")[1]).toEqual({ lotes: "18-21", confirmar: true });
    const destaque = await screen.findByRole("status");
    expect(destaque).toHaveTextContent("Confira a composta #30");
    await userEvent.click(within(destaque).getByRole("button", { name: "Editar #30 agora" })); // já abre a edição da outra
    expect(screen.getByRole("textbox", { name: /Lotes da composta #30/ })).toHaveValue("12-18");
  });

  it("Iniciar análise: a lista vem da composta mais antiga para a mais nova (empate: load e número) e 'Todas' fica no topo", async () => {
    const c = (id: number, load: string, dia: string) => ({ composta_id: id, alvo: `Load ${load} · #${id} (1-5)`, criada_em: dia, pede: true, editavel: true, lotes: "1-5" });
    abrir("/analises/tab?aba=iniciar", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=TAB": () => ({
        status: 200, corpo: [c(40, "43990", "2026-12-10"), c(12, "43500", "2026-12-08"), c(31, "43982", "2026-12-09"), c(30, "43982", "2026-12-09")],
      }),
    });
    await screen.findByRole("checkbox", { name: /#12/ });
    const caixas = screen.getAllByRole("checkbox").map((x) => x.closest("label")?.textContent ?? "");
    expect(caixas[1]).toContain("Todas"); // a 1ª é o "mostrar também as que não pedem"
    expect(caixas.slice(2).map((t) => /#(\d+)/.exec(t)?.[1])).toEqual(["12", "30", "31", "40"]);
  });

  it("TAB › Iniciar análise: os tanques terra entram depois das compostas, 'Todas' marca os dois e um Revisar manda composta_ids e coleta_ids (159)", async () => {
    const tanques = [
      { coleta_id: 501, tanque: "9951", data_coleta: "2026-12-14", alvo: "Tanque terra · TQ 9951 · coleta 14/12" },
      { coleta_id: 502, tanque: "9952", data_coleta: "2026-12-14", alvo: "Tanque terra · TQ 9952 · coleta 14/12" },
    ];
    const { posts } = abrir("/analises/tab?aba=iniciar", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=TAB": () => ({
        status: 200, corpo: [{ composta_id: 12, alvo: "Load 43500 · #12 (1-5)", criada_em: "2026-12-13", pede: true }],
      }),
      "GET /analises/testes/tanques-terra": () => ({ status: 200, corpo: tanques }),
      "POST /analises/testes/feito": (c: { previa: boolean }) => gravacao("TAB no caldo.", c.previa),
    });
    expect(await screen.findByRole("heading", { name: "Compostas e tanques terra que vão para o caldo" })).toBeInTheDocument();
    expect(await screen.findByText(/Pedem TAB:.*tanque terra/)).toBeInTheDocument();
    const grupo = await screen.findByRole("region", { name: "Tanques terra" });
    expect(within(grupo).getByRole("checkbox", { name: /Tanque terra · TQ 9951 · coleta 14\/12/ })).toBeInTheDocument();
    const composta = screen.getByRole("checkbox", { name: /Load 43500 · #12/ });
    expect(composta.compareDocumentPosition(grupo) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy(); // as compostas primeiro
    expect(screen.getByRole("button", { name: "Revisar (0)" })).toBeDisabled();
    await userEvent.click(screen.getByRole("checkbox", { name: "Todas" }));
    expect(screen.getByRole("button", { name: "Revisar (3)" })).toBeEnabled();
    await userEvent.click(within(grupo).getByRole("checkbox", { name: /TQ 9952/ })); // tira um tanque
    expect(screen.getByRole("checkbox", { name: "Todas" })).not.toBeChecked();
    await userEvent.click(screen.getByRole("button", { name: "Revisar (2)" }));
    const previa = posts("POST /analises/testes/feito")[0] as { composta_ids: number[]; coleta_ids: number[]; tipo: string; previa: boolean };
    expect(previa).toMatchObject({ tipo: "TAB", composta_ids: [12], coleta_ids: [501], previa: true });
  });

  it("TAB: o contador de Para fazer e o cartão Atrasados contam os tanques terra; Coliformes não pede os tanques (159)", async () => {
    abrir("/analises/tab", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=TAB": () => ({ status: 200, corpo: [{ composta_id: 12, alvo: "Load 43500 · #12 (1-5)", criada_em: "2026-12-13", pede: true }] }),
      "GET /analises/testes/tanques-terra": () => ({
        status: 200, corpo: [{ coleta_id: 501, tanque: "9951", data_coleta: "2026-12-14", alvo: "Tanque terra · TQ 9951 · coleta 14/12" }],
      }),
    });
    expect(await screen.findByRole("button", { name: "Atrasados (esperando o caldo): 2" })).toBeInTheDocument();
  });

  it("Iniciar análise: composta de navio não tem o botão Editar", async () => {
    abrir("/analises/coliformes?aba=iniciar", {
      "GET /analises/testes/pendentes": () => ({ status: 200, corpo: [] }),
      "GET /analises/testes/compostas?tipo=COLIFORMES": () => ({
        status: 200, corpo: [{ composta_id: 12, alvo: "NAVIO TESTE 1 L1 F1 · #12 (1-3)", criada_em: "2026-12-10", pede: true, editavel: false, lotes: "" }],
      }),
    });
    expect(await screen.findByText(/NAVIO TESTE 1 L1 F1 · #12/)).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: /Editar os lotes/ })).not.toBeInTheDocument();
  });

  it("Embarque: as compostas novas levam o que foi marcado e as recentes se marcam ali mesmo (27/10)", async () => {
    const recente = { composta_id: 12, alvo: "NAVIO TESTE 1 L1 F2 · #12 (1-3)", criada_em: "2026-10-26", tab: false, coliformes: true, howard: false, feitos: [] };
    const { posts, api } = abrir("/analises/embarque-fcoj?aba=compostas", {
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/compostas-recentes": () => ({ status: 200, corpo: [recente] }),
      "POST /analises/embarque/compostas": (c) => gravacao("2 compostas.\nVão esperar: TAB, Coliformes.", c.previa),
      "PUT /analises/compostas/12/testes": () => ({ status: 200, corpo: [{ ...recente, howard: true }] }),
    });
    const form = await screen.findByRole("form", { name: "Compostas do embarque" });
    await userEvent.type(within(form).getByLabelText("Compostas"), "(1-3)(4-6)");
    await userEvent.click(within(within(form).getByRole("group", { name: "Análises das compostas novas" })).getByRole("button", { name: "TAB" }));
    expect(within(form).getByRole("button", { name: "TAB" })).toHaveAttribute("aria-pressed", "true");
    const linha = await screen.findByRole("group", { name: "Análises da composta 12" });
    await userEvent.click(within(linha).getByRole("button", { name: "Howard" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /analises/compostas/12/testes")?.corpo).toEqual({ tab: false, coliformes: true, howard: true });
    expect(posts("POST /analises/embarque/compostas")).toEqual([]);
  });

  it("Drops: vêm todos marcados, vê a prévia e conclui", async () => {
    const drop = { drop_id: 5, drop: "D10", origem: "Terra", tanque: "44", navio: null, data_coleta: "2026-10-14", prevista: "2026-10-24", situacao: "Vence hoje" };
    const { posts } = abrir("/analises/drops", {
      "GET /analises/drops": () => ({ status: 200, corpo: { pendentes: [drop], desvios: [] } }),
      "POST /analises/concluir-lote": (c) => gravacao("1 drop: tanque 44 D10.", c.previa),
    });
    expect(await screen.findByRole("checkbox", { name: /tanque 44 · D10/ })).toBeChecked(); // a lista vem toda marcada
    await userEvent.click(screen.getByRole("button", { name: "Concluir (1)" }));
    await userEvent.click(await screen.findByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/concluir-lote")).toEqual([{ tipo: "drops", ids: [5], previa: true }, { tipo: "drops", ids: [5], previa: false }]);
  });

  it("Desvios: abre o desvio de uma leitura não ok só depois do Confirmar", async () => {
    const { posts } = abrir("/analises/desvios", {
      "GET /analises/desvios": () => ({
        status: 200,
        corpo: { para_abrir: [{ ...LEITURA, resultado: ">300, 2, 2", lida_em: "2026-10-24" }], abertos: [], dia_finalizado: false },
      }),
      "POST /analises/desvios/abrir": () => gravacao("Desvio aberto: repetição com o frasco de arquivo.", false),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Abrir desvio" }));
    expect(posts("POST /analises/desvios/abrir")).toEqual([]);
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/desvios/abrir")).toEqual([{ analise_id: 7, etapa: "final" }]);
  });

  it("NFC: lança o lido e mostra o final da prévia", async () => {
    const pendente = { id: 9, load: "43777", fabrica: "UCH", lote: 123, amostra: "fresh", diluicao: 1, recebido_em: "2026-10-21", analise: "CT", prevista: "2026-10-23", situacao: "Atrasado" };
    const { posts } = abrir("/leituras?aba=recebimento-nfc", {
      "GET /analises/recebimento-nfc/pendentes": () => ({ status: 200, corpo: [pendente] }),
      "POST /analises/recebimento-nfc/lancar": (c) => gravacao("load 43777 lote 123 fresh · C.T 48h: lido 12 → 120 (10^1)", c.previa),
    });
    await userEvent.type(await screen.findByRole("textbox", { name: "C.T 48h do load 43777 lote 123 fresh" }), "12");
    await userEvent.click(screen.getByRole("button", { name: "Lançar resultado (1)" }));
    expect(await screen.findByText(/lido 12 → 120/)).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Salvar" }));
    expect(posts("POST /analises/recebimento-nfc/lancar").map((c) => c.previa)).toEqual([true, false]);
  });

  it("Embarque: o Consultor vê, mas não registra", async () => {
    abrir("/analises/embarque-fcoj?aba=registrar", { "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }) }, { ...ANA, cargo: "Consultor" });
    expect(await screen.findByText(/Só Analista e Admin gravam aqui/)).toBeInTheDocument();
    expect(screen.queryByRole("form", { name: "Registrar embarque" })).toBeNull();
  });

  it("Resultados mostra a tabela ali mesmo, com pílulas quando o app tem mais de uma (26/10)", async () => {
    const pagina = (linhas: object[]) => () => ({ status: 200, corpo: { total: linhas.length, pagina: 1, por_pagina: 50, linhas } });
    abrir("/analises/drops?aba=resultados", {
      "GET /analises/drops/abertos": () => ({ status: 200, corpo: [] }),
      "GET /analises/drops/desvios": () => ({ status: 200, corpo: [] }),
      "GET /paginas/drops?tudo=true&por_pagina=2000": pagina([{ tanque: "T85", data_coleta: "2026-10-20", drop: "D5", prevista: "2026-10-25", situacao: "Concluído" }]),
      "GET /paginas/desvios?pagina=1&por_pagina=50": pagina([]),
    });
    expect(await screen.findByRole("columnheader", { name: "D15" })).toBeInTheDocument();
    expect(screen.getByText("T85")).toBeInTheDocument();
    expect(within(screen.getByRole("main")).queryByRole("link", { name: "Drops" })).toBeNull(); // não é mais um link para outra página
    await userEvent.click(screen.getByRole("button", { name: "Desvios" }));
    expect(await screen.findByText("Nenhum registro com esses filtros.")).toBeInTheDocument();
  });

  it("Embarque abre no painel: números e os últimos navios embarcados, que abrem a página do navio", async () => {
    abrir("/analises/embarque-fcoj", {
      "GET /analises/embarque/navios?pagina=1&por_pagina=10": () => ({
        status: 200,
        corpo: {
          total: 7,
          navios: Array.from({ length: 7 }, (_, i) => ({
            navio: `NAVIO EXEMPLO ${i + 1}`, ultima_data: "2026-10-2" + (7 - i), amostras: 5, lidos: 15, pendentes: 0, nao_ok: i === 0 ? 1 : 0,
          })),
        },
      }),
      "GET /analises/embarque/amostras": () => ({ status: 200, corpo: [] }),
      "GET /analises/embarque/painel": () => ({
        status: 200,
        corpo: { atrasados: 2, para_hoje: 0, nao_ok_semana: 1, navios: [{ navio: "NAVIO EXEMPLO 1", lidos: 12, nao_ok: 1 }] },
      }),
    });
    expect(await screen.findByText("NAVIO EXEMPLO 1")).toBeInTheDocument();
    expect(screen.getByText(/Últimos navios embarcados/)).toBeInTheDocument();
    expect(screen.getByRole("link", { name: /NAVIO EXEMPLO 1/ })).toHaveAttribute("href", "/paginas/navios/NAVIO%20EXEMPLO%201");
    expect(screen.queryByText("NAVIO EXEMPLO 6")).toBeNull(); // 5 à vista
    await userEvent.click(screen.getByRole("button", { name: "Ver mais" }));
    expect(screen.getByText("NAVIO EXEMPLO 7")).toBeInTheDocument();
    expect(screen.getByRole("button", { name: /2\s*Atrasados/ })).toHaveClass("numero-atrasado");
    expect(screen.getByRole("button", { name: /0\s*Para hoje/ })).toHaveClass("numero-neutro");
  });
});
