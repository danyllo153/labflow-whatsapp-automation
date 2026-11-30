import { render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { describe, expect, it } from "vitest";

import RelatorioDiarioExcel from "../componentes/RelatorioDiarioExcel";

describe("Relatório diário em Excel", () => {
  it("baixa o do dia e o de um período com as datas escolhidas", async () => {
    render(<RelatorioDiarioExcel dia="2026-10-05" />);
    expect(screen.getByRole("link", { name: "Relatório do dia (Excel)" })).toHaveAttribute("href", "/relatorio-diario/excel?dia=2026-10-05");
    const de = screen.getByLabelText("De");
    const ate = screen.getByLabelText("Até");
    await userEvent.clear(de);
    await userEvent.type(de, "2026-10-01");
    await userEvent.clear(ate);
    await userEvent.type(ate, "2026-10-03");
    expect(screen.getByRole("link", { name: "Relatório de período (Excel)" })).toHaveAttribute("href", "/relatorio-diario/excel?de=2026-10-01&ate=2026-10-03");
  });

  it("não deixa baixar com a data final antes da inicial", async () => {
    render(<RelatorioDiarioExcel dia="2026-10-05" />);
    await userEvent.clear(screen.getByLabelText("De"));
    await userEvent.type(screen.getByLabelText("De"), "2026-10-09");
    await userEvent.clear(screen.getByLabelText("Até"));
    await userEvent.type(screen.getByLabelText("Até"), "2026-10-03");
    expect(screen.queryByRole("link", { name: "Relatório de período (Excel)" })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("A data inicial é depois da final");
    expect(screen.getByRole("button", { name: "Relatório de período (Excel)" })).toBeDisabled();
  });
});
