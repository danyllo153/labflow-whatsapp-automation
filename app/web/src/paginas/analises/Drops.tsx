import Dica from "../../componentes/Dica";
import BotaoExcluir from "../../componentes/BotaoExcluir";
import { useEffect, useState } from "react";

import { useSessao } from "../../sessao";
import { classeDaSituacao } from "../dados/formatos";
import {
  AppDeAnalise,
  Busca,
  dm,
  Numeros,
  PerguntaDaAcao,
  PreviaDaGravacao,
  Resultados,
  useAcao,
  useGravacao,
  useLista,
  useMarcados,
} from "./comum";
import { BotaoConcluirLote, MAXIMO_POR_VEZ, URL_DO_LOTE } from "./ConcluirEmLote";
import { ABAS_FINAIS } from "./Instrucao";

/** Drops D5, D10 e D15 e o desvio de drop em 7, 13 e 25 °C (Fase E, E5; funções da 044). */

interface Drop {
  drop_id: number;
  drop: string;
  origem: string;
  tanque: string;
  navio: string | null;
  data_coleta: string;
  prevista: string;
  situacao: string;
}

export const ABAS_DROPS = [
  { aba: "concluir", rotulo: "Para concluir" },
  { aba: "resultados", rotulo: "Resultados" },
  ...ABAS_FINAIS,
];

const limparNavio = (navio: string) => navio.replace(/\s*\/\s*/g, "/"); // "042/ 26" vira "042/26"
const nomeDo = (d: { navio: string | null; tanque: string; drop: string }) => `${d.navio ? `${limparNavio(d.navio)} ` : ""}tanque ${d.tanque} · ${d.drop}`;

export default function Drops() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useState("");
  const lista = useLista<{ pendentes: Drop[] }>("/analises/drops", busca);
  const pendentes = lista.dados?.pendentes ?? [];
  const atrasados = pendentes.filter((d) => d.situacao === "Atrasado").length;

  return (
    <AppDeAnalise
      app="drops"
      sigla="D"
      cor="verde"
      titulo="Drops"
      descricao="D5, D10 e D15 de cada coleta e a abertura do desvio de drop; os desvios abertos ficam em Desvios."
      abas={ABAS_DROPS.map((a) =>
        a.aba === "concluir" ? { ...a, contador: atrasados } : a,
      )}
    >
      {(aba) => (
        <>
          {aba !== "resultados" && (
            <>
              <Numeros
                itens={[
                  { rotulo: "Atrasados", valor: atrasados, tom: "atrasado" },
                  { rotulo: "Vencem hoje", valor: pendentes.length - atrasados, tom: "hoje" },
                ]}
              />
              <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar tanque ou navio" dica="Tanque ou navio" />
              {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
              {!lista.dados && !lista.erro && <p className="carregando">Carregando...</p>}
            </>
          )}
          {aba === "concluir" && lista.dados && <Pendentes drops={pendentes} pode={pode} aoGravar={lista.recarregar} />}
          {aba === "resultados" && (
            <Resultados
              paginas={[
                { caminho: "/paginas/drops", titulo: "Drops", descricao: "todos os drops, com quem concluiu" },
                { caminho: "/paginas/desvios", titulo: "Desvios", descricao: "de drop e de tanque" },
              ]}
            />
          )}
        </>
      )}
    </AppDeAnalise>
  );
}

function Pendentes({ drops, pode, aoGravar }: { drops: Drop[]; pode: boolean; aoGravar: () => void }) {
  const m = useMarcados<number>();
  const g = useGravacao(URL_DO_LOTE, () => (m.limpar(), aoGravar()));
  const acao = useAcao(() => aoGravar());
  const ids = drops.map((d) => d.drop_id);
  // a lista vem marcada (decisão de 24/10), como no "Concluir drops" do Início; o analista desmarca o que não fez.
  // O lote vai até 50 por vez: com mais drops, só os 50 primeiros vêm marcados.
  useEffect(() => m.todos(ids.slice(0, MAXIMO_POR_VEZ).filter((i) => !m.tem(i))), [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  if (drops.length === 0) return <p className="texto-secundario">Nenhum drop atrasado nem para hoje.</p>;
  const marcados = drops.filter((d) => m.tem(d.drop_id));
  return (
    <div className="cartao">
      <h2>Drops para concluir</h2>
      <p className="texto-secundario">Marque os que estão ok e veja a prévia. Drop não ok: abra o desvio pelo botão da linha; ele passa a ser acompanhado em Desvios.</p>
      <ul className="lista-marcavel lista-drops">
        {pode && (
          <li className="lista-todos">
            <label>
              <input type="checkbox" onChange={() => (m.todos(drops.map((d) => d.drop_id)), g.voltar())} /> <strong>Todos</strong>
            </label>
          </li>
        )}
        {drops.map((d) => (
          <li key={d.drop_id}>
            <label>
              {pode && <input type="checkbox" checked={m.tem(d.drop_id)} onChange={() => (m.alternar(d.drop_id), g.voltar())} />}
              <span title={nomeDo(d)}>{nomeDo(d)}</span>
              <span className="texto-secundario" title={`coleta ${dm(d.data_coleta)} · prevista ${dm(d.prevista)}`}> · coleta {dm(d.data_coleta)} · prevista {dm(d.prevista)}</span>{" "}
              <span className={classeDaSituacao(d.situacao)}>{d.situacao}</span>
            </label>
            {pode && (
              <Dica texto="Abre um desvio para repetir este drop em 7, 13 e 25 °C">
                <button
                  type="button"
                  className="botao-secundario botao-da-linha"
                  onClick={() =>
                    acao.perguntar(
                      "/analises/drops/desvio",
                      `Abrir desvio de ${nomeDo(d)}: repetição do drop de arquivo em 7, 13 e 25 °C, leitura em até 5 dias. O drop conta como lido.`,
                      { drop_id: d.drop_id },
                    )
                  }
                >
                  Abrir desvio
                </button>
              </Dica>
            )}
            {pode && <BotaoExcluir tipo="drops" id={d.drop_id} oQue={`o drop ${nomeDo(d)}`} aoExcluir={aoGravar} />}
          </li>
        ))}
      </ul>
      {pode && !g.previa && (
        <BotaoConcluirLote quantidade={marcados.length} enviando={g.enviando} aoVer={() => void g.ver({ tipo: "drops", ids: marcados.map((d) => d.drop_id) })} />
      )}
      <PreviaDaGravacao g={g} titulo="O que vai ser concluído" />
      <PerguntaDaAcao a={acao} titulo="Abrir o desvio de drop" />
    </div>
  );
}
