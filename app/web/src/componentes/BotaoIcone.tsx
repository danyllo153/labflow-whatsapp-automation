import type { ButtonHTMLAttributes, ReactNode } from "react";

import Dica from "./Dica";

/**
 * Botão só de ícone da leva de telas (CT-A1). O `rotulo` é OBRIGATÓRIO: vira o `aria-label` e o texto da dica
 * (sem ele o TypeScript não compila). Diga o que o botão FAZ, em português simples ("Baixa o Excel com o filtro atual").
 * O ícone vem por `children`, no traço que o app já usa (ver Icone.tsx / IconeMaterial.tsx).
 */
type Props = Omit<ButtonHTMLAttributes<HTMLButtonElement>, "aria-label" | "children"> & {
  rotulo: string;
  children: ReactNode;
};

export default function BotaoIcone({ rotulo, children, className, type = "button", ...resto }: Props) {
  return (
    <Dica texto={rotulo}>
      <button {...resto} type={type} className={className ? `botao-icone ${className}` : "botao-icone"} aria-label={rotulo}>
        {children}
      </button>
    </Dica>
  );
}
