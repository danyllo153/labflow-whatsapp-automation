import { useCallback, useEffect, useState, type FormEvent } from "react";

import { enviarJson, lerJson } from "../api";
import BotaoCorrigir from "../componentes/BotaoCorrigir";
import BotaoExcluir from "../componentes/BotaoExcluir";

/**
 * "Atividades realizadas" e linha do tempo do turno (APP-033): o que o laboratório fez, com quem e a que horas.
 * As linhas livres substituem o campo escrito à mão do relatório em Excel; o resto vem sozinho dos registros do app.
 */

export interface Registro {
  tipo: "coleta" | "nfc" | "drop" | "esterilizacao" | "estufa" | "atividade" | "livre" | "pendencia";
  texto: string;
  quem: string;
  quando: string; // HH:MM
  id: number | null;
  pode_excluir: boolean;
}

export interface RegistrosDoTurno {
  turno: string;
  dia: string;
  pode_escrever: boolean;
  itens: Registro[];
}

const ROTULO: Record<Registro["tipo"], string> = {
  coleta: "Coleta",
  nfc: "Leitura",
  drop: "Drop",
  esterilizacao: "Esterilização",
  estufa: "Estufa",
  atividade: "Atividade",
  livre: "Anotação",
  pendencia: "Pendência",
};

const ATUALIZAR_A_CADA_MS = 30_000;

export default function RegistrosDoTurnoCartao() {
  const [dados, setDados] = useState<RegistrosDoTurno | null>(null);
  const [erro, setErro] = useState("");
  const [texto, setTexto] = useState("");
  const [enviando, setEnviando] = useState(false);
  const [pessoa, setPessoa] = useState<string | null>(null); // filtro "quem fez o quê"; nulo = todos

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<RegistrosDoTurno>("/turno/registros"));
    } catch {
      /* a linha do tempo é um extra: sem ela o resto da tela segue */
    }
  }, []);

  useEffect(() => {
    void carregar();
    const relogio = window.setInterval(() => void carregar(), ATUALIZAR_A_CADA_MS);
    return () => window.clearInterval(relogio);
  }, [carregar]);

  async function escrever(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    try {
      setDados(await enviarJson<RegistrosDoTurno>("/turno/registros", { texto }));
      setTexto("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível gravar.");
    } finally {
      setEnviando(false);
    }
  }

  if (!dados) return null;
  const pessoas = [...new Set(dados.itens.map((r) => r.quem))];
  const itens = pessoa ? dados.itens.filter((r) => r.quem === pessoa) : dados.itens;

  return (
    <section className="cartao registros-turno" aria-label="Atividades realizadas">
      <div className="titulo-com-acao">
        <h2>
          Quem fez o quê <span className="contador">{dados.itens.length}</span>
        </h2>
        {pessoas.length > 1 && (
          <div className="filtro-pessoas" role="group" aria-label="Filtrar por pessoa">
            <button type="button" className="pilula" aria-pressed={pessoa === null} onClick={() => setPessoa(null)}>
              Todos
            </button>
            {pessoas.map((p) => (
              <button key={p} type="button" className="pilula" aria-pressed={pessoa === p} onClick={() => setPessoa(pessoa === p ? null : p)}>
                {p.split(" ")[0]}
              </button>
            ))}
          </div>
        )}
      </div>
      {dados.pode_escrever && (
        <form className="linha-registro" onSubmit={escrever}>
          <label className="campo">
            <span>O que foi feito</span>
            <input value={texto} maxLength={200} onChange={(e) => setTexto(e.target.value)} placeholder="Ex.: troca das ponteiras da bancada 2" />
          </label>
          <button type="submit" className="botao botao-principal" disabled={enviando || !texto.trim()}>
            Anotar
          </button>
        </form>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {itens.length === 0 ? (
        <p className="texto-secundario">Nada registrado neste turno ainda.</p>
      ) : (
        <ul className="linha-do-tempo">
          {itens.map((r, n) => (
            <li key={`${r.tipo}-${r.id ?? n}-${r.quando}`}>
              <span className={`etiqueta etiqueta-tipo-${r.tipo}`}>{ROTULO[r.tipo]}</span>
              <span className="texto-registro">{r.texto}</span>
              <span className="texto-secundario quem-registro">{r.quem}</span>
              <span className="hora-registro">{r.quando}</span>
              {r.pode_excluir && r.id !== null && (
                <span className="acoes-registro">
                  <BotaoCorrigir
                    tipo="registros_turno"
                    id={r.id}
                    oQue={`a anotação "${r.texto}"`}
                    campos={[{ chave: "texto", rotulo: "O que foi feito", valor: r.texto, maxLength: 200, tipo: "textarea" }]}
                    aoCorrigir={() => void carregar()}
                  />
                  <BotaoExcluir tipo="registros_turno" id={r.id} oQue={`a anotação "${r.texto}"`} aoExcluir={() => void carregar()} />
                </span>
              )}
            </li>
          ))}
        </ul>
      )}
    </section>
  );
}
