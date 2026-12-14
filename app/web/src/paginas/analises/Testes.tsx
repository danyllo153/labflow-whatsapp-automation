import { CampoData } from "../../componentes/CampoData";
import { useEffect, useMemo, useState } from "react";
import { enviarJson } from "../../api";
import { useSearchParams } from "react-router-dom";
import { loadDoEndereco } from "../../atalhos";
import BotaoExcluir from "../../componentes/BotaoExcluir";

import { useSessao } from "../../sessao";
import { classeDaSituacao } from "../dados/formatos";
import {
  AppDeAnalise,
  Busca,
  dm,
  hojeEmSaoPaulo,
  Numeros,
  PerguntaDaAcao,
  PreviaDaGravacao,
  Resultados,
  semApagarComEsc,
  SoQuemGrava,
  useAcao,
  useGravacao,
  useLista,
  useMarcados,
} from "./comum";
import { ABAS_FINAIS } from "./Instrucao";
import { ABA_LAUDO, AbaLaudo } from "./LaudoDoApp";

/**
 * TAB, Coliformes e Howard (Fase E, E4; funções da 043), desde 25/10 (APP-066) em três apps, um para cada (pedido do
 * Danyllo): /analises/tab, /analises/coliformes e /analises/howard. Cada etapa é em lote, como o "sim" do bot: a lista
 * vem toda marcada, o analista tira o que não fez e confirma (decisão de 24/10); os botões ficam presos embaixo da tela,
 * sem rolar a lista inteira. TAB e Coliformes são masculinos nos textos.
 */

interface Teste {
  teste_id: number;
  teste: string; // "Tab" | "Coliformes"
  alvo: string;
  status: string;
  proxima: string;
  prevista: string | null;
  situacao: string;
  lote_aberto: boolean;
}

interface Composta {
  composta_id: number;
  alvo: string;
  criada_em: string;
  pede?: boolean; // a composta pede esse teste (recebimento pela regra do banco; navio pelo que foi marcado)
  editavel?: boolean; // composta do recebimento: dá para corrigir os lotes
  lotes?: string; // "17-21"
}

interface TanqueTerra {
  coleta_id: number;
  tanque: string;
  data_coleta: string;
  alvo: string; // "Tanque terra · TQ 12 · coleta 14/12"
}

interface ConflitoDeComposta {
  composta_id: number;
  lotes_tomados: string;
  lotes_restantes: string;
  aviso: string;
}

interface RespostaEdicao {
  gravado: boolean;
  conflitos: ConflitoDeComposta[];
}

/** A mais antiga primeiro (data de criação); empate: o load (do alvo) e o número da composta. A lista corre descendo a coluna (CSS). */
export function ordenarCompostas(lista: Composta[]): Composta[] {
  return [...lista].sort(
    (a, b) => a.criada_em.localeCompare(b.criada_em) || a.alvo.localeCompare(b.alvo, "pt-BR", { numeric: true }) || a.composta_id - b.composta_id,
  );
}

const CAMINHO_EDITAR = (id: number) => `/analises/recebimento-fcoj/compostas/${id}/lotes`;

/** Edição inline dos lotes de uma composta (152). Enter salva, Esc cancela. Lote que já está em outra composta: avisa e só grava
 * com "Salvar mesmo assim"; depois de gravar, destaca a composta que perdeu o lote com o botão "Editar #N agora". */
