import { CampoData } from "../../componentes/CampoData";
import { enterProximaLinha } from "../../atalhos";
import { lazy, Suspense, useEffect, useRef, useState, type FormEvent, type ReactNode } from "react";
import { useSearchParams } from "react-router-dom";

import { enviarJson } from "../../api";
import BotaoExcluir from "../../componentes/BotaoExcluir";
import Dica from "../../componentes/Dica";
import NavioQueVaiEmbarcar, { viagemSemRevisaoValida, type NavioQueVaiEmbarcarValor } from "../../componentes/NavioQueVaiEmbarcar";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { useSessao } from "../../sessao";
import { classeDaSituacao } from "../dados/formatos";
import {
  AppDeAnalise,
  Busca,
  dm,
  hojeEmSaoPaulo,
  mensagem,
  Numeros,
  focarPrimeiro,
  PreviaDaGravacao,
  RegistradoNoTopo,
  Resultados,
  semApagarComEsc,
  SoQuemGrava,
  useGravacao,
  useLista,
  useMarcados,
} from "./comum";
import { UltimosNavios } from "./Embarque";
import { ABAS_FINAIS } from "./Instrucao";
import { ABA_LAUDO, AbaLaudo } from "./LaudoDoApp";

import RecomendadoParaAnalisar from "./RecomendadoParaAnalisar";
import { formatarData } from "../../datas";

const ColetasDosTanques = lazy(() => import("./ColetasDosTanques"));

/** Tanques de terra e de navio (Fase E, E3; funções da 042): leituras do dia, coleta e análise, como o bot. Desde 27/10
 * são dois apps (Tanques terra e Tanques navio), cada um com o seu painel. */

type Origem = "terra" | "navio";

interface Leitura {
  analise_id: number;
  etapa: "pre" | "final";
  origem: string;
  tanque: string;
  navio: string | null;
  frasco: string;
  analise: string;
  prevista: string;
  situacao: string;
}

export const ABAS_TANQUES = [
  { aba: "painel", rotulo: "Painel" },
  { aba: "analise", rotulo: "Análise" },
  { aba: "resultados", rotulo: "Resultados" },
  ABA_LAUDO,
  ...ABAS_FINAIS,
];


/** As leituras dos tanques (pré-leitura e leitura final), na página Leituras (27/10): de terra, de navio ou de um navio. */
export function LeituraDosTanques({ origem, navio, buscaInicial = "" }: { origem?: "terra" | "navio"; navio?: string; buscaInicial?: string }) {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useState(buscaInicial || navio || "");
  const lista = useLista<Leitura[]>("/analises/tanques/leituras", busca);
  const dados = lista.dados?.filter((l) => !origem || (origem === "navio" ? !!l.navio : !l.navio)) ?? null;
  const atrasadas = (dados ?? []).filter((l) => l.situacao === "Atrasado").length;
  return (
    <>
      <Numeros
        itens={[
          { rotulo: "Atrasadas", valor: atrasadas, tom: "atrasado" },
          { rotulo: "Vencem hoje", valor: (dados ?? []).length - atrasadas, tom: "hoje" },
        ]}
      />
      <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar tanque ou navio" dica="Tanque ou navio (ex.: 44, NAVIO TESTE 1)" />
      <Leituras leituras={dados} erro={lista.erro} pode={pode} aoGravar={lista.recarregar} />
    </>
  );
}

const TEXTOS: Record<Origem, { titulo: string; sigla: string; descricao: string }> = {
  terra: { titulo: "Tanques terra", sigla: "TT", descricao: "Tank farm: coleta, análise normal e stress, pré-leitura e leitura final, e o laudo." },
  navio: { titulo: "Tanques navio", sigla: "TN", descricao: "Tanques dos navios (pesquise pelo navio): coleta, análise, leituras, o histórico de cada navio e o laudo." },
};

/** Só a leitura final, com o gráfico de C.T, B.L e Wort e o limite (27/10); o filtro de origem fica fixo no app. */
const RESULTADOS: Record<Origem, Parameters<typeof Resultados>[0]["paginas"]> = {
  terra: [
    { caminho: "/paginas/tanques", titulo: "Resultados", descricao: "C.T, B.L e Wort de cada tanque, Normal e Stress lado a lado", fixos: { origem: "Terra" } },
    { caminho: "/paginas/tanques-terra", titulo: "Um tanque por coleta", descricao: "o status de cada tanque; clique para ver tudo dele" },
  ],
  navio: [
    { caminho: "/paginas/tanques", titulo: "Resultados", descricao: "C.T, B.L e Wort de cada tanque, Normal e Stress lado a lado", fixos: { origem: "Navio" } },
    { caminho: "/paginas/navios", titulo: "Navios", descricao: "cada navio com os tanques e o FCOJ", fixos: { produto: "NFC" } },
  ],
};

