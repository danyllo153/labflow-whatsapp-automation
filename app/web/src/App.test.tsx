import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { ProvedorDeSessao } from "./sessao";
import { ANA, naoLogado, servidorFalso } from "./testes-servidor";

function abrir(caminho = "/") {
  return render(
    <MemoryRouter initialEntries={[caminho]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
}

const logada = () => ({ status: 200, corpo: ANA });

afterEach(() => {
  vi.unstubAllGlobals();
});

describe("moldura do app (APP-012)", () => {
  it("menu por análise: dia a dia em cima, análises em grupos que abrem; no celular, barra e gaveta", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/");
    const lateral = await screen.findByRole("complementary", { name: "Menu" });
    const barra = screen.getByRole("navigation", { name: "Menu do celular" });
    for (const rotulo of ["Início", "Turno", "Leituras"]) {
      expect(within(lateral).getByRole("link", { name: new RegExp(rotulo) })).toBeInTheDocument();
      expect(within(barra).getByRole("link", { name: rotulo })).toBeInTheDocument();
    }
    expect(within(barra).getByRole("link", { name: "Esterilização" })).toBeInTheDocument();
    const nfc = within(lateral).getByRole("button", { name: /NFC/ });
    expect(nfc).toHaveAttribute("aria-expanded", "false");
    await userEvent.click(nfc);
    expect(within(lateral).getByRole("link", { name: /Drops/ })).toHaveAttribute("href", "/analises/drops");
    // Desvios saiu do grupo NFC: item próprio do topo, logo abaixo de Navios; o NFC fica com Drops, Recebimento NFC, Tanques terra e navio
    const grupoNfc = nfc.parentElement as HTMLElement;
    expect(within(grupoNfc).queryByRole("link", { name: /Desvios/ })).not.toBeInTheDocument();
    expect(within(grupoNfc).getAllByRole("link").map((l) => l.textContent)).toEqual(expect.arrayContaining([expect.stringMatching(/Drops/), expect.stringMatching(/Recebimento NFC/)]));
    const topo = within(lateral).getAllByRole("link").map((l) => l.textContent?.trim());
    expect(topo.indexOf("Desvios")).toBe(topo.indexOf("Navios") + 1);
    expect(within(lateral).getByRole("link", { name: "Desvios" })).toHaveAttribute("href", "/analises/desvios");
    await userEvent.click(within(barra).getByRole("button", { name: "Análises" }));
    expect(lateral).toHaveClass("aberta");
  });

  it("mostra a faixa de demonstração quando o servidor é de demonstração", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/");
    expect(await screen.findByText("Dados de demonstração.")).toBeInTheDocument();
  });

  it("não mostra a faixa fora da demonstração", async () => {
    servidorFalso({ "GET /me": logada, "GET /ambiente": () => ({ status: 200, corpo: { demonstracao: false } }) });
    abrir("/");
    await screen.findByRole("heading", { name: "Início" });
    await new Promise((r) => setTimeout(r, 0));
    expect(screen.queryByText("Dados de demonstração.")).not.toBeInTheDocument();
  });

  it("tela que ainda não existe aparece como Em breve, com a etapa", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/assistente");
    expect(await screen.findByRole("heading", { level: 1, name: "Assistente" })).toBeInTheDocument();
    expect(screen.getByText("Etapa: Fase D")).toBeInTheDocument();
  });

  it("endereço desconhecido mostra página não encontrada com volta ao Início", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/nao-existe");
    expect(await screen.findByRole("heading", { name: "Página não encontrada" })).toBeInTheDocument();
    expect(screen.getByRole("link", { name: "Voltar ao Início" })).toBeInTheDocument();
  });

  it("não usa emoji nos textos", async () => {
    servidorFalso({ "GET /me": logada });
    const { container } = abrir("/");
    await screen.findByRole("heading", { name: "Início" });
    expect(container.textContent ?? "").not.toMatch(/\p{Extended_Pictographic}/u);
  });
});

