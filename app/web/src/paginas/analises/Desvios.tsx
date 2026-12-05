import BotaoExcluir from "../../componentes/BotaoExcluir";
import Dica from "../../componentes/Dica";
import "../listas.css";
import { useState } from "react";

import { useSessao } from "../../sessao";
import { classeDaSituacao } from "../dados/formatos";
import {
  AppDeAnalise,
  Busca,
  dm,
  Numeros,
  PerguntaDaAcao,
  Resultados,
  useAcao,
  useLista,
} from "./comum";
import DesvioEmAnalise, { LaudosDeDesvioEmAnalise } from "./DesvioEmAnalise";
import HistoricoDeDesvios, { LinkDoLaudo } from "./HistoricoDeDesvios";

/**
 * Desvios de tanque (Fase E, E8; funções da 047): só o que fugiu do padrão. O app nunca abre desvio sozinho: lista as
 * leituras não ok e o analista abre (regra do bot). A repetição usa o frasco de arquivo e o desvio fecha com o resultado
 * dela. A "Leitura do dia" (finalizar o dia) saiu daqui em 25/10 e foi para a página Relatório do dia.
 */

interface NaoOk {
  analise_id: number;
  etapa: "pre" | "final";
  origem: string;
  tanque: string;
  navio: string | null;
  frasco: string;
  analise: string;
  resultado: string | null;
  lida_em: string | null;
}

interface Aberto {
  desvio_id: number;
  origem: string;
  tanque: string;
  navio: string | null;
  analise: string | null;
  frasco: string | null;
  aberto_em: string;
  prazo: string | null;
  repeticao_feita: boolean;
  situacao: string;
}

interface AbertoDrop {
  desvio_id: number;
  drop: string;
  origem: string;
  tanque: string;
  navio: string | null;
  aberto_em: string;
  prazo: string | null;
  situacao: string;
}

interface Dados {
  para_abrir: NaoOk[];
  abertos: Aberto[];
  abertos_drop?: AbertoDrop[];
  dia_finalizado: boolean;
}

export const ABAS_DESVIOS = [
  { aba: "abrir", rotulo: "Não ok" },
  { aba: "abertos", rotulo: "Em repetição" },
  { aba: "analise", rotulo: "Desvio em análise" }, // o analista digita a folha do desvio (139)
  { aba: "historico", rotulo: "Histórico" }, // desvios importados da planilha do laboratório (P22)
  { aba: "laudo", rotulo: "Laudo" }, // PDF dos desvios em análise finalizados
  { aba: "resultados", rotulo: "Resultados" }, // sem IT e Vídeo (28/11): só nesta página
];

const limparNavio = (navio: string) => navio.replace(/\s*\/\s*/g, "/"); // "042/ 26" vira "042/26"
const nomeDrop = (d: { navio: string | null; tanque: string; drop: string }) => `${d.navio ? `${limparNavio(d.navio)} ` : ""}tanque ${d.tanque} · ${d.drop}`;

const nome = (d: { navio: string | null; tanque: string; frasco: string | null; analise: string | null }) =>
  `${d.navio ? `${d.navio} ` : ""}tanque ${d.tanque} · ${d.frasco ?? ""} · ${d.analise ?? ""}`;