export default function Tanques({ origem }: { origem: Origem }) {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  // a leitura dos tanques fica só na página Leituras (27/10) e a coleta só na página Coletas (01/11); aqui, análise e o histórico
  const lista = useLista<Leitura[]>("/analises/tanques/leituras", "");
  const t = TEXTOS[origem];

  return (
    <AppDeAnalise
      key={origem}
      app="tanques"
      sigla={t.sigla}
      cor="verde"
      titulo={t.titulo}
      descricao={t.descricao}
      abas={ABAS_TANQUES}
    >
      {(aba) => (
        <>
          {aba === "painel" && (
            <>
              <Suspense fallback={<p className="carregando">Montando o gráfico...</p>}>
                <ColetasDosTanques origem={origem} />
              </Suspense>
              {/* 27/10: como o rastreio do Embarque FCOJ, só os últimos navios; tocar abre a página do navio */}
              {origem === "navio" && <RecomendadoParaAnalisar />}
              {origem === "navio" && <UltimosNavios url="/analises/tanques/navios" titulo="Últimos navios" unidade={["tanque", "tanques"]} />}
            </>
          )}
          {aba === "analise" && (
            <SoQuemGrava pode={pode}>
              <Analise origem={origem} aoGravar={lista.recarregar} />
            </SoQuemGrava>
          )}
          {aba === "laudo" && <AbaLaudo laudo="nfc-tanques" />}
          {aba === "resultados" && <Resultados paginas={RESULTADOS[origem]} />}
        </>
      )}
    </AppDeAnalise>
  );
}

/** Uma linha da tela: as análises do mesmo tanque, frasco, análise e etapa que vencem no mesmo dia. O Wort (Psicrotróficos)
 * tem duas análises por frasco (profundidade e superfície) e aparece numa linha só (pedido de 25/10). */
interface Linha {
  chave: string;
  tanque: string;
  navio: string | null;
  frasco: string;
  rotulo: string; // "Wort 240h", "C.T 48h"...
  etapa: "pre" | "final";
  prevista: string;
  situacao: string;
  itens: Leitura[];
}

const ROTULO_DA_ANALISE = (analise: string) => (/psicrotr|wort/i.test(analise) ? `Wort ${analise.match(/\d+\s*h/i)?.[0] ?? "240h"}` : analise);

export function linhasDeLeitura(leituras: Leitura[]): Linha[] {
  const grupos = new Map<string, Linha>();
  for (const l of leituras) {
    const rotulo = ROTULO_DA_ANALISE(l.analise);
    const k = [l.navio ?? "", l.tanque, l.frasco, rotulo, l.etapa, l.prevista].join("|");
    const g = grupos.get(k) ?? { chave: k, tanque: l.tanque, navio: l.navio, frasco: l.frasco, rotulo, etapa: l.etapa, prevista: l.prevista, situacao: l.situacao, itens: [] };
    g.itens.push(l);
    if (l.situacao === "Atrasado") g.situacao = "Atrasado";
    grupos.set(k, g);
  }
  return [...grupos.values()];
}

const MENOR_QUE_1 = "<1, <1, <1";

