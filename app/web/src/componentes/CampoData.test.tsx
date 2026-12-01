import { fireEvent, render, screen } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { useState } from "react";
import { describe, expect, it } from "vitest";
import { CampoData, CampoHora } from "./CampoData";
import { dataParaIso, horaParaIso, isoParaData, mascararData, mascararHora } from "./campoDataHora";

describe("formatação DD/MM/AAAA", () => {
  it("põe as barras enquanto digita", () => {
    expect(mascararData("2")).toBe("2");
    expect(mascararData("2512")).toBe("25/12");
    expect(mascararData("25122026")).toBe("25/12/2026");
    expect(mascararData("25/12/2026999")).toBe("25/12/2026");
  });
  it("converte para ISO e de volta", () => {
    expect(dataParaIso("25/12/2026")).toBe("2026-12-25");
    expect(isoParaData("2026-12-25")).toBe("25/12/2026");
    expect(isoParaData("2026-12-25T10:00:00-03:00")).toBe("25/12/2026");
    expect(isoParaData("")).toBe("");
  });
  it("recusa data incompleta ou que não existe", () => {
    expect(dataParaIso("25/12")).toBe("");
    expect(dataParaIso("31/02/2026")).toBe("");
    expect(dataParaIso("29/02/2028")).toBe("2028-02-29");
    expect(dataParaIso("29/02/2027")).toBe("");
  });
  it("hora em 24 h", () => {
    expect(mascararHora("0830")).toBe("08:30");
    expect(horaParaIso("08:30")).toBe("08:30");
    expect(horaParaIso("08:30:00")).toBe("08:30");
    expect(horaParaIso("24:00")).toBe("");
    expect(horaParaIso("08:7")).toBe("");
  });
});

function Teste({ max }: { max?: string }) {
  const [v, setV] = useState("2026-03-05");
  const [h, setH] = useState("");
  return (
    <>
      <CampoData aria-label="Data" value={v} max={max} onChange={(e) => setV(e.target.value)} />
      <CampoHora aria-label="Hora" value={h} onChange={(e) => setH(e.target.value)} />
      <output data-testid="iso">{`${v}|${h}`}</output>
    </>
  );
}

describe("CampoData e CampoHora", () => {
  it("mostra a data em DD/MM/AAAA e entrega ISO", async () => {
    render(<Teste />);
    const campo = screen.getByLabelText("Data") as HTMLInputElement;
    expect(campo.value).toBe("05/03/2026");
    await userEvent.clear(campo);
    await userEvent.type(campo, "25122026");
    expect(campo.value).toBe("25/12/2026");
    expect(screen.getByTestId("iso").textContent).toBe("2026-12-25|");
  });
  it("data incompleta entrega vazio e acusa erro de preenchimento", async () => {
    render(<Teste />);
    const campo = screen.getByLabelText("Data") as HTMLInputElement;
    await userEvent.clear(campo);
    await userEvent.type(campo, "2512");
    expect(campo.value).toBe("25/12");
    expect(screen.getByTestId("iso").textContent).toBe("|");
    expect(campo.validity.customError).toBe(true);
  });
  it("respeita o máximo", async () => {
    render(<Teste max="2026-06-30" />);
    const campo = screen.getByLabelText("Data") as HTMLInputElement;
    await userEvent.clear(campo);
    await userEvent.type(campo, "01072026");
    expect(campo.validity.customError).toBe(true);
    expect(campo.validationMessage).toContain("30/06/2026");
  });
  it("calendário nativo preenche o texto em DD/MM/AAAA", () => {
    const { container } = render(<Teste />);
    const nativo = container.querySelector("input[type=date]") as HTMLInputElement;
    fireEvent.change(nativo, { target: { value: "2026-11-30" } });
    expect((screen.getByLabelText("Data") as HTMLInputElement).value).toBe("30/11/2026");
    expect(screen.getByTestId("iso").textContent).toBe("2026-11-30|");
  });
  it("hora 24 h com máscara", async () => {
    render(<Teste />);
    const campo = screen.getByLabelText("Hora") as HTMLInputElement;
    await userEvent.type(campo, "1830");
    expect(campo.value).toBe("18:30");
    expect(screen.getByTestId("iso").textContent).toBe("2026-03-05|18:30");
  });
});
