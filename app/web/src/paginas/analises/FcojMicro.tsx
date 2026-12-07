import { useCallback, useEffect, useState, type FormEvent } from "react";
import { createPortal } from "react-dom";

import { enterProximaLinha, naoApagarComEsc } from "../../atalhos";
import { zeroParaMenorQue } from "./zeroUfc";
import { enviarJson, lerJson } from "../../api";
import Dica from "../../componentes/Dica";
import { CampoData } from "../../componentes/CampoData";
import { AvisoDeLimite, useAvisoDeLimite } from "../../componentes/AvisoDeLimite";
import { perguntaDeLimite } from "../../limites-aviso";
import { useBuscarLimite, type BuscarLimite } from "./limitesVigentes";
import { formatar } from "../dados/formatos";
import { AppDeAnalise, hojeEmSaoPaulo, SoQuemGrava } from "./comum";
import ImportarBombas from "./ImportarBombas";
import { ABA_LAUDO, AbaLaudo } from "./LaudoDoApp";

/**
 * Tanquinhos de FCOJ (pedidos P18 e P19, correções de 02/12): no menu Análises FCOJ, com Recebimento e Embarque FCOJ.
 * Botões Bomba 0 a 5 (como os pontos da Água do processo) e, embaixo de cada um, a opção "Swab" (o Swab SRK não é tela à
 * parte). Resultados por bomba: C.T 48h, B.L 72h e B.L 120h, lidos em dias diferentes. A cor vem da situação que a API
 * calcula pelos limites cadastrados (Admin › Limites, com vigência); sem limite cadastrado a linha fica sem cor e diz
 * "Sem limite cadastrado". Todo texto vai para a tela pelo React (textContent), nunca como HTML.
 */

type Situacao = "sem_limite" | "ok" | "alerta" | "acao" | "pendente";
type Campo = "ct48" | "bl72" | "bl120";

interface Bomba {
  id: number | null;
  bomba: number;
  nome: string;
  lote: string;
  swab: boolean;
  ct48: number | null;
  bl72: number | null;
  bl120: number | null;
  ct48_sinal?: string | null; // "<" ou ">": só nas importadas da planilha
  bl72_sinal?: string | null;
  bl120_sinal?: string | null;
  importada?: boolean;
  ct_situacao: Situacao;
  bl72_situacao: Situacao;
  bl120_situacao: Situacao;
  situacao: Situacao;
  texto: string;
}

interface Coleta {
  id: number | null;
  coletado_em: string;
  registrado_por: string | null;
  bombas: Bomba[];
}

interface Lista {
  pode_lancar: boolean;
  pode_exportar?: boolean;
  tem_limites: boolean;
  coletas: Coleta[];
}

export const ABAS_TANQUINHOS = [
  { aba: "registrar", rotulo: "Lançar resultado" },
  { aba: "resultados", rotulo: "Resultados" },
  ABA_LAUDO,
];

const BOMBAS = [0, 1, 2, 3, 4, 5];
const CAMPOS: { campo: Campo; rotulo: string; situacao: keyof Bomba }[] = [
  { campo: "ct48", rotulo: "C.T 48h", situacao: "ct_situacao" },
  { campo: "bl72", rotulo: "B.L 72h", situacao: "bl72_situacao" },
  { campo: "bl120", rotulo: "B.L 120h", situacao: "bl120_situacao" },
];

export function classeDaSituacaoMicro(s: Situacao): string {
  if (s === "ok") return "etiqueta etiqueta-ok";
  if (s === "acao") return "etiqueta etiqueta-nao-ok";
  if (s === "alerta") return "etiqueta etiqueta-pendente";
  return "etiqueta etiqueta-neutra"; // sem limite ou sem resultado: nada de verde nem de vermelho
}

/** D21: a pílula da Situação sempre traz a palavra, a mesma da legenda (Ok, Atenção, Acima do limite). Sem limite ou sem resultado, vale o texto da API. */
export function textoDaSituacaoMicro(s: Situacao, texto: string): string {
  if (s === "ok") return "Ok";
  if (s === "alerta") return "Atenção";
  if (s === "acao") return "Acima do limite";
  return texto;
}

