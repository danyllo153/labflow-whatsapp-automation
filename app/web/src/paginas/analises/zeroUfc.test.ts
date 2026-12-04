import { describe, expect, it } from "vitest";

import { zeroParaMenorQue } from "./zeroUfc";

describe("0 em contagem UFC", () => {
  it("0 vira <10, com swab <1, NFC <1 (lido)", () => {
    expect(zeroParaMenorQue("0")).toBe("<10");
    expect(zeroParaMenorQue(" 0,0 ")).toBe("<10");
    expect(zeroParaMenorQue("0", "<1")).toBe("<1");
  });
  it("o resto fica como foi digitado", () => {
    for (const t of ["<10", "<1", "5", "12", ">300", "10", "", "0,5"]) expect(zeroParaMenorQue(t)).toBe(t);
  });
});