export default function Desvios() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useState("");
  const lista = useLista<Dados>("/analises/desvios", busca);
  const d = lista.dados;
  return (
    <AppDeAnalise
      app="desvios"
      sigla="!"
      cor="vermelho"
      titulo="Desvios"
      descricao="O que fugiu do padrão: leitura de tanque não ok, desvio de drop, a repetição com o frasco de arquivo e o resultado dela."
      abas={ABAS_DESVIOS.map((a) =>
        a.aba === "abrir" ? { ...a, contador: d?.para_abrir.length } : a.aba === "abertos" ? { ...a, contador: d ? d.abertos.length + (d.abertos_drop?.length ?? 0) : undefined } : a,
      )}
    >
      {(aba) => (
        <>
          {(aba === "abrir" || aba === "abertos") && (
            <>
              <Numeros
                itens={[
                  { rotulo: "Não ok sem desvio", valor: d?.para_abrir.length ?? 0, tom: "nao-ok" },
                  { rotulo: "Em repetição", valor: (d?.abertos.length ?? 0) + (d?.abertos_drop?.length ?? 0), tom: "hoje" },
                ]}
              />
              <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar tanque ou navio" dica="Tanque ou navio" />
              {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
              {!d && !lista.erro && <p className="carregando">Carregando...</p>}
            </>
          )}
          {aba === "abrir" && d && <ParaAbrir leituras={d.para_abrir} pode={pode} aoGravar={lista.recarregar} />}
          {aba === "abertos" && d && (
            <>
              <Abertos desvios={d.abertos} pode={pode} aoGravar={lista.recarregar} />
              <DesviosDeDrop desvios={d.abertos_drop ?? []} pode={pode} aoGravar={lista.recarregar} />
            </>
          )}
          {aba === "analise" && <DesvioEmAnalise />}
          {aba === "historico" && <HistoricoDeDesvios />}
          {aba === "laudo" && <LaudosDeDesvioEmAnalise />}
          {aba === "resultados" && (
            <Resultados
              paginas={[
                { caminho: "/paginas/desvios", titulo: "Desvios", descricao: "de tanque e de drop, com o resultado" },
                { caminho: "/paginas/tanques", titulo: "Leituras de tanques", descricao: "com as placas" },
              ]}
            />
          )}
        </>
      )}
    </AppDeAnalise>
  );
}

function ParaAbrir({ leituras, pode, aoGravar }: { leituras: NaoOk[]; pode: boolean; aoGravar: () => void }) {
  const acao = useAcao(() => aoGravar());
  if (leituras.length === 0) return <p className="texto-secundario">Nenhuma leitura não ok sem desvio nos últimos 30 dias.</p>;
  return (
    <div className="cartao cartao-desvios">
      <h2>Leituras não ok sem desvio</h2>
      <p className="texto-secundario">O app não abre desvio sozinho: confira e abra. A repetição usa o frasco de arquivo.</p>
      <ul className="lista-marcavel">
        {leituras.map((l) => (
          <li key={`${l.analise_id}-${l.etapa}`}>
            <span>
              <strong>{nome(l)}</strong>
              <span className="texto-secundario">
                {l.etapa === "pre" ? " (pré)" : ""} · placas {l.resultado ?? "—"}
                {l.lida_em ? ` · lida ${dm(l.lida_em)}` : ""}
              </span>
            </span>
            {pode && (
              <Dica texto="Cria a repetição com o frasco de arquivo">
                <button
                  type="button"
                  className="botao botao-simples botao-largura"
                  onClick={() =>
                    acao.perguntar(
                      "/analises/desvios/abrir",
                      `Abrir desvio de ${nome(l)}${l.etapa === "pre" ? " (pré)" : ""}: cria a repetição com o frasco de arquivo, com os prazos contados de hoje.`,
                      { analise_id: l.analise_id, etapa: l.etapa },
                    )
                  }
                >
                  Abrir desvio
                </button>
              </Dica>
            )}
          </li>
        ))}
      </ul>
      <PerguntaDaAcao a={acao} titulo="Abrir o desvio" />
    </div>
  );
}

