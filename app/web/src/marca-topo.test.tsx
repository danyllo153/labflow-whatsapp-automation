import { render, screen } from "@testing-library/react";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "./App";
import { aplicarMarca, MARCA_PADRAO } from "./marca";
import { ProvedorDeSessao } from "./sessao";
import { ANA, servidorFalso } from "./testes-servidor";

function abrir() {
  return render(
    <MemoryRouter initialEntries={["/"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
}

afterEach(() => {
  aplicarMarca(MARCA_PADRAO);
  vi.unstubAllGlobals();
});

describe("topo com a marca da instalação", () => {
  it("com logo: só a imagem (nome no alt e no title), sem o texto", async () => {
    aplicarMarca({ ...MARCA_PADRAO, nome: "Laboratório Exemplo", logo: true });
    servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }) });
    const { container } = abrir();
    await screen.findByRole("heading", { level: 1, name: "Início" });
    const imagens = screen.getAllByRole("img", { name: "Laboratório Exemplo" });
    expect(imagens.length).toBeGreaterThan(0);
    imagens.forEach((i) => {
      expect(i).toHaveAttribute("src", "/marca/logo.png");
      expect(i).toHaveAttribute("title", "Laboratório Exemplo");
    });
    expect(container.querySelector(".marca-nome")).toBeNull();
  });

  it("com logo branca: o menu azul usa a logo branca e mostra o nome do app com o tracinho", async () => {
    aplicarMarca({ ...MARCA_PADRAO, nome: "Laboratório Exemplo", logo: true, logo_branco: true });
    servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }) });
    const { container } = abrir();
    await screen.findByRole("heading", { level: 1, name: "Início" });
    const noMenu = container.querySelector(".menu-lateral img.marca-logo-branca");
    expect(noMenu).toHaveAttribute("src", "/marca/logo-branco");
    expect(container.querySelector(".menu-lateral .marca-app-nome")?.textContent).toBe("Laboratório Exemplo");
    expect(container.querySelector(".menu-lateral .marca-traco")).not.toBeNull();
    expect(container.querySelector(".menu-lateral .marca-app-sub")).toBeNull(); // com marca, nada diz LabFlow
    // o topo (claro) continua com a logo normal
    expect(container.querySelector(".topo-celular img")).toHaveAttribute("src", "/marca/logo.png");
  });

  it("com logo e sem logo branca: o menu usa a logo normal (numa pastilha branca, só no CSS)", async () => {
    aplicarMarca({ ...MARCA_PADRAO, nome: "Laboratório Exemplo", logo: true });
    servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }) });
    const { container } = abrir();
    await screen.findByRole("heading", { level: 1, name: "Início" });
    const noMenu = container.querySelector(".menu-lateral img.marca-logo-imagem");
    expect(noMenu).toHaveAttribute("src", "/marca/logo.png");
    expect(noMenu?.classList.contains("marca-logo-branca")).toBe(false);
  });

  it("sem logo: aparece o texto do nome", async () => {
    aplicarMarca({ ...MARCA_PADRAO, logo: false });
    servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }) });
    const { container } = abrir();
    await screen.findByRole("heading", { level: 1, name: "Início" });
    expect(container.querySelector(".marca-nome")?.textContent).toBe("LabFlow");
    expect(container.querySelector("img.marca-logo-imagem")).toBeNull();
  });

  it("só nome-janela.txt (sem marca.json): o menu azul e o alt mostram o nome da empresa, nunca LabFlow", async () => {
    aplicarMarca({ ...MARCA_PADRAO, logo: true, logo_branco: true, nome_janela: "Empresa X Lab" }); // nome continua o padrão
    servidorFalso({ "GET /me": () => ({ status: 200, corpo: ANA }) });
    const { container } = abrir();
    await screen.findByRole("heading", { level: 1, name: "Início" });
    expect(container.querySelector(".menu-lateral .marca-app-nome")?.textContent).toBe("Empresa X Lab");
    expect(container.querySelector(".menu-lateral .marca-app-sub")).toBeNull();
    expect(container.querySelector(".menu-lateral img.marca-logo-branca")).toHaveAttribute("alt", "Empresa X Lab");
    expect(container.textContent).not.toContain("LabFlow");
  });
});
