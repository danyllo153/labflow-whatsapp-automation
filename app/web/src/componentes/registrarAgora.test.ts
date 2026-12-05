import { describe, expect, it } from "vitest";

import type { Pendencia } from "./BlocosDePendencias";
import { caminhoRegistrar, loadDe } from "./registrarAgora";

function p(bloco: string, referencia: string, analise: string, tipo = "C.T/B.L"): Pendencia {
  return { bloco, tipo, referencia, analise, prevista: "2026-10-22", situacao: "Vence hoje" };
}

describe("Registrar agora (S1): o link só abre a tela certa com o load", () => {
  it("lê o número do load da referência", () => {
    expect(loadDe(p("FCOJ Recebimento", "Load 90008 · lote 4", "B.L 72h"))).toBe("90008");
    expect(loadDe(p("NFC Tank farm", "Tanque 41 (coleta 17/10)", "D5", "Drop"))).toBeNull();
  });

  it("cada tipo vai à tela e à aba certas, com ?load=", () => {
    expect(caminhoRegistrar(p("FCOJ Recebimento", "Load 90008 · lote 4", "B.L 72h"))).toBe("/leituras?aba=recebimento&analise=BL72&load=90008");
    expect(caminhoRegistrar(p("FCOJ Embarque", "Load 90013 · Composta #8", "B.L 72h"))).toBe("/leituras?aba=embarque&load=90013");
    expect(caminhoRegistrar(p("Recebimento NFC", "Load 90020 · lote 2", "Resultados", "Resultado"))).toBe("/leituras?aba=recebimento-nfc&load=90020");
    expect(caminhoRegistrar(p("FCOJ Embarque", "Load 90013 · Composta #8", "TAB · para espalhar", "TAB"))).toBe("/analises/tab?load=90013");
  });

  it("sem load na referência abre a tela de sempre; desvio e sem destino não têm o botão", () => {
    expect(caminhoRegistrar(p("NFC Tank farm", "Tanque 41 (coleta 17/10)", "D5", "Drop"))).toBe("/analises/drops");
    expect(caminhoRegistrar(p("Desvios", "Tanque 12", "D10", "Desvio de drop"))).toBeNull();
    expect(caminhoRegistrar(p("Outro bloco", "Load 1", "X", "Y"))).toBeNull();
  });
});
