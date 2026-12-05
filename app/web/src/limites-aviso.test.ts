import { describe, expect, it } from "vitest";

import { foraDoLimite, perguntaDeLimite } from "./limites-aviso";

const LIM = { alerta: 15, acao: 20 };

describe("aviso de resultado fora do limite (S5)", () => {
  it("acima da ação pergunta, com o texto combinado", () => {
    expect(perguntaDeLimite("C.T 48h", "25", LIM)).toBe("C.T 48h = 25: acima da ação (20). Salvar mesmo assim?");
  });

  it("entre o alerta e a ação pergunta pelo alerta", () => {
    expect(perguntaDeLimite("B.L 72h", "16,5", LIM)).toBe("B.L 72h = 16,5: acima do alerta (15). Salvar mesmo assim?");
  });

  it("no Swab SRK a ação se chama limite", () => {
    expect(perguntaDeLimite("C.T 48h", "3", { alerta: null, acao: 2 }, "limite")).toBe("C.T 48h = 3: acima do limite (2). Salvar mesmo assim?");
  });

  it("igual ao limite não passa (mesma regra do servidor); dentro do limite não pergunta", () => {
    expect(foraDoLimite("20", LIM)).toBe("alerta");
    expect(foraDoLimite("15", LIM)).toBeNull();
    expect(foraDoLimite("5", LIM)).toBeNull();
  });

  it('"<10" nunca dispara, mesmo com limite menor', () => {
    expect(foraDoLimite("<10", { alerta: 1, acao: 2 })).toBeNull();
    expect(perguntaDeLimite("C.T 48h", "< 10", { alerta: 1, acao: 2 })).toBeNull();
  });

  it('">N" compara N: ">20" já passa de uma ação de 20; ">5" não passa', () => {
    expect(foraDoLimite(">20", LIM)).toBe("acao");
    expect(foraDoLimite(">5", LIM)).toBeNull();
  });

  it("sem limite cadastrado, ou com texto inválido, não pergunta", () => {
    expect(foraDoLimite("999", null)).toBeNull();
    expect(foraDoLimite("999", { alerta: null, acao: null })).toBeNull();
    expect(foraDoLimite("abc", LIM)).toBeNull();
  });
});
