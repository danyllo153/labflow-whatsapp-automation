import { CampoData } from "../../componentes/CampoData";
import { zeroParaMenorQue } from "./zeroUfc";
import { Fragment, useEffect, useRef, useState, type FormEvent } from "react";
import { Link, useSearchParams } from "react-router-dom";

import { enviarJson, lerJson } from "../../api";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import { enterProximaLinha, loadDoEndereco, naoApagarComEsc } from "../../atalhos";
import BotaoExcluir, { BotaoDaLinha, LinhaDeConfirmacao, useExclusaoEmLinha } from "../../componentes/BotaoExcluir";

import { useSessao } from "../../sessao";
import { classeDaSituacao } from "../dados/formatos";
import {
  AppDeAnalise,
  Busca,
  dm,
  hojeEmSaoPaulo,
  focarPrimeiro,
  mensagem,
  PreviaDaGravacao,
  RegistradoNoTopo,
  Resultados,
  SoQuemGrava,
  useGravacao,
  useLista,
} from "./comum";
import { corSegura } from "../navios/tipos";
import { ABAS_FINAIS } from "./Instrucao";
import { ABA_LAUDO, AbaLaudo } from "./LaudoDoApp";
import { EmbarcadosHoje } from "./ListasDeHoje";

/**
 * Embarque FCOJ (Fase E, E6): amostras A1, A2... do navio, linha e fase e as compostas (045), e o C.T/B.L de cada amostra
 * pela lancar_contagem (040), a mesma do recebimento. O Howard das compostas fica no app de TAB, Coliformes e Howard.
 */

interface Amostra {
  id: number;
  embarque: string;
  amostra: string;
  load: string | null;
  data: string;
  ct: string | null;
  bl72: string | null;
  bl120: string | null;
  composta: number | null;
  compostas?: number[]; // todas as compostas da amostra (149: pode ter uma de TAB e uma de Coliformes/Howard)
  situacao?: string; // Não ok, Atrasado, Para hoje, No prazo, Ok (01/11)
  repeticao?: number; // 0 ou ausente = a amostra; 1, 2... = a repetição FQ (nela `data` é a data da análise)
  repeticao_id?: number | null; // o lançamento do resultado da repetição usa este, não o `id`
}

/** A chave de uma linha de lançar: a amostra e a repetição dela têm o mesmo `id` de amostra. */
const chaveDaAmostra = (a: { id: number; repeticao_id?: number | null }) => (a.repeticao_id ? `r${a.repeticao_id}` : String(a.id));

export const ABAS_EMBARQUE = [
  { aba: "painel", rotulo: "Painel" },
  { aba: "registrar", rotulo: "Lançar resultado" },
  { aba: "compostas", rotulo: "Compostas" },
  { aba: "tabelas", rotulo: "Resultados" },
  ABA_LAUDO,
  ...ABAS_FINAIS,
];

const ANALISES = [
  { cod: "CT", chave: "ct", rotulo: "C.T 48h" },
  { cod: "BL72", chave: "bl72", rotulo: "B.L 72h" },
  { cod: "BL120", chave: "bl120", rotulo: "B.L 120h" },
] as const;

/** A leitura do C.T/B.L das amostras do embarque: aqui e na aba Leituras (27/10). */
export function LeituraDoEmbarque() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const [busca, setBusca] = useState("");
  // como no recebimento (01/11): de início só atrasados, para hoje e não ok
  const [soPendentes, setSoPendentes] = useState(true);
  const lista = useLista<Amostra[]>(`/analises/embarque/amostras${soPendentes ? "?so_pendentes=true" : ""}`, busca);
  // as repetições FQ vêm de outra rota (as compostas e as listas de hoje não as contam); se ela falhar, a tela segue só com as amostras
  const repeticoes = useLista<Amostra[]>(`/analises/embarque/repeticoes${soPendentes ? "?so_pendentes=true" : ""}`, busca);
  const todas = lista.dados
    ? [...lista.dados, ...(repeticoes.dados ?? [])].sort((a, b) => b.data.localeCompare(a.data) || a.embarque.localeCompare(b.embarque) || a.amostra.localeCompare(b.amostra, "pt-BR", { numeric: true }) || (a.repeticao ?? 0) - (b.repeticao ?? 0))
    : null;
  return (
    <>
      <Busca valor={busca} aoMudar={setBusca} rotulo="Procurar navio ou load" dica="Navio ou load (ex.: NAVIO TESTE 1)" />
      <label className="campo-marcar">
        <input type="checkbox" checked={soPendentes} onChange={(e) => setSoPendentes(e.target.checked)} />
        Só atrasados, para hoje e não ok
      </label>
      {lista.erro && <p className="mensagem-erro">{lista.erro}</p>}
      {!lista.dados && !lista.erro && <p className="carregando">Carregando...</p>}
      {todas && <Lancar amostras={todas} pode={pode} aoGravar={() => (lista.recarregar(), repeticoes.recarregar())} />}
    </>
  );
}

export default function Embarque() {
  const { pessoa } = useSessao();
  const pode = !!pessoa?.pode.includes("registrar_analise");
  const lista = useLista<Amostra[]>("/analises/embarque/amostras", "");
  const [registros, setRegistros] = useState(0); // sobe a cada registro, para a lista "Registrado hoje" se atualizar (S14)
  // "Linha X fase Y completa: crie as compostas" leva o navio, a viagem, a linha e a fase escolhidos no Registrar para a aba Compostas
  const [paraCompostas, setParaCompostas] = useState<EscolhaDoEmbarque | null>(null);
  return (
    <AppDeAnalise
      app="embarque-fcoj"
      sigla="EF"
      cor="azul"
      titulo="Embarque FCOJ"
      descricao="Amostras de cada navio, linha e fase, as compostas e o C.T/B.L de cada amostra."
      abas={ABAS_EMBARQUE}
    >
      {(aba, irPara) => (
        <>
          {aba === "painel" && <PainelDoEmbarque irPara={irPara} />}
          {aba === "registrar" && (
            <SoQuemGrava pode={pode}>
              <Registrar aoGravar={() => (setRegistros((n) => n + 1), lista.recarregar())} irParaCompostas={(e) => (setParaCompostas(e), irPara("compostas"))} />
              <EmbarcadosHoje versao={registros} hoje={hojeEmSaoPaulo()} />
            </SoQuemGrava>
          )}
          {aba === "compostas" && (
            <SoQuemGrava pode={pode}>
              <Compostas aoGravar={lista.recarregar} inicial={paraCompostas} />
            </SoQuemGrava>
          )}
          {aba === "laudo" && <AbaLaudo laudo="embarque-fcoj" />}
          {aba === "tabelas" && (
            <Resultados
              paginas={[
                { caminho: "/paginas/embarque", titulo: "Embarque FCOJ", descricao: "amostras e resultados de cada navio" },
                { caminho: "/paginas/howard", titulo: "Howard", descricao: "das compostas do embarque" },
              ]}
            />
          )}
        </>
      )}
    </AppDeAnalise>
  );
}