function Leituras({ leituras, erro, pode, aoGravar }: { leituras: Leitura[] | null; erro: string; pode: boolean; aoGravar: () => void }) {
  const m = useMarcados<string>();
  const [placas, setPlacas] = useState<Record<string, string>>({});
  const gravacao = useGravacao("/analises/tanques/placas", () => (setPlacas({}), aoGravar()));
  // pré-leitura de B.L e de Psicrotróficos: um clique em OK grava a leitura como feita, sem digitar número (11/12)
  const [okEnviando, setOkEnviando] = useState("");
  const [okErro, setOkErro] = useState("");
  async function marcarOk(l: Linha, naoOk = false) {
    setOkEnviando(l.chave);
    setOkErro("");
    try {
      await enviarJson("/analises/tanques/leituras/concluir", { itens: l.itens.map((i) => ({ analise_id: i.analise_id, etapa: i.etapa, ...(naoOk ? { nao_ok: true } : {}) })) });
      aoGravar();
    } catch (e) {
      setOkErro(mensagem(e, "Não foi possível marcar a leitura."));
    } finally {
      setOkEnviando("");
    }
  }
  const linhas = linhasDeLeitura(leituras ?? []);
  const chaves = linhas.map((l) => l.chave);
  // a lista vem toda marcada (decisão de 24/10), como no "Lançar leituras" do Início; o analista desmarca o que não fez
  useEffect(() => m.todos(chaves.filter((k) => !m.tem(k))), [chaves.join(",")]); // eslint-disable-line react-hooks/exhaustive-deps

  if (erro) return <p className="mensagem-erro">{erro}</p>;
  if (!leituras) return <p className="carregando">Carregando...</p>;
  if (leituras.length === 0) return <p className="texto-secundario">Nenhuma leitura atrasada nem para hoje.</p>;

  // a pré-leitura não tem campo de resultado (só OK / Não OK): "<1 em todas" e o contador valem só para as finais
  const marcadas = linhas.filter((l) => m.tem(l.chave) && l.etapa !== "pre");
  // por navio (ou terra) e dia previsto, como o relatório do bot: o atrasado já aparece no título do grupo
  const grupos = [...linhas.reduce((g, l) => {
    const k = `${l.navio ?? "Terra"} · ${dm(l.prevista)}${l.situacao === "Atrasado" ? " · atrasado" : ""}`;
    return g.set(k, [...(g.get(k) ?? []), l]);
  }, new Map<string, Linha[]>())];
  const comPlacas = linhas.filter((l) => (placas[l.chave] ?? "").trim());
  const itensDe = (lista: Linha[], valor: (l: Linha) => string) =>
    lista.flatMap((l) => l.itens.map((i) => ({ analise_id: i.analise_id, etapa: i.etapa, placas: valor(l) })));

  function menorQue1EmTodas() {
    setPlacas({ ...placas, ...Object.fromEntries(marcadas.map((l) => [l.chave, MENOR_QUE_1])) });
    void gravacao.ver({ itens: itensDe(marcadas, () => MENOR_QUE_1) });
  }

  return (
    <div className="cartao">
      <h2>Leituras para fazer</h2>
      <p className="texto-secundario">
        Na <strong>pré-leitura</strong> basta clicar em <strong>OK</strong> ou <strong>Não OK</strong> (sem número). Na <strong>leitura final</strong> e no C.T, use{" "}
        <strong>&lt;1 em todas</strong> ou digite as 3 placas (ex.: <code>&lt;1, &lt;1, 2</code>) e clique em <strong>Lançar resultado</strong>.
        O resultado só é gravado depois do Confirmar.
      </p>
      {okErro && <p className="mensagem-erro" role="alert">{okErro}</p>}
      <div data-linhas="">
      {grupos.map(([grupo, itens]) => (
        <section key={grupo} className="grupo-leituras" aria-label={grupo}>
          <h3>
            {pode && (
              <input
                type="checkbox"
                aria-label={`Marcar todas de ${grupo}`}
                checked={itens.every((l) => m.tem(l.chave))}
                onChange={() => m.todos(itens.map((l) => l.chave))}
              />
            )}
            {grupo} <span className="contador">{itens.length}</span>
          </h3>
          <ul className="lista-marcavel lista-leituras">
            {itens.map((l) => (
              <li key={l.chave}>
                <label>
                  {pode && (
                    <input type="checkbox" aria-label={`Marcar ${l.tanque} ${l.frasco} ${l.rotulo}`} checked={m.tem(l.chave)} onChange={() => m.alternar(l.chave)} />
                  )}
                  <strong>{l.tanque}</strong>
                  <span>
                    {l.frasco} ({l.rotulo}) · {l.etapa === "pre" ? "pré-leitura" : "leitura final"}
                  </span>
                  {l.situacao !== "Atrasado" && <span className={classeDaSituacao(l.situacao)}>{l.situacao === "Vence hoje" ? "De hoje" : l.situacao}</span>}
                </label>
                {pode && l.etapa !== "pre" && (
                  <input
                    className="entrada-resultado entrada-placas"
                    data-col="placas"
                    aria-label={`Placas de ${l.tanque} ${l.frasco} ${l.rotulo}`}
                    placeholder={MENOR_QUE_1}
                    value={placas[l.chave] ?? ""}
                    onChange={(e) => setPlacas({ ...placas, [l.chave]: e.target.value })}
                    onKeyDown={(e) => {
                      semApagarComEsc(e);
                      if (enterProximaLinha(e)) return;
                      if (e.key === "Enter" && !gravacao.previa && !gravacao.enviando && comPlacas.length > 0) (e.preventDefault(), void gravacao.ver({ itens: itensDe(comPlacas, (x) => placas[x.chave]) }));
                    }}
                  />
                )}
                {pode && (
                  l.etapa === "pre" ? (
                    <span className="botoes-ok-pre">
                      <button
                        type="button"
                        className="botao botao-secundario botao-da-linha botao-ok-pre"
                        aria-label={`OK da pré-leitura de ${l.tanque} ${l.frasco} ${l.rotulo}`}
                        disabled={okEnviando !== ""}
                        onClick={() => void marcarOk(l)}
                      >
                        OK
                      </button>
                      <button
                        type="button"
                        className="botao botao-secundario botao-da-linha botao-nao-ok-pre"
                        aria-label={`Não OK da pré-leitura de ${l.tanque} ${l.frasco} ${l.rotulo}`}
                        disabled={okEnviando !== ""}
                        onClick={() => void marcarOk(l, true)}
                      >
                        Não OK
                      </button>
                    </span>
                  ) : (
                    <span aria-hidden="true" />
                  )
                )}
                {pode && l.itens.length === 1 && (
                  <BotaoExcluir
                    tipo="analises"
                    id={l.itens[0].analise_id}
                    oQue={`a análise ${l.frasco} (${l.rotulo}) do tanque ${l.tanque}`}
                    aoExcluir={aoGravar}
                  />
                )}
              </li>
            ))}
          </ul>
        </section>
      ))}
      </div>
      {pode && (
        <div className="botoes-lado barra-acoes-fixa">
          <button type="button" className="botao botao-simples" disabled={marcadas.length === 0 || gravacao.enviando} onClick={menorQue1EmTodas}>
            &lt;1 em todas as leituras ({marcadas.length})
          </button>
          <Dica texto="Mostra o que vai ser gravado; só grava depois do Confirmar">
            <button
              type="button"
              className="botao botao-principal"
              disabled={comPlacas.length === 0 || gravacao.enviando}
              onClick={() => void gravacao.ver({ itens: itensDe(comPlacas, (l) => placas[l.chave]) })}
            >
              Lançar resultado ({comPlacas.length})
            </button>
          </Dica>
        </div>
      )}
      <PreviaDaGravacao g={gravacao} titulo="O que vai ser gravado" />
    </div>
  );
}

