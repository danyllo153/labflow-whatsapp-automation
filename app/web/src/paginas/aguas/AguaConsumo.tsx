import { CampoData, CampoHora } from "../../componentes/CampoData";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { useSearchParams } from "react-router-dom";

import { enviarJson, lerJson } from "../../api";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../../componentes/CabecalhoDaPagina";
import { ConfirmarExclusao } from "../../componentes/BotaoExcluir";
import Dica from "../../componentes/Dica";
import SeletorNavioViagem from "../../componentes/SeletorNavioViagem";
import LaudoEsterilizacao from "../LaudoEsterilizacao";
import ImportarAguaFq from "./ImportarAguaFq";
import "../cadastros.css";
import { enterProximaLinha } from "../../atalhos";
import { agoraSP, classeDaSituacao, dm, hojeSP, mensagem } from "./comum";

/**
 * Água de consumo (pedido de 27/10, migration 079): Santos e TMG (Guarujá), cada um com o mensal e o semanal, e a água
 * dos navios (TEC e COZ). Coleta aqui; o resultado é lançado na aba Leituras (o bag de Coliformes e E.coli em 24 h, o
 * C.T em 48 h, o B.L em 120 h; pH e cloro do semanal na hora). Os pontos e os limites o Admin edita aqui.
 * No mensal, os pontos marcados "semanal" (080) medem também pH e cloro e valem como a coleta semanal daquela semana.
 */

type Unidade = "Santos" | "TMG";
type Escolha = Unidade | "Navio";
type Tipo = "mensal" | "semanal";

interface Ponto {
  id: number;
  nome: string;
  ordem: number;
  ativo: boolean;
  semanal?: boolean; // só no mensal: também é ponto fixo do semanal (pH e cloro)
}

interface Resultado {
  ordem: number;
  ponto: string;
  ct: string | null;
  bl: string | null;
  coliformes: "P" | "A" | null;
  ecoli: "P" | "A" | null;
  ph: number | null;
  cloro: number | null;
  observacao: string | null;
  semanal?: boolean; // linha do mensal que vale também como semanal
  fora: string[];
}

interface Coleta {
  id: number;
  unidade: Escolha;
  tipo: Tipo;
  navio: string | null;
  dia: string;
  hora: string;
  quem: string;
  // a análise de cada laudo semanal (080): "dd/mm/aaaa HH:MM" e quem foi escolhido na leitura
  fq_analisada_em?: string | null;
  fq_analisada_por?: string | null;
  micro_analisada_em?: string | null;
  micro_analisada_por?: string | null;
  resultados: Resultado[];
  faltas: string[];
  situacao: string;
  nao_ok: number;
}

interface Limites {
  ct: number;
  bl: number;
  ph_min: number;
  ph_max: number;
  cloro_min: number;
  cloro_max: number;
}

export interface AguaDeConsumo {
  pode_coletar: boolean;
  pode_lancar: boolean;
  pode_configurar: boolean;
  pontos: Record<Unidade, Record<Tipo, Ponto[]>>;
  pontos_do_navio: Record<string, string>;
  limites: Limites;
  coletas: Coleta[];
  navios: string[];
  pessoas?: string[]; // para escolher quem coletou e quem analisou
}

const NOME: Record<Escolha, string> = { Santos: "Santos", TMG: "TMG (Guarujá)", Navio: "Navios" };

function laudosDe(escolha: Escolha, tipo: Tipo) {
  if (escolha === "Navio")
    return [{ base: "/laudos/agua-consumo-navio", titulo: "Água de consumo dos navios", rotulo: "Laudo da água dos navios", unidade: "linhas",
      explicacao: "Uma folha por navio (cheia, abre outra), no mesmo modelo do mensal: TEC e COZ com o navio e a viagem. Imprima quando quiser." }];
  if (tipo === "mensal")
    return [{ base: `/laudos/agua-consumo-mensal-${escolha}`, titulo: `Água de consumo · ${NOME[escolha]} · mensal`, rotulo: `Laudo mensal ${escolha}`,
      unidade: "linhas", explicacao: "Uma linha por ponto; a data sai só na primeira linha de cada coleta. O mesmo modelo para Santos e TMG." }];
  return [
    { base: `/laudos/agua-consumo-fq-${escolha}`, titulo: `Físico-química · ${NOME[escolha]}`, rotulo: `Laudo físico-químico ${escolha}`, unidade: "coletas",
      explicacao: "Duas coletas por folha: data e hora da coleta e da análise, quem coletou e quem analisou, pH, cloro livre e observação." },
    { base: `/laudos/agua-consumo-micro-${escolha}`, titulo: `Microbiológica · ${NOME[escolha]}`, rotulo: `Laudo microbiológico ${escolha}`, unidade: "coletas",
      explicacao: "Uma coleta por folha: Coliformes totais e E.coli (P = presente, A = ausente)." },
  ];
}

