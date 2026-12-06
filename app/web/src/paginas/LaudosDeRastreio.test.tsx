import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import type { DiaDoFluxo } from "./BrancoDoDia";
import type { DiaDeIncubacao } from "./IncubacaoLeitura";
import type { MeiosELotes } from "./MeiosLotes";
import type { AguaDoProcesso } from "./aguas/AguaProcesso";
import type { Superficies } from "./aguas/Superficies";
import type { LoadRecebido } from "./dados/CorrigirRecebimento";

/** APP-036 a APP-045: meios e lotes, branco do dia, água do processo, baias e linhas, corrigir recebimento. Dados fictícios. */

const ANALISTA = { ...ANA, cargo: "Analista", pode: ["ver_paginas", "registrar_analise", "registrar_coleta", "corrigir_registro"] };

function abrir(caminho: string, rotas: Parameters<typeof servidorFalso>[0] = {}, me: unknown = ANALISTA) {
  const api = servidorFalso({ "GET /me": () => ({ status: 200, corpo: me }), ...rotas });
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

const FLUXO: DiaDoFluxo = {
  dia: "2026-10-22",
  pode_preencher: true,
  registro: null,
  sugestao: { capela_ct: "<1", capela_bl: "<1", osa: "<1", pda: "<1", wort: "-", pca: "<1" },
  motivo_wort: "nenhum tanque de NFC no dia",
  motivo_pca: "1 coleta(s) de água, baia ou linha no dia",
  recentes: [],
};

describe("Branco do dia (APP-038)", () => {
  it("traz a sugestão, explica o traço e salva", async () => {
    const api = abrir("/fluxo-laminar", {
      "GET /fluxo-laminar": () => ({ status: 200, corpo: FLUXO }),
      "PUT /fluxo-laminar/2026-10-22": (corpo) => ({ status: 200, corpo: { ...FLUXO, registro: { ...corpo, quem: "Ana Souza", quando: "22/10 10:00" } } }),
    });
    const form = await screen.findByRole("form", { name: "Branco do dia" });
    expect(within(form).getByText(/Wort: nenhum tanque de NFC no dia/)).toBeInTheDocument();
    expect(within(form).getByLabelText("Wort")).toHaveValue("-");
    expect(within(form).getByLabelText("PCA")).toHaveValue("<1");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar o dia" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /fluxo-laminar/2026-10-22")?.corpo).toEqual(FLUXO.sugestao);
    expect(await within(form).findByText(/Preenchido por Ana Souza/)).toBeInTheDocument();
  });
});

const MEIOS: MeiosELotes = {
  pode_registrar: true,
  pode_importar: false,
  meios: [
    {
      meio: "OSA",
      em_uso: { lote_id: 2, lote: "1000002", desde: "02/03/2026 08:00", quem: "Ana Souza" },
      lotes: [
        { id: 3, lote: "1000003", recebido_em: "2026-10-13", conservacao: "OK", ph: "OK", observacao: null, quem: "Ana Souza", em_uso: false, usos: [] },
        {
          id: 2, lote: "1000002", recebido_em: "2026-03-02", conservacao: "OK", ph: "OK", observacao: null, quem: "Ana Souza", em_uso: true,
          usos: [{ desde: "02/03/2026", ate: null }],
        },
      ],
    },
    { meio: "PDA", em_uso: null, lotes: [] },
    { meio: "PCA", em_uso: null, lotes: [] },
    { meio: "Wort", em_uso: null, lotes: [] },
  ],
};

/** O jsdom não traz `File.text()`: o arquivo de teste ganha o método que o navegador tem. */
function csvFalso(conteudo: string): File {
  const arquivo = new File([conteudo], "historico.csv", { type: "text/csv" });
  Object.defineProperty(arquivo, "text", { value: () => Promise.resolve(conteudo) });
  return arquivo;
}

