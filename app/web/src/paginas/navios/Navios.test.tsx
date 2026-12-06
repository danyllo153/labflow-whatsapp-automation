import { configure, fireEvent, render, screen, waitFor, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../../App";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { ProvedorDeSessao } from "../../sessao";
import { ANA, servidorFalso } from "../../testes-servidor";

/** N06/N07/N15: só "NAVIO EXEMPLO", DESTINO A e DESTINO B (repositório público). */

const viagem = (campos = {}) => ({
  id: 7, navio_id: 1, navio: "NAVIO EXEMPLO", navio_ativo: true, viagem: "999", destino: "DESTINO A", situacao: "em andamento",
  revisao: 2, data_revisao: "2027-01-05", amostras: 10, coletadas: 4, analisadas: 2, ...campos,
});
const destino = (campos = {}) => ({ id: 1, nome: "DESTINO A", cor: "#2e9e5b", grupo: "EUA", tab_individual: false, ativo: true, exige_howard: true, ...campos });
const tanque = (campos = {}) => ({
  tq_navio: "9C", ton: 900, loads: ["90.001"], item: "2001", itens: ["2001"], tts: ["11"], destino: "DESTINO-A", destino_id: null, fase: 1, linha: "L08",
  origens: ["ORI"], vazio: false, posicao: null, ...campos,
});
const leitura = (campos = {}) => ({
  navio_lido: "NAVIO EXEMPLO", navio_id: 1, viagem: "999", viagem_existente: null, data: "2027-01-05", numero: 2,
  tanques: [tanque(), tanque({ tq_navio: "2P", ton: 1200, item: "129", tts: ["36"], destino: "DESTINO-B" })], avisos: [], ...campos,
});
const montagem = (campos = {}) => ({
  tanques: [
    { codigo: "9C", vazio: false, produto: "FCOJ", ton: 900, item: "2001", tts: ["11"], destino: "DESTINO A", destino_id: 1, destino_cor: "#2e9e5b", extras: ["Coliformes", "Howard"], amostras: [1, 2, 3, 4, 5].map((n) => ({ analise: "Normal", numero: n, total: 5 })) },
    { codigo: "2P", vazio: false, produto: "NFC", ton: 1200, item: "129", tts: ["36"], destino: "DESTINO B", destino_id: 2, destino_cor: "#d9534f", extras: [], amostras: [{ analise: "Normal", numero: 1, total: 1 }, { analise: "Stress", numero: 1, total: 1 }] },
  ],
  total_amostras: 7, tt: { coletados: [], faltando: [{ tt: "11", tanques: ["9C"] }, { tt: "36", tanques: ["2P"] }] },
  compostas_sugeridas: [["9C", "2P"]], destinos_desconhecidos: [], avisos: [], ...campos,
});

const PODE = ["ver_paginas", "registrar_coleta"];

function abrir(rotas: Parameters<typeof servidorFalso>[0] = {}, caminho = "/navios", pode = PODE) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: { ...ANA, pode } }),
    "GET /navios/viagens": () => ({ status: 200, corpo: [viagem(), viagem({ id: 8, viagem: "12", situacao: "encerrada", coletadas: 10, analisadas: 10 })] }),
    "GET /navios/viagens?so_andamento=true": () => ({ status: 200, corpo: [viagem()] }),
    "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
    "GET /navios/destinos": () => ({ status: 200, corpo: [destino(), destino({ id: 2, nome: "DESTINO B", cor: "#d9534f", grupo: null, tab_individual: true, exige_howard: false })] }),
    "GET /navios/viagens?navio_id=1": () => ({ status: 200, corpo: [viagem({ id: 9, viagem: "5" })] }),
    "POST /navios/revisao/montar": () => ({ status: 200, corpo: montagem() }),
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

// Máquina carregada (vitest completo em paralelo): esperas de findBy/waitFor e o tempo do teste mais folgados, sem mudar o que se confere.
configure({ asyncUtilTimeout: 5000 });
vi.setConfig({ testTimeout: 20000 });

afterEach(() => vi.unstubAllGlobals());

