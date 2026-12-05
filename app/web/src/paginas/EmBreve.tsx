import { Link } from "react-router-dom";

import type { ItemDoMenu } from "../menu";
import "./listas.css";

export default function EmBreve({ item }: { item: ItemDoMenu }) {
  return (
    <section>
      <h1>{item.rotulo}</h1>
      <div className="cartao pagina-vazia">
        <p>
          <span className="etiqueta etiqueta-pendente">Em breve</span>
        </p>
        <p>Esta parte do app ainda está sendo construída.</p>
        {item.tarefa && <p className="texto-secundario">Etapa: {item.tarefa}</p>}
        <p>
          <Link to="/" className="botao botao-principal botao-grande">
            Voltar ao Início
          </Link>
        </p>
      </div>
    </section>
  );
}