describe("Meios e lotes (APP-036)", () => {
  it("mostra o lote em uso, troca com um toque e cadastra lote novo", async () => {
    const api = abrir("/meios-lotes", {
      "GET /meios": () => ({ status: 200, corpo: MEIOS }),
      "POST /meios/3/usar": () => ({ status: 200, corpo: MEIOS }),
      "POST /meios": () => ({ status: 201, corpo: MEIOS }),
    });
    const emUso = await screen.findByRole("region", { name: "Lote em uso de OSA" });
    expect(within(emUso).getByText("1000002")).toBeInTheDocument();
    expect(screen.queryByRole("button", { name: "Usar o lote 1000002" })).not.toBeInTheDocument(); // já está em uso
    await userEvent.click(screen.getByRole("button", { name: "Usar o lote 1000003" }));
    expect(api.vezes("POST /meios/3/usar")).toBe(1);
    const form = screen.getByRole("form", { name: "Novo lote de OSA" });
    await userEvent.type(within(form).getByLabelText("Número do lote"), "1000004");
    await userEvent.click(within(form).getByLabelText("Já passa a ser o lote em uso"));
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar lote" }));
    expect(api.chamadas.find((c) => c.rota === "POST /meios")?.corpo).toMatchObject({ meio: "OSA", lote: "1000004", conservacao: "OK", ph: "OK", usar: true });
  });

  it("S11: importar o histórico mostra a prévia (N linhas, M com erro) e só grava no Confirmar", async () => {
    const previa = (campos = {}) => ({ total: 3, entram: 2, ja_existiam: 0, com_erro: 0, erros: [], ...campos });
    const api = abrir("/meios-lotes", {
      "GET /meios": () => ({ status: 200, corpo: { ...MEIOS, pode_importar: true } }),
      "PUT /meios/importar/previa": () => ({ status: 200, corpo: previa() }),
      "PUT /meios/importar": () => ({ status: 200, corpo: { importados: 2, ja_existiam: 0, erros: [] } }),
    });
    const campo = await screen.findByLabelText("Arquivo CSV do histórico de lotes");
    await userEvent.upload(campo, csvFalso("meio;lote;recebido_em\nOSA;1;01.01.2026\n"));
    const regiao = await screen.findByRole("region", { name: "Prévia da importação" });
    expect(regiao).toHaveTextContent("Vão entrar 2 linha(s), 0 com erro");
    expect(api.vezes("PUT /meios/importar")).toBe(0); // nada grava antes do Confirmar
    await userEvent.click(screen.getByRole("button", { name: "Confirmar importação" }));
    expect(await screen.findByText("2 lote(s) importado(s), 0 já estavam cadastrados.")).toBeInTheDocument();
    expect(api.vezes("PUT /meios/importar")).toBe(1);
  });

  it("D23: Escolher a planilha e Confirmar importação ficam juntos na mesma barra, nessa ordem", async () => {
    abrir("/meios-lotes", {
      "GET /meios": () => ({ status: 200, corpo: { ...MEIOS, pode_importar: true } }),
      "PUT /meios/importar/previa": () => ({ status: 200, corpo: { total: 1, entram: 1, ja_existiam: 0, com_erro: 0, erros: [] } }),
    });
    const barra = await screen.findByRole("group", { name: "Ações da importação" });
    const confirmar = within(barra).getByRole("button", { name: "Confirmar importação" });
    expect(confirmar).toBeDisabled(); // sem prévia ainda, mas já ao lado do Escolher
    const escolher = within(barra).getByText("Escolher a planilha");
    expect(escolher.compareDocumentPosition(confirmar) & Node.DOCUMENT_POSITION_FOLLOWING).toBeTruthy();
    await userEvent.upload(within(barra).getByLabelText("Arquivo CSV do histórico de lotes"), csvFalso("meio;lote;recebido_em\nOSA;1;01.01.2026\n"));
    await screen.findByRole("region", { name: "Prévia da importação" });
    expect(within(barra).getByRole("button", { name: "Confirmar importação" })).toBeEnabled();
  });

  it("S11: com erro na planilha a prévia mostra linha e motivo e não deixa confirmar", async () => {
    const api = abrir("/meios-lotes", {
      "GET /meios": () => ({ status: 200, corpo: { ...MEIOS, pode_importar: true } }),
      "PUT /meios/importar/previa": () => ({
        status: 200,
        corpo: { total: 2, entram: 1, ja_existiam: 0, com_erro: 1, erros: [{ linha: 2, motivo: "meio desconhecido: <b>XYZ</b>" }] },
      }),
    });
    const campo = await screen.findByLabelText("Arquivo CSV do histórico de lotes");
    await userEvent.upload(campo, csvFalso("x"));
    const regiao = await screen.findByRole("region", { name: "Prévia da importação" });
    expect(regiao).toHaveTextContent("Vão entrar 1 linha(s), 1 com erro");
    expect(regiao).toHaveTextContent("Linha 2: meio desconhecido: <b>XYZ</b>"); // texto, nunca HTML
    expect(regiao.querySelector("b")).toBeNull();
    expect(screen.getByRole("button", { name: "Confirmar importação" })).toBeDisabled();
    expect(api.vezes("PUT /meios/importar")).toBe(0);
  });

  it("corrige desde quando o lote em uso já era usado", async () => {
    const api = abrir("/meios-lotes", {
      "GET /meios": () => ({ status: 200, corpo: MEIOS }),
      "PUT /meios/OSA/em-uso-desde": () => ({ status: 200, corpo: MEIOS }),
    });
    await userEvent.click(await screen.findByRole("button", { name: /Corrigir a data de início/ }));
    const form = screen.getByRole("form", { name: "Corrigir desde quando o lote de OSA está em uso" });
    await userEvent.type(within(form).getByLabelText("Em uso desde"), "01/10/2026");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar a data" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /meios/OSA/em-uso-desde")?.corpo).toEqual({ desde: "2026-10-01" });
  });
});