function Abertos({ desvios, pode, aoGravar }: { desvios: Aberto[]; pode: boolean; aoGravar: () => void }) {
  const acao = useAcao(() => aoGravar());
  if (desvios.length === 0) return <p className="texto-secundario">Nenhum desvio de tanque em repetição.</p>;
  return (
    <div className="cartao cartao-desvios">
      <h2>Desvios em repetição</h2>
      <p className="texto-secundario">O desvio fecha sozinho com o resultado da repetição (lance as placas no app de Tanques).</p>
      <ul className="lista-marcavel">
        {desvios.map((d) => (
          <li key={d.desvio_id}>
            <span>
              <strong>{nome(d)}</strong>
              <span className="texto-secundario">
                {" "}
                · aberto {dm(d.aberto_em)} · prazo {dm(d.prazo)}
              </span>{" "}
              <span className={classeDaSituacao(d.situacao)}>{d.situacao}</span>{" "}
              {d.repeticao_feita && <span className="etiqueta etiqueta-ok">Repetição feita</span>}
            </span>
            {pode && <LinkDoLaudo tipo="tanque" id={d.desvio_id} nome={nome(d)} />}
            {pode && !d.repeticao_feita && (
              <Dica texto="Marca que a repetição já foi feita">
                <button
                  type="button"
                  className="botao botao-simples botao-largura"
                  onClick={() => acao.perguntar(`/analises/desvios/${d.desvio_id}/repeticao`, `Marcar que a repetição de ${nome(d)} foi feita.`)}
                >
                  Repetição feita
                </button>
              </Dica>
            )}
            {pode && <BotaoExcluir tipo="desvios_tanque" id={d.desvio_id} oQue={`o desvio de ${nome(d)}`} aoExcluir={aoGravar} />}
          </li>
        ))}
      </ul>
      <PerguntaDaAcao a={acao} titulo="Registrar a repetição" />
    </div>
  );
}

/** Desvios de drop abertos (antes numa aba dentro de Drops): fecha com as temperaturas em que a repetição confirmou (7, 13 e 25 °C). */
function DesviosDeDrop({ desvios, pode, aoGravar }: { desvios: AbertoDrop[]; pode: boolean; aoGravar: () => void }) {
  if (desvios.length === 0) return <p className="texto-secundario">Nenhum desvio de drop aberto.</p>;
  return (
    <>
      {desvios.map((d) => (
        <DesvioDeDropAberto key={d.desvio_id} d={d} pode={pode} aoGravar={aoGravar} />
      ))}
    </>
  );
}

function DesvioDeDropAberto({ d, pode, aoGravar }: { d: AbertoDrop; pode: boolean; aoGravar: () => void }) {
  const [temperaturas, setTemperaturas] = useState<number[]>([]);
  const acao = useAcao(() => aoGravar());
  const alternar = (t: number) => setTemperaturas((ts) => (ts.includes(t) ? ts.filter((x) => x !== t) : [...ts, t].sort((a, b) => a - b)));
  return (
    <section className="cartao" aria-label={`Desvio de ${nomeDrop(d)}`}>
      <h2>{nomeDrop(d)}</h2>
      <p className="texto-secundario">
        Desvio de drop · aberto em {dm(d.aberto_em)} · ler até {dm(d.prazo)} <span className={classeDaSituacao(d.situacao)}>{d.situacao}</span>
      </p>
      {pode && (
        <>
          <p>Em que temperatura confirmou? Sem nenhuma marcada, não confirmou.</p>
          <div className="botoes-lado">
            {[7, 13, 25].map((t) => (
              <button key={t} type="button" className="botao-tipo" aria-pressed={temperaturas.includes(t)} onClick={() => alternar(t)}>
                {t} °C
              </button>
            ))}
            <button
              type="button"
              className="botao botao-principal"
              onClick={() =>
                acao.perguntar(
                  `/analises/drops/desvio/${d.desvio_id}/fechar`,
                  `Fechar o desvio de ${nomeDrop(d)}: ${temperaturas.length ? `confirmou em ${temperaturas.join(", ")} °C` : "não confirmou"}.`,
                  { temperaturas },
                )
              }
            >
              Fechar o desvio
            </button>
            <BotaoExcluir tipo="desvios_drop" id={d.desvio_id} oQue={`o desvio de ${nomeDrop(d)}`} aoExcluir={aoGravar} />
          </div>
        </>
      )}
      <PerguntaDaAcao a={acao} titulo="Fechar o desvio" />
    </section>
  );
}
