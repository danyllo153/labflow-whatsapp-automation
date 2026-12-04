import { render, screen, within } from "@testing-library/react";
import userEvent from "@testing-library/user-event";
import { MemoryRouter } from "react-router-dom";
import { afterEach, describe, expect, it, vi } from "vitest";

import App from "../App";
import { ProvedorDeSessao } from "../sessao";
import { ANA, servidorFalso } from "../testes-servidor";
import type { DadosPendencias } from "./PendenciasProximoTurno";

const BASE: DadosPendencias = {
  turno: "Manhã",
  dia: "2026-10-22",
  pode_passar: true,
  meios: ["OSA", "PDA", "Wort", "PCA", "YEGCA", "Caldo BAT", "Meio BAT", "CR ES", "UPEB"],
  itens_esterilizar: ["Frascos", "Conexões", "Frascos de coleta", "Ponteiras", "Descarte"],
  limite_texto: 200,
  passadas: [],
};

function abrir(dados: DadosPendencias = BASE, rotas: Parameters<typeof servidorFalso>[0] = {}) {
  const api = servidorFalso({
    "GET /me": () => ({ status: 200, corpo: ANA }),
    "GET /turno/pendencias": () => ({ status: 200, corpo: dados }),
    ...rotas,
  });
  render(
    <MemoryRouter initialEntries={["/turno"]} future={{ v7_startTransition: true, v7_relativeSplatPath: true }}>
      <ProvedorDeSessao>
        <App />
      </ProvedorDeSessao>
    </MemoryRouter>,
  );
  return api;
}

const cartao = () => screen.findByRole("region", { name: "Pendências para o próximo turno" });

afterEach(() => vi.unstubAllGlobals());