const AGUA: AguaDoProcesso = {
  pode_coletar: true,
  pode_lancar: true,
  coletas: [
    {
      id: 7, dia: "2026-10-22", hora: "09:30",
      pontos: {
        manifold: { coletado: true, ct: null, bl: null },
        camara4: { coletado: false, ct: null, bl: null },
        camara5: { coletado: false, ct: null, bl: null },
        camara6: { coletado: true, ct: null, bl: null },
      },
      observacao: "Esterilizando", quem: "Ana Souza", resultado_por: null, situacao: "Aguardando C.T 48h (24/10)",
    },
  ],
};

describe("Água do processo (APP-037)", () => {
  it("registra a coleta com os pontos, edita a coleta (sem o resultado: é na página Leituras) e exclui pela Lixeira", async () => {
    let excluida = false;
    const api = abrir("/paginas/agua-processo", {
      "GET /aguas/processo": () => ({ status: 200, corpo: excluida ? { ...AGUA, coletas: [] } : AGUA }),
      "POST /aguas/processo": () => ({ status: 201, corpo: AGUA }),
      "PUT /aguas/processo/7": () => ({ status: 200, corpo: AGUA }),
      "PUT /aguas/processo/7/resultados": () => ({ status: 200, corpo: AGUA }),
      "GET /lixeira/previa?tipo=coletas_agua_processo&id=7": () => ({ status: 200, corpo: { rotulo: "x", junto: [] } }),
      "POST /lixeira/excluir": () => ((excluida = true), { status: 201, corpo: { lixeira_id: 9, rotulo: "Água do processo", itens: 1 } }),
    });
    const form = await screen.findByRole("form", { name: "Nova coleta da água do processo" });
    expect(within(form).getByRole("button", { name: "Câmara 5" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(form).getByRole("button", { name: "Câmara 5" })); // não coletou
    expect(within(form).getByRole("button", { name: "Câmara 5" })).toHaveAttribute("aria-pressed", "false");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/processo")?.corpo.pontos).toEqual(["manifold", "camara4", "camara6"]);

    await userEvent.click(screen.getByRole("button", { name: "Editar a coleta de 22/10/2026 09:30" }));
    const edicao = screen.getByRole("group", { name: "Editar a coleta de 22/10/2026 09:30" });
    await userEvent.clear(within(edicao).getByLabelText("Hora"));
    await userEvent.type(within(edicao).getByLabelText("Hora"), "10:15");
    expect(within(edicao).queryByRole("button", { name: "C.T. <1 em todos" })).toBeNull();
    await userEvent.click(within(edicao).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/processo/7")?.corpo).toMatchObject({ hora: "10:15", pontos: ["manifold", "camara6"] });
    expect(api.chamadas.some((c) => c.rota === "PUT /aguas/processo/7/resultados")).toBe(false);

    await userEvent.click(screen.getByRole("button", { name: "Excluir a coleta de 22/10/2026 09:30" }));
    const exclusao = screen.getByRole("group", { name: "Confirmar exclusão: a coleta de 22/10/2026 09:30" });
    await userEvent.click(within(exclusao).getByRole("button", { name: "Excluir" }));
    expect(api.chamadas.find((c) => c.rota === "POST /lixeira/excluir")?.corpo).toEqual({ tipo: "coletas_agua_processo", id: 7 });
    expect(await screen.findByText("Nenhuma coleta registrada.")).toBeInTheDocument();
  });

  it("2ª coleta do mesmo dia: o que já foi coletado vem riscado e desmarcado, e a coleta leva só o que falta (P23)", async () => {
    const hoje = new Date().toLocaleDateString("sv-SE", { timeZone: "America/Sao_Paulo" });
    const dehoje: AguaDoProcesso = { ...AGUA, coletas: [{ ...AGUA.coletas[0], dia: hoje }] }; // manifold e Câmara 6 de manhã
    const api = abrir("/paginas/agua-processo", {
      "GET /aguas/processo": () => ({ status: 200, corpo: dehoje }),
      "POST /aguas/processo": () => ({ status: 201, corpo: dehoje }),
    });
    const form = await screen.findByRole("form", { name: "Nova coleta da água do processo" });
    for (const nome of ["Manifold", "Câmara 6"]) {
      const botao = within(form).getByRole("button", { name: new RegExp(`^${nome}`) });
      expect(botao).toHaveAttribute("aria-pressed", "false");
      // D12: "feito" em texto no botão, sem risco (que parecia desligado)
      expect(botao).toHaveTextContent("feito");
      expect(botao).not.toHaveStyle({ textDecoration: "line-through" });
    }
    for (const nome of ["Câmara 4", "Câmara 5"]) {
      expect(within(form).getByRole("button", { name: new RegExp(`^${nome}$`) })).toHaveAttribute("aria-pressed", "true");
    }
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/processo")?.corpo.pontos).toEqual(["camara4", "camara5"]);
  });

  it("Desvios: a coleta com crescimento, os pontos e o encerrar com o que foi feito (081)", async () => {
    const desvio = { coleta_id: 7, dia: "2026-10-22", hora: "09:30", quem: "Ana Souza", pontos: [{ ponto: "Câmara 5", ct: "12", bl: null }],
      aberto: true, encerrado_em: null, encerrado_por: null, nota: null };
    const api = abrir("/paginas/agua-processo?aba=desvios", {
      "GET /aguas/processo": () => ({ status: 200, corpo: AGUA }),
      "GET /aguas/processo/desvios": () => ({ status: 200, corpo: { pode_encerrar: true, desvios: [desvio] } }),
      "POST /aguas/processo/7/encerrar-desvio": () => ({ status: 200, corpo: { pode_encerrar: true, desvios: [{ ...desvio, aberto: false, encerrado_em: "22/10/2026 11:00", encerrado_por: "Ana Souza", nota: "Recoletado" }] } }),
    });
    expect(await screen.findByRole("cell", { name: "12" })).toBeInTheDocument();
    const grupo = screen.getByRole("group", { name: "Encerrar o desvio de 22/10/2026 09:30" });
    await userEvent.type(within(grupo).getByLabelText(/O que foi feito/), "Recoletado");
    await userEvent.click(within(grupo).getByRole("button", { name: "Encerrar o desvio" }));
    expect(await screen.findByText(/Encerrado em 22\/10\/2026 11:00 por Ana Souza: Recoletado/)).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/processo/7/encerrar-desvio")?.corpo).toEqual({ nota: "Recoletado" });
  });

  it("na página Leituras: o Editar traz o C.T. e o B.L.", async () => {
    const atrasada = { ...AGUA, coletas: AGUA.coletas.map((c) => ({ ...c, situacao: "Atrasado: C.T 48h" })) };
    const api = abrir("/leituras?aba=agua-processo", {
      "GET /aguas/processo": () => ({ status: 200, corpo: atrasada }),
      "PUT /aguas/processo/7": () => ({ status: 200, corpo: atrasada }),
      "PUT /aguas/processo/7/resultados": () => ({ status: 200, corpo: AGUA }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Editar a coleta de 22/10/2026 09:30" }));
    const edicao = screen.getByRole("group", { name: "Editar a coleta de 22/10/2026 09:30" });
    await userEvent.click(within(edicao).getByRole("button", { name: "C.T. <1 em todos" }));
    await userEvent.click(within(edicao).getByRole("button", { name: "Salvar" }));
    expect(await screen.findByText("Nenhuma leitura pendente.")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/processo/7/resultados")?.corpo).toEqual({
      ct: { manifold: "<1", camara6: "<1" }, bl: { manifold: "", camara6: "" },
    });
  });
});

const BAIAS: Superficies = {
  tipo: "Baia",
  pode_coletar: true,
  pode_lancar: true,
  coletas: [
    {
      id: 9, tipo: "Baia", ponto: "08", dia: "2026-10-22", hora: "07:10", analisada_em: "2026-10-22", ct_48: null, bl_72: null, bl_120: null,
      observacao: null, quem: "Ana Souza", resultado_por: null, situacao: "Aguardando C.T 48h (24/10)",
    },
  ],
};

describe("Baias e linhas (APP-037)", () => {
  it("registra várias baias de uma vez e corrige a coleta; o C.T. se lança na página Leituras", async () => {
    const api = abrir("/paginas/baias", {
      "GET /aguas/superficies?tipo=Baia": () => ({ status: 200, corpo: BAIAS }),
      "POST /aguas/superficies": () => ({ status: 201, corpo: BAIAS }),
      "PUT /aguas/superficies/9/resultados": () => ({ status: 200, corpo: BAIAS }),
      "PUT /aguas/superficies/9": () => ({ status: 200, corpo: BAIAS }),
    });
    const form = await screen.findByRole("form", { name: "Nova coleta de baias" });
    // só existem as baias 6 a 14, em botões de clicar
    expect(within(form).getAllByRole("button", { name: /^Baia \d+$/ })).toHaveLength(9);
    expect(within(form).queryByRole("button", { name: "Baia 5" })).toBeNull();
    expect(within(form).queryByRole("button", { name: "Baia 15" })).toBeNull();
    expect(within(form).getByRole("button", { name: "Salvar" })).toBeDisabled();
    await userEvent.click(within(form).getByRole("button", { name: "Baia 10" }));
    await userEvent.click(within(form).getByRole("button", { name: "Baia 8" }));
    expect(within(form).getByRole("button", { name: "Baia 8" })).toHaveAttribute("aria-pressed", "true");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/superficies")?.corpo).toMatchObject({ tipo: "Baia", pontos: ["8", "10"] });
    expect(screen.queryByLabelText("C.T. 48h da Baia 08 de 22/10/2026")).toBeNull(); // o resultado é na página Leituras
    await userEvent.click(screen.getByRole("button", { name: "Editar a coleta da Baia 08 de 22/10/2026" }));
    const edicao = screen.getByRole("group", { name: "Editar a coleta da Baia 08" });
    await userEvent.selectOptions(within(edicao).getByLabelText("Baia"), "9");
    await userEvent.click(within(edicao).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/superficies/9")?.corpo).toMatchObject({ ponto: "9", dia: "2026-10-22", hora: "07:10" });
  });

  it("linhas: botões de 1 a 9, sem a linha 10", async () => {
    const linhas = { ...BAIAS, tipo: "Linha", coletas: [] };
    const api = abrir("/paginas/linhas", {
      "GET /aguas/superficies?tipo=Linha": () => ({ status: 200, corpo: linhas }),
      "POST /aguas/superficies": () => ({ status: 201, corpo: linhas }),
    });
    const form = await screen.findByRole("form", { name: "Nova coleta de linhas" });
    expect(within(form).getAllByRole("button", { name: /^Linha \d+$/ })).toHaveLength(9);
    expect(within(form).queryByRole("button", { name: "Linha 10" })).toBeNull();
    await userEvent.click(within(form).getByRole("button", { name: "Linha 4" }));
    await userEvent.click(within(form).getByRole("button", { name: "Linha 4" })); // clicar de novo desmarca
    expect(within(form).getByRole("button", { name: "Salvar" })).toBeDisabled();
    await userEvent.click(within(form).getByRole("button", { name: "Linha 9" }));
    await userEvent.click(within(form).getByRole("button", { name: "Salvar" }));
    expect(api.chamadas.find((c) => c.rota === "POST /aguas/superficies")?.corpo).toMatchObject({ tipo: "Linha", pontos: ["9"] });
  });

  it("na página Leituras: lança o C.T. na tabela", async () => {
    const vence = { ...BAIAS, coletas: BAIAS.coletas.map((c) => ({ ...c, situacao: "Vence hoje: C.T 48h" })) };
    const api = abrir("/leituras?aba=cip-baia", {
      "GET /aguas/superficies?tipo=Baia": () => ({ status: 200, corpo: vence }),
      "PUT /aguas/superficies/9/resultados": () => ({ status: 200, corpo: vence }),
    });
    await userEvent.type(await screen.findByLabelText("C.T. 48h da Baia 08 de 22/10/2026"), "<1");
    await userEvent.click(screen.getByRole("button", { name: "Salvar Baia 08 de 22/10/2026" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /aguas/superficies/9/resultados")?.corpo).toEqual({ ct_48: "<1", bl_72: "", bl_120: "" });
  });
});

const LOAD: LoadRecebido[] = [{ id: 4, numero: "98765", item: "99901", fabrica: "AQA", lotes: [{ id: 11, lote: 2, data_recebimento: "2026-10-20" }] }];

describe("Corrigir recebimento (APP-045)", () => {
  it("busca o load e mostra a recusa do banco como veio", async () => {
    const api = abrir("/paginas/recebimento/corrigir", {
      "GET /recebimento-fcoj/load?numero=98765": () => ({ status: 200, corpo: LOAD }),
      "PUT /recebimento-fcoj/lotes/11": () => ({ status: 422, corpo: { detail: "Esse load já tem o lote 1." } }),
    });
    await userEvent.type(await screen.findByLabelText("Número do load"), "98765");
    await userEvent.click(screen.getByRole("button", { name: "Buscar" }));
    await userEvent.click(await screen.findByRole("button", { name: "Corrigir o lote 2" }));
    const form = screen.getByRole("form", { name: "Corrigir o lote 2" });
    await userEvent.clear(within(form).getByLabelText("Número do lote"));
    await userEvent.type(within(form).getByLabelText("Número do lote"), "1");
    await userEvent.click(within(form).getByRole("button", { name: "Salvar correção" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /recebimento-fcoj/lotes/11")?.corpo).toEqual({ motivo: "", lote: 1 });
    expect(await within(form).findByRole("alert")).toHaveTextContent("Esse load já tem o lote 1.");
  });

  it("vindo da página do load (?load=), já busca e mostra o load", async () => {
    abrir("/paginas/recebimento/corrigir?load=98765", {
      "GET /recebimento-fcoj/load?numero=98765": () => ({ status: 200, corpo: LOAD }),
    });
    expect(await screen.findByRole("button", { name: "Corrigir o lote 2" })).toBeInTheDocument();
    expect(screen.getByLabelText("Número do load")).toHaveValue("98765");
  });
});

const INCUBACAO: DiaDeIncubacao = {
  dia: "2026-10-22",
  amostras: ["REC: 98770 (1, 2); TQ: 38 (N), 40 (ST);", "Baias 08, 10"],
  meios: { OSA: "1000002", PDA: "2000001", PCA: null, Wort: "-" },
  leituras: { "48h": "2026-10-24", "72h": "2026-10-25", "120h": "2026-10-27", "240h": null },
  na_folha: false,
};

describe("Incubação e leitura (APP-040)", () => {
  it("mostra as amostras do dia e quando ler, sem a tabela de lotes, e avisa o meio sem lote", async () => {
    abrir("/incubacao", { "GET /incubacao": () => ({ status: 200, corpo: INCUBACAO }) });
    const cartao = await screen.findByRole("generic", { name: "Incubação de 22/10/2026" });
    expect(within(cartao).getByText("Baias 08, 10")).toBeInTheDocument();
    expect(within(cartao).queryByText("1000002")).not.toBeInTheDocument(); // os lotes saíram da tela (25/10); o laudo usa o lote em uso
    expect(within(cartao).getByText("Entra na folha ao abrir o laudo")).toBeInTheDocument();
    expect(within(cartao).getByText(/Ler em: .*27\/10/)).toBeInTheDocument();
    expect(within(cartao).getByRole("link", { name: "Meios e lotes" })).toHaveAttribute("href", "/meios-lotes");
  });
  it("dia já na folha com leitura por vir mostra o selo Em andamento", async () => {
    abrir("/incubacao", { "GET /incubacao": () => ({ status: 200, corpo: { ...INCUBACAO, na_folha: true, parcial: true } }) });
    const cartao = await screen.findByRole("generic", { name: "Incubação de 22/10/2026" });
    expect(within(cartao).getByText("Na folha · Em andamento")).toBeInTheDocument();
  });
});
