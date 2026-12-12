import { describe, expect, it } from "vitest";

import { celulaCompacta, agruparDrops, agruparLinhas, agruparTanques, destinoDoTanque, resumoDasLinhas, type CelulaDeAnalise } from "./ladoALado";

const base = { data_coleta: "2026-11-20", origem: "Terra", navio: null, tanque: "T99", frasco: "Normal", lida_por: "Ana (demo)", repeticao: false };

describe("Tanques lado a lado (Normal | Stress)", () => {
  const f = (frasco: string, analise: string, extra: Record<string, unknown> = {}) => ({
    ...base, frasco, analise, etapa: "Leitura final", prevista: "2026-11-22", contagem: "12", resultado: "Ok", situacao: "Lido", ...extra,
  });

  it("Normal e Stress do mesmo tanque viram 1 linha, em duas divisões com as mesmas análises", () => {
    const { linhas, colunas } = agruparTanques([
      f("Normal", "C.T"),
      f("Normal", "B.L", { etapa: "Pré-leitura", contagem: "<1" }),
      f("Normal", "B.L", { contagem: null, resultado: "Pendente", situacao: "Atrasado", prevista: "2026-11-25" }),
      f("Stress", "C.T", { contagem: "7" }),
      f("Stress", "Psicrotróficos", { contagem: null, resultado: "Pendente", situacao: "No prazo", prevista: "2026-11-25" }),
    ]);
    expect(linhas).toHaveLength(1);
    expect(colunas.map((c) => [c.grupo ?? "", c.rotulo])).toEqual([
      ["", "Tanque"], ["", "Data da coleta"], ["", "Origem"], ["", "Navio"],
      ["Normal", "C.T"], ["Normal", "B.L"], ["Normal", "Psicrotróficos"],
      ["Stress", "C.T"], ["Stress", "B.L"], ["Stress", "Psicrotróficos"],
      ["", "Situação"], ["", "Lido por"],
    ]);
    const c = (k: string) => linhas[0][k] as CelulaDeAnalise | undefined;
    expect(c("n_analise_0")?.texto).toBe("12");
    expect(c("n_analise_1")?.texto).toBe("Pré: <1 · Final: Atrasado · 25/11");
    expect(c("s_analise_0")?.texto).toBe("7");
    expect(c("s_analise_2")).toMatchObject({ texto: "Para ler · 25/11", pendente: true });
    expect(c("s_analise_1")).toBeUndefined(); // metade sem a análise: a tela mostra "—"
    expect(linhas[0].situacao).toBe("Atrasado");
  });

  it("a célula mostra os quatro estados: para ler, em análise, atrasado e o resultado", () => {
    const e = (analise: string, extra: Record<string, unknown>) => f("Normal", analise, { contagem: null, resultado: "Pendente", ...extra });
    const { linhas } = agruparTanques([
      f("Normal", "C.T"),
      e("B.L", { situacao: "Vence hoje", prevista: "2026-11-28" }),
      e("Psicrotróficos", { situacao: "No prazo", prevista: "2026-12-03" }),
      e("Wort", { situacao: "Atrasado", prevista: "2026-11-26" }),
    ]);
    const c = (n: number) => linhas[0][`n_analise_${n}`] as CelulaDeAnalise;
    expect([c(0).estado, c(0).texto]).toEqual(["resultado", "12"]);
    expect([c(1).estado, c(1).texto]).toEqual(["em_analise", "Em análise · 28/11"]);
    expect([c(2).estado, c(2).texto]).toEqual(["para_ler", "Para ler · 03/12"]);
    expect([c(3).estado, c(3).texto]).toEqual(["atrasado", "Atrasado · 26/11"]);
  });

  it("tanque só com Normal (ou só com Stress) deixa a outra metade vazia", () => {
    const { linhas } = agruparTanques([f("Normal", "C.T"), f("Stress", "C.T", { tanque: "T100" })]);
    expect(linhas).toHaveLength(2);
    expect(linhas[0].n_analise_0).toBeDefined();
    expect(linhas[0].s_analise_0).toBeUndefined();
    expect(linhas[1].n_analise_0).toBeUndefined();
    expect(linhas[1].s_analise_0).toBeDefined();
  });

  it("Não ok em qualquer metade vence a situação da linha", () => {
    const { linhas } = agruparTanques([f("Normal", "C.T"), f("Stress", "C.T", { contagem: "250", resultado: "Não ok" })]);
    expect(linhas[0].situacao).toBe("Não ok");
    expect((linhas[0].s_analise_0 as CelulaDeAnalise).nao_ok).toBe(true);
  });

  it("as duas leituras do Wort (profundidade e superfície) ficam na mesma etapa da célula", () => {
    const wort = { ...base, analise: "Psicrotróficos", etapa: "Leitura final", prevista: "2026-11-30", resultado: "Ok", situacao: "Lido" };
    const { linhas } = agruparTanques([{ ...wort, contagem: "5" }, { ...wort, contagem: "<1" }]);
    expect(linhas).toHaveLength(1);
    expect((linhas[0].n_analise_2 as CelulaDeAnalise).texto).toBe("5 / <1");
  });

  it("origem e navio entram na chave: o mesmo tanque de navios diferentes não se mistura", () => {
    const n = { ...base, origem: "Navio", analise: "C.T", etapa: "Leitura final", prevista: "2026-11-22", contagem: "1", resultado: "Ok", situacao: "Lido" };
    expect(agruparTanques([{ ...n, navio: "NAVIO TESTE 1" }, { ...n, navio: "NAVIO TESTE 2" }]).linhas).toHaveLength(2);
  });
});

