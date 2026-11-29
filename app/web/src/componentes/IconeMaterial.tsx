/**
 * O ícone de cada material da esterilização (pedido de 25/10, rumo-do-app.md): Ponteira, Meio (placa de Petri),
 * Frasco (grande, vazio), Água de diluição (erlenmeyer), Descarte (lixeira) e Outro (mais). Todos no mesmo traço e na mesma cor do tema;
 * quem diferencia o tipo é o desenho (a cor do gráfico G4 segue no gráfico e na barra do botão).
 */

export const TIPOS_DE_MATERIAL = ["Ponteira", "Meio", "Frasco", "Descarte", "Outro", "Água de diluição"]; // ordem das cores --g4-*

export function corDoMaterial(tipo: string): string {
  return `material-cor-${Math.max(0, TIPOS_DE_MATERIAL.indexOf(tipo))}`;
}

// Todos no mesmo estilo: traço de 1,6 em 24x24, pontas redondas, e uma parte preenchida de leve ("duo") para dar corpo.
const DESENHOS: Record<string, JSX.Element> = {
  // ponteira de pipeta: argola no alto, cone fino e a faixa do filtro
  Ponteira: (
    <>
      <path className="duo" d="M9 5.5h6l-1.6 15.2h-2.8z" />
      <rect x="8" y="2.5" width="8" height="3" rx="1" />
      <path d="M9 5.5l1.6 15.2h2.8L15 5.5M9.7 10.5h4.6" />
    </>
  ),
  // placa de Petri com meio de cultura e colônias
  Meio: (
    <>
      <circle className="duo" cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="8.5" />
      <circle cx="12" cy="12" r="5.6" />
      <circle className="ponto" cx="10" cy="10.5" r="1" />
      <circle className="ponto" cx="14.2" cy="11.2" r="0.9" />
      <circle className="ponto" cx="11.8" cy="14.6" r="0.9" />
    </>
  ),
  // frasco de vidro com tampa e rótulo
  Frasco: (
    <>
      <path className="duo" d="M7 13.5h10v6a2 2 0 0 1-2 2H9a2 2 0 0 1-2-2z" />
      <rect x="9.3" y="2.5" width="5.4" height="2.5" rx="0.8" />
      <path d="M10 5v2.3L7 9.6v9.9a2 2 0 0 0 2 2h6a2 2 0 0 0 2-2V9.6L14 7.3V5M7 13.5h10" />
    </>
  ),
  // erlenmeyer com água (diluente)
  "Água de diluição": (
    <>
      <path className="duo" d="M7.9 14.8h8.2l2.6 4.3a1.1 1.1 0 0 1-1 1.7H6.3a1.1 1.1 0 0 1-1-1.7z" />
      <path d="M9.3 2.5h5.4M10.4 2.5v6.3L5.1 18.2a2.2 2.2 0 0 0 2 3.3h9.8a2.2 2.2 0 0 0 2-3.3l-5.3-9.4V2.5" />
      <path d="M8.6 17.6c1.1-.8 2.1-.8 3.4 0s2.3.8 3.4 0" />
    </>
  ),
  // lixeira de descarte
  Descarte: (
    <>
      <path className="duo" d="M6.5 6.5l1 13A1.5 1.5 0 0 0 9 21h6a1.5 1.5 0 0 0 1.5-1.5l1-13z" />
      <path d="M4 6.5h16M9.5 6.5V4h5v2.5M6.5 6.5l1 13A1.5 1.5 0 0 0 9 21h6a1.5 1.5 0 0 0 1.5-1.5l1-13M10 10.5v6M14 10.5v6" />
    </>
  ),
  // mais
  Outro: (
    <>
      <circle className="duo" cx="12" cy="12" r="9" />
      <circle cx="12" cy="12" r="9" />
      <path d="M12 8v8M8 12h8" />
    </>
  ),
};

export default function IconeMaterial({ tipo, tamanho = 22 }: { tipo: string; tamanho?: number }) {
  return (
    <svg
      className={`icone-material ${corDoMaterial(tipo)}`}
      width={tamanho}
      height={tamanho}
      viewBox="0 0 24 24"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.6"
      strokeLinecap="round"
      strokeLinejoin="round"
      aria-hidden="true"
      focusable="false"
    >
      {DESENHOS[tipo] ?? DESENHOS.Outro}
    </svg>
  );
}