describe("Aba Navios (N06)", () => {
  it("mostra um cartão por viagem com barras e os botões Nossos navios e Destinos", async () => {
    abrir();
    const cartao = await screen.findByRole("article", { name: "Navio NAVIO EXEMPLO viagem 999" });
    expect(cartao).toHaveTextContent("Em andamento");
    expect(cartao).not.toHaveTextContent("Destino:"); // destino é por tanque, nunca da viagem inteira
    expect(cartao).toHaveTextContent("Revisão 2 de 05/01/2027");
    expect(cartao).toHaveTextContent("4 de 10 coletadas");
    expect(cartao).toHaveTextContent("2 de 10 analisadas");
    // V5: a barra mostra o número (4 de 10 = 40%, 2 de 10 = 20%)
    expect(cartao).toHaveTextContent("40%");
    expect(cartao).toHaveTextContent("20%");
    expect(screen.getByRole("link", { name: "Nossos navios" })).toHaveClass("botao-simples"); // D8: só botões, sem link solto
    expect(screen.getByRole("link", { name: "Destinos" })).toHaveClass("botao-simples");
    expect(screen.getByRole("article", { name: "Navio NAVIO EXEMPLO viagem 12" })).toHaveTextContent("Encerrada");
    expect(screen.getByRole("link", { name: "Nossos navios" })).toHaveAttribute("href", "/navios/nossos");
    expect(screen.getByRole("link", { name: "Destinos" })).toHaveAttribute("href", "/navios/destinos");
  });

  it("S10: o cartão mostra a próxima ação que veio do servidor, só como texto", async () => {
    abrir({
      "GET /navios/viagens": () => ({ status: 200, corpo: [viagem({ proxima_acao: "faltam 6 coletas" }), viagem({ id: 8, viagem: "12", proxima_acao: "<b>Concluída</b>" })] }),
    });
    const cartao = await screen.findByRole("article", { name: "Navio NAVIO EXEMPLO viagem 999" });
    expect(cartao).toHaveTextContent("Próxima ação: faltam 6 coletas");
    const outro = screen.getByRole("article", { name: "Navio NAVIO EXEMPLO viagem 12" });
    expect(outro).toHaveTextContent("<b>Concluída</b>"); // texto, nunca HTML
    expect(outro.querySelector("b")).toBeNull();
  });

  it("S10: o cartão mostra o teste que falta numa composta (TAB 1x1, Coliformes, Howard) como texto", async () => {
    abrir({
      "GET /navios/viagens": () => ({
        status: 200,
        corpo: [viagem({ proxima_acao: "Falta TAB da composta #2 (+3)" }), viagem({ id: 8, viagem: "12", proxima_acao: "Falta Howard da composta #<i>1</i>" })],
      }),
    });
    const cartao = await screen.findByRole("article", { name: "Navio NAVIO EXEMPLO viagem 999" });
    expect(cartao).toHaveTextContent("Próxima ação: Falta TAB da composta #2 (+3)");
    const outro = screen.getByRole("article", { name: "Navio NAVIO EXEMPLO viagem 12" });
    expect(outro).toHaveTextContent("Falta Howard da composta #<i>1</i>");
    expect(outro.querySelector("i")).toBeNull();
  });

  it("o filtro Em andamento pede só as viagens em andamento", async () => {
    const api = abrir();
    await screen.findByRole("article", { name: "Navio NAVIO EXEMPLO viagem 12" });
    await userEvent.click(screen.getByRole("button", { name: "Em andamento" }));
    await waitFor(() => expect(screen.queryByRole("article", { name: "Navio NAVIO EXEMPLO viagem 12" })).not.toBeInTheDocument());
    expect(api.vezes("GET /navios/viagens?so_andamento=true")).toBe(1);
  });

  it("colar o texto mostra a prévia editável e Criar navio grava de uma vez", async () => {
    const api = abrir({
      "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura() }),
      "POST /navios/viagens": () => ({ status: 201, corpo: { viagem_id: 7, navio_id: 1, tanques: 2, amostras: 7 } }),
      "GET /navios/viagens/7": () => ({ status: 200, corpo: { id: 7, navio: "NAVIO EXEMPLO", viagem: "999", destino: null, situacao: "em andamento", amostras: 7, coletadas: 0, analisadas: 0, revisao_atual: null } }),
      "GET /navios/viagens/7/amostras": () => ({ status: 200, corpo: { amostras: [], tt: { coletados: [], faltando: [] } } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    const janela = screen.getByRole("dialog", { name: "Novo navio" });
    fireEvent.change(within(janela).getByLabelText("Texto da revisão"), { target: { value: "NAVIO EXEMPLO 999 ..." } });
    await userEvent.click(within(janela).getByRole("button", { name: "Ler o texto" }));
    expect(api.chamadas.find((c) => c.rota === "POST /navios/revisao/ler")?.corpo).toEqual({ texto: "NAVIO EXEMPLO 999 ..." });
    // prévia: cabeçalho, tabela de tanques e pré-montagem por destino
    expect(await within(janela).findByLabelText("Revisão nº")).toHaveValue(2);
    expect(within(janela).getByLabelText("Viagem")).toHaveValue("999");
    expect(within(janela).getByLabelText("Data da revisão")).toHaveValue("2027-01-05");
    expect(within(janela).getByLabelText("Navio")).toHaveDisplayValue("NAVIO EXEMPLO");
    await within(janela).findByText("5 Normal");
    expect(within(janela).getByText("Howard")).toBeInTheDocument();
    expect(within(janela).getByText("Pré-montagem: 7 amostras")).toBeInTheDocument();
    // editar toneladas refaz a montagem sem gravar
    const antes = api.vezes("POST /navios/revisao/montar");
    fireEvent.change(within(janela).getByLabelText("Toneladas do tanque 9C"), { target: { value: "150" } });
    await waitFor(() => expect(api.vezes("POST /navios/revisao/montar")).toBeGreaterThan(antes));
    expect(api.vezes("POST /navios/viagens")).toBe(0);
    // adicionar tanque deixa a linha em branco e trava o Confirmar até o nome
    await userEvent.click(within(janela).getByRole("button", { name: "Adicionar tanque" }));
    expect(within(janela).getByRole("button", { name: "Criar navio e montar amostras" })).toBeDisabled();
    await userEvent.type(within(janela).getByLabelText("Tanque da linha 3"), "3P");
    const confirmar = within(janela).getByRole("button", { name: "Criar navio e montar amostras" });
    await waitFor(() => expect(confirmar).toBeEnabled());
    await userEvent.click(confirmar);
    const corpo = api.chamadas.find((c) => c.rota === "POST /navios/viagens")?.corpo;
    expect(corpo).toMatchObject({ navio_id: 1, viagem: "999", numero: 2, data: "2027-01-05", navio_nome: null });
    expect(corpo.tanques.map((t: { tq_navio: string }) => t.tq_navio)).toEqual(["9C", "2P", "3P"]);
    expect(corpo.tanques[0].ton).toBe(150);
    // waitFor: a página do navio pode redesenhar ao terminar de carregar; o que importa é o cabeçalho ficar na tela
    await waitFor(() => expect(screen.getByRole("heading", { name: "NAVIO EXEMPLO · viagem 999" })).toBeInTheDocument());
  });

  it("nome combinado, Empty, vários itens, TT e posição do PDF seguem intactos até o Confirmar", async () => {
    const posicao = { pagina: 0, x: 40, y: 700, largura: 30, altura: 10 };
    const api = abrir({
      "POST /navios/revisao/ler": () => ({
        status: 200,
        corpo: leitura({
          tanques: [
            tanque({ tq_navio: "2PF/2PA", item: "2548", itens: ["2548 SCL", "2748 SCL"], tts: ["15", "16"], loads: ["1", "2", "3"], origens: ["COM", "COL"], destino: null, posicao }),
            tanque({ tq_navio: "OC/OP/OS", vazio: true, ton: null, item: null, itens: [], tts: [], loads: [], destino: null, posicao }),
          ],
        }),
      }),
      "POST /navios/viagens": () => ({ status: 201, corpo: { viagem_id: 7, navio_id: 1, tanques: 2, amostras: 0 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.change(screen.getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(screen.getByRole("button", { name: "Ler o texto" }));
    expect(await screen.findByLabelText("Item do tanque 2PF/2PA")).toHaveValue("2548 SCL / 2748 SCL");
    expect(screen.getByLabelText("TT do tanque 2PF/2PA")).toHaveValue("15, 16");
    await waitFor(() => expect(screen.getByRole("button", { name: "Criar navio e montar amostras" })).toBeEnabled());
    await userEvent.click(screen.getByRole("button", { name: "Criar navio e montar amostras" }));
    const corpo = api.chamadas.find((c) => c.rota === "POST /navios/viagens")?.corpo;
    expect(corpo.tanques[0]).toMatchObject({ tq_navio: "2PF/2PA", item: "2548", itens: ["2548 SCL", "2748 SCL"], tts: ["15", "16"], loads: ["1", "2", "3"], origens: ["COM", "COL"], posicao });
    expect(corpo.tanques[1]).toMatchObject({ tq_navio: "OC/OP/OS", vazio: true, posicao });
  });

  it("arrastar o PDF manda o arquivo para ler (sem gravar nada) e aceita só PDF ou .docx", async () => {
    const api = abrir({ "POST /navios/revisao/ler-arquivo": () => ({ status: 200, corpo: leitura({ navio_id: null }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    const zona = screen.getByTestId("zona-soltar");
    fireEvent.drop(zona, { dataTransfer: { files: [new File(["x"], "revisao.txt", { type: "text/plain" })] } });
    expect(await screen.findByText("Só PDF ou .docx.")).toBeInTheDocument();
    fireEvent.drop(zona, { dataTransfer: { files: [new File(["%PDF-1.4"], "revisao.pdf", { type: "application/pdf" })] } });
    expect(await screen.findByLabelText("Revisão nº")).toHaveValue(2);
    expect(api.vezes("POST /navios/revisao/ler-arquivo")).toBe(1);
    expect(screen.getByText("Arquivo: revisao.pdf")).toBeInTheDocument();
    // navio fora da lista: a prévia oferece criar o navio novo
    expect(screen.getByLabelText("Navio")).toHaveDisplayValue("Criar navio novo");
    expect(screen.getByLabelText("Nome do navio novo")).toHaveValue("NAVIO EXEMPLO");
    expect(api.vezes("POST /navios/viagens")).toBe(0);
  });

  it("nome de navio novo terminado em número mostra o aviso antes de enviar e trava o Confirmar", async () => {
    abrir({ "POST /navios/revisao/ler-arquivo": () => ({ status: 200, corpo: leitura({ navio_id: null }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.drop(screen.getByTestId("zona-soltar"), { dataTransfer: { files: [new File(["%PDF-1.4"], "revisao.pdf", { type: "application/pdf" })] } });
    const nome = await screen.findByLabelText(/Nome do navio novo/);
    await userEvent.clear(nome);
    await userEvent.type(nome, "NAVIO Y 114");
    expect(await screen.findByRole("alert")).toHaveTextContent("O nome do navio não leva a viagem: escolha o navio da lista e digite a viagem no campo Viagem.");
    expect(screen.getByRole("button", { name: /Confirmar|Criar navio e montar/ })).toBeDisabled();
  });

  it("destino fora do cadastro trava o Confirmar até cadastrar com cor e regras", async () => {
    const api = abrir({
      "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ tanques: [tanque({ destino: "DESTINO X" })] }) }),
      "POST /navios/viagens": () => ({ status: 201, corpo: { viagem_id: 7, navio_id: 1, tanques: 1, amostras: 5 } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.change(screen.getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(screen.getByRole("button", { name: "Ler o texto" }));
    const painel = await screen.findByRole("region", { name: "Destino DESTINO X fora do cadastro" });
    const confirmar = screen.getByRole("button", { name: "Criar navio e montar amostras" });
    expect(confirmar).toBeDisabled();
    await userEvent.click(within(painel).getByLabelText("Cadastrar DESTINO X agora"));
    await userEvent.click(within(painel).getByRole("button", { name: "Cor #2f6fd0 para DESTINO X" }));
    await userEvent.type(within(painel).getByLabelText("Grupo/país (EUA faz Howard)"), "EUA");
    await waitFor(() => expect(confirmar).toBeEnabled());
    await userEvent.click(confirmar);
    const corpo = api.chamadas.find((c) => c.rota === "POST /navios/viagens")?.corpo;
    expect(corpo.novos_destinos).toEqual([{ nome: "DESTINO X", cor: "#2f6fd0", grupo: "EUA", tab_individual: false }]);
  });

  it("escolher um destino do cadastro troca o nome nos tanques e libera o Confirmar", async () => {
    abrir({ "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ tanques: [tanque({ destino: "DESTINO X" })] }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.change(screen.getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(screen.getByRole("button", { name: "Ler o texto" }));
    const painel = await screen.findByRole("region", { name: "Destino DESTINO X fora do cadastro" });
    await userEvent.selectOptions(within(painel).getByLabelText("Usar um destino do cadastro"), "DESTINO B");
    await waitFor(() => expect(screen.queryByRole("region", { name: "Destino DESTINO X fora do cadastro" })).not.toBeInTheDocument());
    await waitFor(() => expect(screen.getByRole("button", { name: "Criar navio e montar amostras" })).toBeEnabled());
  });

  it("mesma viagem: diz que já existe e manda subir como nova revisão (sem poder criar)", async () => {
    abrir({ "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ viagem_existente: { id: 7, situacao: "em andamento" } }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.change(screen.getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(screen.getByRole("button", { name: "Ler o texto" }));
    const aviso = await screen.findByText(/Essa viagem já existe para o navio: suba como nova revisão/);
    expect(within(aviso).getByRole("link", { name: "página do navio" })).toHaveAttribute("href", "/navios/viagem/7");
    expect(screen.getByRole("button", { name: "Criar navio e montar amostras" })).toBeDisabled();
  });

  it("texto de PDF com tags aparece como texto, nunca como HTML", async () => {
    abrir({ "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ avisos: ["<img src=x onerror=alert(1)>"], navio_lido: "<b>NAVIO</b>" }) }) });
    await userEvent.click(await screen.findByRole("button", { name: "Novo navio" }));
    fireEvent.change(screen.getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(screen.getByRole("button", { name: "Ler o texto" }));
    expect(await screen.findByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(document.querySelector("img")).toBeNull();
  });

  it("sem permissão de escrever não aparece o Novo navio (ler continua liberado)", async () => {
    abrir({}, "/navios", ["ver_paginas"]);
    await screen.findByRole("article", { name: "Navio NAVIO EXEMPLO viagem 999" });
    expect(screen.queryByRole("button", { name: "Novo navio" })).not.toBeInTheDocument();
  });
});

describe("Seletor navio + viagem", () => {
  it("soComRevisao pede só navios atracados e só as viagens com revisão", async () => {
    const api = servidorFalso({
      "GET /navios?so_ativos=true&so_com_revisao=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true&so_com_revisao=true": () => ({ status: 200, corpo: [viagem()] }),
    });
    render(<SeletorNavioViagem soComRevisao valor={null} onChange={vi.fn()} />);
    await userEvent.selectOptions(await screen.findByLabelText("Navio"), "NAVIO EXEMPLO");
    expect(await screen.findByRole("option", { name: "999" })).toBeInTheDocument();
    expect(api.chamadas.map((c) => c.rota)).toEqual([
      "GET /navios?so_ativos=true&so_com_revisao=true",
      "GET /navios/viagens?navio_id=1&so_andamento=true&so_com_revisao=true",
    ]);
  });

  it("escolhe o navio da lista, depois a viagem, e devolve a viagem", async () => {
    servidorFalso({
      "GET /navios?so_ativos=true": () => ({ status: 200, corpo: [{ id: 1, nome: "NAVIO EXEMPLO", ativo: true }] }),
      "GET /navios/viagens?navio_id=1&so_andamento=true": () => ({ status: 200, corpo: [viagem()] }),
    });
    const aoMudar = vi.fn();
    render(<SeletorNavioViagem valor={null} onChange={aoMudar} />);
    expect(screen.getByLabelText("Viagem")).toBeDisabled();
    await userEvent.selectOptions(await screen.findByLabelText("Navio"), "NAVIO EXEMPLO");
    await userEvent.selectOptions(await screen.findByRole("combobox", { name: "Viagem" }), "999");
    expect(aoMudar).toHaveBeenLastCalledWith(expect.objectContaining({ id: 7, viagem: "999" }));
  });
});

const AM = (campos = {}) => ({
  id: 1, tanque: "9C", analise: "Normal", numero: 1, total: 5, produto: "FCOJ", ton: 900, item: "2001", loads: ["90.001"], tt: "11", origem: "FAZENDA TESTE", fase: 1, linha: null, destino: "DESTINO A",
  destino_cor: "#2e9e5b", data_coleta: null, situacao: "Falta coletar", fora_da_revisao_atual: false, extras: ["Coliformes", "Howard"], ...campos,
});

const CAB = { id: 7, navio: "NAVIO EXEMPLO", viagem: "999", destino: "DESTINO A", situacao: "em andamento", amostras: 3, coletadas: 1, analisadas: 0,
  revisao_atual: { id: 20, numero: 2, data_revisao: "2027-01-05", cadastrada_em: "2027-01-05T12:00:00Z", nome_arquivo: "revisao.pdf", cadastrada_por: "Ana (teste)" } };

function abrirPagina(rotas: Parameters<typeof servidorFalso>[0] = {}) {
  return abrir(
    {
      "GET /navios/viagens/7": () => ({ status: 200, corpo: CAB }),
      "POST /navios/viagens/7/ligar-tt": () => ({ status: 200, corpo: { ligadas: 0 } }),
      "GET /navios/viagens/7/amostras": () => ({
        status: 200,
        corpo: {
          amostras: [AM(), AM({ id: 2, numero: 2, extras: [] }), AM({ id: 3, tanque: "2S", analise: "Stress", total: 1, produto: "NFC", item: "129", tt: "36", destino: "DESTINO B", destino_cor: "#d9534f", extras: [], situacao: "Fora da revisão atual", fora_da_revisao_atual: true })],
          tt: { coletados: [{ tt: "36", tipo: "previa", id: 3, tanques: ["2P", "2S"], data: "2027-01-04" }], faltando: [{ tt: "11", tanques: ["9C"] }] },
        },
      }),
      ...rotas,
    },
    "/navios/viagem/7",
  );
}

describe("Página do navio (N07)", () => {
  it("Gerar contra amostra chama o passo e conta o que foi criado e ajustado (P36)", async () => {
    const api = abrirPagina({
      "POST /navios/viagens/7/contra-amostra": () => ({ status: 200, corpo: { ok: true, criadas: 3, ajustadas: 1, fora: 0, linhas: 4, caixa: 931, sem_caixa: false } }),
    });
    await userEvent.click(await screen.findByRole("button", { name: "Gerar contra amostra" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Contra amostra: 3 linhas criadas, 1 ajustada. Caixa 931.");
    expect(api.vezes("POST /navios/viagens/7/contra-amostra")).toBe(1);
  });

  it("Gerar contra amostra mostra o recado do servidor se ele recusar (P36)", async () => {
    const api = abrirPagina({
      "POST /navios/viagens/7/contra-amostra": () => ({ status: 409, corpo: { detail: "A caixa do navio já foi descartada." } }),
    });
    expect(await screen.findByRole("heading", { name: "NAVIO EXEMPLO · viagem 999" })).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Gerar contra amostra" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A caixa do navio já foi descartada.");
    expect(api.vezes("POST /navios/viagens/7/contra-amostra")).toBe(1);
  });

  it("mostra cabeçalho navio + viagem e a aba Amostras com TT coletados × faltando", async () => {
    const api = abrirPagina();
    expect(await screen.findByRole("heading", { name: "NAVIO EXEMPLO · viagem 999" })).toBeInTheDocument();
    expect(api.vezes("POST /navios/viagens/7/ligar-tt")).toBe(1);
    const tabela = await screen.findByRole("table", { name: "Amostras da viagem" });
    const linhas = within(tabela).getAllByRole("row");
    expect(linhas[1]).toHaveTextContent("9C");
    expect(linhas[1]).toHaveTextContent("1 de 5");
    expect(linhas[1]).toHaveTextContent("Coliformes");
    expect(linhas[1]).toHaveTextContent("Howard");
    expect(linhas[3]).toHaveTextContent("Fora da revisão atual");
    const quadro = screen.getByRole("region", { name: "TT da revisão" });
    expect(quadro).toHaveTextContent("TT 36 (prévia, 04/01/2027) enche 2P, 2S");
    expect(quadro).toHaveTextContent("Faltando: TT 11 (9C)");
    expect(screen.getAllByRole("tab").map((a) => a.textContent)).toEqual(["Amostras", "Revisões", "Histórico", "Planta", "Anexos", "Previsão de análise"]);
  });

  it("aba Revisões: atual e antiga, e a nova revisão mostra entra, sai e muda antes de confirmar", async () => {
    const api = abrirPagina({
      "GET /navios/viagens/7/revisoes": () => ({
        status: 200,
        corpo: [
          { id: 20, numero: 2, data_revisao: "2027-01-05", atual: true, cadastrada_em: "2027-01-05T12:00:00Z", cadastrada_por: "Ana (teste)", nome_arquivo: null, tanques: [{ codigo: "9C", produto: "FCOJ", ton: 900, loads: [], item: "2001", tt: "11", destino: "DESTINO A", destino_cor: "#2e9e5b" }] },
          { id: 10, numero: 1, data_revisao: "2027-01-02", atual: false, cadastrada_em: "2027-01-02T12:00:00Z", cadastrada_por: "Ana (teste)", nome_arquivo: null, tanques: [] },
        ],
      }),
      "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ numero: 3, viagem_existente: { id: 7, situacao: "em andamento" } }) }),
      "POST /navios/revisao/montar": () => ({
        status: 200,
        corpo: montagem({ comparacao: { numero_atual: 2, entram: ["3P"], saem: ["2S"], saem_com_coleta: ["2S"], mudam: [{ tanque: "9C", campos: { toneladas: [900, 700] } }] } }),
      }),
      "POST /navios/viagens/7/revisoes/3/sobrescrever-previa": () => ({ status: 200, corpo: { existe: false, numero: 3, atual: false, coletas: 0, sem_tanque: [] } }),
      "POST /navios/viagens/7/revisoes": () => ({ status: 201, corpo: { viagem_id: 7, numero: 3, amostras_fora_da_revisao: 2 } }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Revisões" }));
    expect(await screen.findByRole("region", { name: "Revisão 2" })).toHaveTextContent("Atual");
    expect(screen.getByRole("region", { name: "Revisão 1" })).toHaveTextContent("Antiga");
    await userEvent.click(screen.getByRole("button", { name: "Nova revisão" }));
    const janela = await screen.findByRole("dialog", { name: "Nova revisão" });
    fireEvent.change(within(janela).getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(within(janela).getByRole("button", { name: "Ler o texto" }));
    const mudancas = await within(janela).findByRole("region", { name: "O que muda na revisão" });
    expect(mudancas).toHaveTextContent("Entram: 3P");
    expect(mudancas).toHaveTextContent("Saem: 2S");
    expect(mudancas).toHaveTextContent('2S: já coletado, fica como "fora da revisão atual"');
    expect(mudancas).toHaveTextContent("9C: toneladas 900 → 700");
    expect(api.vezes("POST /navios/viagens/7/revisoes")).toBe(0);
    await userEvent.click(within(janela).getByRole("button", { name: "Salvar como revisão atual" }));
    expect(api.chamadas.find((c) => c.rota === "POST /navios/viagens/7/revisoes")?.corpo).toMatchObject({ numero: 3, data: "2027-01-05" });
    await waitFor(() => expect(screen.queryByRole("dialog", { name: "Nova revisão" })).not.toBeInTheDocument());
  });

  const REVISOES = [
    { id: 20, numero: 2, data_revisao: "2027-01-05", atual: true, cadastrada_em: "2027-01-05T12:00:00Z", cadastrada_por: "Ana (teste)", nome_arquivo: null, coletas: 0, pode_excluir: true, tanques: [] },
    { id: 10, numero: 1, data_revisao: "2027-01-02", atual: false, cadastrada_em: "2027-01-02T12:00:00Z", cadastrada_por: "Ana (teste)", nome_arquivo: null, coletas: 0, pode_excluir: true, tanques: [] },
  ];

  it("número de revisão que já existe: pergunta se quer sobrescrever, avisa das coletas e só então grava", async () => {
    const api = abrirPagina({
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: REVISOES }),
      "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ numero: 2, viagem_existente: { id: 7, situacao: "em andamento" } }) }),
      "POST /navios/revisao/montar": () => ({ status: 200, corpo: montagem() }),
      "POST /navios/viagens/7/revisoes/2/sobrescrever-previa": () => ({ status: 200, corpo: { existe: true, numero: 2, atual: true, coletas: 3, sem_tanque: ["2S"] } }),
      "POST /navios/viagens/7/revisoes": () => ({ status: 201, corpo: { viagem_id: 7, numero: 2, amostras_fora_da_revisao: 1, sobrescrita: true } }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Revisões" }));
    await userEvent.click(await screen.findByRole("button", { name: "Nova revisão" }));
    const janela = await screen.findByRole("dialog", { name: "Nova revisão" });
    fireEvent.change(within(janela).getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(within(janela).getByRole("button", { name: "Ler o texto" }));
    await userEvent.click(await within(janela).findByRole("button", { name: "Salvar como revisão atual" }));
    const pergunta = await within(janela).findByRole("alertdialog", { name: "Sobrescrever revisão" });
    expect(pergunta).toHaveTextContent("A revisão 2 já existe nesta viagem. Deseja sobrescrever a atual?");
    expect(pergunta).toHaveTextContent("existem 3 amostras coletadas");
    expect(pergunta).toHaveTextContent("2S");
    expect(api.vezes("POST /navios/viagens/7/revisoes")).toBe(0); // nada gravado antes do "sim"
    await userEvent.click(within(pergunta).getByRole("button", { name: "Sim, sobrescrever e manter as coletas" }));
    expect(api.chamadas.find((c) => c.rota === "POST /navios/viagens/7/revisoes")?.corpo).toMatchObject({ numero: 2, sobrescrever: true });
  });

  it("responder Não à pergunta de sobrescrever não grava", async () => {
    const api = abrirPagina({
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: REVISOES }),
      "POST /navios/revisao/ler": () => ({ status: 200, corpo: leitura({ numero: 2, viagem_existente: { id: 7, situacao: "em andamento" } }) }),
      "POST /navios/revisao/montar": () => ({ status: 200, corpo: montagem() }),
      "POST /navios/viagens/7/revisoes/2/sobrescrever-previa": () => ({ status: 200, corpo: { existe: true, numero: 2, atual: true, coletas: 0, sem_tanque: [] } }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Revisões" }));
    await userEvent.click(await screen.findByRole("button", { name: "Nova revisão" }));
    const janela = await screen.findByRole("dialog", { name: "Nova revisão" });
    fireEvent.change(within(janela).getByLabelText("Texto da revisão"), { target: { value: "x" } });
    await userEvent.click(within(janela).getByRole("button", { name: "Ler o texto" }));
    await userEvent.click(await within(janela).findByRole("button", { name: "Salvar como revisão atual" }));
    const pergunta = await within(janela).findByRole("alertdialog", { name: "Sobrescrever revisão" });
    await userEvent.click(within(pergunta).getByRole("button", { name: "Não" }));
    expect(within(janela).queryByRole("alertdialog", { name: "Sobrescrever revisão" })).not.toBeInTheDocument();
    expect(api.vezes("POST /navios/viagens/7/revisoes")).toBe(0);
  });

  it("Excluir revisão pede confirmação e só então chama DELETE", async () => {
    const api = abrirPagina({
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: REVISOES }),
      "DELETE /navios/viagens/7/revisoes/1": () => ({ status: 200, corpo: { viagem_id: 7, numero: 1, atual_agora: null } }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Revisões" }));
    await userEvent.click(await screen.findByRole("button", { name: "Excluir revisão 1" }));
    expect(api.vezes("DELETE /navios/viagens/7/revisoes/1")).toBe(0);
    const conf = screen.getByRole("alertdialog", { name: "Confirmar exclusão da revisão 1" });
    expect(conf).toHaveTextContent("a revisão atual não muda");
    await userEvent.click(within(conf).getByRole("button", { name: "Sim, excluir" }));
    await waitFor(() => expect(api.vezes("DELETE /navios/viagens/7/revisoes/1")).toBe(1));
  });

  it("Excluir revisão atual com coletas mostra a recusa do servidor", async () => {
    abrirPagina({
      "GET /navios/viagens/7/revisoes": () => ({ status: 200, corpo: [{ ...REVISOES[0], coletas: 4, pode_excluir: false }, REVISOES[1]] }),
      "DELETE /navios/viagens/7/revisoes/2": () => ({ status: 409, corpo: { detail: "Essa revisão já tem 4 amostras coletadas: não pode ser excluída." } }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Revisões" }));
    await userEvent.click(await screen.findByRole("button", { name: "Excluir revisão 2" }));
    const conf = screen.getByRole("alertdialog", { name: "Confirmar exclusão da revisão 2" });
    expect(conf).toHaveTextContent("Essa revisão já tem 4 amostras coletadas: não pode ser excluída.");
    await userEvent.click(within(conf).getByRole("button", { name: "Sim, excluir" }));
    expect(await within(conf).findByRole("alert")).toHaveTextContent("Essa revisão já tem 4 amostras coletadas");
  });

  it("aba Histórico lista quem fez e quando", async () => {
    abrirPagina({
      "GET /navios/viagens/7/historico": () => ({
        status: 200,
        corpo: [{ quando: "2027-01-06T17:00:00Z", tipo: "coleta", texto: "Coleta do tanque 2P (06/01/2027).", quem: "Ana (teste)" }],
      }),
    });
    await userEvent.click(await screen.findByRole("tab", { name: "Histórico" }));
    expect(await screen.findByText("Coleta do tanque 2P (06/01/2027).")).toBeInTheDocument();
    expect(screen.getByText("(Ana (teste))")).toBeInTheDocument();
  });

  it("encerrar a viagem manda PATCH", async () => {
    const api = abrirPagina({ "PATCH /navios/viagens/7": () => ({ status: 200, corpo: { id: 7, situacao: "encerrada" } }) });
    await userEvent.click(await screen.findByRole("button", { name: "Encerrar a viagem" }));
    expect(api.chamadas.find((c) => c.rota === "PATCH /navios/viagens/7")?.corpo).toEqual({ situacao: "encerrada" });
  });
});

describe("Planta (N15)", () => {
  const caixa = (campos = {}) => ({
    codigo: "1C", nomes: ["1C"], vazio: false, fora_da_revisao_atual: false, produto: "FCOJ", ton: 900, item: "2001", loads: ["90.001"], tt: "11", origem: "FAZENDA TESTE", fase: 1, linha: null,
    tts_coletados: [{ tt: "11", tipo: "definitivo", data: "2027-01-04" }], destino: "DESTINO A", destino_cor: "#2e9e5b", lote_cor: "#2f6fd0",
    lote_rotulo: "Coleta 06/01 às 14h", analises: [{ analise: "Normal 1", situacao: "Coletada" }, { analise: "Coliformes", situacao: "Prevista" }], ...campos,
  });
  const planta = (campos = {}) => ({
    modo: "grade",
    linhas: [{ fileira: 1, esq: null, centro: 0, dir: null }, { fileira: 2, esq: 1, centro: null, dir: 2 }, { fileira: 3, esq: 3, centro: null, dir: null }],
    pdf: [],
    tanques: [
      caixa(),
      caixa({ codigo: "2P", nomes: ["2P"], produto: "NFC", tt: "36", lote_cor: "#e07b28", lote_rotulo: "Coleta 06/01 às 21h", destino: "DESTINO B", destino_cor: "#d9534f" }),
      caixa({ codigo: "2S", nomes: ["2S"], produto: "NFC", tt: "36", lote_cor: null, lote_rotulo: null, destino_cor: "red; background: url(x)" }),
      caixa({ codigo: "OCOPOS", nomes: ["OC", "OP", "OS"], vazio: true, produto: "Empty", tt: null, lote_cor: null, lote_rotulo: null, destino: null, destino_cor: null, analises: [] }),
    ],
    lotes: [{ rotulo: "Coleta 06/01 às 14h", cor: "#2f6fd0" }, { rotulo: "Coleta 06/01 às 21h", cor: "#e07b28" }],
    avisos: [],
    ...campos,
  });

  async function abrirPlanta(corpo = planta()) {
    abrirPagina({ "GET /navios/viagens/7/planta": () => ({ status: 200, corpo }) });
    await userEvent.click(await screen.findByRole("tab", { name: "Planta" }));
  }

  it("dois lotes de coleta = duas cores com legenda; contorno com a cor do destino", async () => {
    await abrirPlanta();
    const legenda = await screen.findByRole("list", { name: "Legenda" });
    expect(legenda).toHaveTextContent("Coleta 06/01 às 14h");
    expect(legenda).toHaveTextContent("Coleta 06/01 às 21h");
    expect(legenda).toHaveTextContent("Sem coleta");
    const a = screen.getByRole("button", { name: "Tanque 1C" });
    const b = screen.getByRole("button", { name: "Tanque 2P" });
    expect(a.getAttribute("data-lote")).toBe("#2f6fd0");
    expect(b.getAttribute("data-lote")).toBe("#e07b28");
    expect(a.getAttribute("data-destino")).toBe("#2e9e5b");
    expect(b.getAttribute("data-destino")).toBe("#d9534f");
    expect(a).toHaveTextContent("1C");
    expect(a).toHaveTextContent("900 ton");
    expect(a).toHaveTextContent("Load: 90.001");
    expect(a).toHaveTextContent("item: 2001");
    expect(a).toHaveTextContent("TT: 11");
    expect(a).toHaveTextContent("Destino: DESTINO A");
    expect(a).toHaveTextContent("FASE 1");
    expect(a).toHaveTextContent("Origem: FAZENDA TESTE");
    expect(a.querySelector("mark")!.getAttribute("style") ?? "").toContain("background");
  });

  it("toneladas com separador de milhar e load duplo; linha no canto", async () => {
    const p = planta();
    p.tanques[0] = caixa({ ton: 1200, loads: ["43.959", "43.960"], linha: "L07" });
    await abrirPlanta(p);
    const a = await screen.findByRole("button", { name: "Tanque 1C" });
    expect(a).toHaveTextContent("1.200 ton");
    expect(a).toHaveTextContent("Load: 43.959 / 43.960");
    expect(a).toHaveTextContent("L07");
  });

  it("cor que não é #RRGGBB não vira CSS; Empty fica sem lote", async () => {
    await abrirPlanta();
    const s = await screen.findByRole("button", { name: "Tanque 2S" });
    expect(s.getAttribute("data-destino")).toBe("");
    expect(s.getAttribute("style") ?? "").not.toContain("url(");
    const vazio = screen.getByRole("button", { name: "Tanque OC / OP / OS" });
    expect(vazio).toHaveTextContent("Empty");
    expect(vazio.className).toContain("planta-empty");
    expect(vazio.getAttribute("data-lote")).toBe("");
  });

  it("clicar no tanque abre o painel com TT, data do TT, destino e análises", async () => {
    await abrirPlanta();
    expect(await screen.findByText("Clique em um tanque para ver os detalhes.")).toBeInTheDocument();
    await userEvent.click(screen.getByRole("button", { name: "Tanque 1C" }));
    const painel = screen.getByRole("complementary", { name: "Detalhe do tanque" });
    expect(painel).toHaveTextContent("Tanque 1C");
    expect(painel).toHaveTextContent("TT 11 definitivo, coletado em 04/01/2027");
    expect(painel).toHaveTextContent("DESTINO A");
    expect(painel).toHaveTextContent("Coleta 06/01 às 14h");
    expect(painel).toHaveTextContent("Normal 1: Coletada");
    expect(painel).toHaveTextContent("Coliformes: Prevista");
  });

  it("tanque fora da revisão atual aparece riscado e avisos aparecem como texto", async () => {
    const p = planta({ avisos: ["Tanque 3X: letra X desconhecida, desenhado ao centro."] });
    p.tanques[2] = caixa({ codigo: "2S", nomes: ["2S"], fora_da_revisao_atual: true, destino_cor: null });
    await abrirPlanta(p);
    const s = await screen.findByRole("button", { name: "Tanque 2S (fora da revisão atual)" });
    expect(s.className).toContain("planta-fora");
    expect(screen.getByText("Tanque 3X: letra X desconhecida, desenhado ao centro.")).toBeInTheDocument();
  });
});