describe("Drops lado a lado", () => {
  const drop = { data_coleta: "2026-11-20", origem: "Terra", navio: null, tanque: "T99", concluido_por: null, desvio_resultado: null };

  it("D5, D10 e D15 do mesmo tanque e coleta viram 1 linha", () => {
    const { linhas, colunas } = agruparDrops([
      { ...drop, drop: "D5", prevista: "2026-11-25", situacao: "Concluído", concluido_por: "Ana (demo)" },
      { ...drop, drop: "D10", prevista: "2026-11-30", situacao: "Atrasado" },
      { ...drop, drop: "D15", prevista: "2026-12-05", situacao: "No prazo" },
    ]);
    expect(linhas).toHaveLength(1);
    expect(colunas.map((c) => c.rotulo)).toContain("D15");
    expect(linhas[0].drop_0).toEqual({ situacao: "Concluído", texto: "prevista 25/11", estado: "resultado" });
    expect(linhas[0].drop_1).toEqual({ situacao: "Atrasado", texto: "prevista 30/11", estado: "atrasado" });
    expect(linhas[0].drop_2).toEqual({ situacao: "No prazo", texto: "prevista 05/12", estado: "para_ler" });
    expect(linhas[0].situacao).toBe("Atrasado");
    expect(linhas[0].concluido_por).toBe("Ana (demo)");
  });

  it("coletas diferentes do mesmo tanque são linhas diferentes e o resumo conta as linhas", () => {
    const { linhas } = agruparDrops([
      { ...drop, drop: "D5", prevista: "2026-11-25", situacao: "Concluído" },
      { ...drop, data_coleta: "2026-11-27", drop: "D5", prevista: "2026-12-02", situacao: "No prazo" },
    ]);
    expect(linhas).toHaveLength(2);
    expect(resumoDasLinhas(linhas)).toEqual([{ rotulo: "No prazo", total: 1 }, { rotulo: "Concluído", total: 1 }]);
  });
});

