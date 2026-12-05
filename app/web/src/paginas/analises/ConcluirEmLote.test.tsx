import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it, vi } from "vitest";

import { BotaoConcluirLote, MAXIMO_POR_VEZ } from "./ConcluirEmLote";

describe("BotaoConcluirLote", () => {
  it("com 50 marcados deixa concluir; com 51 desliga e explica", async () => {
    const ver = vi.fn();
    const { rerender } = render(<BotaoConcluirLote quantidade={MAXIMO_POR_VEZ} enviando={false} aoVer={ver} />);
    await userEvent.click(screen.getByRole("button", { name: "Concluir (50)" }));
    expect(ver).toHaveBeenCalledTimes(1);
    rerender(<BotaoConcluirLote quantidade={MAXIMO_POR_VEZ + 1} enviando={false} aoVer={ver} />);
    expect(screen.getByRole("button", { name: "Concluir (51)" })).toBeDisabled();
    expect(screen.getByRole("status")).toHaveTextContent("no máximo 50");
  });

  it("sem marcados ou enviando, fica desligado", () => {
    const { rerender } = render(<BotaoConcluirLote quantidade={0} enviando={false} aoVer={() => {}} />);
    expect(screen.getByRole("button", { name: "Concluir (0)" })).toBeDisabled();
    rerender(<BotaoConcluirLote quantidade={3} enviando aoVer={() => {}} />);
    expect(screen.getByRole("button", { name: "Concluir (3)" })).toBeDisabled();
  });
});