function EdicaoDaComposta({ composta, aoFechar, aoSalvar }: { composta: Composta; aoFechar: () => void; aoSalvar: (r: RespostaEdicao) => void }) {
  const [texto, setTexto] = useState(composta.lotes ?? "");
  const [erro, setErro] = useState("");
  const [conflitos, setConflitos] = useState<ConflitoDeComposta[]>([]);
  const [enviando, setEnviando] = useState(false);

  async function salvar(confirmar: boolean) {
    if (enviando || texto.trim() === "") return;
    setEnviando(true);
    setErro("");
    try {
      const r = await enviarJson<RespostaEdicao>(CAMINHO_EDITAR(composta.composta_id), { lotes: texto.trim(), confirmar });
      if (r.gravado) aoSalvar(r);
      else setConflitos(r.conflitos);
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível salvar os lotes.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <div className="edicao-composta" role="group" aria-label={`Editar os lotes da composta ${composta.composta_id}`}>
      <label className="campo">
        Lotes da composta #{composta.composta_id}
        <input
          autoFocus
          maxLength={300}
          value={texto}
          placeholder="1-5, 7"
          onChange={(e) => (setTexto(e.target.value), setConflitos([]), setErro(""))}
          onKeyDown={(e) => {
            if (e.key === "Enter") (e.preventDefault(), void salvar(false));
            if (e.key === "Escape") (e.preventDefault(), aoFechar());
          }}
        />
      </label>
      {conflitos.length > 0 && (
        <div role="alert" className="texto-secundario">
          {conflitos.map((c) => (
            <p key={c.composta_id}>{c.aviso}</p>
          ))}
          <p>Se salvar mesmo assim, o lote sai da outra composta e você precisa corrigir a lista dela.</p>
        </div>
      )}
      {erro && <p role="alert" className="erro">{erro}</p>}
      <div className="botoes-lado">
        {conflitos.length > 0 ? (
          <button type="button" className="botao botao-principal" disabled={enviando} onClick={() => void salvar(true)}>
            Salvar mesmo assim
          </button>
        ) : (
          <button type="button" className="botao botao-principal" disabled={enviando || texto.trim() === ""} onClick={() => void salvar(false)}>
            Salvar
          </button>
        )}
        <button type="button" className="botao botao-simples" onClick={aoFechar}>
          Cancelar
        </button>
      </div>
    </div>
  );
}

export type QualTeste = "TAB" | "COLIFORMES" | "HOWARD";

// 27/10: "Para fazer" (os números e o espalhar/estriar), "Iniciar análise" (as compostas que vão para o caldo) e "No caldo e
// incubados" (o que está na estufa); a leitura fica na página Leituras
export const ABAS_TESTES = [
  { aba: "para-fazer", rotulo: "Para fazer" },
  { aba: "iniciar", rotulo: "Iniciar análise" },
  { aba: "andamento", rotulo: "No caldo e incubados" },
  { aba: "resultados", rotulo: "Resultados" },
  ABA_LAUDO,
  ...ABAS_FINAIS,
];

export const ABAS_HOWARD = [
  { aba: "howard", rotulo: "Lançar" },
  { aba: "resultados", rotulo: "Resultados" },
  ABA_LAUDO,
  ...ABAS_FINAIS,
];

const APP_DO_TESTE: Record<QualTeste, { titulo: string; descricao: string; icone: string; cor: string; pagina: { caminho: string; titulo: string; descricao: string } }> = {
  TAB: {
    titulo: "TAB",
    descricao: "Compostas no caldo, espalhar, ler e confirmar no PCA, tudo em lote.",
    icone: "tab",
    cor: "tab",
    pagina: { caminho: "/paginas/tab", titulo: "TAB", descricao: "do recebimento, do embarque e dos tanques" },
  },
  COLIFORMES: {
    titulo: "Coliformes",
    descricao: "Compostas no caldo, estriar, ler e o resultado de cada lote, tudo em lote.",
    icone: "coliformes",
    cor: "coli",
    pagina: { caminho: "/paginas/coliformes", titulo: "Coliformes", descricao: "com os lotes abertos" },
  },
  HOWARD: {
    titulo: "Howard",
    descricao: "Campos positivos das compostas do embarque de FCOJ (cada campo vale 2%).",
    icone: "howard",
    cor: "howard",
    pagina: { caminho: "/paginas/howard", titulo: "Howard", descricao: "das compostas do embarque" },
  },
};

type Botao = { rotulo: string; acao: string; resultado?: "Positivo" | "Negativo"; principal?: boolean };

/** O que se faz com cada grupo (a mesma regra da teste_acao). */
function botoesDo(tipo: "TAB" | "COLIFORMES", proxima: string): Botao[] {
  if (tipo === "TAB") {
    if (proxima === "espalhar") return [{ rotulo: "Espalhei", acao: "espalhar", principal: true }];
    if (proxima === "ler") return [{ rotulo: "Todos negativos", acao: "negativos", principal: true }, { rotulo: "Positivo: confirmar no PCA", acao: "confirmar" }];
    if (proxima === "confirmar")
      return [{ rotulo: "Negativo", acao: "resultado", resultado: "Negativo", principal: true }, { rotulo: "Positivo", acao: "resultado", resultado: "Positivo" }];
  } else {
    if (proxima === "espalhar") return [{ rotulo: "Estriei", acao: "espalhar", principal: true }, { rotulo: "Abrir por lote", acao: "abrir" }];
    if (proxima === "ler") return [{ rotulo: "Todos negativos", acao: "negativos", principal: true }, { rotulo: "Positivo: abrir por lote", acao: "abrir" }];
    if (proxima === "resultado do lote")
      return [{ rotulo: "Negativo", acao: "resultado", resultado: "Negativo", principal: true }, { rotulo: "Positivo", acao: "resultado", resultado: "Positivo" }];
  }
  return [];
}

const NOME_DA_ETAPA: Record<string, string> = {
  espalhar: "para espalhar",
  ler: "para ler",
  confirmar: "em confirmação (ler o PCA)",
  "resultado do lote": "aberto por lote (resultado de cada lote)",
};

/** O nome da etapa na tela: o TAB se espalha, o Coliformes se estria (27/10). */
const nomeDaEtapa = (teste: string, proxima: string) =>
  proxima === "espalhar" && teste !== "Tab" ? "para estriar" : (NOME_DA_ETAPA[proxima] ?? proxima);

/** A leitura do TAB e do Coliformes (ler a placa e confirmar no PCA): aqui e na aba Leituras (27/10). Sem o "para espalhar",
 * que é análise. */
export function LeituraDoTeste({ qual }: { qual: "TAB" | "COLIFORMES" }) {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [params] = useSearchParams();
  const [busca, setBusca] = useState(() => loadDoEndereco(params)); // S1: ?load= preenche a busca
  const lista = useLista<Teste[]>("/analises/testes/pendentes", busca);
  const paraLer = (lista.dados ?? []).filter((t) => (qual === "TAB" ? t.teste === "Tab" : t.teste !== "Tab") && t.proxima !== "espalhar");
  return (
    <>
      <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar load, tanque ou composta" dica="Load, tanque ou nº da composta" />
      {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
      {!lista.dados && !lista.erro && <p className="carregando">Carregando...</p>}
      {lista.dados && paraLer.length === 0 && <p className="texto-secundario">Nada para ler agora.</p>}
      {lista.dados && <Grupos testes={paraLer} pode={pode} aoGravar={lista.recarregar} />}
    </>
  );
}

export default function Testes({ qual }: { qual: QualTeste }) {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [params] = useSearchParams();
  const [busca, setBusca] = useState(() => loadDoEndereco(params)); // S1: ?load= preenche a busca
  const howard = qual === "HOWARD";
  const lista = useLista<Teste[]>("/analises/testes/pendentes", busca);
  const doTeste = (lista.dados ?? []).filter((t) => (qual === "TAB" ? t.teste === "Tab" : t.teste !== "Tab"));
  // as compostas que pedem o teste e ainda não foram para o caldo (o "atrasado" do laboratório)
  const esperando = useLista<Composta[]>(`/analises/testes/compostas?tipo=${qual}`);
  // 159: o tanque terra coletado pede TAB desde o dia da coleta (só o TAB; os Coliformes não)
  const tanques = useLista<TanqueTerra[]>(qual === "TAB" ? "/analises/testes/tanques-terra" : "");
  const nTanques = qual === "TAB" ? (tanques.dados?.length ?? 0) : 0;
  const paraEspalhar = doTeste.filter((t) => t.proxima === "espalhar");
  const app = APP_DO_TESTE[qual];
  const recarregar = () => (lista.recarregar(), esperando.recarregar(), tanques.recarregar());

  return (
    <AppDeAnalise
      app="testes"
      icone={app.icone}
      sigla={app.titulo.slice(0, 3)}
      cor={app.cor}
      titulo={app.titulo}
      descricao={app.descricao}
      abas={
        howard
          ? ABAS_HOWARD
          : ABAS_TESTES.map((a) => (a.aba === "para-fazer" ? { ...a, contador: (esperando.dados?.length ?? 0) + nTanques + paraEspalhar.length || undefined } : a))
      }
    >
      {(aba, irPara) => (
        <>
          {aba === "para-fazer" && !howard && (
            <>
              <Numeros
                itens={[
                  { rotulo: "Atrasados (esperando o caldo)", valor: (esperando.dados?.length ?? 0) + nTanques, tom: "atrasado", aoClicar: () => irPara("iniciar") },
                  { rotulo: "Em andamento", valor: doTeste.length, tom: "hoje", aoClicar: () => irPara("andamento") },
                ]}
              />
              <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar load, tanque ou composta" dica="Load, tanque ou nº da composta" />
              {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
              {!lista.dados && !lista.erro && <p className="carregando">Carregando...</p>}
              {lista.dados && paraEspalhar.length === 0 && (
                <p className="texto-secundario">Nada para {qual === "TAB" ? "espalhar" : "estriar"} agora. A leitura fica na página Leituras.</p>
              )}
              {lista.dados && <Grupos testes={paraEspalhar} pode={pode} aoGravar={recarregar} />}
            </>
          )}
          {aba === "iniciar" && !howard && (
            <SoQuemGrava pode={pode}>
              <Caldo tipo={qual as "TAB" | "COLIFORMES"} aoGravar={recarregar} />
            </SoQuemGrava>
          )}
          {aba === "andamento" && !howard && <EmAndamento testes={doTeste} carregando={!lista.dados} nome={app.titulo} />}
          {aba === "howard" && howard && (
            <SoQuemGrava pode={pode}>
              <Howard />
            </SoQuemGrava>
          )}
          {aba === "resultados" && <Resultados paginas={[app.pagina]} />}
          {aba === "laudo" && <AbaLaudo laudo={howard ? "howard" : qual === "TAB" ? "tab" : "coliformes"} />}
        </>
      )}
    </AppDeAnalise>
  );
}

function Grupos({ testes, pode, aoGravar }: { testes: Teste[]; pode: boolean; aoGravar: () => void }) {
  const grupos = useMemo(() => {
    const g = new Map<string, Teste[]>();
    for (const t of testes) {
      const k = `${t.teste}|${t.proxima}`;
      g.set(k, [...(g.get(k) ?? []), t]);
    }
    return [...g.entries()];
  }, [testes]);
  return (
    <>
      {grupos.map(([k, itens]) => (
        <Grupo key={k} itens={itens} pode={pode} aoGravar={aoGravar} />
      ))}
    </>
  );
}

function Grupo({ itens, pode, aoGravar }: { itens: Teste[]; pode: boolean; aoGravar: () => void }) {
  const tipo = itens[0].teste === "Tab" ? "TAB" : "COLIFORMES";
  const nome = tipo === "TAB" ? "TAB" : "Coliformes";
  const m = useMarcados<number>();
  const acao = useAcao(() => aoGravar());
  const ids = itens.map((t) => t.teste_id);
  // P34 (02/12): a leitura do TAB espalhado fica aberta em qualquer dia e a pessoa marca QUAIS ficaram positivos (vão para
  // "Em confirmação"); os não marcados seguem o fluxo normal (negativos). Nos demais grupos a lista vem toda marcada (24/10).
  const marcaPositivos = tipo === "TAB" && itens[0].proxima === "ler";
  useEffect(() => {
    if (!marcaPositivos) m.todos(ids.filter((i) => !m.tem(i)));
  }, [ids.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps
  const marcados = itens.filter((t) => m.tem(t.teste_id));
  const naoMarcados = itens.filter((t) => !m.tem(t.teste_id));
  const botoes = botoesDo(tipo, itens[0].proxima);

  function perguntar(b: Botao, alvos: Teste[] = marcados) {
    acao.perguntar(
      "/analises/testes/acao",
      `${nome} · ${b.rotulo} (${alvos.length}):\n` + alvos.map((t) => t.alvo).join("\n"),
      { acao: b.acao, tipo, ids: alvos.map((t) => t.teste_id), resultado: b.resultado ?? null },
    );
  }

  return (
    <section className="cartao" aria-label={`${nome} ${nomeDaEtapa(itens[0].teste, itens[0].proxima)}`}>
      <h2>
        {nome} {nomeDaEtapa(itens[0].teste, itens[0].proxima)} <span className="contador">{itens.length}</span>
      </h2>
      <ul className="lista-marcavel">
        {itens.map((t) => (
          <li key={t.teste_id}>
            <label>
              {pode && <input type="checkbox" checked={m.tem(t.teste_id)} onChange={() => m.alternar(t.teste_id)} />}
              {/* a situação ("Vence hoje") embaixo do nome, em todas as linhas (27/10: estava ora ao lado, ora embaixo) */}
              <span className="alvo-e-situacao">
                <span>
                  {t.alvo}
                  <span className="texto-secundario">{t.prevista ? ` · ${dm(t.prevista)}` : ""}</span>
                </span>
                {t.situacao && <span className={classeDaSituacao(t.situacao)}>{t.situacao}</span>}
              </span>
            </label>
            {pode && <BotaoExcluir tipo="testes" id={t.teste_id} oQue={`${nome} ${t.alvo}`} aoExcluir={aoGravar} className="botao botao-perigo" />}
          </li>
        ))}
      </ul>
      {pode && marcaPositivos && <p className="texto-secundario">Marque só os que ficaram positivos; os outros seguem como negativos.</p>}
      {pode && marcaPositivos ? (
        <div className="botoes-lado barra-acoes-fixa">
          <button type="button" className="botao botao-principal" disabled={marcados.length === 0} onClick={() => perguntar({ rotulo: "Positivos: confirmar no PCA", acao: "confirmar" })}>
            Positivos: confirmar no PCA ({marcados.length})
          </button>
          <button type="button" className="botao botao-simples" disabled={naoMarcados.length === 0} onClick={() => perguntar({ rotulo: "Negativos", acao: "negativos" }, naoMarcados)}>
            Os outros são negativos ({naoMarcados.length})
          </button>
        </div>
      ) : (
        pode && (
        <div className="botoes-lado barra-acoes-fixa">
          {botoes.map((b) => (
            <button
              key={b.rotulo}
              type="button"
              className={b.principal ? "botao botao-principal" : "botao botao-simples"}
              disabled={marcados.length === 0}
              onClick={() => perguntar(b)}
            >
              {b.rotulo} ({marcados.length})
            </button>
          ))}
        </div>
        )
      )}
      <PerguntaDaAcao a={acao} />
    </section>
  );
}

/** O que está no caldo, incubado, estriado ou em confirmação, por etapa (só para ver: a leitura é na página Leituras). */
function EmAndamento({ testes, carregando, nome }: { testes: Teste[]; carregando: boolean; nome: string }) {
  if (carregando) return <p className="carregando">Carregando...</p>;
  const etapas = [...testes.reduce((g, t) => g.set(t.status, [...(g.get(t.status) ?? []), t]), new Map<string, Teste[]>())];
  return (
    <div className="cartao" aria-label={`${nome} no caldo e incubados`}>
      <h2>
        No caldo e incubados <span className="contador">{testes.length}</span>
      </h2>
      {testes.length === 0 && <p className="texto-secundario">Nenhum {nome} na estufa.</p>}
      {etapas.map(([status, itens]) => (
        <section key={status} aria-label={status}>
          <h3>
            {status} <span className="contador">{itens.length}</span>
          </h3>
          <ul className="lista-marcavel">
            {itens.map((t) => (
              <li key={t.teste_id}>
                <span className="alvo-e-situacao">
                  <span>
                    {t.alvo}
                    <span className="texto-secundario">{t.prevista ? ` · ${nomeDaEtapa(t.teste, t.proxima)} · ${dm(t.prevista)}` : ""}</span>
                  </span>
                  {t.situacao && <span className={classeDaSituacao(t.situacao)}>{t.situacao}</span>}
                </span>
              </li>
            ))}
          </ul>
        </section>
      ))}
    </div>
  );
}

function Caldo({ tipo, aoGravar }: { tipo: "TAB" | "COLIFORMES"; aoGravar: () => void }) {
  const [data, setData] = useState(hojeEmSaoPaulo());
  const [todas, setTodas] = useState(false);
  const lista = useLista<Composta[]>(`/analises/testes/compostas?tipo=${tipo}${todas ? "&todas=true" : ""}`);
  const m = useMarcados<number>();
  const tanques = useLista<TanqueTerra[]>(tipo === "TAB" ? "/analises/testes/tanques-terra" : ""); // 159: os tanques terra, depois das compostas
  const mt = useMarcados<number>();
  const g = useGravacao("/analises/testes/feito", () => (m.limpar(), mt.limpar(), lista.recarregar(), tanques.recarregar(), aoGravar()));
  const marcadas = (lista.dados ?? []).filter((c) => m.tem(c.composta_id));
  const tanquesMarcados = (tanques.dados ?? []).filter((t) => mt.tem(t.coleta_id));
  const idsCompostas = (lista.dados ?? []).map((c) => c.composta_id);
  const idsTanques = (tanques.dados ?? []).map((t) => t.coleta_id);
  const totalMarcado = marcadas.length + tanquesMarcados.length;
  const nada = (lista.dados?.length ?? 0) + idsTanques.length === 0;
  const todasMarcadas = !nada && idsCompostas.every((i) => m.tem(i)) && idsTanques.every((i) => mt.tem(i));
  // "Todas" marca (ou desmarca) as compostas e os tanques juntos
  const marcarTodas = () => {
    const alvo = !todasMarcadas;
    if (idsCompostas.length > 0 && idsCompostas.every((i) => m.tem(i)) !== alvo) m.todos(idsCompostas);
    if (idsTanques.length > 0 && idsTanques.every((i) => mt.tem(i)) !== alvo) mt.todos(idsTanques);
    g.voltar();
  };
  const [editando, setEditando] = useState<number | null>(null);
  const [perdeu, setPerdeu] = useState<ConflitoDeComposta[]>([]);
  const salvouEdicao = (r: RespostaEdicao) => (setEditando(null), setPerdeu(r.conflitos), lista.recarregar());
  return (
    <div className="cartao">
      <h2>{tipo === "TAB" ? "Compostas e tanques terra que vão para o caldo" : "Compostas que vão para o caldo"}</h2>
      <p className="texto-secundario">
        Marque o que entrou no caldo.{" "}
        {tipo === "TAB" ? "O TAB é espalhado em 5 dias." : "Os Coliformes são estriados no dia seguinte."}{" "}
        {tipo === "TAB"
          ? "Pedem TAB: toda composta do recebimento, as do navio marcadas com TAB e todo tanque terra coletado (desde o dia da coleta)."
          : "Pedem Coliformes: a primeira composta de cada load (na COL, todas) e as do navio marcadas com Coliformes."}
      </p>
      <label className="marca-ponto">
        <input type="checkbox" checked={todas} onChange={(e) => (setTodas(e.target.checked), m.limpar(), g.voltar())} /> mostrar também as que
        não pedem (exceção)
      </label>
      <div className="linha-formulario">
        <label className="campo">
          Data
          <CampoData max={hojeEmSaoPaulo()} value={data} onChange={(e) => (setData(e.target.value), g.voltar())} />
        </label>
      </div>
      {perdeu.length > 0 && (
        <div role="status" className="aviso-composta">
          {perdeu.map((c) => (
            <p key={c.composta_id}>
              <strong>Confira a composta #{c.composta_id}:</strong> {c.lotes_tomados} passou para a composta que você editou. Sobrou: {c.lotes_restantes || "nada"}.{" "}
              {lista.dados?.some((x) => x.composta_id === c.composta_id && x.editavel) && (
                <button
                  type="button"
                  className="botao botao-principal"
                  onClick={() => (setEditando(c.composta_id), setPerdeu((p) => p.filter((x) => x.composta_id !== c.composta_id)))}
                >
                  Editar #{c.composta_id} agora
                </button>
              )}
            </p>
          ))}
        </div>
      )}
      {lista.dados && lista.dados.length === 0 && idsTanques.length === 0 && (
        <p className="texto-secundario">
          {tipo === "TAB" ? "Nenhuma composta ou tanque terra esperando o caldo (últimos 60 dias)." : "Nenhuma composta esperando o caldo (últimos 60 dias)."}
        </p>
      )}
      {!nada && (
        <label className="marca-ponto">
          <input type="checkbox" checked={todasMarcadas} onChange={marcarTodas} /> <strong>Todas</strong>
        </label>
      )}
      {lista.dados && lista.dados.length > 0 && (
        <ul className="lista-marcavel lista-por-coluna">
          {ordenarCompostas(lista.dados).map((c) => (
            <li key={c.composta_id}>
              <label>
                <input type="checkbox" checked={m.tem(c.composta_id)} onChange={() => (m.alternar(c.composta_id), g.voltar())} /> {c.alvo}
                <span className="texto-secundario"> · criada {dm(c.criada_em)}</span>
                {c.pede === false && <span className="etiqueta etiqueta-pendente">não pede</span>}
              </label>
              {c.editavel && editando !== c.composta_id && (
                <button type="button" className="botao botao-simples" aria-label={`Editar os lotes da composta ${c.composta_id}`} onClick={() => (setEditando(c.composta_id), setPerdeu([]))}>
                  <svg width="14" height="14" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
                    <path d="M12 20h9" />
                    <path d="M16.5 3.5a2.1 2.1 0 0 1 3 3L7 19l-4 1 1-4Z" />
                  </svg>{" "}
                  Editar
                </button>
              )}
              {editando === c.composta_id && <EdicaoDaComposta composta={c} aoFechar={() => setEditando(null)} aoSalvar={salvouEdicao} />}
            </li>
          ))}
        </ul>
      )}
      {idsTanques.length > 0 && (
        <section aria-label="Tanques terra">
          <h3>
            Tanques terra <span className="contador">{idsTanques.length}</span>
          </h3>
          <ul className="lista-marcavel lista-por-coluna">
            {(tanques.dados ?? []).map((t) => (
              <li key={t.coleta_id}>
                <label>
                  <input type="checkbox" checked={mt.tem(t.coleta_id)} onChange={() => (mt.alternar(t.coleta_id), g.voltar())} /> {t.alvo}
                </label>
              </li>
            ))}
          </ul>
        </section>
      )}
      {!g.previa && (
        <button
          type="button"
          className="botao botao-principal"
          disabled={totalMarcado === 0 || g.enviando}
          onClick={() =>
            void g.ver({
              tipo,
              composta_ids: marcadas.map((c) => c.composta_id),
              ...(tipo === "TAB" ? { coleta_ids: tanquesMarcados.map((t) => t.coleta_id) } : {}),
              data,
            })
          }
        >
          Revisar ({totalMarcado})
        </button>
      )}
      <PreviaDaGravacao g={g} />
    </div>
  );
}

function Howard() {
  const lista = useLista<Composta[]>("/analises/testes/compostas?tipo=HOWARD");
  const [composta, setComposta] = useState<number | null>(null);
  const [campos, setCampos] = useState("");
  const [data, setData] = useState(hojeEmSaoPaulo());
  const acao = useAcao(() => (setComposta(null), setCampos(""), setData(hojeEmSaoPaulo()), lista.recarregar()));
  const n = Number(campos);
  const valido = campos.trim() !== "" && Number.isInteger(n) && n >= 0 && n <= 50;
  const escolhida = lista.dados?.find((c) => c.composta_id === composta);
  const lancar = () =>
    acao.perguntar("/analises/testes/howard", `Howard de ${escolhida?.alvo}, em ${data.split("-").reverse().join("/")}: ${n} campos positivos de 50 = ${n * 2}%.`, {
      composta_id: composta,
      percentual: n * 2,
      data,
    });
  return (
    <div className="cartao" onKeyDown={semApagarComEsc}>
      <h2>Howard</h2>
      <p className="texto-secundario">Compostas do embarque sem Howard. Diga quantos campos deram positivo dos 50 (cada um vale 2%).</p>
      {lista.dados && lista.dados.length === 0 && <p className="texto-secundario">Nenhuma composta do embarque esperando o Howard.</p>}
      {lista.dados && lista.dados.length > 0 && (
        <div className="linha-formulario">
          <label className="campo">
            Composta
            <select value={composta ?? ""} onChange={(e) => setComposta(e.target.value ? Number(e.target.value) : null)}>
              <option value="">Escolha</option>
              {lista.dados.map((c) => (
                <option key={c.composta_id} value={c.composta_id}>
                  {c.alvo}
                </option>
              ))}
            </select>
          </label>
          <label className="campo">
            Data
            <CampoData max={hojeEmSaoPaulo()} value={data} onChange={(e) => setData(e.target.value)} />
          </label>
          <label className="campo">
            Campos positivos (de 50)
            <input
              inputMode="numeric"
              maxLength={2}
              value={campos}
              onChange={(e) => setCampos(e.target.value.replace(/\D/g, ""))}
              onKeyDown={(e) => {
                semApagarComEsc(e);
                if (e.key === "Enter" && escolhida && valido && !acao.pedido && !acao.enviando) (e.preventDefault(), lancar());
              }}
            />
          </label>
        </div>
      )}
      <button type="button" className="botao botao-principal" disabled={!escolhida || !valido || !data} onClick={lancar}>
        Lançar resultado
      </button>
      <PerguntaDaAcao a={acao} titulo="O que vai ser gravado" />
    </div>
  );
}
