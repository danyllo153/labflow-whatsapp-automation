import { cloneElement, useEffect, useId, useLayoutEffect, useRef, useState } from "react";
import type { MouseEvent, ReactElement, ReactNode } from "react";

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
  const balao = useRef<HTMLSpanElement>(null);

  // Botão perto da borda: empurra a dica para dentro da janela (antes ela saía cortada à direita) e, se faltar
  // espaço em cima, mostra embaixo.
  useLayoutEffect(() => {
    const el = balao.current;
    if (!el) return;
    el.style.removeProperty("--dica-desloca");
    el.classList.remove("dica-abaixo");
    if (!aberta) return;
    const margem = 8;
    const r = el.getBoundingClientRect();
    let desloca = 0;
    if (r.right > window.innerWidth - margem) desloca = window.innerWidth - margem - r.right;
    else if (r.left < margem) desloca = margem - r.left;
    if (desloca) el.style.setProperty("--dica-desloca", `${Math.round(desloca)}px`);
    if (r.top < margem) el.classList.add("dica-abaixo");
  }, [aberta]);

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

  // S13: botão `disabled` não recebe foco, então a dica nunca abria no teclado. Troca por aria-disabled (continua focável)
  // e segura o clique: desligado não faz nada, nem envia formulário.
  const filhoProps = children.props as { disabled?: boolean; onClick?: (e: MouseEvent<HTMLElement>) => void };
  const desligado = filhoProps.disabled === true;
  const propsDoFilho: Record<string, unknown> = { "aria-describedby": id };
  if (desligado) {
    propsDoFilho.disabled = undefined;
    propsDoFilho["aria-disabled"] = true;
    propsDoFilho.onClick = (e: MouseEvent<HTMLElement>) => e.preventDefault();
  }

  return (
    <span
      className="dica-ancora"
      onMouseEnter={abrirPorMouse}
      onMouseLeave={() => setMouse(false)}
      onFocus={abrirPorFoco}
      onBlur={() => setFoco(false)}
    >
      {cloneElement(children, propsDoFilho)}
      <span ref={balao} id={id} role="tooltip" className="dica-balao" hidden={!aberta}>
        {texto}
      </span>
    </span>
  );
}
