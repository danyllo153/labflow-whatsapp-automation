import { cloneElement, useEffect, useId, useState } from "react";
import type { ReactElement, ReactNode } from "react";

/**
 * Dica (tooltip acessível) da leva de telas (CT-A1). Abre no foco e no mouse, fecha ao sair e com Esc.
 * O texto vem por JSX (nunca HTML em texto): um `<script>` escrito na dica aparece como texto, não roda.
 * O elemento filho recebe `aria-describedby` apontando para a dica, então o leitor de tela lê a explicação.
 * Uso: <Dica texto="Baixa o Excel com o filtro atual"><button>Exportar</button></Dica>
 */
type Props = {
  texto: ReactNode;
  children: ReactElement;
};

export default function Dica({ texto, children }: Props) {
  const id = useId();
  const [mouse, setMouse] = useState(false);
  const [foco, setFoco] = useState(false);
  const [fechadaPorEsc, setFechadaPorEsc] = useState(false);
  const aberta = (mouse || foco) && !fechadaPorEsc;

  useEffect(() => {
    if (!aberta) return;
    function aoTeclar(e: KeyboardEvent) {
      if (e.key === "Escape") setFechadaPorEsc(true);
    }
    document.addEventListener("keydown", aoTeclar);
    return () => document.removeEventListener("keydown", aoTeclar);
  }, [aberta]);

  function abrirPorMouse() {
    setFechadaPorEsc(false);
    setMouse(true);
  }
  function abrirPorFoco() {
    setFechadaPorEsc(false);
    setFoco(true);
  }

  return (
    <span
      className="dica-ancora"
      onMouseEnter={abrirPorMouse}
      onMouseLeave={() => setMouse(false)}
      onFocus={abrirPorFoco}
      onBlur={() => setFoco(false)}
    >
      {cloneElement(children, { "aria-describedby": id })}
      <span id={id} role="tooltip" className="dica-balao" hidden={!aberta}>
        {texto}
      </span>
    </span>
  );
}
