import { useCallback, useEffect, useState } from "react";
import { Link, useNavigate } from "react-router-dom";

import { lerJson } from "../api";
import { useSessao } from "../sessao";
import { DestinoColorido, useCoresDeDestino } from "./navios/CoresDeDestino";
import NovoNavio from "./navios/NovoNavio";
import { formatarData, type ViagemResumo } from "./navios/tipos";

/**
 * Navios (menu, embaixo de Coletas), tarefa N06: um cartão por viagem (navio + viagem, destino, revisão, amostras, coletadas e
 * analisadas), filtro "Em andamento", botões "Nossos navios" e "Destinos" e a janela "Novo navio". Textos só pelo React.
 */
export default function Navios() {
  const corDe = useCoresDeDestino();
  const { pessoa } = useSessao();
  const podeEscrever = !!pessoa?.pode.includes("registrar_coleta");
  const navegar = useNavigate();
  const [viagens, setViagens] = useState<ViagemResumo[] | null>(null);
  const [soAndamento, setSoAndamento] = useState(false);
  const [erro, setErro] = useState("");
  const [novo, setNovo] = useState(false);

  const carregar = useCallback(async () => {
    try {
      setViagens(await lerJson<ViagemResumo[]>(`/navios/viagens${soAndamento ? "?so_andamento=true" : ""}`));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, [soAndamento]);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  return (
    <section>
      <h1>Navios</h1>
      <p className="texto-secundario">Cada cartão é uma viagem: o navio e a viagem são o rastreio das coletas, análises, embarque e laudos.</p>
      <p className="acoes">
        <Link to="/navios/nossos" className="botao">
          Nossos navios
        </Link>{" "}
        <Link to="/navios/destinos" className="botao">
          Destinos
        </Link>{" "}
        {podeEscrever && (
          <button type="button" className="botao botao-principal" onClick={() => setNovo(true)}>
            Novo navio
          </button>
        )}{" "}
        <button type="button" className="botao-secundario" aria-pressed={soAndamento} onClick={() => setSoAndamento((v) => !v)}>
          Em andamento
        </button>
      </p>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {viagens && viagens.length === 0 && (
        <p className="texto-secundario">{soAndamento ? "Nenhuma viagem em andamento." : 'Nenhuma viagem cadastrada ainda. Use "Novo navio".'}</p>
      )}
      <div className="grade-cartoes-navio">
        {viagens?.map((v) => (
          <article key={v.id} className="cartao cartao-viagem" aria-label={`Navio ${v.navio} viagem ${v.viagem}`}>
            <h2>
              <Link to={`/navios/viagem/${v.id}`}>
                {v.navio} · viagem {v.viagem}
              </Link>
            </h2>
            <p>
              <span className={v.situacao === "em andamento" ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-neutra"}>
                {v.situacao === "em andamento" ? "Em andamento" : "Encerrada"}
              </span>
               {v.destino && <DestinoColorido nome={v.destino} cor={corDe(v.destino)} rotulo="Destino: " />}
            </p>
            <p className="texto-secundario">{v.revisao ? `Revisão ${v.revisao} de ${formatarData(v.data_revisao)}` : "Sem revisão"}</p>
            <p>{v.amostras} amostras</p>
            <Barra rotulo="coletadas" valor={v.coletadas} total={v.amostras} />
            <Barra rotulo="analisadas" valor={v.analisadas} total={v.amostras} />
          </article>
        ))}
      </div>
      {novo && (
        <NovoNavio
          onFechar={() => setNovo(false)}
          onGravado={(id) => {
            setNovo(false);
            navegar(`/navios/viagem/${id}`);
          }}
        />
      )}
    </section>
  );
}

function Barra({ rotulo, valor, total }: { rotulo: string; valor: number; total: number }) {
  return (
    <p className="barra-linha">
      <span>
        {valor} de {total} {rotulo}
      </span>
      <progress value={valor} max={Math.max(total, 1)} aria-label={`${valor} de ${total} ${rotulo}`} />
    </p>
  );
}
