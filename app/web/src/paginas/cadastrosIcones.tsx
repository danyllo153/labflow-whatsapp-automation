import type { ReactNode } from "react";

/**
 * Ícones de traço simples das telas de cadastro (CT-A3), no mesmo estilo do conjunto do app (24x24, `currentColor`).
 * Decorativos: o texto do botão (ou o `aria-label`) é quem diz o que ele faz.
 */
function Tracado({ children }: { children: ReactNode }) {
  return (
    <svg width="16" height="16" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
      {children}
    </svg>
  );
}

export const IcMais = () => (
  <Tracado>
    <path d="M12 5v14M5 12h14" />
  </Tracado>
);
export const IcLapis = () => (
  <Tracado>
    <path d="M12 20h9M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4z" />
  </Tracado>
);
export const IcDesligar = () => (
  <Tracado>
    <path d="M12 3v9M6.4 6.6a8 8 0 1 0 11.2 0" />
  </Tracado>
);
export const IcReativar = () => (
  <Tracado>
    <path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5" />
  </Tracado>
);
export const IcLixeira = () => (
  <Tracado>
    <path d="M3 6h18M8 6V4h8v2M6 6l1 14h10l1-14M10 11v5M14 11v5" />
  </Tracado>
);
export const IcSalvar = () => (
  <Tracado>
    <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2zM17 21v-8H7v8M7 3v5h8" />
  </Tracado>
);
export const IcFechar = () => (
  <Tracado>
    <path d="M18 6 6 18M6 6l12 12" />
  </Tracado>
);
export const IcFaixa = () => (
  <Tracado>
    <path d="M14 14.8V5a2 2 0 0 0-4 0v9.8a4 4 0 1 0 4 0z" />
  </Tracado>
);
export const IcHistorico = () => (
  <Tracado>
    <path d="M3 12a9 9 0 1 0 3-6.7L3 8M3 3v5h5M12 7v5l3 2" />
  </Tracado>
);