/** Cor só do valor (C.T e B.L): amarelo na atenção, vermelho acima do limite; dentro do normal, sem limite ou sem leitura, sem cor. */
export function classeDoValorMicro(s: Situacao): string | undefined {
  if (s === "acao") return "etiqueta etiqueta-nao-ok";
  if (s === "alerta") return "etiqueta etiqueta-pendente";
  return undefined;
}

/** "12,5" -> "12.5"; "<10" ou "< 10" -> "<10"; ">300" -> ">300". Texto, "=" solto ou negativo -> undefined (inválido). Mesma regra do servidor. */
export function resultadoMicro(texto: string): string | undefined {
  const m = /^([<>]?)\s*(\d+(?:[.,]\d+)?)$/.exec(texto.trim());
  return m ? m[1] + m[2].replace(",", ".") : undefined;
}

const mostrar = (n: number | null, sinal?: string | null) => (n === null ? "—" : `${sinal ?? ""}${String(n).replace(".", ",")}`);

function useTanquinhos() {
  const [lista, setLista] = useState<Lista | null>(null);
  const [erro, setErro] = useState("");
  const carregar = useCallback(async () => {
    try {
      setLista(await lerJson<Lista>("/fcoj-micro/tanquinhos"));
      setErro("");
    } catch (e) {
      setErro(e instanceof Error ? e.message : "Não foi possível carregar.");
    }
  }, []);
  useEffect(() => {
    void carregar();
  }, [carregar]);
  return { lista, setLista, erro, setErro, carregar };
}

export default function Tanquinhos() {
  const t = useTanquinhos();
  const buscarLimite = useBuscarLimite();
  const [gravadas, setGravadas] = useState<number[]>([]); // coletas registradas nesta tela (ficam na lista "Lançado hoje" mesmo com outra data)
  return (
    <AppDeAnalise
      app="recebimento-fcoj"
      sigla="TQ"
      cor="fcoj"
      titulo="Tanquinhos de FCOJ"
      descricao="Bomba 0 a 5, com Swab opcional, C.T 48h, B.L 72h e B.L 120h, a situação pelo alerta e pela ação, e o laudo."
      abas={ABAS_TANQUINHOS}
    >
      {(aba) => (
        <>
          {t.erro && (
            <p className="mensagem-erro" role="alert">
              {t.erro}
            </p>
          )}
          {t.lista && !t.lista.tem_limites && aba !== "laudo" && (
            <p className="texto-secundario">
              Ainda não há limite cadastrado: os resultados aparecem sem cor. O Admin cadastra em Administração › Limites.
            </p>
          )}
          {aba === "registrar" && (
            <SoQuemGrava pode={!!t.lista?.pode_lancar}>
              <Registrar aoGravar={async (c) => { if (c.id !== null) setGravadas((g) => [...g, c.id as number]); await t.carregar(); }} />
            </SoQuemGrava>
          )}
          {aba === "registrar" && t.lista?.pode_lancar && (
            <LancadoHoje lista={t.lista} gravadas={gravadas} aoMudar={t.carregar} aoErro={t.setErro} buscarLimite={buscarLimite} />
          )}
          {aba === "resultados" && t.lista?.pode_lancar && <ImportarBombas aoMudar={t.carregar} />}
          {aba === "resultados" && t.lista?.pode_exportar && <Exportar />}
          {aba === "resultados" && t.lista && <Resultados lista={t.lista} aoMudar={t.carregar} aoErro={t.setErro} buscarLimite={buscarLimite} />}
          {aba === "laudo" && <AbaLaudo laudo="tanquinhos-fcoj" />}
        </>
      )}
    </AppDeAnalise>
  );
}

