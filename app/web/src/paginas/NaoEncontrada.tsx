import { Link } from "react-router-dom";

import { nomeDoApp, useMarca } from "../marca";
import "./listas.css";

export default function NaoEncontrada() {
  const nome = nomeDoApp(useMarca());
  return (
    <section>
      <h1>Página não encontrada</h1>
      <div className="cartao pagina-vazia">
        <p>Esse endereço não existe no {nome}.</p>
        <p>
          <Link to="/" className="botao botao-principal botao-grande">
            Voltar ao Início
          </Link>
        </p>
      </div>
    </section>
  );
}