describe("Tanques terra: Coleta | Análise | Tanque | Navio e Normal | Stress", () => {
  const base = { coleta_id: 7, origem: "Terra", tanque: "44", data_coleta: "2026-12-01", prevista: "2026-12-05", data_analise: "2026-12-02", situacao: "Lido", resultado: "Ok", contagem: "<1, <1, <1" };
  const linhas = [
    { ...base, frasco: "Normal", analise: "C.T", metodo: "Profundidade", etapa: "Leitura final", destino_navio: "Navio Teste 1", destino_tanque: "3" },
    { ...base, frasco: "Normal", analise: "Psicrotróficos", metodo: "Superficie", etapa: "Pré-leitura", destino_navio: "Navio Teste 1", destino_tanque: "3" },
    { ...base, frasco: "Stress", analise: "B.L", metodo: "Superficie", etapa: "Leitura final", destino_navio: "Navio Teste 1", destino_tanque: "3" },
  ];

  it("uma linha por coleta, sem B.L de superfície, com o navio e o tanque", () => {
    const { colunas, linhas: r } = agruparLinhas("tanques-terra", linhas);
    expect(r).toHaveLength(1);
    expect(r[0].destino).toBe("Navio Teste 1 · tanque 3");
    expect((r[0].n_ct as { texto: string }).texto).toBe("<1, <1, <1");
    expect(r[0].n_ps).toBeDefined();
    expect(r[0].s_bl).toBeUndefined(); // B.L de superfície não entra
    expect(colunas.map((c) => c.rotulo)).toEqual(["Coleta", "Análise", "Tanque", "Navio", "C.T 48h", "B.L Prof. 120h", "Psicro Prof. 240h", "Psicro Sup. 240h", "Data de análise", "C.T 48h", "B.L Prof. 120h", "Psicro Prof. 240h", "Psicro Sup. 240h"]);
  });

  it("o destino sem revisão e sem vínculo", () => {
    expect(destinoDoTanque({ destino_navio: "Navio Teste 2", destino_sem_revisao: true })).toBe("Navio Teste 2 · sem revisão ainda");
    expect(destinoDoTanque({})).toBe("");
  });
});

describe("Tanques navio: a mesma tabela, com a coluna Terra", () => {
  const base = { coleta_id: 9, origem: "Navio", tanque: "1C", navio: "Navio Teste 1 501", data_coleta: "2026-12-01", prevista: "2026-12-05", data_analise: "2026-12-02", situacao: "Lido", resultado: "Ok", contagem: "<1, <1, <1" };

  it("troca Navio por Terra e lista os tanques terra separados por vírgula", () => {
    const { colunas, linhas: r } = agruparLinhas("tanques-navio", [
      { ...base, frasco: "Normal", analise: "C.T", metodo: "Profundidade", etapa: "Leitura final", origem_terra: "TA1, TB1" },
    ]);
    expect(r).toHaveLength(1);
    expect(r[0].origem_terra).toBe("TA1, TB1");
    expect(r[0].navio).toBe("Navio Teste 1 501");
    expect(colunas.map((c) => c.rotulo).slice(0, 4)).toEqual(["Coleta", "Análise", "Tanque", "Terra"]);
    expect(colunas[3].formato).toBe("origem_terra");
  });

  it("sem ligação, o texto fica vazio (a tela mostra o traço)", () => {
    const { linhas: r } = agruparLinhas("tanques-navio", [{ ...base, frasco: "Normal", analise: "C.T", metodo: "Profundidade", etapa: "Leitura final" }]);
    expect(r[0].origem_terra).toBe("");
  });
});

describe("Resultados dos tanques: só a leitura final, em uma linha", () => {
  const base = { analise: "B.L", metodo: "Profundidade", frasco: "Normal", prevista: "2026-12-05", resultado: "Ok", contagem: "7, 8, 9" };
  const pre = (extra = {}) => ({ ...base, etapa: "Pré-leitura", situacao: "Lido", ...extra });
  const final = (extra = {}) => ({ ...base, etapa: "Leitura final", situacao: "No prazo", resultado: "Pendente", contagem: "", ...extra });

  it("final lida: só o número da final, nunca o da pré", () => {
    const c = celulaCompacta([pre(), final({ situacao: "Lido", resultado: "Ok", contagem: "<1, <1, <1" })]);
    expect(c.texto).toBe("<1, <1, <1");
    expect(c.partes).toHaveLength(1);
  });

  it("final não lida: só o dia da final com a cor, sem nada da pré (nem número, nem 'Pré OK')", () => {
    const c = celulaCompacta([pre(), final({ situacao: "Atrasado" })]);
    expect(c.texto).toBe("05/12");
    expect(c.estado).toBe("atrasado");
    expect(c.texto).not.toMatch(/7|Pré/);
  });

  it("só a pré gravada (sem linha de final): a célula fica vazia", () => {
    expect(celulaCompacta([pre()]).partes).toHaveLength(0);
  });

  it("C.T (sem pré): igual a antes, o resultado ou o dia da final", () => {
    expect(celulaCompacta([final({ analise: "C.T" })]).texto).toBe("05/12");
  });
});
