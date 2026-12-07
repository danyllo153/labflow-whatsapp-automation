import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { CartaoDeCaixa, LegendaDeCaixas, prazoDaCaixa } from "../componentes/CartaoDeCaixa";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";

const HOJE = "2026-11-29";

describe("cartão de caixa", () => {
  it("o prazo vem em palavras e em tom: perto laranja, vencido vermelho", () => {
    expect(prazoDaCaixa("2026-11-30", HOJE)).toMatchObject({ texto: "descarta amanhã", tom: "perto" });
    expect(prazoDaCaixa("2026-12-02", HOJE)).toMatchObject({ texto: "descarta em 3 dias", tom: "perto" });
    expect(prazoDaCaixa("2026-12-10", HOJE)).toMatchObject({ texto: "descarta em 11 dias", tom: "normal" });
    expect(prazoDaCaixa("2028-01-03", HOJE)).toMatchObject({ texto: "descarta em 03/01/2028", tom: "normal" });
    expect(prazoDaCaixa("2026-11-27", HOJE)).toMatchObject({ texto: "venceu há 2 dias", tom: "vencido" });
  });

  it("livre é tracejada; ocupada mostra a quantidade e o embarque; perto ganha a classe laranja", () => {
    const { rerender } = render(<CartaoDeCaixa dados={{ estado: "livre", titulo: "7" }} aoClicar={() => {}} rotuloAcessivel="Caixa 7" hoje={HOJE} />);
    expect(screen.getByRole("button", { name: "Caixa 7" })).toHaveClass("caixa-livre");
    expect(screen.getByText("livre")).toBeInTheDocument();
    rerender(
      <CartaoDeCaixa dados={{ estado: "ocupada", titulo: "8", quantidade: 3, unidade: "loads", rotulo: "NAVIO A 5", descarte: "2026-12-01" }} aoClicar={() => {}} rotuloAcessivel="Caixa 8" hoje={HOJE} />,
    );
    const b = screen.getByRole("button", { name: "Caixa 8" });
    expect(b).toHaveClass("caixa-ocupada", "caixa-perto");
    expect(b).toHaveTextContent("3 loads");
    expect(b).toHaveTextContent("NAVIO A 5");
    expect(b).toHaveTextContent("descarta em 2 dias");
  });

  it("a legenda conta livres, ocupadas, vencendo e vencidas", () => {
    render(
      <LegendaDeCaixas
        hoje={HOJE}
        itens={[{ estado: "livre" }, { estado: "livre" }, { estado: "ocupada", descarte: "2026-12-01" }, { estado: "ocupada", descarte: "2027-05-01" }, { estado: "vencida", descarte: "2026-11-01" }]}
      />,
    );
    const l = screen.getByRole("list", { name: "Legenda das caixas" });
    expect(l).toHaveTextContent("2 livres");
    expect(l).toHaveTextContent("2 ocupadas");
    expect(l).toHaveTextContent("1 vencendo em até 3 dias");
    expect(l).toHaveTextContent("1 vencidas");
  });
});

const BAG = { id: 5, coleta_id: 77, tanque: "34", data_coleta: "2026-11-10", data_descarte: "2027-11-10", situacao: "Arquivado", descartado_em: null, descartado_por: null, automatico: false, registrado_por: "Ana (teste)" };
const ARQUIVO = { sugerida_recebimento: 121, pode_gravar: true, caixas: [{ tipo: "tanque", numero: 34, familia: null, navio: null, viagem: null, itens: 1, amostras: 1, descarte_em: "2027-11-10", situacao: "Em uso", itens_vencidos: 0 }] };