export default function AguaConsumo() {
  const [params, setParams] = useSearchParams();
  const escolha = (["Santos", "TMG", "Navio"].includes(params.get("unidade") ?? "") ? params.get("unidade") : "TMG") as Escolha;
  const tipo: Tipo = escolha === "Navio" ? "mensal" : params.get("tipo") === "semanal" ? "semanal" : "mensal";
  const [dados, setDados] = useState<AguaDeConsumo | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<AguaDeConsumo>("/aguas/consumo"));
      setErro("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar a água de consumo."));
    }
  }, []);
  useEffect(() => {
    void carregar();
  }, [carregar]);
  const mudou = (d: AguaDeConsumo) => (setDados(d), setVersao((v) => v + 1));

  const abas = [
    { aba: "coletar", rotulo: escolha === "Navio" ? "Registrar e histórico" : "Coletar" },
    { aba: "coletas", rotulo: "Coletas" },
    ...(dados?.pode_lancar ? [{ aba: "laudo", rotulo: "Laudo" }] : []),
    ...(dados?.pode_configurar ? [{ aba: "pontos", rotulo: "Pontos e limites" }] : []),
  ];
  const [aba, irPara] = useAba(abas);
  const escolher = (u: Escolha, t: Tipo = "mensal") => setParams({ unidade: u, tipo: t, aba: params.get("aba") ?? "coletar" });
  const daEscolha = (dados?.coletas ?? []).filter((c) => c.unidade === escolha && c.tipo === tipo);
  const pendentes = (u: Escolha, t: Tipo) => (dados?.coletas ?? []).filter((c) => c.unidade === u && c.tipo === t && c.situacao !== "Concluída").length;

  return (
    <section>
      <CabecalhoDaPagina
        icone="agua"
        cor="agua"
        titulo="Água de consumo"
        descricao="Santos e TMG (Guarujá), mensal e semanal, e a água dos navios. O resultado é lançado na aba Leituras."
      />
      <div className="cartoes-agua" role="group" aria-label="Unidade e frequência">
        {(["Santos", "TMG"] as const).map((u) => (
          <div key={u} className={`cartao cartao-agua${escolha === u ? " escolhido" : ""}`}>
            <h2>{NOME[u]}</h2>
            <div className="botoes-lado">
              {(["mensal", "semanal"] as const).map((t) => (
                <button
                  key={t}
                  type="button"
                  className="botao botao-simples"
                  aria-pressed={escolha === u && tipo === t}
                  aria-label={`${NOME[u]} ${t}`}
                  onClick={() => escolher(u, t)}
                >
                  {t === "mensal" ? "Mensal" : "Semanal"}
                  {pendentes(u, t) > 0 && <span className="abas-contador">{pendentes(u, t)}</span>}
                </button>
              ))}
            </div>
          </div>
        ))}
        <div className={`cartao cartao-agua${escolha === "Navio" ? " escolhido" : ""}`}>
          <h2>Água do navio</h2>
          <button type="button" className="botao botao-simples" aria-pressed={escolha === "Navio"} onClick={() => escolher("Navio")}>
            Registrar água do navio
          </button>
        </div>
      </div>
      <h2 className="titulo-da-escolha">
        {NOME[escolha]}
        {escolha !== "Navio" && ` · ${tipo === "mensal" ? "mensal" : "semanal"}`}
      </h2>
      <AbasDaPagina titulo="Água de consumo" abas={abas} aba={aba} irPara={irPara} />
      {erro && (
        <div className="cartao" role="alert">
          <p className="mensagem-erro">{erro}</p>
        </div>
      )}
      {!dados && !erro && <p className="carregando">Carregando...</p>}
      {dados && aba === "coletar" && (
        <>
          {dados.pode_coletar ? (
            <NovaColeta key={`${escolha}-${tipo}`} dados={dados} escolha={escolha} tipo={tipo} aoGravar={mudou} />
          ) : (
            <p className="texto-secundario">Só quem coleta registra aqui.</p>
          )}
          {escolha === "Navio" && <HistoricoDosNavios dados={dados} versao={versao} />}
        </>
      )}
      {dados && aba === "coletas" && (
        <>
          {dados.pode_lancar && escolha !== "Navio" && tipo === "semanal" && <ImportarAguaFq aoMudar={() => void carregar().then(() => setVersao((v) => v + 1))} />}
          <ListaDeColetas
            key={`${escolha}-${tipo}`}
            coletas={daEscolha}
            unidade={escolha}
            tipo={tipo}
            versao={versao}
            pode={dados.pode_lancar}
            aoExcluir={() => void carregar().then(() => setVersao((v) => v + 1))}
          />
        </>
      )}
      {dados?.pode_lancar && aba === "laudo" && laudosDe(escolha, tipo).map((l) => <LaudoEsterilizacao key={l.base} versao={versao} config={l} />)}
      {dados?.pode_configurar && aba === "pontos" && (
        <>
          {escolha !== "Navio" && <Pontos key={`${escolha}-${tipo}`} unidade={escolha} tipo={tipo} pontos={dados.pontos[escolha][tipo]} aoMudar={mudou} />}
          <LimitesDaAgua limites={dados.limites} aoMudar={mudou} />
        </>
      )}
    </section>
  );
}