describe("Turno: pendências para o próximo turno", () => {
  it("fica ao lado de Quem fez o quê e abre as listas de meios e de itens", async () => {
    abrir();
    const c = await cartao();
    expect(c.parentElement).toBe((await screen.findByRole("region", { name: "Atividades realizadas" })).parentElement);
    await userEvent.click(within(c).getByRole("button", { name: "Preparar" }));
    const meios = within(c).getByRole("group", { name: "Meios para preparar" });
    expect(within(meios).getAllByRole("button").map((b) => b.textContent)).toEqual(BASE.meios);
    await userEvent.click(within(c).getByRole("button", { name: "Esterilizar" }));
    const itens = within(c).getByRole("group", { name: "Itens para esterilizar" });
    expect(within(itens).getAllByRole("button").map((b) => b.textContent)).toEqual(BASE.itens_esterilizar);
  });

  it("escolhe vários itens, marca o plaquear só de um meio e grava tudo num clique", async () => {
    const api = abrir(BASE, {
      "POST /turno/pendencias": () => ({
        status: 201,
        corpo: { ...BASE, passadas: [{ id: 1, texto: "Preparar OSA e plaquear", quem: "Ana Souza", quando: "10:00", resolvida: false }] },
      }),
    });
    const c = await cartao();
    const passar = within(c).getByRole("button", { name: "Passar como pendência" });
    expect(passar).toBeDisabled();
    await userEvent.type(within(c).getByLabelText("Pendência escrita"), "Conferir a balança");
    await userEvent.click(within(c).getByRole("button", { name: "Preparar" }));
    await userEvent.click(within(c).getByRole("button", { name: "OSA" }));
    await userEvent.click(within(c).getByRole("button", { name: "PDA" }));
    await userEvent.click(within(c).getByRole("button", { name: "Esterilizar" }));
    await userEvent.click(within(c).getByRole("button", { name: "Ponteiras" }));
    const escolhidas = within(c).getByRole("list", { name: "Escolhidas para passar" });
    expect(within(escolhidas).getAllByRole("checkbox")).toHaveLength(2); // só os meios têm o "Plaquear: sim"
    expect(within(escolhidas).getAllByRole("checkbox").every((x) => !(x as HTMLInputElement).checked)).toBe(true);
    await userEvent.click(within(escolhidas).getAllByRole("checkbox")[0]);
    await userEvent.click(passar);
    expect(api.chamadas.find((x) => x.rota === "POST /turno/pendencias")?.corpo).toEqual({
      itens: [
        { tipo: "livre", texto: "Conferir a balança" },
        { tipo: "preparar", meio: "OSA", plaquear: true },
        { tipo: "preparar", meio: "PDA", plaquear: false },
        { tipo: "esterilizar", item: "Ponteiras" },
      ],
    });
    expect(await within(c).findByText("Preparar OSA e plaquear")).toBeInTheDocument();
    expect(within(c).queryByRole("list", { name: "Escolhidas para passar" })).not.toBeInTheDocument(); // limpou
    expect(within(c).getByLabelText("Pendência escrita")).toHaveValue("");
  });

  it("clicar de novo no meio tira da lista e o texto livre respeita o limite", async () => {
    abrir();
    const c = await cartao();
    expect(within(c).getByLabelText("Pendência escrita")).toHaveAttribute("maxLength", "200");
    await userEvent.click(within(c).getByRole("button", { name: "Preparar" }));
    await userEvent.click(within(c).getByRole("button", { name: "UPEB" }));
    expect(within(c).getByRole("list", { name: "Escolhidas para passar" })).toHaveTextContent("Preparar UPEB");
    await userEvent.click(within(c).getByRole("button", { name: "UPEB" }));
    expect(within(c).queryByRole("list", { name: "Escolhidas para passar" })).not.toBeInTheDocument();
  });

  it("texto da pendência entra como texto (nunca como HTML) e quem só consulta não vê o formulário", async () => {
    abrir({ ...BASE, pode_passar: false, passadas: [{ id: 2, texto: "<img src=x onerror=alert(1)>", quem: "Ana Souza", quando: "09:00", resolvida: true }] });
    const c = await cartao();
    expect(within(c).getByText("<img src=x onerror=alert(1)>")).toBeInTheDocument();
    expect(c.querySelector("img")).toBeNull();
    expect(within(c).queryByRole("button", { name: "Passar como pendência" })).not.toBeInTheDocument();
  });

  it("Já resolvi: resolve a pendência passada neste turno (sem apagar) e o botão some nas já resolvidas", async () => {
    const passadas = [
      { id: 1, texto: "Preparar OSA", quem: "Ana Souza", quando: "09:00", resolvida: false },
      { id: 2, texto: "Esterilizar Frascos", quem: "Ana Souza", quando: "09:05", resolvida: true },
    ];
    const api = abrir({ ...BASE, passadas }, {
      "PUT /turno/pendencias/1/retirar": () => ({ status: 200, corpo: { ...BASE, passadas: passadas.map((p) => ({ ...p, resolvida: true })) } }),
    });
    const c = await cartao();
    expect(within(c).getAllByRole("button", { name: /^Já resolvi/ })).toHaveLength(1); // a resolvida não tem o botão
    await userEvent.click(within(c).getByRole("button", { name: "Já resolvi: Preparar OSA" }));
    expect(api.chamadas.some((x) => x.rota === "PUT /turno/pendencias/1/retirar")).toBe(true);
    expect(await within(c).findAllByText("Resolvida")).toHaveLength(2);
    expect(within(c).queryByRole("button", { name: /^Já resolvi/ })).not.toBeInTheDocument();
  });

  it("quem só consulta não vê o Já resolvi", async () => {
    abrir({ ...BASE, pode_passar: false, passadas: [{ id: 1, texto: "Preparar OSA", quem: "Ana Souza", quando: "09:00", resolvida: false }] });
    const c = await cartao();
    expect(within(c).queryByRole("button", { name: /^Já resolvi/ })).not.toBeInTheDocument();
  });

  it("mostra o erro do servidor ao gravar", async () => {
    abrir(BASE, { "POST /turno/pendencias": () => ({ status: 422, corpo: { detail: "Escreva a pendência." } }) });
    const c = await cartao();
    await userEvent.type(within(c).getByLabelText("Pendência escrita"), "algo");
    await userEvent.click(within(c).getByRole("button", { name: "Passar como pendência" }));
    expect(await within(c).findByRole("alert")).toHaveTextContent("Escreva a pendência");
  });
});
