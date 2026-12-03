import { configure, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** N14: aba Anexos da página do navio. Só NAVIO EXEMPLO e dados fictícios (repositório público). */
configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 20000 });
afterEach(() => vi.unstubAllGlobals());

const CAB = {
  id: 7, navio: "NAVIO EXEMPLO", viagem: "999", destino: "DESTINO A", situacao: "em andamento", amostras: 3, coletadas: 1, analisadas: 0,
  revisao_atual: { id: 20, numero: 2, data_revisao: "2027-01-05", cadastrada_em: "2027-01-05T12:00:00Z", nome_arquivo: null, cadastrada_por: "Ana (teste)" },
};
const item = (campos = {}) => ({
  chave: "laudo-5", origem: "automatico", tipo: "laudo", titulo: "Laudo NFC dos tanques · folha 5", detalhe: "06/01/2027", data: "06/01/2027", situacao: "Aberto",
  anexo_id: null, baixavel: false, ...campos,
});
const PDF = item({ chave: "arquivo-3", origem: "enviado", tipo: "arquivo", titulo: "<b>relatorio</b>.pdf", detalhe: "2 KB", anexo_id: 3, baixavel: true, situacao: "" });

async function abrir(pode: string[], rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode } }),
    "GET /navios/viagens/7": () => ({ status: 200, corpo: CAB }),
    "POST /navios/viagens/7/ligar-tt": () => ({ status: 200, corpo: { ligadas: 0 } }),
    "GET /navios/viagens/7/amostras": () => ({ status: 200, corpo: { amostras: [], tt: { coletados: [], faltando: [] } } }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/navios/viagem/7"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  await userEvent.click(await screen.findByRole("tab", { name: "Anexos" }));
  return api;
}

describe("Aba Anexos (N14)", () => {
  it("lista o automático, o ligado à mão e o PDF; texto do usuário aparece como texto, nunca como HTML", async () => {
    await abrir(["ver_paginas", "registrar_coleta"], {
      "GET /navios/viagens/7/anexos": () => ({ status: 200, corpo: { limite_mb: 10, itens: [item({ link: "/laudos/nfc-tanques/5/pdf" }), item({ chave: "desvio-1000002", tipo: "desvio", origem: "manual", titulo: "Desvio 2", anexo_id: 9 }), PDF] } }),
    });
    const tabela = await screen.findByRole("table", { name: "Anexos da viagem" });
    const linhas = within(tabela).getAllByRole("row");
    expect(linhas).toHaveLength(4);
    expect(linhas[1]).toHaveTextContent("Automático");
    expect(within(linhas[1]).queryByRole("button")).toBeNull(); // o automático não se desliga
    expect(within(linhas[1]).getByRole("link", { name: "Abrir PDF" })).toHaveAttribute("href", "/laudos/nfc-tanques/5/pdf");
    expect(linhas[2]).toHaveTextContent("Ligado à mão");
    expect(linhas[3]).toHaveTextContent("<b>relatorio</b>.pdf");
    expect(tabela.querySelector("b")).toBeNull();
    expect(within(linhas[3]).getByRole("link", { name: "Baixar" })).toHaveAttribute("href", "/navios/viagens/7/anexos/3/arquivo");
  });

  it("quem só lê não vê os botões de ligar, enviar e desligar", async () => {
    await abrir(["ver_paginas"], { "GET /navios/viagens/7/anexos": () => ({ status: 200, corpo: { limite_mb: 10, itens: [PDF] } }) });
    await screen.findByRole("table", { name: "Anexos da viagem" });
    expect(screen.queryByRole("button", { name: "Ligar um desvio" })).toBeNull();
    expect(screen.queryByText("Enviar PDF")).toBeNull();
    expect(screen.queryByRole("button", { name: /Desligar/ })).toBeNull();
    expect(screen.getByRole("link", { name: "Baixar" })).toBeInTheDocument();
  });

  it("liga um desvio escolhido e desliga um anexo", async () => {
    let ligado = false;
    const api = await abrir(["ver_paginas", "registrar_coleta"], {
      "GET /navios/viagens/7/anexos": () => ({ status: 200, corpo: { limite_mb: 10, itens: ligado ? [item({ chave: "desvio-1000002", tipo: "desvio", origem: "manual", titulo: "Desvio 2", anexo_id: 9 })] : [] } }),
      "GET /navios/viagens/7/anexos/candidatos?tipo=desvio": () => ({ status: 200, corpo: [{ ...item({ chave: "desvio-1000002", tipo: "desvio", titulo: "Desvio 2", detalhe: "tanque 2P" }), ref_id: 1000002 }] }),
      "POST /navios/viagens/7/anexos/ligar": () => {
        ligado = true;
        return { status: 201, corpo: { id: 9 } };
      },
      "DELETE /navios/viagens/7/anexos/9": () => {
        ligado = false;
        return { status: 204 };
      },
    });
    expect(await screen.findByText("Nenhum anexo nesta viagem ainda.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Ligar um desvio" }));
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Desvio a ligar" }), "1000002");
    await userEvent.click(screen.getByRole("button", { name: "Ligar" }));
    expect(await screen.findByText("Desvio 2")).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /navios/viagens/7/anexos/ligar")?.corpo).toEqual({ tipo: "desvio", ref_id: 1000002 });
    await userEvent.click(screen.getByRole("button", { name: "Desligar Desvio 2" }));
    expect(await screen.findByText("Nenhum anexo nesta viagem ainda.")).toBeInTheDocument();
    expect(api.vezes("DELETE /navios/viagens/7/anexos/9")).toBe(1);
  });

  it("envia o PDF com o nome codificado e recusa arquivo grande ou que não é PDF sem chamar o servidor", async () => {
    let enviado = false;
    const api = await abrir(["ver_paginas", "registrar_coleta"], {
      "GET /navios/viagens/7/anexos": () => ({ status: 200, corpo: { limite_mb: 10, itens: enviado ? [PDF] : [] } }),
      "POST /navios/viagens/7/anexos/arquivo?nome=relat%C3%B3rio.pdf": () => {
        enviado = true;
        return { status: 201, corpo: { id: 3 } };
      },
    });
    await screen.findByText("Nenhum anexo nesta viagem ainda.");
    const entrada = screen.getByLabelText("Enviar PDF") as HTMLInputElement;
    const grande = new File([new Uint8Array(10 * 1024 * 1024 + 1)], "grande.pdf", { type: "application/pdf" });
    await userEvent.upload(entrada, grande);
    expect(await screen.findByRole("alert")).toHaveTextContent("máximo 10 MB");
    await userEvent.upload(entrada, new File(["MZ"], "programa.exe", { type: "application/pdf" }), { applyAccept: false });
    await waitFor(() => expect(screen.getByRole("alert")).toHaveTextContent("Só arquivo PDF"));
    expect(api.chamadas.some((c) => c.rota.includes("/arquivo?"))).toBe(false);
    await userEvent.upload(entrada, new File(["%PDF-1.4"], "relatório.pdf", { type: "application/pdf" }));
    expect(await screen.findByText("<b>relatorio</b>.pdf")).toBeInTheDocument();
    expect(api.vezes("POST /navios/viagens/7/anexos/arquivo?nome=relat%C3%B3rio.pdf")).toBe(1);
  });
});
