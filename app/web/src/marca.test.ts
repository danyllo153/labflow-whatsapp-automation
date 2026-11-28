import { afterEach, describe, expect, it, vi } from "vitest";

import { aplicarMarca, carregarMarca, cssDasCores, MARCA_PADRAO, misturar, nomeDoApp } from "./marca";

afterEach(() => {
  aplicarMarca(MARCA_PADRAO);
  vi.unstubAllGlobals();
});

describe("marca da instalação (Lite)", () => {
  it("mistura as cores para os tons claros e escuros", () => {
    expect(misturar("#000000", "#ffffff", 0.5)).toBe("#808080");
    expect(misturar("#123", "#ffffff", 0)).toBe("#112233");
  });

  it("sem cores não gera CSS (o visual do LabFlow fica como está)", () => {
    expect(cssDasCores({ cor_principal: null, cor_secundaria: null })).toBe("");
  });

  it("a cor principal vale nos botões e links, nos dois temas", () => {
    const css = cssDasCores({ cor_principal: "#0a7c4a", cor_secundaria: null });
    expect(css).toContain(':root:not([data-tema="escuro"]) { --acao: #0a7c4a;');
    expect(css).toContain(':root[data-tema="escuro"]');
    expect(css).toContain('@media (prefers-color-scheme: dark) { :root:not([data-tema="claro"])');
    expect(css).not.toContain("--menu-fundo");
  });

  it("a secundária vai no menu e no topo", () => {
    expect(cssDasCores({ cor_principal: null, cor_secundaria: "#223344" })).toContain("--menu-fundo: #223344; --topo-fundo: #223344;");
  });

  it("aplica nome, cores e estilo extra na página e tira tudo ao voltar ao padrão", () => {
    aplicarMarca({ nome: "Laboratório Exemplo", cor_principal: "#0a7c4a", cor_secundaria: null, logo: true, estilo: true });
    expect(document.title).toBe("Laboratório Exemplo");
    expect(document.getElementById("marca-cores")?.textContent).toContain("#0a7c4a");
    expect(document.getElementById("marca-estilo")?.getAttribute("href")).toBe("/marca/estilo.css");
    aplicarMarca(MARCA_PADRAO);
    expect(document.title).toBe("LabFlow");
    expect(document.getElementById("marca-cores")).toBeNull();
    expect(document.getElementById("marca-estilo")).toBeNull();
  });

  it("nome da janela (nome-janela.txt) vira o título e o texto não vira HTML", () => {
    aplicarMarca({ ...MARCA_PADRAO, nome: "Laboratório Exemplo", nome_janela: "Empresa X Lab <b>" });
    expect(document.title).toBe("Empresa X Lab <b>");
    expect(document.head.querySelector("title")?.children.length).toBe(0);
    aplicarMarca({ ...MARCA_PADRAO, nome_janela: null });
    expect(document.title).toBe("LabFlow");
  });

  it("cor fora de #rgb/#rrggbb é ignorada (nada de fora entra no CSS)", () => {
    expect(cssDasCores({ cor_principal: "red; } body { display:none", cor_secundaria: "url(x)" })).toBe("");
    expect(cssDasCores({ cor_principal: "#ABC", cor_secundaria: null })).toContain("--acao: #abc;");
    expect(cssDasCores({ cor_principal: "#12345", cor_secundaria: "#1234567" })).toBe("");
  });

  it("o nome do app é o da janela, senão o da marca, senão LabFlow", () => {
    expect(nomeDoApp(MARCA_PADRAO)).toBe("LabFlow");
    expect(nomeDoApp({ nome: "Lab Exemplo", nome_janela: null })).toBe("Lab Exemplo");
    expect(nomeDoApp({ nome: "Lab Exemplo", nome_janela: "Empresa X Lab" })).toBe("Empresa X Lab");
  });

  it("sem resposta da API fica a marca do LabFlow, sem erro", async () => {
    vi.stubGlobal("fetch", vi.fn().mockRejectedValue(new Error("sem rede")));
    await carregarMarca();
    expect(document.title).toBe("LabFlow");
  });
});
