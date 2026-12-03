import { describe, expect, it } from "vitest";

import { CAIXA_A, CAIXA_L, FOLGA, posicionarPdf, posicionarSimetrica } from "./Planta";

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

describe("planta simétrica: 1C; 2P..7P; 2S..7S; 8C; 9C com posições do PDF desalinhadas", () => {
  const nomes = ["1C", ...[2, 3, 4, 5, 6, 7].map((n) => `${n}P`), ...[2, 3, 4, 5, 6, 7].map((n) => `${n}S`), "8C", "9C"];
  const entrada = nomes.map((nome, indice) => {
    const n = Number.parseInt(nome, 10);
    const lado = nome.endsWith("P") ? 0.04 : nome.endsWith("S") ? 0.93 : 0.47;
    const desvio = nome.endsWith("P") ? 0.03 : 0; // coluna P começa mais baixa que a S
    return { indice, nome, x: lado + (indice % 3) * 0.01, y: 0.05 + (n - 1) * 0.1 + desvio };
  });
  const res = posicionarSimetrica(entrada)!;
  const pos = (nome: string) => res.itens.find((i) => i.indice === nomes.indexOf(nome))!;
  it("P e S do mesmo número ficam na mesma linha", () => {
    for (const n of [2, 3, 4, 5, 6, 7]) expect(pos(`${n}P`).top).toBe(pos(`${n}S`).top);
    expect(pos("2P").left).toBeLessThan(pos("2S").left);
  });
  it("os C têm o mesmo centro horizontal, no meio, e 1C fica no topo", () => {
    expect(pos("1C").left).toBe(pos("8C").left);
    expect(pos("8C").left).toBe(pos("9C").left);
    expect(pos("1C").left + CAIXA_L / 2).toBeCloseTo(res.largura / 2, 5);
    expect(pos("1C").top).toBeLessThan(pos("2P").top);
    expect(pos("8C").top).toBeGreaterThan(pos("7P").top);
    expect(pos("9C").top).toBeGreaterThan(pos("8C").top);
  });
  it("sem sobreposição e dentro do casco", () => {
    expect(res.itens).toHaveLength(15);
    for (const a of res.itens) {
      expect(a.left).toBeGreaterThanOrEqual(0);
      expect(a.top).toBeGreaterThanOrEqual(0);
      expect(a.left + CAIXA_L).toBeLessThanOrEqual(res.largura);
      expect(a.top + CAIXA_A).toBeLessThanOrEqual(res.altura);
      for (const b of res.itens) {
        if (a.indice >= b.indice) continue;
        expect(Math.abs(a.left - b.left) >= CAIXA_L + FOLGA || Math.abs(a.top - b.top) >= CAIXA_A + FOLGA).toBe(true);
      }
    }
  });
  it("código fora do padrão devolve null (vale a posição do PDF)", () => {
    expect(posicionarSimetrica([{ indice: 0, nome: "2PF", x: 0, y: 0 }])).toBeNull();
  });
});