describe("entrar (APP-013)", () => {
  it("sem sessão abre a tela de entrar; com usuário e senha certos abre o Início com o nome", async () => {
    const api = servidorFalso({ "GET /me": naoLogado, "POST /login": () => logada() });
    abrir("/");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Usuário"), "  Ana.Souza ");
    await u.type(screen.getByLabelText("Senha"), "Senha-certa-1");
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("heading", { name: "Início" })).toBeInTheDocument();
    expect(screen.getByText("Ana", { selector: ".saudacao-topo b" })).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /login")?.corpo).toEqual({ usuario: "Ana.Souza", senha: "Senha-certa-1" });
  });

  it("o botão Entrar fica travado enquanto espera: dois cliques mandam um login só", async () => {
    let responder!: (r: { status: number; corpo?: unknown }) => void;
    const api = servidorFalso({
      "GET /me": naoLogado,
      "POST /login": () => new Promise((ok) => (responder = ok)),
    });
    abrir("/");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Usuário"), "ana.souza");
    await u.type(screen.getByLabelText("Senha"), "K7m4-Tq2p");
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    const botao = screen.getByRole("button", { name: "Entrando..." });
    expect(botao).toBeDisabled();
    await u.click(botao);
    await u.keyboard("{Enter}");
    expect(api.vezes("POST /login")).toBe(1);
    responder({ status: 200, corpo: { ...ANA, trocar_senha: true } });
    expect(await screen.findByRole("heading", { name: "Crie a sua senha" })).toBeInTheDocument();
  });

  it("senha errada mostra a mensagem da API e libera o botão de novo", async () => {
    servidorFalso({
      "GET /me": naoLogado,
      "POST /login": () => ({ status: 401, corpo: { detail: "Usuário ou senha incorretos." } }),
    });
    abrir("/");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Usuário"), "ana.souza");
    await u.type(screen.getByLabelText("Senha"), "errada");
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Usuário ou senha incorretos.");
    expect(screen.getByRole("button", { name: "Entrar" })).toBeEnabled();
  });

  it("login bloqueado mostra até que horas", async () => {
    servidorFalso({
      "GET /me": naoLogado,
      "POST /login": () => ({ status: 423, corpo: { detail: "Muitas senhas erradas. Tente de novo depois das 14:35." } }),
    });
    abrir("/");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Usuário"), "ana.souza");
    await u.type(screen.getByLabelText("Senha"), "errada");
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("depois das 14:35");
  });

  it("sem internet avisa em português", async () => {
    vi.stubGlobal("fetch", vi.fn(async () => Promise.reject(new TypeError("Failed to fetch"))));
    abrir("/");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Usuário"), "ana.souza");
    await u.type(screen.getByLabelText("Senha"), "x");
    await u.click(screen.getByRole("button", { name: "Entrar" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("Sem conexão com o servidor");
  });

  it("mostrar a senha troca o campo para texto", async () => {
    servidorFalso({ "GET /me": naoLogado });
    abrir("/");
    const u = userEvent.setup();
    const senha = await screen.findByLabelText("Senha");
    expect(senha).toHaveAttribute("type", "password");
    await u.click(screen.getByLabelText("Exibir senha"));
    expect(senha).toHaveAttribute("type", "text");
  });
});

describe("criar a senha depois da provisória (APP-013)", () => {
  function provisoria(extra: Record<string, any> = {}) {
    let trocou = false;
    const api = servidorFalso({
      "GET /me": () => ({ status: 200, corpo: { ...ANA, trocar_senha: !trocou } }),
      "POST /trocar-senha": (corpo) => {
        trocou = true;
        return extra.trocar ? extra.trocar(corpo) : { status: 204 };
      },
      "POST /sair": () => ({ status: 204 }),
    });
    abrir("/");
    return api;
  }

  it("não deixa entrar no app antes de trocar", async () => {
    provisoria();
    expect(await screen.findByRole("heading", { name: "Crie a sua senha" })).toBeInTheDocument();
    expect(screen.queryByRole("complementary", { name: "Menu" })).not.toBeInTheDocument();
  });

  it("confere tamanho, senha igual ao usuário e as duas senhas antes de mandar", async () => {
    const api = provisoria();
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Senha nova"), "curta");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(screen.getByRole("alert")).toHaveTextContent("pelo menos 8 caracteres");

    await u.clear(screen.getByLabelText("Senha nova"));
    await u.type(screen.getByLabelText("Senha nova"), "ANA.SOUZA");
    await u.type(screen.getByLabelText("Repita a senha nova"), "ANA.SOUZA");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(screen.getByRole("alert")).toHaveTextContent("igual ao seu usuário");

    await u.clear(screen.getByLabelText("Senha nova"));
    await u.type(screen.getByLabelText("Senha nova"), "Senha-nova-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(screen.getByRole("alert")).toHaveTextContent("não são iguais");
    expect(api.vezes("POST /trocar-senha")).toBe(0);
  });

  it("senha válida grava sem pedir a atual e abre o Início", async () => {
    const api = provisoria();
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Senha nova"), "Senha-nova-123");
    await u.type(screen.getByLabelText("Repita a senha nova"), "Senha-nova-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(await screen.findByRole("heading", { name: "Início" })).toBeInTheDocument();
    expect(screen.getByText("Ana", { selector: ".saudacao-topo b" })).toBeInTheDocument();
    expect(api.chamadas.find((c) => c.rota === "POST /trocar-senha")?.corpo).toEqual({ nova_senha: "Senha-nova-123", senha_atual: null });
  });

  it("dá para sair sem trocar", async () => {
    provisoria();
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Sair" }));
    expect(await screen.findByRole("heading", { name: "Entrar" })).toBeInTheDocument();
  });
});

describe("sair, trocar a senha por vontade própria e sessão expirada (APP-013)", () => {
  it("Sair encerra a sessão e volta para entrar", async () => {
    const api = servidorFalso({ "GET /me": logada, "POST /sair": () => ({ status: 204 }) });
    abrir("/");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Conta de Ana Souza" }));
    await u.click(within(screen.getByRole("menu", { name: "Conta" })).getByRole("menuitem", { name: "Sair" }));
    expect(await screen.findByRole("heading", { name: "Entrar" })).toBeInTheDocument();
    expect(api.vezes("POST /sair")).toBe(1);
  });

  it("troca voluntária pede a senha atual e mostra o erro da API", async () => {
    const api = servidorFalso({
      "GET /me": logada,
      "POST /trocar-senha": (corpo) =>
        corpo.senha_atual === "Atual-certa-1" ? { status: 204 } : { status: 403, corpo: { detail: "A senha atual não confere." } },
    });
    abrir("/conta/senha");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Senha nova"), "Senha-nova-123");
    await u.type(screen.getByLabelText("Repita a senha nova"), "Senha-nova-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(screen.getByRole("alert")).toHaveTextContent("Escreva a sua senha atual.");

    await u.type(screen.getByLabelText("Senha atual"), "errada-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(await screen.findByRole("alert")).toHaveTextContent("A senha atual não confere.");

    await u.clear(screen.getByLabelText("Senha atual"));
    await u.type(screen.getByLabelText("Senha atual"), "Atual-certa-1");
    await u.type(screen.getByLabelText("Senha nova"), "Senha-nova-123");
    await u.type(screen.getByLabelText("Repita a senha nova"), "Senha-nova-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(await screen.findByRole("status")).toHaveTextContent("Senha trocada.");
    expect(api.vezes("POST /trocar-senha")).toBe(2);
  });

  it("sessão que acabou no meio do uso volta para a tela de entrar", async () => {
    let vale = true;
    servidorFalso({
      "GET /me": () => (vale ? logada() : naoLogado()),
      "POST /trocar-senha": () => {
        vale = false;
        return naoLogado();
      },
    });
    abrir("/conta/senha");
    const u = userEvent.setup();
    await u.type(await screen.findByLabelText("Senha atual"), "qualquer-1");
    await u.type(screen.getByLabelText("Senha nova"), "Senha-nova-123");
    await u.type(screen.getByLabelText("Repita a senha nova"), "Senha-nova-123");
    await u.click(screen.getByRole("button", { name: "Salvar a senha" }));
    expect(await screen.findByRole("heading", { name: "Entrar" })).toBeInTheDocument();
  });

  it("Minha conta não tem mais a escolha de aparência: o claro/escuro é o sol e a lua do topo (27/10)", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/conta");
    expect(await screen.findByRole("heading", { level: 1, name: "Minha conta" })).toBeInTheDocument();
    expect(screen.queryByRole("group", { name: "Aparência" })).toBeNull();
  });

  it("o canto direito do topo tem só dois símbolos: configurações e conta (APP-032)", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/");
    const configuracoes = await screen.findByRole("link", { name: "Configurações" });
    expect(configuracoes).toHaveAttribute("href", "/conta");
    expect(screen.queryByText("Trocar senha")).not.toBeInTheDocument(); // o menu só abre ao tocar no boneco
    const u = userEvent.setup();
    await u.click(screen.getByRole("button", { name: "Conta de Ana Souza" }));
    const menu = screen.getByRole("menu", { name: "Conta" });
    expect(menu).toHaveTextContent("Ana Souza");
    expect(menu).toHaveTextContent("ana.souza · Analista");
    expect(within(menu).getByRole("menuitem", { name: "Minha conta" })).toHaveAttribute("href", "/conta");
    expect(within(menu).getByRole("menuitem", { name: "Trocar senha" })).toHaveAttribute("href", "/conta/senha");
    expect(within(menu).getByRole("menuitem", { name: "Sair" })).toBeInTheDocument();
    await u.keyboard("{Escape}");
    expect(screen.queryByRole("menu", { name: "Conta" })).not.toBeInTheDocument();
  });

  it("o menu da conta fecha ao tocar fora e ao mudar de tela", async () => {
    servidorFalso({ "GET /me": logada });
    abrir("/");
    const u = userEvent.setup();
    await u.click(await screen.findByRole("button", { name: "Conta de Ana Souza" }));
    expect(screen.getByRole("menu", { name: "Conta" })).toBeInTheDocument();
    await u.click(screen.getByRole("heading", { level: 1 }));
    expect(screen.queryByRole("menu", { name: "Conta" })).not.toBeInTheDocument();
    await u.click(screen.getByRole("button", { name: "Conta de Ana Souza" }));
    await u.click(within(screen.getByRole("menu", { name: "Conta" })).getByRole("menuitem", { name: "Minha conta" }));
    expect(await screen.findByRole("heading", { level: 1, name: "Minha conta" })).toBeInTheDocument();
    expect(screen.queryByRole("menu", { name: "Conta" })).not.toBeInTheDocument();
  });
});