function CamposDeTanque({
  campos,
  mudar,
  extra,
  permitirFuturo = false,
}: {
  campos: { origem: string; navio: string; tanques: string; data: string };
  mudar: (c: Partial<typeof campos>) => void;
  extra?: ReactNode;
  permitirFuturo?: boolean; // a coleta aceita data futura, mas só depois de um aviso na tela (ver ColetaDeTanque)
}) {
  return (
    <>
      <div className="linha-formulario">
        {campos.origem === "navio" && (
          <label className="campo">
            Navio e viagem
            <input required maxLength={40} value={campos.navio} placeholder="ex.: NAVIO TESTE 1" onChange={(e) => mudar({ navio: e.target.value })} />
          </label>
        )}
        {extra}
      </div>
      <div className="linha-formulario">
        <label className="campo campo-largo">
          Tanques
          <input
            required
            maxLength={200}
            data-primeiro=""
            value={campos.tanques}
            placeholder={campos.origem === "navio" ? "1C, 2P, 2S (até 16)" : "44, 45 (até 8)"}
            onChange={(e) => mudar({ tanques: e.target.value })}
          />
        </label>
        <label className="campo">
          Data
          <CampoData required max={permitirFuturo ? undefined : hojeEmSaoPaulo()} value={campos.data} onChange={(e) => mudar({ data: e.target.value })} />
        </label>
      </div>
    </>
  );
}

