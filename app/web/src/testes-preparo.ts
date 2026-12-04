import "@testing-library/jest-dom/vitest";
import { configure } from "@testing-library/react";
import { createElement } from "react";
import { vi } from "vitest";

// O jsdom não desenha canvas: nos testes, o gráfico do Chart.js vira um <canvas> com as séries em data-series
// (nome e quantos pontos), para conferir o que foi montado sem depender do desenho.
function graficoFalso(props: { data: { datasets: { label?: string; data: unknown[] }[] }; type?: string; "aria-label"?: string }) {
  return createElement("canvas", {
    role: "img",
    "aria-label": props["aria-label"],
    "data-tipo": props.type ?? "bar",
    "data-series": JSON.stringify(props.data.datasets.map((d) => [d.label, d.data.length])),
  });
}
vi.mock("react-chartjs-2", () => ({ Chart: graficoFalso, Bar: graficoFalso, Line: graficoFalso, Doughnut: graficoFalso }));

// Os testes das telas renderizam o <App/> inteiro, e com os arquivos rodando em paralelo (e a máquina ocupada) o primeiro
// findBy*, que espera a sessão e depois a lista, passava de 1 s (AppsFaseE, ImportarBombas: "Unable to find role", reproduzido
// com dois vitest ao mesmo tempo). findBy* devolve assim que acha: o teste certo não fica mais lento; só o que falha demora a falhar.
// Nenhuma verificação foi afrouxada.
configure({ asyncUtilTimeout: 5000 });