function abrir(pode: string[], extras: Record<string, Parameters<typeof servidorFalso>[0][string]> = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode } }),
    "GET /arquivo": () => ({ status: 200, corpo: ARQUIVO }),
    "GET /arquivo/bags": () => ({ status: 200, corpo: { pode_gravar: true, tanques: [{ tanque: "34", bags: [BAG] }, { tanque: "35", bags: [] }] } }),
    "GET /arquivo/bags-da-caixa/34": () => ({ status: 200, corpo: [{ bag: BAG, folhas_nfc: [{ pagina_id: 9, finalizada: true }], rastreio: "/paginas/tanques-terra/77" }] }),
    "POST /arquivo/descartar-manual": () => ({ status: 200, corpo: { ok: true, previa: true, texto: "Bag do tanque 34 marcada como descartada.", dados: {} } }),
    "GET /arquivo/faixas": () => ({ status: 200, corpo: { pode_configurar: true, faixas: [{ nome: "NAVIO A", de: 901, ate: 903, caixas: 3, ocupadas: 1 }] } }),
    "PUT /arquivo/faixas": () => ({ status: 200, corpo: { ok: true, texto: "Faixa de NAVIO B (caixas 910 a 912) criada.", dados: {} } }),
    "GET /arquivo/faixas-recebimento": () => ({ status: 200, corpo: { pode_configurar: true, texto: "121 a 153", faixas: [{ de: 121, ate: 153, caixas: 33, ocupadas: 2 }] } }),
    "PUT /arquivo/faixas-recebimento": () => ({ status: 200, corpo: { ok: true, texto: "Caixas 154 a 156 são do recebimento (3 novas). Recebimento agora: 121 a 156.", dados: {} } }),
    "POST /arquivo/faixas-recebimento/remover": () => ({ status: 422, corpo: { detail: "Não dá para tirar: a(s) caixa(s) 130 tem(têm) amostra (em uso ou já descartada). Nada foi alterado." } }),
    "POST /arquivo/marcar-arquivado": () => ({ status: 200, corpo: { ok: true, texto: "Marcado como arquivado.", dados: {} } }),
    ...extras,
  });
  render(
    <MemoryRouter initialEntries={["/arquivo"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

afterEach(() => vi.unstubAllGlobals());

describe("bags dos tanques terra e faixas", () => {
  it("grade de caixas 34 a 49, a caixa abre a lista de bags, detalhe com laudo NFC e Marcar como descartada com confirmação", async () => {
    const api = abrir(["ver_paginas", "registrar_analise"]);
    await userEvent.click(await screen.findByRole("button", { name: "Tanques terra" }));
    const grade = await screen.findByRole("list", { name: "Caixas" });
    await userEvent.click(within(grade).getByRole("button", { name: "Caixa 34, Tanque terra, Em uso" }));
    const detalhe = await screen.findByRole("article", { name: "Caixa 34 · Tanque terra" });
    expect(await within(detalhe).findByRole("link", { name: /Laudo NFC/ })).toHaveAttribute("href", "/laudos/nfc-tanques/9/pdf");
    expect(within(detalhe).getByRole("link", { name: /Rastrear a coleta de/ })).toBeInTheDocument();
    await userEvent.click(within(detalhe).getByRole("button", { name: /Marcar como descartada a bag/ }));
    expect(api.chamadas.find((c) => c.rota === "POST /arquivo/descartar-manual")?.corpo).toEqual({ tipo: "tanque", numero: 34, id: 5, previa: true });
    expect(await screen.findByText("Bag do tanque 34 marcada como descartada.")).toBeInTheDocument();
  });

  it("a aba Faixas é do Admin: lista as faixas, cadastra uma nova e mostra a importação da planilha", async () => {
    const api = abrir(["ver_paginas", "registrar_analise", "configurar_turnos"]);
    await userEvent.click(await screen.findByRole("button", { name: "Faixas" }));
    expect(await screen.findByLabelText("Nome da faixa NAVIO A")).toHaveValue("NAVIO A");
    const form = screen.getByRole("form", { name: "Nova faixa" });
    await userEvent.type(within(form).getByLabelText(/Navio \(nome/), "NAVIO B");
    await userEvent.type(within(form).getByLabelText("Caixa de"), "910");
    await userEvent.type(within(form).getByLabelText("Até"), "912");
    await userEvent.click(within(form).getByRole("button", { name: "Cadastrar faixa" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /arquivo/faixas")?.corpo).toEqual({ nome: "NAVIO B", de: 910, ate: 912 });
    expect(await screen.findByText(/NAVIO B \(caixas 910 a 912\) criada/)).toBeInTheDocument();
  });

  it("as caixas do recebimento são configuráveis na aba Faixas: acrescentar vale na hora e tirar caixa com amostra mostra o aviso", async () => {
    const api = abrir(["ver_paginas", "registrar_analise", "configurar_turnos"]);
    await userEvent.click(await screen.findByRole("button", { name: "Faixas" }));
    const secao = await screen.findByRole("region", { name: "Caixas do recebimento" });
    expect(await within(secao).findByText(/Agora: 121 a 153/)).toBeInTheDocument();
    const form = within(secao).getByRole("form", { name: "Acrescentar caixas do recebimento" });
    await userEvent.type(within(form).getByLabelText("Caixa de"), "154");
    await userEvent.type(within(form).getByLabelText("Até"), "156");
    await userEvent.click(within(form).getByRole("button", { name: "Acrescentar ao recebimento" }));
    expect(api.chamadas.find((c) => c.rota === "PUT /arquivo/faixas-recebimento")?.corpo).toEqual({ de: 154, ate: 156 });
    expect(await within(secao).findByText(/Recebimento agora: 121 a 156/)).toBeInTheDocument();

    await userEvent.click(within(secao).getByRole("button", { name: "Tirar as caixas 121 a 153 do recebimento" }));
    await userEvent.click(within(secao).getByRole("button", { name: "Confirmar tirar as caixas 121 a 153 do recebimento" }));
    expect(api.chamadas.find((c) => c.rota === "POST /arquivo/faixas-recebimento/remover")?.corpo).toEqual({ de: 121, ate: 153 });
    expect(await within(secao).findByRole("alert")).toHaveTextContent("caixa(s) 130 tem(têm) amostra");
  });

  it("a bag nasce pendente para arquivar e só vira arquivada quando alguém marca (grava quem e quando)", async () => {
    const pendente = { ...BAG, pendente_arquivar: true, arquivado_por: null, arquivado_em: null };
    const api = abrir(["ver_paginas", "registrar_analise"], {
      "GET /arquivo/bags-da-caixa/34": () => ({ status: 200, corpo: [{ bag: pendente, folhas_nfc: [], rastreio: "/paginas/tanques-terra/77" }] }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanques terra" }));
    const grade = await screen.findByRole("list", { name: "Caixas" });
    await userEvent.click(within(grade).getByRole("button", { name: "Caixa 34, Tanque terra, Em uso" }));
    const detalhe = await screen.findByRole("article", { name: "Caixa 34 · Tanque terra" });
    expect(await within(detalhe).findByText("Pendente para arquivar")).toBeInTheDocument();
    await userEvent.click(within(detalhe).getByRole("button", { name: /Marcar como arquivada a bag/ }));
    expect(api.chamadas.find((c) => c.rota === "POST /arquivo/marcar-arquivado")?.corpo).toEqual({ item: "bag", ref_id: 5 });
  });

  it("a bag já marcada mostra quem e quando arquivou e não oferece marcar de novo", async () => {
    const marcada = { ...BAG, pendente_arquivar: false, arquivado_por: "Ana (teste)", arquivado_em: "02/12/2026 09:30" };
    abrir(["ver_paginas", "registrar_analise"], {
      "GET /arquivo/bags-da-caixa/34": () => ({ status: 200, corpo: [{ bag: marcada, folhas_nfc: [], rastreio: "/paginas/tanques-terra/77" }] }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Tanques terra" }));
    const grade = await screen.findByRole("list", { name: "Caixas" });
    await userEvent.click(within(grade).getByRole("button", { name: "Caixa 34, Tanque terra, Em uso" }));
    const detalhe = await screen.findByRole("article", { name: "Caixa 34 · Tanque terra" });
    expect(await within(detalhe).findByText(/por Ana \(teste\) em 02\/12\/2026 09:30/)).toBeInTheDocument();
    expect(within(detalhe).queryByRole("button", { name: /Marcar como arquivada a bag/ })).toBeNull();
  });

  it("abrir a caixa pede o detalhe das bags numa chamada só (não uma por bag)", async () => {
    const api = abrir(["ver_paginas"]);
    await userEvent.click(await screen.findByRole("button", { name: "Tanques terra" }));
    const grade = await screen.findByRole("list", { name: "Caixas" });
    await userEvent.click(within(grade).getByRole("button", { name: "Caixa 34, Tanque terra, Em uso" }));
    await screen.findByRole("article", { name: "Caixa 34 · Tanque terra" });
    const pedidas = api.chamadas.map((c) => c.rota).filter((r) => r.startsWith("GET /arquivo/bags"));
    expect(pedidas.filter((r) => r === "GET /arquivo/bags-da-caixa/34")).toHaveLength(1);
    expect(pedidas.some((r) => /^GET \/arquivo\/bags\/\d+$/.test(r))).toBe(false);
  });

  it("quem não é Admin não vê a aba Faixas", async () => {
    abrir(["ver_paginas", "registrar_analise"]);
    await screen.findByRole("button", { name: "Navios" });
    expect(screen.queryByRole("button", { name: "Faixas" })).toBeNull();
  });

describe("CT-B2c: Faixas (S12 e dica)", () => {
  it("explica o que é faixa e Enter numa linha mudada salva a faixa uma vez; Esc não apaga o digitado", async () => {
    const api = abrir(["ver_paginas", "registrar_analise", "configurar_turnos"]);
    await userEvent.click(await screen.findByRole("button", { name: "Faixas" }));
    expect(await screen.findByText(/intervalo de caixas/)).toBeInTheDocument();
    const ate = await screen.findByLabelText("Última caixa de NAVIO A");
    await userEvent.clear(ate);
    await userEvent.type(ate, "905");
    await userEvent.keyboard("{Escape}");
    expect(ate).toHaveValue("905");
    await userEvent.keyboard("{Enter}");
    const puts = api.chamadas.filter((c) => c.rota === "PUT /arquivo/faixas");
    expect(puts).toHaveLength(1);
    expect(puts[0].corpo).toEqual({ nome: "NAVIO A", de: 901, ate: 905, nome_antigo: "NAVIO A" });
  });
});
});
