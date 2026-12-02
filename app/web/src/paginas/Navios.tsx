import { Link } from "react-router-dom";

/**
 * Navios (menu, embaixo de Coletas). Por enquanto leva ao cadastro "Nossos navios" (N03); os cartões por viagem, a revisão e as
 * amostras entram nas próximas tarefas desta leva e ficam nesta mesma página.
 */
export default function Navios() {
  return (
    <section>
      <h1>Navios</h1>
      <p className="texto-secundario">O cadastro dos navios do laboratório. Cada coleta, embarque e laudo escolhe o navio nesta lista.</p>
      <p>
        <Link to="/navios/nossos" className="botao">
          Nossos navios
        </Link>
      </p>
    </section>
  );
}