function Registrar({ aoGravar }: { aoGravar: (c: Coleta) => Promise<void> }) {
  const [dia, setDia] = useState(hojeEmSaoPaulo);
  const [marcadas, setMarcadas] = useState<number[]>([]);
  const [swab, setSwab] = useState<number[]>([]);
  const [previa, setPrevia] = useState<Coleta | null>(null);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  const corpo = (p: boolean) => ({ coletado_em: dia, bombas: marcadas.map((b) => ({ bomba: b, swab: swab.includes(b) })), previa: p });

  function alternar(b: number) {
    setPrevia(null);
    if (marcadas.includes(b)) {
      setMarcadas(marcadas.filter((x) => x !== b));
      setSwab(swab.filter((x) => x !== b)); // sem a bomba, sem Swab
    } else {
      setMarcadas([...marcadas, b]);
    }
  }

  async function conferir(e: FormEvent) {
    e.preventDefault();
    setErro("");
    try {
      setPrevia(await enviarJson<Coleta>("/fcoj-micro/tanquinhos", corpo(true)));
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível conferir.");
    }
  }

  async function confirmar() {
    setEnviando(true);
    setErro("");
    try {
      const gravada = await enviarJson<Coleta>("/fcoj-micro/tanquinhos", corpo(false));
      setMarcadas([]);
      setSwab([]);
      setPrevia(null);
      await aoGravar(gravada);
    } catch (x) {
      setErro(x instanceof Error ? x.message : "Não foi possível registrar.");
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao" onSubmit={conferir} aria-label="Registrar Tanquinhos de FCOJ" onKeyDown={naoApagarComEsc}>
      <h2>Registrar coleta</h2>
      <div className="campo">
        <label htmlFor="tanquinho-data">Data da coleta</label>
        <CampoData id="tanquinho-data" value={dia} max={hojeEmSaoPaulo()} required onChange={(e) => { setDia(e.target.value); setPrevia(null); }} />
      </div>
      <p className="texto-secundario">Bombas coletadas (desmarque o que não foi coletado):</p>
      <div className="botoes-tipo" role="group" aria-label="Bombas coletadas">
        {BOMBAS.map((b) => (
          <div key={b}>
            <button type="button" className="botao botao-simples botao-tipo" aria-pressed={marcadas.includes(b)} onClick={() => alternar(b)}>
              Bomba {b}
            </button>
            <label className="campo-marcar">
              <input
                type="checkbox"
                checked={swab.includes(b)}
                disabled={!marcadas.includes(b)}
                onChange={(e) => { setPrevia(null); setSwab(e.target.checked ? [...swab, b] : swab.filter((x) => x !== b)); }}
              />
              Swab<span className="so-leitor"> da bomba {b}</span>
            </label>
          </div>
        ))}
      </div>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {previa ? (
        <div role="group" aria-label="Prévia do que vai para o banco">
          <p>
            Coleta de {formatar(previa.coletado_em, "data")}:{" "}
            {previa.bombas.map((b) => `${b.nome}${b.swab ? " (Swab)" : ""}`).join(", ")}
          </p>
          <div className="botoes-lado">
            <button type="button" className="botao botao-principal" disabled={enviando} onClick={() => void confirmar()}>
              Confirmar
            </button>
            <button type="button" className="botao-secundario" onClick={() => setPrevia(null)}>
              Corrigir
            </button>
          </div>
        </div>
      ) : (
        <button type="submit" className="botao botao-principal" disabled={marcadas.length === 0}>
          Conferir
        </button>
      )}
    </form>
  );
}

/** Exportar Excel no padrão da planilha das bombas do laboratório (uma aba por mês), no período escolhido. */
function Exportar() {
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const consulta = new URLSearchParams({ ...(de ? { de } : {}), ...(ate ? { ate } : {}) }).toString();
  return (
    <div className="cartao botoes-lado" role="group" aria-label="Exportar bombas">
      <div className="campo">
        <label htmlFor="bombas-de">De</label>
        <CampoData id="bombas-de" value={de} max={ate || hojeEmSaoPaulo()} onChange={(e) => setDe(e.target.value)} />
      </div>
      <div className="campo">
        <label htmlFor="bombas-ate">Até</label>
        <CampoData id="bombas-ate" value={ate} min={de || undefined} max={hojeEmSaoPaulo()} onChange={(e) => setAte(e.target.value)} />
      </div>
      <Dica texto="Baixa o Excel no padrão da planilha das bombas, no período escolhido">
        <a className="botao botao-simples" aria-label="Exportar Excel" href={`/fcoj-micro/importar-bombas/exportar${consulta ? `?${consulta}` : ""}`} download>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" aria-hidden="true">
            <path d="M14 3H6a2 2 0 0 0-2 2v14a2 2 0 0 0 2 2h12a2 2 0 0 0 2-2V9z" />
            <path d="M14 3v6h6M9 13l6 6M15 13l-6 6" />
          </svg>
          Exportar Excel
        </a>
      </Dica>
    </div>
  );
}

/** S3 (piloto): o que foi lançado hoje (e o que se acabou de registrar) aparece embaixo do formulário, sem trocar de aba. */
function LancadoHoje({ lista, gravadas, ...resto }: { lista: Lista; gravadas: number[]; aoMudar: () => Promise<void>; aoErro: (m: string) => void; buscarLimite: BuscarLimite }) {
  const hoje = hojeEmSaoPaulo();
  const coletas = lista.coletas.filter((c) => c.coletado_em === hoje || (c.id !== null && gravadas.includes(c.id)));
  return (
    <section aria-label="Lançado hoje">
      <h2>Lançado hoje</h2>
      {coletas.length === 0 ? (
        <div className="cartao">
          <p className="texto-secundario">Nada lançado hoje ainda.</p>
        </div>
      ) : (
        <Resultados lista={{ ...lista, coletas }} {...resto} />
      )}
    </section>
  );
}

function Resultados({ lista, aoMudar, aoErro, buscarLimite }: { lista: Lista; aoMudar: () => Promise<void>; aoErro: (m: string) => void; buscarLimite: BuscarLimite }) {
  if (lista.coletas.length === 0) {
    return (
      <div className="cartao">
        <p>Nenhuma coleta registrada ainda.</p>
      </div>
    );
  }
  return (
    <>
      <p className="texto-secundario legenda-limites" aria-label="Legenda das cores">
        <span className="etiqueta etiqueta-ok">Ok</span> <span className="etiqueta etiqueta-pendente">Atenção</span> <span className="etiqueta etiqueta-nao-ok">Acima do limite</span>
      </p>
      {lista.coletas.map((c) => (
        <section key={c.id ?? c.coletado_em} className="cartao" aria-label={`Coleta de ${formatar(c.coletado_em, "data")}`}>
          <h2>Coleta de {formatar(c.coletado_em, "data")}</h2>
          <div className="tabela-rolavel">
            <table className="tabela-dados tabela-tanquinhos">
              <thead>
                <tr>
                  <th>Bomba</th>
                  {CAMPOS.map((x) => (
                    <th key={x.campo}>{x.rotulo}</th>
                  ))}
                  <th>Situação</th>
                </tr>
              </thead>
              <tbody>
                {c.bombas.map((b) => (
                  <LinhaBomba key={b.id ?? b.bomba} b={b} c={c} lista={lista} buscarLimite={buscarLimite} aoMudar={aoMudar} aoErro={aoErro} />
                ))}
              </tbody>
            </table>
          </div>
        </section>
      ))}
    </>
  );
}

/** Uma bomba da tabela. O aviso de limite do "Completar" abre numa linha extra logo abaixo, ocupando a linha inteira (D22). */
function LinhaBomba({ b, c, lista, buscarLimite, aoMudar, aoErro }: { b: Bomba; c: Coleta; lista: Lista; buscarLimite: BuscarLimite; aoMudar: () => Promise<void>; aoErro: (m: string) => void }) {
  const [abertos, setAbertos] = useState<string[]>([]);
  const [vaga, setVaga] = useState<HTMLElement | null>(null);
  const mudarAviso = useCallback((campo: string, aberto: boolean) => {
    setAbertos((a) => (aberto ? (a.includes(campo) ? a : [...a, campo]) : a.filter((x) => x !== campo)));
  }, []);
  return (
    <>
      <tr>
        <td>
          {b.nome}
          {b.swab && <span className="etiqueta etiqueta-neutra"> Swab</span>}
          {b.importada && <span className="etiqueta etiqueta-neutra"> Importada</span>}
        </td>
        {CAMPOS.map((x) => (
          <td key={x.campo}>
            {b[x.campo] !== null ? (
              <span className={classeDoValorMicro(b[x.situacao] as Situacao)}>{mostrar(b[x.campo], b[`${x.campo}_sinal` as "ct48_sinal" | "bl72_sinal" | "bl120_sinal"])}</span>
            ) : lista.pode_lancar && b.id !== null ? (
              <Completar id={b.id} campo={x.campo} rotulo={x.rotulo} nome={b.nome} swab={b.swab} dia={c.coletado_em} buscarLimite={buscarLimite} aoSalvar={aoMudar} aoErro={aoErro} vagaAviso={vaga} aoAvisoMudar={mudarAviso} />
            ) : (
              "—"
            )}
          </td>
        ))}
        <td>
          <span className={classeDaSituacaoMicro(b.situacao)}>{textoDaSituacaoMicro(b.situacao, b.texto)}</span>
        </td>
      </tr>
      {abertos.length > 0 && (
        <tr className="linha-aviso-limite">
          <td colSpan={CAMPOS.length + 2}>
            <div ref={setVaga} />
          </td>
        </tr>
      )}
    </>
  );
}

/** O resultado que ainda não foi lido: digita e salva só o que estava vazio. */
function Completar({
  id, campo, rotulo, nome, swab, dia, buscarLimite, aoSalvar, aoErro, vagaAviso, aoAvisoMudar,
}: {
  vagaAviso?: HTMLElement | null; aoAvisoMudar?: (campo: string, aberto: boolean) => void;
  id: number; swab: boolean; campo: Campo; rotulo: string; nome: string; dia: string; buscarLimite: BuscarLimite;
  aoSalvar: () => Promise<void>; aoErro: (m: string) => void;
}) {
  const [valor, setValor] = useState("");
  const aviso = useAvisoDeLimite();
  const temAviso = aviso.pendente !== null;
  useEffect(() => {
    aoAvisoMudar?.(campo, temAviso);
    return () => aoAvisoMudar?.(campo, false);
  }, [temAviso, campo, aoAvisoMudar]);
  async function salvar(evento: FormEvent) {
    evento.preventDefault();
    const n = resultadoMicro(valor);
    if (n === undefined) {
      aoErro("Use só números (ex.: 12, 12,5, <10 ou >300), sem sinal de menos.");
      return;
    }
    // S5: acima do alerta ou da ação do limite vigente, só pergunta (não bloqueia); sem limite cadastrado, grava direto
    const limite = await buscarLimite(dia, swab, campo === "ct48" ? "ct" : "bl");
    aviso.pedir(perguntaDeLimite(rotulo, n, limite, swab ? "limite" : "ação"), () => gravar(n));
  }
  async function gravar(n: string) {
    try {
      await enviarJson(`/fcoj-micro/tanquinhos/bombas/${id}`, { [campo]: n }, "PUT");
      aoErro("");
      await aoSalvar();
    } catch (e) {
      aoErro(e instanceof Error ? e.message : "Não foi possível salvar.");
    }
  }
  return (
    <form onSubmit={salvar} onKeyDown={naoApagarComEsc} aria-label={`Completar ${rotulo} da ${nome}`} className="botoes-lado">
      <input aria-label={`${rotulo} da ${nome}`} data-col={campo} onKeyDown={(e) => { if (enterProximaLinha(e)) e.stopPropagation(); }} className="campo-completar" inputMode="decimal" size={8} value={valor} onChange={(e) => setValor(e.target.value)} onBlur={(e) => setValor(zeroParaMenorQue(e.target.value, swab ? "<1" : "<10"))} />
      <button type="submit" className="botao-secundario">
        Salvar
      </button>
      {aoAvisoMudar ? (vagaAviso ? createPortal(<AvisoDeLimite aviso={aviso} />, vagaAviso) : null) : <AvisoDeLimite aviso={aviso} />}
    </form>
  );
}