function NovaColeta({ dados, escolha, tipo, aoGravar }: { dados: AguaDeConsumo; escolha: Escolha; tipo: Tipo; aoGravar: (d: AguaDeConsumo) => void }) {
  const opcoes =
    escolha === "Navio"
      ? Object.entries(dados.pontos_do_navio).map(([cod, nome], i) => ({ id: i + 1, nome: `${cod} · ${nome}`, semanal: false }))
      : dados.pontos[escolha][tipo].filter((p) => p.ativo).map((p) => ({ id: p.id, nome: p.nome, semanal: tipo === "mensal" && !!p.semanal }));
  const [dia, setDia] = useState(hojeSP());
  const [hora, setHora] = useState(agoraSP());
  const [viagemId, setViagemId] = useState<number | null>(null);
  const [coletadoPor, setColetadoPor] = useState("");
  const [fora, setFora] = useState<Set<number>>(new Set());
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState("");
  const [enviando, setEnviando] = useState(false);
  const marcados = opcoes.filter((p) => !fora.has(p.id));

  async function gravar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    setFeito("");
    try {
      aoGravar(
        await enviarJson<AguaDeConsumo>("/aguas/consumo/coletas", {
          unidade: escolha, tipo, navio_viagem_id: escolha === "Navio" ? viagemId : null, dia, hora, coletado_por: coletadoPor, pontos: marcados.map((p) => p.id),
        }),
      );
      setFeito(`Coleta registrada: ${marcados.length} ${marcados.length === 1 ? "ponto" : "pontos"}. O resultado é lançado na aba Leituras.`);
    } catch (e) {
      setErro(mensagem(e, "Não foi possível registrar a coleta."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao coleta-agua-nova" onSubmit={gravar} aria-label="Nova coleta da água de consumo">
      <h2>{escolha === "Navio" ? "Água do navio" : "Nova coleta"}</h2>
      <div className="linha-formulario">
        {escolha === "Navio" && (
          <SeletorNavioViagem valor={viagemId} onChange={(v) => setViagemId(v?.id ?? null)} />
        )}
        <label className="campo campo-hora">
          Data
          <CampoData max={hojeSP()} value={dia} onChange={(e) => setDia(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Hora
          <CampoHora value={hora} onChange={(e) => setHora(e.target.value)} />
        </label>
        <label className="campo">
          Coletado por (se não foi você)
          <input maxLength={60} placeholder="opcional" value={coletadoPor} onChange={(e) => setColetadoPor(e.target.value)} />
        </label>
      </div>
      <p className="texto-secundario">Pontos coletados (desmarque o que não foi coletado):</p>
      <div className="botoes-tipo" role="group" aria-label="Pontos coletados">
        {opcoes.map((p) => (
          <button
            key={p.id}
            type="button"
            className="botao-secundario botao-tipo"
            aria-pressed={!fora.has(p.id)}
            onClick={() =>
              setFora((s) => {
                const novo = new Set(s);
                if (novo.has(p.id)) novo.delete(p.id);
                else novo.add(p.id);
                return novo;
              })
            }
          >
            {p.nome}
            {p.semanal && <span className="marca-semanal">pH e cloro</span>}
          </button>
        ))}
      </div>
      {opcoes.some((p) => p.semanal) && (
        <p className="texto-secundario">"pH e cloro": ponto fixo do semanal. Nele se medem também pH e cloro, e a coleta vale como a semanal.</p>
      )}
      {opcoes.length === 0 && <p className="texto-secundario">Nenhum ponto ativo: o Admin cadastra em "Pontos e limites".</p>}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {feito && (
        <p className="texto-secundario" role="status">
          {feito}
        </p>
      )}
      {/* Separado dos pontos (que são marcar e desmarcar): uma faixa embaixo, com o botão verde à direita. */}
      <div className="rodape-coleta">
        <span className="texto-secundario">
          {marcados.length} de {opcoes.length} {opcoes.length === 1 ? "ponto" : "pontos"}
        </span>
        <button type="submit" className="botao botao-principal" disabled={enviando || marcados.length === 0 || (escolha === "Navio" && viagemId === null)}>
          <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2.5" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
            <path d="M20 6 9 17l-5-5" />
          </svg>
          Salvar ({marcados.length})
        </button>
      </div>
    </form>
  );
}

function resumo(r: Resultado, tipo: Tipo): string {
  const pa = (v: string | null) => v ?? "…";
  if (tipo === "semanal")
    return `pH ${r.ph?.toLocaleString("pt-BR") ?? "…"} · cloro ${r.cloro?.toLocaleString("pt-BR") ?? "…"} · Colif. ${pa(r.coliformes)} · E.coli ${pa(r.ecoli)}`;
  const fq = r.semanal ? ` · pH ${r.ph?.toLocaleString("pt-BR") ?? "…"} · cloro ${r.cloro?.toLocaleString("pt-BR") ?? "…"}` : "";
  return `C.T ${r.ct ?? "…"} · B.L ${r.bl ?? "…"} · Colif. ${pa(r.coliformes)} · E.coli ${pa(r.ecoli)}${fq}`;
}

function ListaDeColetas({
  coletas,
  unidade,
  tipo,
  versao,
  pode,
  aoExcluir,
}: {
  coletas: Coleta[];
  unidade: Escolha;
  tipo: Tipo;
  versao: number;
  pode: boolean;
  aoExcluir: () => void;
}) {
  // filtro por data (P25): com "de" ou "até" preenchido, a lista vem do servidor para o período; vazio, são os últimos 60 dias
  const [de, setDe] = useState("");
  const [ate, setAte] = useState("");
  const [filtradas, setFiltradas] = useState<Coleta[] | null>(null);
  const [erro, setErro] = useState("");
  const filtrando = Boolean(de || ate);
  useEffect(() => {
    if (!filtrando) {
      setFiltradas(null);
      setErro("");
      return;
    }
    let vivo = true;
    const consulta = new URLSearchParams({ unidade, tipo });
    if (de) consulta.set("de", de);
    if (ate) consulta.set("ate", ate);
    lerJson<Coleta[]>(`/aguas/consumo/coletas?${consulta.toString()}`).then(
      (r) => {
        if (!vivo) return;
        setFiltradas(r);
        setErro("");
      },
      (e) => vivo && setErro(mensagem(e, "Não foi possível filtrar as coletas.")),
    );
    return () => {
      vivo = false;
    };
  }, [filtrando, de, ate, unidade, tipo, versao]);
  const mostradas = filtrando ? (filtradas ?? []) : coletas;
  return (
    <div className="cartao" aria-label="Coletas da água de consumo">
      <h2>
        {filtrando ? "Coletas do período" : "Coletas dos últimos 60 dias"} <span className="contador">{mostradas.length}</span>
      </h2>
      <div className="linha-formulario" role="group" aria-label="Filtrar as coletas por data">
        <label className="campo">
          De <CampoData value={de} aria-label="Coletas de" onChange={(e) => setDe(e.target.value)} />
        </label>
        <label className="campo">
          até <CampoData value={ate} aria-label="Coletas até" onChange={(e) => setAte(e.target.value)} />
        </label>
        {filtrando && (
          <button
            type="button"
            className="link-botao"
            onClick={() => {
              setDe("");
              setAte("");
            }}
          >
            Limpar o filtro
          </button>
        )}
      </div>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {mostradas.length === 0 ? (
        <p className="texto-secundario">{filtrando && filtradas === null && !erro ? "Carregando..." : "Nenhuma coleta registrada."}</p>
      ) : (
        mostradas.map((c) => <CartaoDaColeta key={c.id} coleta={c} pode={pode} aoExcluir={aoExcluir} />)
      )}
    </div>
  );
}

function CartaoDaColeta({ coleta, pode, aoExcluir }: { coleta: Coleta; pode: boolean; aoExcluir: () => void }) {
  const [excluindo, setExcluindo] = useState(false);
  const quando = `${dm(coleta.dia)} ${coleta.hora}`;
  return (
    <details className="coleta-agua">
      <summary>
        <strong>{coleta.navio ? `${coleta.navio} · ` : ""}{quando}</strong> · {coleta.resultados.length} pontos · {coleta.quem}{" "}
        <span className={classeDaSituacao(coleta.situacao)}>{coleta.situacao}</span>
        {coleta.nao_ok > 0 && <span className="etiqueta etiqueta-nao-ok"> {coleta.nao_ok} fora do limite</span>}
      </summary>
      <ul className="resultados-agua">
        {coleta.resultados.map((r) => (
          <li key={r.ordem}>
            <strong>{r.ponto}</strong> <span className="texto-secundario">{resumo(r, coleta.tipo)}</span>
            {r.fora.length > 0 && <span className="etiqueta etiqueta-nao-ok"> {r.fora.join(", ")}</span>}
          </li>
        ))}
      </ul>
      {pode &&
        (excluindo ? (
          <ConfirmarExclusao tipo="coletas_agua_consumo" id={coleta.id} oQue={`a coleta de ${quando}`} aoExcluir={aoExcluir} aoCancelar={() => setExcluindo(false)} />
        ) : (
          <button type="button" className="link-botao" aria-label={`Excluir a coleta de ${quando}`} onClick={() => setExcluindo(true)}>
            Excluir
          </button>
        ))}
    </details>
  );
}

/** Histórico da água dos navios (embaixo do registro): as coletas de cada navio e o laudo, uma folha por navio. */
function HistoricoDosNavios({ dados, versao }: { dados: AguaDeConsumo; versao: number }) {
  const doNavio = (n: string) => dados.coletas.filter((c) => c.navio === n);
  return (
    <>
      <div className="cartao" aria-label="Histórico da água dos navios">
        <h2>
          Histórico dos navios <span className="contador">{dados.navios.length}</span>
        </h2>
        {dados.navios.length === 0 ? (
          <p className="texto-secundario">Nenhum navio registrado.</p>
        ) : (
          <ul className="lista-navios">
            {dados.navios.map((n) => {
              const coletas = doNavio(n);
              const pendentes = coletas.filter((c) => c.situacao !== "Concluída").length;
              const fora = coletas.reduce((s, c) => s + c.nao_ok, 0);
              return (
                <li key={n}>
                  <span>
                    <strong>{n}</strong>
                    <span className="texto-secundario">
                      {" "}
                      · {coletas.length} {coletas.length === 1 ? "coleta" : "coletas"}
                      {coletas[0] && ` · última ${dm(coletas[0].dia)}`}
                    </span>
                  </span>
                  <span className={fora ? "etiqueta etiqueta-nao-ok" : pendentes ? "etiqueta etiqueta-pendente" : "etiqueta etiqueta-ok"}>
                    {fora ? `${fora} fora do limite` : pendentes ? "A ler" : "Concluído"}
                  </span>
                </li>
              );
            })}
          </ul>
        )}
      </div>
      {dados.pode_lancar && <LaudoEsterilizacao versao={versao} config={laudosDe("Navio", "mensal")[0]} />}
    </>
  );
}

const limpo = (nome: string) => nome.split(/\s+/).filter(Boolean).join(" ");

/** Um ponto: nome editável e o disquete (Enter também salva). A chave tem o nome, então depois de salvar a linha recomeça
 * com o nome que o banco guardou (ele tira espaços sobrando; antes o botão ficava na tela e parecia que não tinha salvado). */
function LinhaDoPonto({ ponto, tipo, enviar }: { ponto: Ponto; tipo: Tipo; enviar: (fazer: () => Promise<AguaDeConsumo>) => Promise<string> }) {
  const [nome, setNome] = useState(ponto.nome);
  const [erro, setErro] = useState("");
  const mudou = limpo(nome) !== ponto.nome && limpo(nome) !== "";
  const salvar = async () => setErro(await enviar(() => enviarJson(`/aguas/consumo/pontos/${ponto.id}`, { nome: limpo(nome) }, "PUT")));
  return (
    <li>
      <span className="texto-secundario">{ponto.ordem}.</span>
      <input
        aria-label={`Nome do ponto ${ponto.ordem}`}
        maxLength={50}
        value={nome}
        onChange={(e) => setNome(e.target.value)}
        onKeyDown={(e) => {
          if (e.key === "Enter" && mudou) {
            e.preventDefault();
            void salvar();
          }
        }}
      />
      <Dica texto={mudou ? "Salva o novo nome deste ponto" : "Sem mudança para salvar"}>
      <button
        type="button"
        className="botao-icone"
        aria-label={`Salvar o nome do ponto ${ponto.ordem}`}
        disabled={!mudou}
        onClick={() => void salvar()}
      >
        <svg width="18" height="18" viewBox="0 0 24 24" fill="none" stroke="currentColor" strokeWidth="2" strokeLinecap="round" strokeLinejoin="round" aria-hidden="true">
          <path d="M19 21H5a2 2 0 0 1-2-2V5a2 2 0 0 1 2-2h11l5 5v11a2 2 0 0 1-2 2z" />
          <path d="M17 21v-8H7v8M7 3v5h8" />
        </svg>
      </button>
      </Dica>
      {tipo === "mensal" && (
        <label className="marca-ponto" title="Ponto fixo do semanal: mede também pH e cloro e vale como a coleta semanal">
          <input
            type="checkbox"
            checked={!!ponto.semanal}
            onChange={(e) => {
              const semanal = e.target.checked;
              void enviar(() => enviarJson(`/aguas/consumo/pontos/${ponto.id}`, { semanal }, "PUT")).then(setErro);
            }}
          />
          também semanal (pH e cloro)
        </label>
      )}
      <button
        type="button"
        className="link-botao"
        aria-label={`${ponto.ativo ? "Desativar" : "Ativar"} ${ponto.nome}`}
        onClick={() => void enviar(() => enviarJson(`/aguas/consumo/pontos/${ponto.id}`, { ativo: !ponto.ativo }, "PUT")).then(setErro)}
      >
        {ponto.ativo ? "Desativar" : "Ativar"}
      </button>
      {erro && (
        <span className="mensagem-erro" role="alert">
          {erro}
        </span>
      )}
    </li>
  );
}

function Pontos({ unidade, tipo, pontos, aoMudar }: { unidade: Unidade; tipo: Tipo; pontos: Ponto[]; aoMudar: (d: AguaDeConsumo) => void }) {
  const [novo, setNovo] = useState("");
  const [erro, setErro] = useState("");
  /** Devolve o erro ("" se deu certo), para cada linha mostrar o seu ao lado. */
  async function enviarNaLinha(fazer: () => Promise<AguaDeConsumo>): Promise<string> {
    try {
      aoMudar(await fazer());
      return "";
    } catch (e) {
      return mensagem(e, "Não foi possível salvar.");
    }
  }
  async function enviar(fazer: () => Promise<AguaDeConsumo>) {
    setErro("");
    try {
      aoMudar(await fazer());
    } catch (e) {
      setErro(mensagem(e, "Não foi possível salvar."));
    }
  }
  return (
    <div className="cartao" aria-label="Pontos de coleta">
      <h2>
        Pontos · {NOME[unidade]} · {tipo} <span className="contador">{pontos.filter((p) => p.ativo).length}</span>
      </h2>
      <p className="texto-secundario">
        Renomear não muda o que já foi coletado (a coleta guarda o nome do dia).{" "}
        {tipo === "semanal"
          ? "Os mesmos pontos na físico-química e na microbiológica."
          : "Marque \"também semanal\" nos pontos fixos do semanal: neles se medem pH e cloro, e a coleta mensal entra nos laudos semanais."}
      </p>
      <ul className="lista-pontos">
        {pontos.map((p) => (
          <LinhaDoPonto key={`${p.id}-${p.nome}`} ponto={p} tipo={tipo} enviar={enviarNaLinha} />
        ))}
      </ul>
      <form
        className="linha-formulario"
        onSubmit={(e) => {
          e.preventDefault();
          void enviar(() => enviarJson(`/aguas/consumo/pontos`, { unidade, tipo, nome: novo })).then(() => setNovo(""));
        }}
      >
        <label className="campo">
          Novo ponto
          <input maxLength={50} value={novo} onChange={(e) => setNovo(e.target.value)} />
        </label>
        <button type="submit" className="botao botao-principal" disabled={!novo.trim()}>
          Acrescentar
        </button>
      </form>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
    </div>
  );
}

const CAMPOS_DO_LIMITE: [keyof Limites, string][] = [
  ["ct", "C.T máximo (UFC/mL)"],
  ["bl", "B.L máximo (UFC/mL)"],
  ["ph_min", "pH mínimo"],
  ["ph_max", "pH máximo"],
  ["cloro_min", "Cloro livre mínimo"],
  ["cloro_max", "Cloro livre máximo"],
];

function LimitesDaAgua({ limites, aoMudar }: { limites: Limites; aoMudar: (d: AguaDeConsumo) => void }) {
  const [valores, setValores] = useState<Record<string, string>>(Object.fromEntries(CAMPOS_DO_LIMITE.map(([k]) => [k, String(limites[k]).replace(".", ",")])));
  const [erro, setErro] = useState("");
  const [feito, setFeito] = useState(false);
  async function salvar(e: FormEvent) {
    e.preventDefault();
    setErro("");
    setFeito(false);
    try {
      const corpo = Object.fromEntries(CAMPOS_DO_LIMITE.map(([k]) => [k, Number(valores[k].replace(",", "."))]));
      aoMudar(await enviarJson<AguaDeConsumo>("/aguas/consumo/limites", corpo, "PUT"));
      setFeito(true);
    } catch (er) {
      setErro(mensagem(er, "Não foi possível salvar os limites."));
    }
  }
  return (
    <form className="cartao" onSubmit={salvar} aria-label="Limites da água de consumo">
      <h2>Limites</h2>
      <p className="texto-secundario">Valem para Santos, TMG e os navios. Coliformes e E.coli: presente é sempre fora do limite.</p>
      <div className="grade-filtros">
        {CAMPOS_DO_LIMITE.map(([k, rotulo]) => (
          <label key={k} className="campo">
            {rotulo}
            <input inputMode="decimal" value={valores[k]} onChange={(e) => setValores({ ...valores, [k]: e.target.value })} />
          </label>
        ))}
      </div>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      {feito && <p role="status" className="texto-secundario">Limites salvos.</p>}
      <button type="submit" className="botao botao-principal">
        Salvar os limites
      </button>
    </form>
  );
}

// --- a leitura (aba Leituras) -------------------------------------------------------------------------------------------

type Campo = "ct" | "bl" | "coliformes" | "ecoli" | "ph" | "cloro" | "observacao";
const CAMPOS: Record<Tipo, [Campo, string][]> = {
  mensal: [["coliformes", "Coliformes (P/A)"], ["ecoli", "E.coli (P/A)"], ["ct", "C.T 48h"], ["bl", "B.L 120h"]],
  semanal: [["ph", "pH"], ["cloro", "Cloro livre"], ["observacao", "Observação"], ["coliformes", "Coliformes (P/A)"], ["ecoli", "E.coli (P/A)"]],
};

function valorInicial(r: Resultado, c: Campo): string {
  const v = r[c];
  if (v === null || v === undefined) return "";
  return typeof v === "number" ? v.toLocaleString("pt-BR") : String(v);
}

/** As coletas com resultado por lançar, uma por cartão; aqui e na página da água de consumo. */
export function LeituraDaAguaDeConsumo() {
  const [dados, setDados] = useState<AguaDeConsumo | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  useEffect(() => {
    lerJson<AguaDeConsumo>("/aguas/consumo").then(setDados, (e) => setErro(mensagem(e, "Não foi possível carregar a água de consumo.")));
  }, []);
  if (erro) return <p className="mensagem-erro">{erro}</p>;
  if (!dados) return <p className="carregando">Carregando...</p>;
  const abertas = dados.coletas.filter((c) => c.situacao !== "Concluída").sort((a, b) => (a.dia + a.hora).localeCompare(b.dia + b.hora));
  return (
    <div aria-label="Leituras da água de consumo">
      <h2>
        Água de consumo: resultados por lançar <span className="contador">{abertas.length}</span>
      </h2>
      {abertas.length === 0 && <p className="texto-secundario">Nenhuma leitura pendente.</p>}
      {abertas.map((c) => (
        <LeituraDaColeta
          key={`${c.id}-${versao}`}
          coleta={c}
          pode={dados.pode_lancar}
          pessoas={dados.pessoas ?? []}
          aoGravar={(d) => (setDados(d), setVersao((v) => v + 1))}
        />
      ))}
    </div>
  );
}

const FQ: [Campo, string][] = [["ph", "pH"], ["cloro", "Cloro livre"], ["observacao", "Observação"]];

/** No mensal, pH, cloro e observação só nos pontos que valem também como semanal (080). */
const doPonto = (r: Resultado, tipo: Tipo, c: Campo) => tipo === "semanal" || !!r.semanal || !FQ.some(([f]) => f === c);

function LeituraDaColeta({
  coleta,
  pode,
  pessoas,
  aoGravar,
}: {
  coleta: Coleta;
  pode: boolean;
  pessoas: string[];
  aoGravar: (d: AguaDeConsumo) => void;
}) {
  const campos = coleta.tipo === "mensal" && coleta.resultados.some((r) => r.semanal) ? [...FQ, ...CAMPOS.mensal] : CAMPOS[coleta.tipo];
  const inicial = () => Object.fromEntries(coleta.resultados.map((r) => [r.ordem, Object.fromEntries(campos.map(([c]) => [c, valorInicial(r, c)]))]));
  const [valores, setValores] = useState<Record<number, Record<string, string>>>(inicial);
  const [previa, setPrevia] = useState<{ texto: string; fora: string[] } | null>(null);
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);
  // quem coletou, quem analisou e quando (vão para o cabeçalho do laudo semanal); vazio = quem está lançando
  const [coletadoPor, setColetadoPor] = useState(coleta.quem);
  const [analisadoPor, setAnalisadoPor] = useState("");
  const [analiseDia, setAnaliseDia] = useState(hojeSP());
  const [analiseHora, setAnaliseHora] = useState(agoraSP());
  const titulo = `${coleta.navio ?? NOME[coleta.unidade]}${coleta.navio ? "" : ` ${coleta.tipo}`} · coleta ${dm(coleta.dia)} ${coleta.hora}`;

  const itens = () =>
    coleta.resultados
      .map((r) => {
        const mudou = Object.fromEntries(campos.filter(([c]) => (valores[r.ordem]?.[c] ?? "") !== valorInicial(r, c)).map(([c]) => [c, valores[r.ordem][c]]));
        return Object.keys(mudou).length ? { ordem: r.ordem, ...mudou } : null;
      })
      .filter(Boolean);

  function emTodos(c: Campo, valor: string) {
    setPrevia(null);
    setValores((v) => Object.fromEntries(Object.entries(v).map(([o, linha]) => [o, linha[c] ? linha : { ...linha, [c]: valor }])));
  }

  async function enviar(confirmar: boolean) {
    setEnviando(true);
    setErro("");
    try {
      const r = await enviarJson<{ previa: boolean; texto: string; fora: string[]; agua: AguaDeConsumo | null }>(
        `/aguas/consumo/coletas/${coleta.id}/resultados`,
        {
          itens: itens(),
          previa: !confirmar,
          coletado_por: coletadoPor.trim() === coleta.quem ? "" : coletadoPor,
          analisado_por: analisadoPor,
          analise_dia: analiseDia,
          analise_hora: analiseHora,
        },
        "PUT",
      );
      if (confirmar && r.agua) aoGravar(r.agua);
      else setPrevia({ texto: r.texto, fora: r.fora });
    } catch (e) {
      setErro(mensagem(e, "Não foi possível gravar."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <section className="cartao" aria-label={titulo}>
      <h3>
        {titulo} <span className={classeDaSituacao(coleta.situacao)}>{coleta.situacao}</span>
      </h3>
      {(coleta.fq_analisada_em || coleta.micro_analisada_em) && (
        <p className="texto-secundario">
          {coleta.fq_analisada_em && `Físico-química: ${coleta.fq_analisada_em}, ${coleta.fq_analisada_por ?? ""}. `}
          {coleta.micro_analisada_em && `Microbiológica: ${coleta.micro_analisada_em}, ${coleta.micro_analisada_por ?? ""}.`}
        </p>
      )}
      {pode && (
        <div className="linha-formulario" role="group" aria-label="Quem coletou e quem analisou">
          <label className="campo">
            Coletado por
            <input list={`pessoas-${coleta.id}`} maxLength={60} value={coletadoPor} onChange={(e) => (setPrevia(null), setColetadoPor(e.target.value))} />
          </label>
          <label className="campo">
            Analisado por
            <input
              list={`pessoas-${coleta.id}`}
              maxLength={60}
              placeholder="você"
              value={analisadoPor}
              onChange={(e) => (setPrevia(null), setAnalisadoPor(e.target.value))}
            />
          </label>
          <label className="campo campo-hora">
            Data da análise
            <CampoData max={hojeSP()} value={analiseDia} onChange={(e) => (setPrevia(null), setAnaliseDia(e.target.value))} />
          </label>
          <label className="campo campo-hora">
            Hora
            <CampoHora value={analiseHora} onChange={(e) => (setPrevia(null), setAnaliseHora(e.target.value))} />
          </label>
          <datalist id={`pessoas-${coleta.id}`}>
            {pessoas.map((p) => (
              <option key={p} value={p} />
            ))}
          </datalist>
        </div>
      )}
      <div className="tabela-rolagem">
        <table className="tabela">
          <thead>
            <tr>
              <th scope="col">Ponto</th>
              {campos.map(([c, rotulo]) => (
                <th key={c} scope="col">
                  {rotulo}
                </th>
              ))}
            </tr>
          </thead>
          <tbody>
            {coleta.resultados.map((r) => (
              <tr key={r.ordem}>
                <th scope="row">{r.ponto}</th>
                {campos.map(([c, rotulo]) => (
                  <td key={c}>
                    {doPonto(r, coleta.tipo, c) ? (
                      <input
                        className="campo-curto"
                        data-col={c}
                        onKeyDown={(e) => enterProximaLinha(e)}
                        aria-label={`${rotulo} de ${r.ponto}`}
                        disabled={!pode}
                        maxLength={c === "observacao" ? 40 : 10}
                        value={valores[r.ordem]?.[c] ?? ""}
                        onChange={(e) => {
                          setPrevia(null);
                          setValores({ ...valores, [r.ordem]: { ...valores[r.ordem], [c]: e.target.value } });
                        }}
                      />
                    ) : (
                      <span className="texto-secundario" title="Só nos pontos do semanal">
                        —
                      </span>
                    )}
                  </td>
                ))}
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      {pode && (
        <>
          <div className="botoes-lado">
            <button type="button" className="botao botao-simples" onClick={() => (emTodos("coliformes", "A"), emTodos("ecoli", "A"))}>
              Ausente em todos (Coliformes e E.coli)
            </button>
            {coleta.tipo === "mensal" && (
              <button type="button" className="botao botao-simples" onClick={() => (emTodos("ct", "<1"), emTodos("bl", "<1"))}>
                &lt;1 nos vazios (C.T e B.L)
              </button>
            )}
          </div>
          {!previa && (
            <button type="button" className="botao botao-principal" disabled={enviando || itens().length === 0} onClick={() => void enviar(false)}>
              Revisar ({itens().length})
            </button>
          )}
          {previa && (
            <div className="previa-app" role="status" aria-label="O que vai ser gravado">
              <pre className="texto-previa">{previa.texto}</pre>
              {previa.fora.length > 0 && (
                <ul className="mensagem-erro">
                  {previa.fora.map((f) => (
                    <li key={f}>{f}</li>
                  ))}
                </ul>
              )}
              <div className="botoes-lado">
                <button type="button" className="botao botao-principal" disabled={enviando} onClick={() => void enviar(true)}>
                  Salvar
                </button>
                <button type="button" className="botao botao-simples" onClick={() => setPrevia(null)}>
                  Cancelar
                </button>
              </div>
            </div>
          )}
        </>
      )}
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
    </section>
  );
}
