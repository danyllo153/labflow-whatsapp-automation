import { describe, expect, it } from "vitest";
import { formatarData, formatarDataHora, formatarDiaMes } from "./datas";

describe("formatarData", () => {
  it("data pura não volta um dia", () => {
    expect(formatarData("2026-12-05")).toBe("05/12/2026");
    expect(formatarData("2026-01-01")).toBe("01/01/2026");
    expect(formatarData("2026-12-31")).toBe("31/12/2026");
    expect(formatarData("2027-01-01")).toBe("01/01/2027");
  });
  it("vazio, inválido e dia que não existe", () => {
    for (const v of [null, undefined, "", "   ", "abc", "2026-13-01", "2026-02-30", "2026-00-10"]) expect(formatarData(v)).toBe("—");
  });
  it("texto que já está em dd/mm/aaaa passa igual", () => {
    expect(formatarData("05/12/2026")).toBe("05/12/2026");
  });
  it("ISO com hora e fuso vai para São Paulo (virada de dia)", () => {
    expect(formatarData("2026-12-06T02:30:00Z")).toBe("05/12/2026"); // 23:30 em SP
    expect(formatarData("2027-01-01T02:59:00Z")).toBe("31/12/2026");
    expect(formatarData("2027-01-01T03:00:00Z")).toBe("01/01/2027");
  });
  it("ISO com hora e sem fuso é o horário local, sem mexer", () => {
    expect(formatarData("2026-12-05T23:59:00")).toBe("05/12/2026");
  });
});

describe("formatarDataHora", () => {
  it("converte para America/Sao_Paulo", () => {
    expect(formatarDataHora("2026-12-05T17:30:00Z")).toBe("05/12/2026 14:30");
    expect(formatarDataHora("2026-12-05T17:30:00+00:00")).toBe("05/12/2026 14:30");
  });
  it("perto da meia-noite", () => {
    expect(formatarDataHora("2026-12-06T02:59:00Z")).toBe("05/12/2026 23:59");
    expect(formatarDataHora("2026-12-06T03:00:00Z")).toBe("06/12/2026 00:00");
    expect(formatarDataHora("2027-01-01T02:59:59Z")).toBe("31/12/2026 23:59");
  });
  it("sem fuso é local; só data fica só data; vazio e inválido", () => {
    expect(formatarDataHora("2026-12-05 14:30:10")).toBe("05/12/2026 14:30");
    expect(formatarDataHora("2026-12-05")).toBe("05/12/2026");
    expect(formatarDataHora("")).toBe("—");
    expect(formatarDataHora("lixo")).toBe("—");
    expect(formatarDataHora("05/12/2026 14:30")).toBe("05/12/2026 14:30");
  });
});

describe("formatarDiaMes (eixo e legenda curta)", () => {
  it("dd/mm", () => {
    expect(formatarDiaMes("2026-12-31")).toBe("31/12");
    expect(formatarDiaMes("2027-01-01")).toBe("01/01");
    expect(formatarDiaMes(null)).toBe("—");
  });
});

import { formatar } from "./paginas/dados/formatos";
import { formatarData as dataDoNavio, formatarQuando } from "./paginas/navios/tipos";

describe("telas que já usavam formatar() e navios/tipos", () => {
  it("coluna de data pura mostra dd/mm/aaaa e a chave ISO continua ordenando igual", () => {
    const chaves = ["2026-12-31", "2026-01-01", "2027-01-01", "2026-12-05"];
    expect([...chaves].sort()).toEqual(["2026-01-01", "2026-12-05", "2026-12-31", "2027-01-01"]);
    expect(chaves.map((c) => formatar(c, "data"))).toEqual(["31/12/2026", "01/01/2026", "01/01/2027", "05/12/2026"]);
    expect(chaves).toEqual(["2026-12-31", "2026-01-01", "2027-01-01", "2026-12-05"]); // formatar não mexe no valor de origem
  });
  it("coluna de data ignora o fuso (é o dia que veio) e dataHora usa São Paulo", () => {
    expect(formatar("2026-12-05T02:00:00Z", "data")).toBe("05/12/2026");
    expect(formatar("2026-12-05T02:00:00Z", "dataHora")).toBe("04/12/2026 23:00");
    expect(formatar("lixo", "dataHora")).toBe("lixo");
    expect(formatar("", "data")).toBe("");
  });
  it("navios: data, quando e vazio", () => {
    expect(dataDoNavio("2026-12-31")).toBe("31/12/2026");
    expect(dataDoNavio(null)).toBe("");
    expect(formatarQuando("2027-01-01T02:59:00Z")).toBe("31/12/2026 23:59");
    expect(formatarQuando("xx")).toBe("xx");
  });
});
