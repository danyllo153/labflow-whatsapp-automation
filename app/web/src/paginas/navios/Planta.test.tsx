import { describe, expect, it } from "vitest";

import { CAIXA_A, CAIXA_L, FOLGA, posicionarPdf } from "./Planta";

// 18 tanques fictícios, com as posições bagunçadas como numa leitura de PDF (colunas P e S coladas, C empilhados)
const NOMES = ["1C", ...[2, 3, 4, 5, 6, 7].flatMap((n) => [`${n}P`, `${n}S`]), "8C", "9C", "10C", "11C", "12C"];
const pdf = NOMES.map((nome, indice) => {
  const n = Number.parseInt(nome, 10);
  const x = nome.endsWith("P") ? 0.05 : nome.endsWith("S") ? 0.95 : 0.5;
  return { indice, x, y: n >= 9 ? 0.9 + (n - 9) * 0.03 : 0.04 + (n - 1) * 0.05 }; // fileiras muito juntas
});

describe("planta do PDF: posições em pixels", () => {
  const { itens, largura, altura } = posicionarPdf(pdf);
  it("não deixa nenhuma caixa encostar em outra", () => {
    expect(itens).toHaveLength(18);
    for (const a of itens)
      for (const b of itens) {
        if (a.indice >= b.indice) continue;
        const separadas = Math.abs(a.left - b.left) >= CAIXA_L + FOLGA || Math.abs(a.top - b.top) >= CAIXA_A + FOLGA;
        expect(separadas, `${NOMES[a.indice]} x ${NOMES[b.indice]}`).toBe(true);
      }
  });
  it("o casco contém todas as caixas, em qualquer lado", () => {
    for (const i of itens) {
      expect(i.left).toBeGreaterThanOrEqual(0);
      expect(i.top).toBeGreaterThanOrEqual(0);
      expect(i.left + CAIXA_L).toBeLessThanOrEqual(largura);
      expect(i.top + CAIXA_A).toBeLessThanOrEqual(altura);
    }
  });
  it("P fica à esquerda e S à direita, com os C no meio", () => {
    const x = (nome: string) => itens.find((i) => i.indice === NOMES.indexOf(nome))!.left;
    expect(x("4P")).toBeLessThan(x("1C"));
    expect(x("1C")).toBeLessThan(x("4S"));
  });
});

describe("planta do PDF: posições reais (colunas P/C/S, fileiras a ~34 pt)", () => {
  const monta = (n: number) =>
    Array.from({ length: n }, (_, i) => {
      const col = i % 3; // P, C, S
      return { indice: i, x: [0.1, 0.5, 0.9][col] + (i % 2) * 0.004, y: 0.05 + Math.floor(i / 3) * 0.0425 + (i % 2) * 0.003 };
    });
  for (const n of [15, 18]) {
    it(`${n} posições: termina rápido, sem sobreposição e dentro do casco`, () => {
      const t0 = Date.now();
      const { itens, largura, altura } = posicionarPdf(monta(n));
      expect(Date.now() - t0).toBeLessThan(200);
      expect(itens).toHaveLength(n);
      for (const a of itens) {
        expect(a.left + CAIXA_L).toBeLessThanOrEqual(largura);
        expect(a.top + CAIXA_A).toBeLessThanOrEqual(altura);
        for (const b of itens)
          if (a.indice < b.indice) expect(Math.abs(a.left - b.left) >= CAIXA_L + FOLGA - 0.01 || Math.abs(a.top - b.top) >= CAIXA_A + FOLGA - 0.01).toBe(true);
      }
    });
  }
});
