import { Link } from "react-router-dom";

import { nomeDoApp, useMarca } from "../marca";

export default function NaoEncontrada() {
  const nome = nomeDoApp(useMarca());
  return (
    <section>
      <h1>Página não encontrada</h1>
      <div className="cartao">
        <p>Esse endereço não existe no {nome}.</p>
        <p>
          <Link to="/">Voltar ao Início</Link>
        </p>
      </div>
    </section>
  );
}