interface Painel {
  atrasados: number;
  para_hoje: number;
  nao_ok_semana: number;
}

/** O painel do Embarque, igual ao do Recebimento FCOJ (padronização de 26/10): os números e o Não ok por navio. */
function PainelDoEmbarque({ irPara }: { irPara: (aba: string) => void }) {
  const painel = useLista<Painel>("/analises/embarque/painel");
  if (painel.erro) return <p className="mensagem-erro">{painel.erro}</p>;
  if (!painel.dados) return <p className="carregando">Carregando...</p>;
  const p = painel.dados;
  return (
    <>
      <div className="numeros-app">
        <button type="button" className={`numero-app numero-${p.atrasados ? "atrasado" : "neutro"}`} onClick={() => irPara("resultados")}>
          <strong>{p.atrasados}</strong>
          <span>Atrasados</span>
        </button>
        <button type="button" className={`numero-app numero-${p.para_hoje ? "hoje" : "neutro"}`} onClick={() => irPara("resultados")}>
          <strong>{p.para_hoje}</strong>
          <span>Para hoje</span>
        </button>
        <div className={`numero-app numero-${p.nao_ok_semana ? "nao-ok" : "neutro"}`}>
          <strong>{p.nao_ok_semana}</strong>
          <span>Não ok na semana</span>
        </div>
      </div>
      <UltimosNavios />
    </>
  );
}

interface NavioEmbarcado {
  navio: string;
  ultima_data: string | null;
  amostras: number;
  lidos: number;
  pendentes: number;
  nao_ok: number;
}

const POR_PAGINA_NAVIOS = 10;

/** Últimos navios embarcados (pedido de 27/10): 5 à vista, "Ver mais" até 10 e páginas para os mais antigos; tocar no
 * navio abre a página dele, com todas as análises do FCOJ. Os Tanques navio usam o mesmo, com os tanques coletados. */
