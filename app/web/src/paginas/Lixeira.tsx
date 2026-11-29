import { useCallback, useEffect, useState } from "react";

import { enviarJson, lerJson } from "../api";

/** Lixeira (29/11): o que foi excluído nos últimos 30 dias, quem excluiu e quando. Restaurar devolve o registro como era,
 * com tudo que estava ligado a ele; passados os 30 dias, some de vez. Qualquer pessoa pode restaurar. */

interface Item {
  id: number;
  tipo: string;
  tela: string;
  rotulo: string;
  itens: number;
  excluido_por: string | null;
  excluido_em: string;
  dias_restantes: number;
}

interface Dados {
  dias: number;
  itens: Item[];
}

export default function Lixeira() {
  const [dados, setDados] = useState<Dados | null>(null);
  const [erro, setErro] = useState(""); // da lista
  const [falha, setFalha] = useState<{ id: number; texto: string } | null>(null); // do restaurar: no cartão do item
  const [aviso, setAviso] = useState("");

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<Dados>("/lixeira"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  async function restaurar(item: Item) {
    setErro("");
    setAviso("");
    setFalha(null);
    let motivo = "";
    try {
      await enviarJson(`/lixeira/${item.id}/restaurar`);
      setAviso(`${item.rotulo} voltou para ${item.tela}.`);
    } catch (e) {
      motivo = e instanceof Error ? e.message : "Não foi possível restaurar.";
    }
    await carregar();
    if (motivo) setFalha({ id: item.id, texto: motivo });
  }

  return (
    <section className="lixeira">
      <h1>Lixeira</h1>
      <p className="texto-secundario">
        O que você exclui nas telas fica aqui por {dados?.dias ?? 30} dias. Restaurar devolve o registro como era, com o que estava ligado a ele.
        Depois disso, some de vez.
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {aviso && (
        <p role="status" className="mensagem-ok aviso-restaurado" ref={(e) => e?.scrollIntoView?.({ block: "nearest", behavior: "smooth" })}>
          {aviso}
        </p>
      )}
      {dados && dados.itens.length === 0 && (
        <div className="cartao">
          <p>A Lixeira está vazia.</p>
        </div>
      )}
      {dados?.itens.map((i) => (
        <section key={i.id} className="cartao" aria-label={i.rotulo}>
          <div className="linha-turno">
            <div>
              <h2>{i.rotulo}</h2>
              <p className="texto-secundario">
                {i.tela} · excluído por {i.excluido_por ?? "?"} em {i.excluido_em}
                {i.itens > 1 && ` · ${i.itens} registros foram junto`}
              </p>
              <p className="texto-secundario">
                {i.dias_restantes > 0
                  ? `Some de vez em ${i.dias_restantes} ${i.dias_restantes === 1 ? "dia" : "dias"}.`
                  : "Some de vez hoje."}
              </p>
            </div>
            <button type="button" className="botao botao-principal" aria-label={`Restaurar ${i.rotulo}`} onClick={() => void restaurar(i)}>
              Restaurar
            </button>
          </div>
          {falha?.id === i.id && (
            <p className="mensagem-erro" role="alert" ref={(e) => e?.scrollIntoView?.({ block: "nearest", behavior: "smooth" })}>
              {falha.texto}
            </p>
          )}
        </section>
      ))}
    </section>
  );
}