/** O registro da coleta de tanque TERRA (desde 01/11 só na página Coletas). N13 (02/12): a coleta nova escolhe o navio de destino
 * (seletor navio + viagem) OU marca Prévia: um dos dois é obrigatório. A coleta de navio é a ColetaNavio (botões da revisão). */
export function ColetaDeTanque({ aoGravar, coletor }: { aoGravar: () => void; coletor: boolean }) {
  const [campos, setCampos] = useState({ origem: "terra", navio: "", tanques: "", data: hojeEmSaoPaulo(), coletado_por: "" });
  const [tipo, setTipo] = useState<"" | "previa" | "definitivo">("");
  const [viagemId, setViagemId] = useState<number | null>(null);
  // dentro de "Navio de destino": navio atracado (já tem revisão) ou navio que vai embarcar (sem revisão ainda: navio + viagem digitada)
  const [modoNavio, setModoNavio] = useState<"atracado" | "embarcar">("atracado");
  const [atracado, setAtracado] = useState<{ navio: string; viagem: string } | null>(null);
  const [embarcar, setEmbarcar] = useState<NavioQueVaiEmbarcarValor>({ navioId: null, viagem: "" });
  const formulario = useRef<HTMLFormElement>(null);
  // volta limpa: navio de destino, tipo e data ficam; tanques e "coletado por" saem, e o foco vai para Tanques
  const g = useGravacao("/analises/tanques/coleta", () => (setCampos({ ...campos, tanques: "", coletado_por: "" }), focarPrimeiro(formulario.current), aoGravar()));
  const [confirmouFuturo, setConfirmouFuturo] = useState(false);
  const futura = !!campos.data && campos.data > hojeEmSaoPaulo();
  const mudar = (c: Partial<typeof campos>) => (setCampos({ ...campos, ...c }), c.data !== undefined && setConfirmouFuturo(false), g.voltar());
  const destinoOk =
    tipo === "previa" ||
    (tipo === "definitivo" && (modoNavio === "atracado" ? viagemId !== null : embarcar.navioId !== null && viagemSemRevisaoValida(embarcar.viagem)));
  const textoDestino =
    tipo === "previa"
      ? "Destino: Prévia (sem navio)"
      : modoNavio === "atracado"
        ? atracado && viagemId !== null && `Destino: ${atracado.navio} · viagem ${atracado.viagem}`
        : embarcar.navioNome && `Destino: ${embarcar.navioNome} · viagem ${embarcar.viagem.trim()} (sem revisão)`;
  const destino =
    tipo !== "definitivo"
      ? { viagem_id: null }
      : modoNavio === "atracado"
        ? { viagem_id: viagemId }
        : { viagem_id: null, destino_navio_id: embarcar.navioId, destino_viagem: embarcar.viagem.trim() };
  return (
    <form
      ref={formulario}
      className="cartao"
      aria-label="Registrar coleta"
      onKeyDown={semApagarComEsc}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (g.previa || g.enviando) return; // Enter de novo não repete o pedido nem lança em dobro
        void g.ver({ ...campos, tipo_tt: tipo, ...destino });
      }}
    >
      <h2>Registrar coleta</h2>
      <RegistradoNoTopo g={g} />
      <p className="texto-secundario">Cria os drops D5, D10 e D15 e a amostra de arquivo (bag na terra).</p>
      <CamposDeTanque campos={campos} mudar={mudar} permitirFuturo />
      <fieldset className="campo-grupo">
        <legend>Para onde vai este tanque terra?</legend>
        <div className="botoes-lado" role="group" aria-label="Prévia ou navio de destino">
          <button
            type="button"
            className={tipo === "previa" ? "botao botao-principal" : "botao botao-simples"}
            aria-pressed={tipo === "previa"}
            onClick={() => (setTipo("previa"), setViagemId(null), g.voltar())}
          >
            Prévia
          </button>
          <button
            type="button"
            className={tipo === "definitivo" ? "botao botao-principal" : "botao botao-simples"}
            aria-pressed={tipo === "definitivo"}
            onClick={() => (setTipo("definitivo"), g.voltar())}
          >
            Navio de destino
          </button>
        </div>
        {tipo === "definitivo" && (
          <>
            <div className="botoes-lado" role="group" aria-label="Navio atracado ou navio que vai embarcar">
              <button
                type="button"
                className={modoNavio === "atracado" ? "botao botao-principal" : "botao botao-simples"}
                aria-pressed={modoNavio === "atracado"}
                onClick={() => (setModoNavio("atracado"), g.voltar())}
              >
                Navio atracado (com revisão)
              </button>
              <button
                type="button"
                className={modoNavio === "embarcar" ? "botao botao-principal" : "botao botao-simples"}
                aria-pressed={modoNavio === "embarcar"}
                onClick={() => (setModoNavio("embarcar"), g.voltar())}
              >
                Navio que vai embarcar (sem revisão ainda)
              </button>
            </div>
            {modoNavio === "atracado" ? (
              <SeletorNavioViagem
                soComRevisao
                valor={viagemId}
                onChange={(v) => (setViagemId(v ? v.id : null), setAtracado(v ? { navio: v.navio, viagem: v.viagem } : null), g.voltar())}
              />
            ) : (
              <NavioQueVaiEmbarcar valor={embarcar} onChange={(v) => (setEmbarcar(v), g.voltar())} />
            )}
          </>
        )}
        {tipo === "" && <p className="texto-secundario">Escolha um dos dois: depois dá para editar a prévia e escolher o navio.</p>}
      </fieldset>
      {futura && (
        <div className="aviso-turno-faixa" role="alert">
          <p>
            <strong>Data no futuro, confirma?</strong> A coleta fica marcada para {formatarData(campos.data)} e só aparece
            em "Para analisar" nesse dia.
          </p>
          {!confirmouFuturo ? (
            <button type="button" className="botao botao-simples botao-pequeno" onClick={() => setConfirmouFuturo(true)}>
              Sim, a data está certa
            </button>
          ) : (
            <p className="texto-secundario">Data confirmada.</p>
          )}
        </div>
      )}
      {!coletor && (
        <label className="campo">
          Coletado por (se não foi você)
          <input maxLength={60} value={campos.coletado_por} placeholder="opcional" onChange={(e) => mudar({ coletado_por: e.target.value })} />
        </label>
      )}
      {!g.previa && (
        <button type="submit" className="botao botao-principal" disabled={g.enviando || !destinoOk || (futura && !confirmouFuturo)}>
          Revisar
        </button>
      )}
      <PreviaDaGravacao g={g} detalhe={textoDestino || undefined} feitoNoTopo />
    </form>
  );
}

