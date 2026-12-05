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
    await userEvent.type(de, "01/10/2026");
    await userEvent.clear(ate);
    await userEvent.type(ate, "03/10/2026");
    const periodo = screen.getByRole("link", { name: "Relatório de período (Excel)" });
    expect(periodo).toHaveAttribute("href", "/relatorio-diario/excel?de=2026-10-01&ate=2026-10-03");
    // D5b: mesmo estilo (principal) do botão do dia
    expect(periodo).toHaveClass("botao-principal");
    expect(screen.getByRole("link", { name: "Relatório do dia (Excel)" })).toHaveClass("botao-principal");
  });

  it("não deixa baixar com a data final antes da inicial", async () => {
    render(<RelatorioDiarioExcel dia="2026-10-05" />);
    await userEvent.clear(screen.getByLabelText("De"));
    await userEvent.type(screen.getByLabelText("De"), "09/10/2026");
    await userEvent.clear(screen.getByLabelText("Até"));
    await userEvent.type(screen.getByLabelText("Até"), "03/10/2026");
    expect(screen.queryByRole("link", { name: "Relatório de período (Excel)" })).not.toBeInTheDocument();
    expect(screen.getByRole("alert")).toHaveTextContent("A data inicial é depois da final");
    expect(screen.getByRole("button", { name: "Relatório de período (Excel)" })).toBeDisabled();
  });
});