export function UltimosNavios({
  url = "/analises/embarque/navios",
  titulo = "Últimos navios embarcados",
  unidade = ["amostra", "amostras"],
}: {
  url?: string;
  titulo?: string;
  unidade?: [string, string];
}) {
  const [pagina, setPagina] = useState(1);
  const [todos, setTodos] = useState(false);
  const [dados, setDados] = useState<{ total: number; navios: NavioEmbarcado[] } | null>(null);
  const [erro, setErro] = useState("");
  useEffect(() => {
    let vivo = true;
    lerJson<{ total: number; navios: NavioEmbarcado[] }>(`${url}?pagina=${pagina}&por_pagina=${POR_PAGINA_NAVIOS}`).then(
      (d) => vivo && (setDados(d), setErro("")),
      (e) => vivo && setErro(e instanceof Error ? e.message : "Não foi possível carregar os navios."),
    );
    return () => {
      vivo = false;
    };
  }, [pagina, url]);
  const paginas = dados ? Math.max(1, Math.ceil(dados.total / POR_PAGINA_NAVIOS)) : 1;
  const visiveis = dados ? (todos ? dados.navios : dados.navios.slice(0, 5)) : [];
  return (
    <div className="cartao">
      <h2>
        {titulo} {dados && <span className="contador">{dados.total}</span>}
      </h2>
      {erro && <p className="mensagem-erro">{erro}</p>}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {dados && dados.navios.length === 0 && <p className="texto-secundario">Nenhum navio embarcado.</p>}
      {visiveis.length > 0 && (
        <ul className="lista-navios">
          {visiveis.map((n) => (
            <li key={n.navio}>
              <Link to={`/paginas/navios/${encodeURIComponent(n.navio)}`}>
                <strong>{n.navio}</strong>
                <span className="texto-secundario">
                  {n.ultima_data ? dm(n.ultima_data) : "-"} · {n.amostras} {n.amostras === 1 ? unidade[0] : unidade[1]}
                  {n.pendentes > 0 && ` · ${n.pendentes} a ler`}
                </span>
              </Link>
              <span className={n.nao_ok ? "etiqueta etiqueta-nao-ok" : n.pendentes ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-ok"}>
                {n.nao_ok ? `${n.nao_ok} não ok` : n.pendentes ? "Em andamento" : "Ok"}
              </span>
            </li>
          ))}
        </ul>
      )}
      {dados && !todos && dados.navios.length > 5 && (
        <button type="button" className="botao botao-simples botao-pequeno" onClick={() => setTodos(true)}>
          Ver mais
        </button>
      )}
      {todos && paginas > 1 && (
        <nav className="paginacao" aria-label="Páginas dos navios">
          <button type="button" className="botao-secundario" disabled={pagina <= 1} onClick={() => setPagina(pagina - 1)}>
            Anterior
          </button>
          <span>
            {pagina} de {paginas}
          </span>
          <button type="button" className="botao-secundario" disabled={pagina >= paginas} onClick={() => setPagina(pagina + 1)}>
            Próxima
          </button>
        </nav>
      )}
    </div>
  );
}

export interface EscolhaDoEmbarque { navio: string; navioId: number | null; viagemId: number | null; linha: string; fase: string }
type CamposNavio = { navio: string; linha: string; fase: string; viagemId: number | null; navioId?: number | null };

/** Botões de clicar de 1 a 9 (N09). Valor antigo fora de 1–9 continua à vista (selecionado) para o registro abrir sem quebrar. */
function BotoesDe1a9({ rotulo, valor, mudar }: { rotulo: string; valor: string; mudar: (v: string) => void }) {
  const opcoes = ["1", "2", "3", "4", "5", "6", "7", "8", "9"];
  const antigo = valor !== "" && !opcoes.includes(valor);
  return (
    <div className="campo campo-escolha" role="group" aria-label={rotulo}>
      {rotulo}
      <div className="botoes-de-escolha">
        {(antigo ? [valor, ...opcoes] : opcoes).map((n) => (
          <button
            key={n}
            type="button"
            className={n === valor ? "botao botao-principal" : "botao-secundario"}
            aria-pressed={n === valor}
            aria-label={`${rotulo} ${n}`}
            onClick={() => mudar(n)}
          >
            {n}
          </button>
        ))}
      </div>
    </div>
  );
}

function CamposDoEmbarque({ campos, mudar }: { campos: CamposNavio; mudar: (c: Partial<CamposNavio>) => void }) {
  return (
    <>
    <div className="linha-formulario">
      <SeletorNavioViagem
        valor={campos.viagemId}
        navioInicial={campos.navioId ?? null}
        onNavio={(n) => mudar({ navioId: n?.id ?? null })}
        onChange={(v) => mudar({ viagemId: v?.id ?? null, navio: v ? `${v.navio} ${v.viagem}` : "" })}
      />
      {campos.navio && campos.viagemId === null && (
        <p className="texto-secundario">
          Embarque de <strong>{campos.navio}</strong>
        </p>
      )}
    </div>
    <div className="linha-formulario linha-fase">
      <BotoesDe1a9 rotulo="Linha" valor={campos.linha} mudar={(linha) => mudar({ linha })} />
      <BotoesDe1a9 rotulo="Fase" valor={campos.fase} mudar={(fase) => mudar({ fase })} />
    </div>
    </>
  );
}

/** Tanque da última revisão da viagem, como a API devolve (só o que o Registrar usa). */
export interface TanqueDaRevisao {
  codigo: string;
  vazio: boolean;
  loads: string[];
  item: string | null;
  fase: number | null;
  linha: string | null;
  destino?: string | null;
  destino_cor?: string | null;
}

const ITEM_NFC = "129";
const ehNfc = (t: TanqueDaRevisao) => (t.item ?? "").split("/").includes(ITEM_NFC);
const numeroDaLinha = (l: string | null) => {
  const m = /^L?0*(\d+)$/i.exec((l ?? "").trim());
  return m ? Number(m[1]) : null;
};

/** FCOJ casa linha + fase; NFC (sem linha na revisão) casa só a fase. Nunca junta os dois: quem escolhe é a pessoa. */
export function tanquesDaRevisao(tanques: TanqueDaRevisao[], linha: string, fase: string): { fcoj: TanqueDaRevisao[]; nfc: TanqueDaRevisao[] } {
  const certos = tanques.filter((t) => !t.vazio && t.fase === Number(fase));
  return {
    fcoj: certos.filter((t) => !ehNfc(t) && numeroDaLinha(t.linha) === Number(linha)),
    nfc: certos.filter(ehNfc),
  };
}

/** TAB e Howard que os destinos da revisão atual pedem para esta linha e fase (GET /analises/embarque/sugestao-analises). */
export interface SugestaoDaRevisao {
  encontrada: boolean;
  tab: boolean;
  howard: boolean;
  tab_destinos?: string[];
  esperadas?: number | null; // amostras FCOJ que a revisão prevê para a linha e fase
  registradas?: number;
  texto: string;
  // destino com TAB individual (149): TAB uma composta por amostra; Coliformes e Howard em grupos de 5, nas mesmas amostras
  tab_1x1?: string[];
  texto_tab_1x1?: string;
  grupos_coliformes_howard?: string[];
  texto_grupos?: string;
}

/** Busca a sugestão quando navio (nome + viagem), linha e fase estão escolhidos; falhou ou não achou, não sugere nada. */
function useSugestaoDaRevisao(navio: string, linha: string, fase: string, versao = 0): SugestaoDaRevisao | null {
  const [sugestao, setSugestao] = useState<SugestaoDaRevisao | null>(null);
  useEffect(() => {
    setSugestao(null);
    if (!navio || !linha || !fase) return;
    let vivo = true;
    const q = new URLSearchParams({ navio, linha, fase }).toString();
    lerJson<SugestaoDaRevisao>(`/analises/embarque/sugestao-analises?${q}`)
      .then((r) => vivo && setSugestao(r.encontrada ? r : null))
      .catch(() => vivo && setSugestao(null));
    return () => {
      vivo = false;
    };
  }, [navio, linha, fase, versao]);
  return sugestao;
}

const unicos = (v: string[]) => [...new Set(v.filter(Boolean))];
/** "43.865" -> "43865": a revisão escreve load e item com ponto de milhar; o servidor só aceita letras e números (igual aos registros antigos). */
export const semPontoDeMilhar = (t: string) => t.replace(/(?<=\d)\.(?=\d{3}(?!\d))/g, "");

function Registrar({ aoGravar, irParaCompostas }: { aoGravar: () => void; irParaCompostas: (e: EscolhaDoEmbarque) => void }) {
  const [params] = useSearchParams(); // S1: ?load= preenche o campo (não grava sozinho)
  const [campos, setCampos] = useState({ navio: "", viagemId: null as number | null, navioId: null as number | null, linha: "", fase: "", load: loadDoEndereco(params), item: "", amostras: "", data: hojeEmSaoPaulo() });
  const [revisao, setRevisao] = useState<TanqueDaRevisao[] | null>(null);
  const [aMao, setAMao] = useState(false);
  const [grupo, setGrupo] = useState<"fcoj" | "nfc" | null>(null);
  const [desmarcados, setDesmarcados] = useState<string[]>([]);
  const [gravou, setGravou] = useState(false); // gravou amostra nesta linha e fase (para o aviso de "completa")
  const [versao, setVersao] = useState(0);
  const [numeros, setNumeros] = useState<number[]>([]);
  const formulario = useRef<HTMLFormElement>(null);
  // volta limpa para o próximo load: navio, viagem, linha, fase e data ficam; load, item, amostras e tanques marcados saem
  const g = useGravacao("/analises/embarque/registrar", () => {
    setCampos({ ...campos, load: "", item: "", amostras: "" });
    setNumeros([]);
    setDesmarcados(lista.map((t) => t.codigo));
    setGravou(true);
    setVersao((v) => v + 1); // conta de novo as amostras registradas
    focarPrimeiro(formulario.current);
    aoGravar();
  });
  const mudar = (c: Partial<typeof campos>) => {
    if ("viagemId" in c || "linha" in c || "fase" in c) (setGrupo(null), setDesmarcados([]), setGravou(false));
    setCampos({ ...campos, ...c });
    g.voltar();
  };
  const viagemId = campos.viagemId;
  useEffect(() => {
    setRevisao(null);
    setAMao(false);
    if (viagemId === null) return;
    let vivo = true;
    lerJson<{ atual: boolean; tanques: TanqueDaRevisao[] }[]>(`/navios/viagens/${viagemId}/revisoes`)
      .then((r) => vivo && setRevisao((r.find((x) => x.atual) ?? r[0])?.tanques ?? []))
      .catch(() => vivo && setRevisao([]));
    return () => {
      vivo = false;
    };
  }, [viagemId]);

  // "Criar repetição": a amostra já registrada ganha uma linha nova no laudo ("Repetição FQ"), com resultados próprios
  const [feitoRepeticao, setFeitoRepeticao] = useState("");
  const [erroRepeticao, setErroRepeticao] = useState("");
  const existentes = ((g.previa?.dados as { existentes?: { numero: number }[] } | undefined)?.existentes ?? []).map((e) => e.numero);
  async function criarRepeticao() {
    setErroRepeticao("");
    try {
      const r = await enviarJson<{ texto: string }>("/analises/embarque/repeticao", {
        navio: campos.navio,
        linha: Number(campos.linha),
        fase: Number(campos.fase),
        amostras: existentes.join(","),
        data: campos.data,
        previa: false,
      });
      g.voltar();
      setFeitoRepeticao(r.texto);
      aoGravar();
    } catch (e) {
      setErroRepeticao(mensagem(e, "Não foi possível criar a repetição."));
    }
  }
  const sugestao = useSugestaoDaRevisao(campos.navio, campos.linha, campos.fase, versao);
  const completa = gravou && !!sugestao?.esperadas && (sugestao.registradas ?? 0) >= sugestao.esperadas;
  const achados = revisao && campos.linha && campos.fase ? tanquesDaRevisao(revisao, campos.linha, campos.fase) : null;
  const doisGrupos = !!achados && achados.fcoj.length > 0 && achados.nfc.length > 0;
  const grupoAtivo = !achados ? null : doisGrupos ? (grupo ?? "fcoj") : achados.fcoj.length ? "fcoj" : achados.nfc.length ? "nfc" : null;
  const lista = achados && grupoAtivo ? achados[grupoAtivo] : [];
  const modoRevisao = !aMao && lista.length > 0;
  const marcados = lista.filter((t) => !desmarcados.includes(t.codigo));
  const loadsRev = unicos(marcados.flatMap((t) => t.loads).map(semPontoDeMilhar)).join("/");
  const itensRev = unicos(marcados.map((t) => semPontoDeMilhar(t.item ?? ""))).join("/");
  const amostrasRev = faixas(numeros);
  const longo = modoRevisao && (loadsRev.length > 60 || itensRev.length > 60);
  const pronto = !modoRevisao || (marcados.length > 0 && numeros.length > 0 && !!loadsRev && !!itensRev && !longo);
  const aviso =
    viagemId === null || revisao === null || aMao
      ? ""
      : revisao.length === 0
        ? "Esta viagem não tem revisão cadastrada. Digite os dados."
        : achados && !doisGrupos && lista.length === 0
          ? "Nenhum tanque da revisão casou com esta linha e fase. Digite os dados."
          : "";
  return (
    <form
      ref={formulario}
      className="cartao"
      aria-label="Registrar embarque"
      onKeyDown={naoApagarComEsc}
      onSubmit={(e: FormEvent) => {
        e.preventDefault();
        // vários loads e itens (102): "43783, 43784" ou "43783 43784" vira "43783/43784", como o bot entende
        const varios = (t: string) => semPontoDeMilhar(t).trim().replace(/\s*[,;/\s]\s*/g, "/");
        if (!campos.navio || !campos.linha || !campos.fase || !pronto) return;
        const { viagemId: _v, navioId: _n, ...resto } = campos;
        const load = modoRevisao ? loadsRev : varios(campos.load);
        const item = modoRevisao ? itensRev : varios(campos.item);
        void g.ver({ ...resto, load, item, amostras: modoRevisao ? amostrasRev : campos.amostras, linha: Number(campos.linha), fase: Number(campos.fase) });
      }}
    >
      <h2>Registrar amostras do embarque</h2>
      <p className="texto-secundario">Tab pula de campo na ordem da tela e Enter confere. Nada é gravado antes de você confirmar.</p>
      <RegistradoNoTopo g={g} />
      {feitoRepeticao && (
        <p className="recado-feito" role="status">
          <span aria-hidden="true">✓ </span>
          {feitoRepeticao}
        </p>
      )}
      {erroRepeticao && (
        <p className="mensagem-erro" role="alert">
          {erroRepeticao}
        </p>
      )}
      <CamposDoEmbarque campos={campos} mudar={mudar} />
      {aviso && <p className="texto-secundario">{aviso}</p>}
      {completa && (
        <p className="mensagem-ok" role="status">
          Linha {campos.linha} fase {campos.fase} completa ({sugestao?.registradas} de {sugestao?.esperadas} amostras): crie as compostas.{" "}
          <button
            type="button"
            className="botao-secundario"
            onClick={() => irParaCompostas({ navio: campos.navio, navioId: campos.navioId, viagemId: campos.viagemId, linha: campos.linha, fase: campos.fase })}
          >
            Ir para as compostas
          </button>
        </p>
      )}
      {sugestao?.texto && (
        <p className="texto-secundario" role="status">
          {sugestao.texto} Na aba Compostas deste embarque, essas análises já vêm marcadas (dá para desmarcar).
        </p>
      )}
      {doisGrupos && (
        <p className="texto-secundario">
          {grupoAtivo === "fcoj" ? "FCOJ da revisão. " : "NFC da revisão. "}
          <button type="button" className="link-botao" onClick={() => (setGrupo(grupoAtivo === "fcoj" ? "nfc" : "fcoj"), setDesmarcados([]))}>
            {grupoAtivo === "fcoj" ? `ver NFC da fase ${campos.fase}` : "voltar ao FCOJ"}
          </button>
        </p>
      )}
      {longo && (
        <p className="mensagem-erro" role="alert">
          Muitos loads: desmarque tanques ou use Digitar à mão.
        </p>
      )}
      {modoRevisao && (
        <div className="campo campo-escolha" role="group" aria-label="Tanques da revisão">
          Tanques da revisão
          <div className="chips-tanques">
            {lista.map((t) => (
              <button
                key={t.codigo}
                type="button"
                data-primeiro={t === lista[0] ? "" : undefined}
                className="botao-secundario botao-tipo"
                style={corSegura(t.destino_cor) ? { borderLeft: `5px solid ${corSegura(t.destino_cor)}` } : undefined}
                title={t.destino ?? undefined}
                aria-pressed={!desmarcados.includes(t.codigo)}
                aria-label={`Tanque ${t.codigo}`}
                onClick={() => setDesmarcados(desmarcados.includes(t.codigo) ? desmarcados.filter((c) => c !== t.codigo) : [...desmarcados, t.codigo])}
              >
                {t.codigo} · item {t.item ?? "?"} · load {t.loads.join("/") || "?"}
              </button>
            ))}
            <button type="button" className="botao-secundario" onClick={() => setAMao(true)}>
              Digitar à mão
            </button>
          </div>
        </div>
      )}
      <div className="linha-formulario">
        <label className="campo campo-largo">
          Load
          <input
            required
            maxLength={60}
            data-primeiro=""
            readOnly={modoRevisao}
            title={modoRevisao ? loadsRev : campos.load}
            value={modoRevisao ? loadsRev : campos.load}
            placeholder="43783 ou 43783, 43784"
            onChange={(e) => mudar({ load: e.target.value })}
          />
        </label>
        <label className="campo campo-largo">
          Item
          <input
            required
            maxLength={60}
            readOnly={modoRevisao}
            title={modoRevisao ? itensRev : campos.item}
            value={modoRevisao ? itensRev : campos.item}
            placeholder="um por load ou um só"
            onChange={(e) => mudar({ item: e.target.value })}
          />
        </label>
      </div>
      <div className="linha-formulario linha-fase">
        {modoRevisao ? (
          <div className="campo campo-escolha" role="group" aria-label="Amostras">
            Amostras
            <div className="botoes-de-escolha">
              {[1, 2, 3, 4, 5].map((n) => (
                <button
                  key={n}
                  type="button"
                  className={numeros.includes(n) ? "botao botao-principal" : "botao-secundario"}
                  aria-pressed={numeros.includes(n)}
                  aria-label={`Amostra A${n}`}
                  onClick={() => (setNumeros(numeros.includes(n) ? numeros.filter((x) => x !== n) : [...numeros, n]), g.voltar())}
                >
                  A{n}
                </button>
              ))}
            </div>
          </div>
        ) : (
          <label className="campo campo-largo">
            Amostras
            <input required maxLength={200} value={campos.amostras} placeholder="1-5 (A1 a A5)" onChange={(e) => mudar({ amostras: e.target.value })} />
          </label>
        )}
        <label className="campo">
          Data
          <CampoData required max={hojeEmSaoPaulo()} value={campos.data} onChange={(e) => mudar({ data: e.target.value })} />
        </label>
      </div>
      {!g.previa && (
        <button type="submit" className="botao botao-principal" disabled={g.enviando || !pronto}>
          Revisar
        </button>
      )}
      <PreviaDaGravacao
        g={g}
        feitoNoTopo
        extra={existentes.length > 0 ? { rotulo: "Criar repetição", aoClicar: () => void criarRepeticao() } : undefined}
        detalhe={
          existentes.length > 0
            ? `${existentes.length > 1 ? "As amostras" : "A amostra"} ${existentes.map((n) => `A${n}`).join(", ")} já ${existentes.length > 1 ? "estavam registradas" : "estava registrada"}. Para refazer a análise (resultado alto), use Criar repetição: entra no laudo como uma linha nova, com “Repetição FQ” na Observação, na data de “Data”.`
            : undefined
        }
      />
    </form>
  );
}

const TESTES_DA_COMPOSTA = [
  { chave: "tab", rotulo: "TAB" },
  { chave: "coliformes", rotulo: "Coliformes" },
  { chave: "howard", rotulo: "Howard" },
] as const;
type Marcas = Record<(typeof TESTES_DA_COMPOSTA)[number]["chave"], boolean>;

interface TestesDaComposta extends Marcas {
  composta_id: number;
  alvo: string;
  criada_em: string;
  feitos: string[];
}

/** Os três cartões marcáveis (TAB, Coliformes, Howard): a composta fica esperando o que estiver marcado (27/10). */
function MarcasDeTeste({ marcas, mudar, rotulo, travados = [], sem = [] }: { marcas: Marcas; mudar: (m: Marcas) => void; rotulo: string; travados?: string[]; sem?: string[] }) {
  return (
    <div className="marcas-de-teste" role="group" aria-label={rotulo}>
      {TESTES_DA_COMPOSTA.filter((t) => !sem.includes(t.rotulo)).map((t) => (
        <button
          key={t.chave}
          type="button"
          className="botao-secundario botao-tipo"
          aria-pressed={marcas[t.chave]}
          disabled={travados.includes(t.rotulo)}
          title={travados.includes(t.rotulo) ? "Já começou" : undefined}
          onClick={() => mudar({ ...marcas, [t.chave]: !marcas[t.chave] })}
        >
          {t.rotulo}
        </button>
      ))}
    </div>
  );
}

/** "1-5, 7": os números das amostras em faixas. */
function faixas(numeros: number[]): string {
  const ns = [...new Set(numeros)].sort((a, b) => a - b);
  const partes: string[] = [];
  for (let i = 0; i < ns.length; i++) {
    let j = i;
    while (j + 1 < ns.length && ns[j + 1] === ns[j] + 1) j++;
    partes.push(i === j ? `${ns[i]}` : `${ns[i]}-${ns[j]}`);
    i = j;
  }
  return partes.join(", ");
}

interface SemComposta {
  embarque: string; // "NAVIO TESTE 1 L1 F2"
  navio: string;
  linha: string;
  fase: string;
  numeros: number[];
  data: string;
}

/** As amostras registradas que ainda não estão em nenhuma composta, por navio, linha e fase (pedido de 01/11). */
function semComposta(amostras: Amostra[] | null): SemComposta[] {
  const grupos = new Map<string, SemComposta>();
  for (const a of amostras ?? []) {
    if (a.composta !== null) continue;
    const m = /^(.*) L(\d+) F(\d+)$/.exec(a.embarque);
    if (!m) continue;
    const g = grupos.get(a.embarque) ?? { embarque: a.embarque, navio: m[1], linha: m[2], fase: m[3], numeros: [], data: a.data };
    g.numeros.push(Number(a.amostra.replace(/\D/g, "")));
    if (a.data < g.data) g.data = a.data;
    grupos.set(a.embarque, g);
  }
  return [...grupos.values()];
}

function Compostas({ aoGravar, inicial = null }: { aoGravar: () => void; inicial?: EscolhaDoEmbarque | null }) {
  const [campos, setCampos] = useState({
    navio: inicial?.navio ?? "", viagemId: inicial?.viagemId ?? (null as number | null), navioId: inicial?.navioId ?? (null as number | null),
    linha: inicial?.linha ?? "", fase: inicial?.fase ?? "", grupos: "", tab1x1: "",
  });
  const [marcas, setMarcas] = useState<Marcas>({ tab: false, coliformes: true, howard: false });
  const recentes = useLista<TestesDaComposta[]>("/analises/embarque/compostas-recentes");
  const amostras = useLista<Amostra[]>("/analises/embarque/amostras");
  const pendentes = semComposta(amostras.dados);
  const sugestao = useSugestaoDaRevisao(campos.navio, campos.linha, campos.fase);
  // quantas amostras a revisão prevê para a linha e fase x quantas já foram registradas (só orienta; criar antes continua valendo)
  const previstas = sugestao?.esperadas ?? null;
  const registradas = sugestao?.registradas ?? 0;
  const completa = previstas !== null && registradas >= previstas;
  // destino com TAB individual (149): dois blocos, TAB uma composta por amostra e Coliformes/Howard em grupos de 5, nas mesmas amostras
  const individual = !!sugestao?.tab;
  const listaTab = (sugestao?.tab_1x1 ?? []).map(Number);
  const gruposSugeridos = sugestao?.grupos_coliformes_howard ?? [];
  const tab1x1Sugerido = listaTab.length ? faixas(listaTab) : "";
  const gruposAtuais = useRef(campos.grupos);
  gruposAtuais.current = campos.grupos;
  const veioDaLista = useRef(false); // "Fazer compostas" da lista de pendentes: já preenche o TAB quando a sugestão chegar
  // completa: vem a sugestão de grupos de 5 (só se o campo está vazio; o que a pessoa digitou fica)
  useEffect(() => {
    if (!completa || individual) return;
    let vivo = true;
    void sugerir(campos.navio, campos.linha, campos.fase).then((texto) => {
      if (vivo && texto && gruposAtuais.current === "") setCampos((c) => ({ ...c, grupos: texto }));
    });
    return () => {
      vivo = false;
    };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [completa, individual, campos.navio, campos.linha, campos.fase]);
  // TAB individual: a sugestão do servidor já traz os dois conjuntos (só preenche o que está vazio)
  useEffect(() => {
    if (!individual || !(completa || veioDaLista.current)) return;
    setCampos((c) => ({
      ...c,
      tab1x1: c.tab1x1 === "" ? tab1x1Sugerido : c.tab1x1,
      grupos: c.grupos === "" ? (sugestao?.texto_grupos ?? "") : c.grupos,
    }));
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [individual, completa, sugestao]);
  // a revisão manda: Howard já vem marcado quando o destino pede (a pessoa pode desmarcar); Coliformes segue como está.
  // O TAB individual não é marca: vai no bloco próprio (uma composta por amostra).
  useEffect(() => {
    if (sugestao) setMarcas((m) => ({ ...m, tab: false, howard: sugestao.howard }));
  }, [sugestao]);
  const g = useGravacao("/analises/embarque/compostas", () => (setCampos({ ...campos, grupos: "", tab1x1: "" }), recentes.recarregar(), amostras.recarregar(), aoGravar()));
  const [vazio, setVazio] = useState(false); // TAB individual com os dois campos vazios: Revisar avisa em vez de ficar parado
  const mudar = (c: Partial<typeof campos>) => (setCampos({ ...campos, ...c }), setVazio(false), g.voltar());
  const [aviso, setAviso] = useState("");
  /** N10: grupos de 5 na ordem das amostras que faltam (a pessoa ajusta o texto e confirma); falhou, fica o que já havia. */
  async function sugerir(navio: string, linha: string, fase: string): Promise<string | null> {
    try {
      const q = new URLSearchParams({ navio, linha, fase }).toString();
      const r = await lerJson<{ grupos: string[]; texto: string }>(`/analises/embarque/compostas-sugeridas?${q}`);
      setAviso(
        r.grupos.length === 0
          ? "Este navio ainda não tem amostras nesta linha/fase."
          : r.grupos.length > 1
            ? `Sugeridos ${r.grupos.length} grupos de 5 (a última pode ter menos). Ajuste se precisar.`
            : "",
      );
      return r.texto || null;
    } catch {
      setAviso("Não foi possível sugerir os grupos agora. Tente de novo.");
      return null;
    }
  }
  return (
    <>
      <section className="cartao" aria-label="Amostras sem composta">
        <h2>
          Amostras sem composta <span className="contador">{pendentes.length}</span>
        </h2>
        {pendentes.length === 0 ? (
          <p className="texto-secundario">Todas as amostras dos últimos 30 dias já estão em composta.</p>
        ) : (
          <ul className="lista-simples">
            {pendentes.map((p) => (
              <li key={p.embarque} className="linha-turno">
                <span>
                  <strong>{p.embarque}</strong> · A{faixas(p.numeros).replace(/, /g, ", A").replace(/-/g, " a A")}{" "}
                  <span className="texto-secundario">· {dm(p.data)}</span>
                </span>
                <button
                  type="button"
                  className="botao-secundario"
                  aria-label={`Fazer as compostas de ${p.embarque}`}
                  onClick={async () => {
                    veioDaLista.current = true;
                    const texto = await sugerir(p.navio, p.linha, p.fase);
                    const achada = await lerJson<{ navio_id: number | null; viagem_id: number | null }>(
                      `/analises/embarque/viagem-do-texto?${new URLSearchParams({ navio: p.navio })}`,
                    ).catch(() => null); // mantém o navio e a viagem escolhidos no seletor
                    const grupos = texto ?? faixas(p.numeros).split(", ").map((f) => `(${f})`).join("");
                    mudar({ navio: p.navio, navioId: achada?.navio_id ?? null, viagemId: achada?.viagem_id ?? null, linha: p.linha, fase: p.fase, grupos });
                  }}
                >
                  Fazer compostas
                </button>
              </li>
            ))}
          </ul>
        )}
      </section>
      <form
        className="cartao"
        aria-label="Compostas do embarque"
        onKeyDown={naoApagarComEsc}
        onSubmit={(e: FormEvent) => {
          e.preventDefault();
          if (!campos.navio || !campos.linha || !campos.fase) return;
          const { viagemId: _v, navioId: _n, tab1x1, ...resto } = campos;
          if (individual) {
            if (!tab1x1.trim() && !campos.grupos.trim()) {
              setVazio(true);
              return;
            }
            void g.ver({ ...resto, tab_1x1: tab1x1.trim(), linha: Number(campos.linha), fase: Number(campos.fase), ...marcas, tab: false });
            return;
          }
          void g.ver({ ...resto, linha: Number(campos.linha), fase: Number(campos.fase), ...marcas });
        }}
      >
        <h2>Compostas do embarque</h2>
        <p className="texto-secundario">
          {individual ? "Destino com TAB individual: o TAB é uma composta por amostra e Coliformes e Howard ficam em grupos de 5, nas mesmas amostras." : "Uma composta por grupo de amostras, ex.: (1-3)(4-6) junta A1 a A3 e A4 a A6."}
        </p>
        <CamposDoEmbarque campos={campos} mudar={mudar} />
        {individual ? (
          <>
            <fieldset className="bloco-composta">
              <legend>1. TAB</legend>
              <p className="texto-secundario">Uma composta para cada amostra.</p>
              <label className="campo">
                {listaTab.length ? `TAB: uma composta por amostra (amostras ${tab1x1Sugerido.replace(/-/g, " a ")})` : "TAB: uma composta por amostra"}
                <input maxLength={300} value={campos.tab1x1} placeholder="ex.: 1-12" onChange={(e) => mudar({ tab1x1: e.target.value })} />
              </label>
            </fieldset>
            <fieldset className="bloco-composta">
              <legend>2. Coliformes e Howard</legend>
              <p className="texto-secundario">Grupos de 5 amostras, nas mesmas amostras do TAB.</p>
              <label className="campo">
                {gruposSugeridos.length ? `Coliformes e Howard: grupos de 5 (${gruposSugeridos.join(", ")})` : "Coliformes e Howard: grupos de 5"}
                <input
                  maxLength={300}
                  value={campos.grupos}
                  placeholder="ex.: (1-5)(6-10)"
                  aria-label="Coliformes e Howard em grupos"
                  onChange={(e) => mudar({ grupos: e.target.value })}
                />
              </label>
            </fieldset>
          </>
        ) : (
          <label className="campo">
            Compostas
            <input required maxLength={300} value={campos.grupos} placeholder="ex.: (1-3)(4-6)" onChange={(e) => mudar({ grupos: e.target.value })} />
          </label>
        )}
        {campos.navio && campos.linha && campos.fase && (
          <button
            type="button"
            className="botao-secundario"
            onClick={async () => {
              if (individual) {
                mudar({ tab1x1: tab1x1Sugerido, grupos: sugestao?.texto_grupos ?? "" });
                return;
              }
              const texto = await sugerir(campos.navio, campos.linha, campos.fase);
              if (texto) mudar({ grupos: texto });
            }}
          >
            {individual ? "Sugerir os dois campos" : "Sugerir grupos de 5"}
          </button>
        )}
        {aviso && <p className="texto-secundario">{aviso}</p>}
        {vazio && (
          <p className="mensagem-erro" role="alert">
            Preencha as amostras do TAB ou os grupos de Coliformes e Howard.
          </p>
        )}
        {previstas !== null && (
          <p className={completa ? "mensagem-ok" : "texto-secundario"} role="status">
            {completa
              ? `${registradas} de ${previstas} amostras registradas: pronto para criar as compostas.`
              : `${registradas} de ${previstas} amostras registradas nesta linha e fase: faltam ${previstas - registradas}.`}
          </p>
        )}
        <p className="texto-secundario">O que essas compostas vão fazer (ficam esperando no TAB, no Coliformes e no Howard):</p>
        {sugestao?.texto && (
          <p className="texto-secundario" role="status">
            {sugestao.texto}{" "}
            {individual ? "" : "Já vem marcado; desmarque se não for o caso."}
          </p>
        )}
        <MarcasDeTeste marcas={marcas} mudar={(m) => (setMarcas(m), g.voltar())} rotulo="Análises das compostas novas" sem={individual ? ["TAB"] : []} />
        {!g.previa && (
          <button type="submit" className="botao botao-principal" disabled={g.enviando}>
            Revisar
          </button>
        )}
        <PreviaDaGravacao g={g} />
      </form>
      <CompostasRecentes lista={recentes} />
    </>
  );
}

/** As compostas do embarque dos últimos 30 dias, cada uma com os cartões para marcar ou desmarcar o que vai fazer. */
function CompostasRecentes({ lista }: { lista: ReturnType<typeof useLista<TestesDaComposta[]>> }) {
  const [erro, setErro] = useState("");
  async function marcar(c: TestesDaComposta, m: Marcas) {
    setErro("");
    try {
      await enviarJson(`/analises/compostas/${c.composta_id}/testes`, m, "PUT");
      lista.recarregar();
    } catch (e) {
      setErro(mensagem(e, "Não foi possível marcar."));
    }
  }
  if (!lista.dados?.length) return null;
  return (
    <div className="cartao" aria-label="Compostas do embarque e o que cada uma faz">
      <h2>
        Compostas do embarque (30 dias) <span className="contador">{lista.dados.length}</span>
      </h2>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <ul className="lista-compostas-testes">
        {lista.dados.map((c) => (
          <li key={c.composta_id}>
            <span className="alvo-e-situacao">
              <strong>{c.alvo}</strong>
              <span className="texto-secundario">criada {dm(c.criada_em)}{c.feitos.length ? ` · já começou: ${c.feitos.join(", ")}` : ""}</span>
            </span>
            <MarcasDeTeste marcas={{ tab: c.tab, coliformes: c.coliformes, howard: c.howard }} mudar={(m) => void marcar(c, m)} rotulo={`Análises da composta ${c.composta_id}`} travados={c.feitos} />
            <BotaoExcluir tipo="compostas" id={c.composta_id} oQue={`a composta ${c.alvo}`} aoExcluir={lista.recarregar} />
          </li>
        ))}
      </ul>
    </div>
  );
}

function Lancar({ amostras, pode, aoGravar }: { amostras: Amostra[]; pode: boolean; aoGravar: () => void }) {
  const [analise, setAnalise] = useState<(typeof ANALISES)[number]>(ANALISES[0]);
  const [valores, setValores] = useState<Record<string, string>>({});
  const g = useGravacao("/analises/embarque/lancar", () => (setValores({}), aoGravar()));
  const exclusao = useExclusaoEmLinha();
  if (amostras.length === 0) return <p className="texto-secundario">Nenhuma amostra de embarque para mostrar (nada atrasado, para hoje ou não ok).</p>;
  const vazias = amostras.filter((a) => a[analise.chave] === null);
  const preenchidas = vazias.filter((a) => (valores[chaveDaAmostra(a)] ?? "").trim());
  return (
    <div className="cartao">
      {pode && (
        <div className="lancar-app">
          <span>Lançar</span>
          {ANALISES.map((a) => (
            <button key={a.cod} type="button" className="botao-tipo" aria-pressed={analise.cod === a.cod} onClick={() => (setAnalise(a), setValores({}), g.voltar())}>
              {a.rotulo}
            </button>
          ))}
          {vazias.length > 0 && (
            <button
              type="button"
              className="botao botao-simples"
              onClick={() => (setValores(Object.fromEntries(vazias.map((a) => [chaveDaAmostra(a), valores[chaveDaAmostra(a)]?.trim() || "<10"]))), g.voltar())}
            >
              &lt;10 em todos os vazios ({vazias.length})
            </button>
          )}
        </div>
      )}
      <div className="tabela-rolavel">
        <table className="tabela-dados">
          <thead>
            <tr>
              <th>Embarque</th>
              <th>Amostra</th>
              <th>Load</th>
              <th>Data</th>
              {ANALISES.map((a) => (
                <th key={a.cod}>{a.rotulo}</th>
              ))}
              <th>Composta</th>
              <th>Situação</th>
              {pode && <th>Ações</th>}
            </tr>
          </thead>
          <tbody>
            {amostras.map((am) => (
              <Fragment key={chaveDaAmostra(am)}>
              <tr>
                <td>{am.embarque}</td>
                <td>
                  {am.amostra}
                  {am.repeticao_id ? <span className="texto-secundario"> · Repetição FQ{am.repeticao && am.repeticao > 1 ? ` ${am.repeticao}` : ""}</span> : null}
                </td>
                <td>{am.load ?? "—"}</td>
                <td>{dm(am.data)}</td>
                {ANALISES.map((a) =>
                  pode && a.cod === analise.cod && am[a.chave] === null ? (
                    <td key={a.cod}>
                      <input
                        className="entrada-resultado"
                        data-col={a.cod}
                        onKeyDown={(e) => enterProximaLinha(e)}
                        aria-label={`${a.rotulo} de ${am.embarque} ${am.amostra}${am.repeticao_id ? " (repetição)" : ""}`}
                        maxLength={12}
                        value={valores[chaveDaAmostra(am)] ?? ""}
                        onChange={(e) => (setValores({ ...valores, [chaveDaAmostra(am)]: e.target.value }), g.voltar())}
                        onBlur={(e) => setValores({ ...valores, [chaveDaAmostra(am)]: zeroParaMenorQue(e.target.value) })}
                      />
                    </td>
                  ) : (
                    <td key={a.cod}>{am[a.chave] ?? <span className="texto-secundario">—</span>}</td>
                  ),
                )}
                <td>{am.compostas?.length ? am.compostas.map((c) => `#${c}`).join(", ") : am.composta ? `#${am.composta}` : "—"}</td>
                <td>{am.situacao && <span className={classeDaSituacao(am.situacao === "Para hoje" ? "Vence hoje" : am.situacao)}>{am.situacao}</span>}</td>
                {pode && (
                  <td className="acoes-celula">
                    {!am.repeticao_id && <BotaoDaLinha oQue={`a amostra ${am.embarque} ${am.amostra}`} aoClicar={() => exclusao.abrir(am.id)} />}
                  </td>
                )}
              </tr>
              {!am.repeticao_id && exclusao.aberta(am.id) && (
                <LinhaDeConfirmacao
                  colunas={ANALISES.length + 6}
                  tipo="embarque_amostras"
                  id={am.id}
                  oQue={`a amostra ${am.embarque} ${am.amostra}`}
                  aoExcluir={() => (exclusao.fechar(), aoGravar())}
                  aoCancelar={exclusao.fechar}
                />
              )}
              </Fragment>
            ))}
          </tbody>
        </table>
      </div>
      {pode && !g.previa && preenchidas.length > 0 && (
        <button
          type="button"
          className="botao botao-principal"
          disabled={g.enviando}
          onClick={() =>
            void g.ver({
              analise: analise.cod,
              itens: preenchidas.map((a) => ({ ...(a.repeticao_id ? { repeticao_id: a.repeticao_id } : { embarque_amostra_id: a.id }), resultado: valores[chaveDaAmostra(a)].trim() })),
            })
          }
        >
          Revisar ({preenchidas.length})
        </button>
      )}
      <PreviaDaGravacao g={g} titulo="O que vai ser gravado" />
    </div>
  );
}