function Analise({ origem, aoGravar }: { origem: Origem; aoGravar: () => void }) {
  // o "Abrir" do Início traz o frasco, o navio e os tanques (?frasco=Normal&navio=...&tanques=44, 45)
  const [params] = useSearchParams();
  const frascoDoEndereco = params.get("frasco") === "Stress" ? "Stress" : "Normal";
  const [campos, setCampos] = useState({
    origem: origem as string,
    navio: origem === "navio" ? (params.get("navio") ?? "").slice(0, 40) : "",
    tanques: (params.get("tanques") ?? "").slice(0, 200),
    data: hojeEmSaoPaulo(),
    frasco: frascoDoEndereco,
  });
  const formulario = useRef<HTMLFormElement>(null);
  const g = useGravacao("/analises/tanques/analise", () => (setCampos({ ...campos, tanques: "" }), focarPrimeiro(formulario.current), aoGravar()));
  const mudar = (c: Partial<typeof campos>) => (setCampos({ ...campos, ...c }), g.voltar());
  return (
    <form
      ref={formulario}
      className="cartao"
      aria-label="Registrar análise"
      onKeyDown={semApagarComEsc}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        if (g.previa || g.enviando) return; // Enter de novo não repete o pedido nem lança em dobro
        void g.ver(campos);
      }}
    >
      <h2>Registrar análise</h2>
      <RegistradoNoTopo g={g} />
      <p className="texto-secundario">
        4 leituras por tanque: C.T Prof. 48 h; B.L Prof. pré 3 e final 5 dias; WORT Prof. e Sup. pré 5 e final 10 dias.
      </p>
      <CamposDeTanque
        campos={campos}
        mudar={mudar}
        extra={
          <label className="campo">
            Frasco
            <select value={campos.frasco} onChange={(e) => mudar({ frasco: e.target.value })}>
              <option>Normal</option>
              <option>Stress</option>
            </select>
          </label>
        }
      />
      {!g.previa && (
        <button type="submit" className="botao botao-principal" disabled={g.enviando}>
          Revisar
        </button>
      )}
      <PreviaDaGravacao g={g} feitoNoTopo />
    </form>
  );
}
