import { CampoData, CampoHora } from "../../componentes/CampoData";
import { useCallback, useEffect, useState, type FormEvent } from "react";
import { AbasDaPagina, CabecalhoDaPagina, useAba } from "../../componentes/CabecalhoDaPagina";

import { enviarJson, lerJson } from "../../api";
import { ConfirmarExclusao } from "../../componentes/BotaoExcluir";
import LaudoEsterilizacao from "../LaudoEsterilizacao";
import "../listas.css";
import { enterProximaLinha } from "../../atalhos";
import { CartaoDeHoje } from "../analises/ListaDeHoje";
import { agoraSP, classeDaSituacao, dm, hojeSP, mensagem } from "./comum";

/**
 * Água do processo (07 §5.1; APP-037): coleta nos anéis de água estéril (Manifold e Câmaras 4, 5 e 6), C.T. (48 h) e
 * B.L. (120 h) de cada ponto. Ponto não coletado sai "-" no laudo. As leituras que faltam viram pendência no Início.
 * Desde 27/10: o resultado se lança só na página Leituras; aqui ficam as coletas dos últimos 30 dias, os desvios (a coleta
 * com crescimento, aberta até alguém encerrar com a ação feita, 081) e o laudo.
 */

const PONTOS = [
  { chave: "manifold", nome: "Manifold" },
  { chave: "camara4", nome: "Câmara 4" },
  { chave: "camara5", nome: "Câmara 5" },
  { chave: "camara6", nome: "Câmara 6" },
] as const;
type Ponto = (typeof PONTOS)[number]["chave"];

interface Leitura {
  coletado: boolean;
  ct: string | null;
  bl: string | null;
}

interface Coleta {
  id: number;
  dia: string;
  hora: string;
  pontos: Record<Ponto, Leitura>;
  observacao: string | null;
  quem: string;
  resultado_por: string | null;
  situacao: string;
}

interface DesvioDaAgua {
  coleta_id: number;
  dia: string;
  hora: string;
  quem: string;
  pontos: { ponto: string; ct: string | null; bl: string | null }[];
  aberto: boolean;
  encerrado_em: string | null;
  encerrado_por: string | null;
  nota: string | null;
}

interface DesviosDaAgua {
  pode_encerrar: boolean;
  desvios: DesvioDaAgua[];
}

export interface AguaDoProcesso {
  pode_coletar: boolean;
  pode_lancar: boolean;
  coletas: Coleta[];
}

const LAUDO = {
  base: "/laudos/agua-processo",
  titulo: "Laudo da água do processo",
  rotulo: "Laudo da água do processo",
  explicacao: "Uma coleta por linha, com o nome de quem coletou. RCA (visto e data) é à mão, na folha impressa.",
  unidade: "coletas",
};

// para ler hoje: a situação da coleta diz "Atrasado: ..." ou "Vence hoje: ..." (rotas_aguas._situacao)
const PARA_LER = (situacao: string) => situacao.startsWith("Atrasado") || situacao.startsWith("Vence hoje");

/** A leitura da água do processo: só as coletas com resultado por lançar; aqui e na aba Leituras (27/10). */
export function LeituraDaAguaDoProcesso() {
  const [dados, setDados] = useState<AguaDoProcesso | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);
  const recarregar = useCallback(() => {
    lerJson<AguaDoProcesso>("/aguas/processo").then(setDados, (e) => setErro(mensagem(e, "Não foi possível carregar a água do processo.")));
  }, []);
  useEffect(recarregar, [recarregar]);
  const pendentes = (dados?.coletas ?? []).filter((c) => PARA_LER(c.situacao));
  if (erro) return <p className="mensagem-erro">{erro}</p>;
  if (!dados) return <p className="carregando">Carregando...</p>;
  return (
    <div className="cartao" aria-label="Leituras da água do processo">
      <h2>
        Água do processo: resultados por lançar <span className="contador">{pendentes.length}</span>
      </h2>
      {pendentes.length === 0 ? (
        <p className="texto-secundario">Nenhuma leitura pendente.</p>
      ) : (
        <div className="tabela-rolagem">
          <table className="tabela">
            <thead>
              <tr>
                <th scope="col">Coleta</th>
                {PONTOS.map((p) => (
                  <th key={p.chave} scope="col">
                    {p.nome}
                    <br />
                    <span className="texto-secundario">C.T. / B.L.</span>
                  </th>
                ))}
                <th scope="col">Observação</th>
                <th scope="col">Quem</th>
                <th scope="col">Situação</th>
                {dados.pode_lancar && <th scope="col">Ações</th>}
              </tr>
            </thead>
            <tbody>
              {pendentes.map((c) => (
                <LinhaDaColeta key={`${c.id}-${versao}`} coleta={c} pode={dados.pode_lancar} lancar aoMudar={(d) => (setDados(d), setVersao((v) => v + 1))} aoExcluir={recarregar} />
              ))}
            </tbody>
          </table>
        </div>
      )}
    </div>
  );
}

export default function AguaProcesso() {
  const [dados, setDados] = useState<AguaDoProcesso | null>(null);
  const [erro, setErro] = useState("");
  const [versao, setVersao] = useState(0);

  const carregar = useCallback(async () => {
    try {
      setDados(await lerJson<AguaDoProcesso>("/aguas/processo"));
      setErro("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível carregar a água do processo."));
    }
  }, []);

  useEffect(() => {
    void carregar();
  }, [carregar]);

  function mudou(novo: AguaDoProcesso) {
    setDados(novo);
    setVersao((v) => v + 1);
  }

  const [desvios, setDesvios] = useState<DesviosDaAgua | null>(null);
  useEffect(() => {
    lerJson<DesviosDaAgua>("/aguas/processo/desvios").then(setDesvios, () => setDesvios(null));
  }, [versao]);
  const abertos = (desvios?.desvios ?? []).filter((d) => d.aberto).length;
  const abas = [
    { aba: "principal", rotulo: "Coletas" },
    { aba: "desvios", rotulo: "Desvios", contador: abertos || undefined },
    ...(dados?.pode_lancar ? [{ aba: "laudo", rotulo: "Laudo" }] : []),
  ];
  const [aba, irPara] = useAba(abas);
  return (
    <section>
      <CabecalhoDaPagina
        icone="agua"
        cor="agua"
        titulo="Água do processo"
        descricao={
          <>
            Anéis de água estéril do Manifold e das linhas de carregamento das Câmaras 4, 5 e 6.
          </>
        }
      />
      <AbasDaPagina titulo="Água do processo" abas={abas} aba={aba} irPara={irPara} />
      {aba === "principal" && (
        <>
          {erro && (
            <div className="cartao" role="alert">
              <p className="mensagem-erro">{erro}</p>
            </div>
          )}
          {!dados && !erro && <p className="carregando">Carregando...</p>}
          {dados?.pode_coletar && <NovaColeta coletas={dados.coletas} aoGravar={mudou} />}
          {dados?.pode_coletar && <ColetadoHoje coletas={dados.coletas} hoje={hojeSP()} />}
          {dados && (
            <div className="cartao" aria-label="Coletas da água do processo">
              <h2>
                Coletas dos últimos 30 dias <span className="contador">{dados.coletas.length}</span>
              </h2>
              {dados.coletas.length === 0 ? (
                <p className="texto-secundario">Nenhuma coleta registrada.</p>
              ) : (
                <div className="tabela-rolagem">
                  <table className="tabela">
                    <thead>
                      <tr>
                        <th scope="col">Coleta</th>
                        {PONTOS.map((p) => (
                          <th key={p.chave} scope="col">
                            {p.nome}
                            <br />
                            <span className="texto-secundario">C.T. / B.L.</span>
                          </th>
                        ))}
                        <th scope="col">Observação</th>
                        <th scope="col">Quem</th>
                        <th scope="col">Situação</th>
                        {dados.pode_lancar && <th scope="col">Ações</th>}
                      </tr>
                    </thead>
                    <tbody>
                      {dados.coletas.map((c) => (
                        <LinhaDaColeta key={`${c.id}-${versao}`} coleta={c} pode={dados.pode_lancar} aoMudar={mudou} aoExcluir={() => void carregar()} />
                      ))}
                    </tbody>
                  </table>
                </div>
              )}
            </div>
          )}
        </>
      )}
      {aba === "desvios" && <Desvios dados={desvios} aoMudar={setDesvios} />}
      {aba === "laudo" && dados?.pode_lancar && <LaudoEsterilizacao versao={versao} config={LAUDO} />}
    </section>
  );
}

/** S14: as coletas de hoje embaixo do formulário (mesmo cartão do "Recebido hoje"); vem da lista que a página já carregou, sem rota nova. */
export function ColetadoHoje({ coletas, hoje }: { coletas: Coleta[]; hoje: string }) {
  const deHoje = coletas.filter((c) => c.dia === hoje);
  return (
    <CartaoDeHoje
      titulo="Coletado hoje"
      vazio="Nada coletado hoje ainda."
      linhas={deHoje}
      chave={(c) => c.id}
      colunas={[
        { titulo: "Hora", celula: (c) => c.hora },
        { titulo: "Pontos", celula: (c) => PONTOS.filter((p) => c.pontos[p.chave].coletado).map((p) => p.nome).join(", ") || "—" },
        { titulo: "Quem", celula: (c) => c.quem },
        { titulo: "Situação", celula: (c) => <span className={classeDaSituacao(c.situacao)}>{c.situacao}</span> },
      ]}
    />
  );
}

/** Os pontos que já foram coletados naquele dia (em coletas anteriores): na nova coleta do mesmo dia (P23) eles vêm riscados e
 * desmarcados, e a linha nova do laudo fica só com o que falta. */
export function jaColetadosNoDia(coletas: Coleta[], dia: string): Ponto[] {
  return PONTOS.filter((p) => coletas.some((c) => c.dia === dia && c.pontos[p.chave].coletado)).map((p) => p.chave);
}

function NovaColeta({ coletas, aoGravar }: { coletas: Coleta[]; aoGravar: (d: AguaDoProcesso) => void }) {
  const [dia, setDia] = useState(hojeSP());
  const [hora, setHora] = useState(agoraSP());
  const jaColetados = jaColetadosNoDia(coletas, dia);
  const chaveDosJa = jaColetados.join(",");
  const [pontos, setPontos] = useState<Ponto[]>(() => PONTOS.map((p) => p.chave).filter((c) => !jaColetados.includes(c)));
  useEffect(() => {
    setPontos(PONTOS.map((p) => p.chave).filter((c) => !chaveDosJa.split(",").includes(c)));
  }, [chaveDosJa]);
  const [observacao, setObservacao] = useState("");
  const [erro, setErro] = useState("");
  const [enviando, setEnviando] = useState(false);

  async function gravar(evento: FormEvent) {
    evento.preventDefault();
    setEnviando(true);
    setErro("");
    try {
      aoGravar(await enviarJson<AguaDoProcesso>("/aguas/processo", { dia, hora, pontos, observacao }));
      setObservacao("");
    } catch (e) {
      setErro(mensagem(e, "Não foi possível registrar a coleta."));
    } finally {
      setEnviando(false);
    }
  }

  return (
    <form className="cartao" onSubmit={gravar} aria-label="Nova coleta da água do processo">
      <h2>Nova coleta</h2>
      <div className="linha-formulario">
        <label className="campo campo-hora">
          Data
          <CampoData max={hojeSP()} value={dia} onChange={(e) => setDia(e.target.value)} />
        </label>
        <label className="campo campo-hora">
          Hora
          <CampoHora value={hora} onChange={(e) => setHora(e.target.value)} />
        </label>
      </div>
      <p className="texto-secundario">
        Pontos coletados (desmarque o que não foi coletado).
        {jaColetados.length > 0 && ' Os marcados com "feito" já foram coletados neste dia e saem sem marca na linha nova do laudo.'}
      </p>
      <div className="botoes-tipo" role="group" aria-label="Pontos coletados">
        {PONTOS.map((p) => (
          <button
            key={p.chave}
            type="button"
            className="botao-secundario botao-tipo"
            aria-pressed={pontos.includes(p.chave)}
            title={jaColetados.includes(p.chave) ? "Já coletado neste dia" : undefined}
            onClick={() => setPontos((a) => (a.includes(p.chave) ? a.filter((x) => x !== p.chave) : [...a, p.chave]))}
          >
            {p.nome}
            {jaColetados.includes(p.chave) && <span className="ponto-feito-selo">· feito</span>}
          </button>
        ))}
      </div>
      <label className="campo">
        Observação (opcional)
        <input maxLength={60} placeholder="Ex.: Esterilizando" value={observacao} onChange={(e) => setObservacao(e.target.value)} />
      </label>
      {erro && (
        <p className="mensagem-erro" role="alert">
          {erro}
        </p>
      )}
      <button type="submit" className="botao botao-principal" disabled={enviando || pontos.length === 0}>
        Salvar
      </button>
    </form>
  );
}

/** `lancar`: o Editar traz também o C.T. e o B.L. (a leitura), só na página Leituras (27/10); na página da água do
 * processo, o Editar corrige só a coleta. */
function LinhaDaColeta({ coleta, pode, lancar = false, aoMudar, aoExcluir }: { coleta: Coleta; pode: boolean; lancar?: boolean; aoMudar: (d: AguaDoProcesso) => void; aoExcluir: () => void }) {
  const [modo, setModo] = useState<"editar" | "excluir" | null>(null);
  const [dia, setDia] = useState(coleta.dia);
  const [hora, setHora] = useState(coleta.hora);
  const [pontos, setPontos] = useState<Ponto[]>(PONTOS.filter((p) => coleta.pontos[p.chave].coletado).map((p) => p.chave));
  const [observacao, setObservacao] = useState(coleta.observacao ?? "");
  const [ct, setCt] = useState<Record<string, string>>(Object.fromEntries(PONTOS.map((p) => [p.chave, coleta.pontos[p.chave].ct ?? ""])));
  const [bl, setBl] = useState<Record<string, string>>(Object.fromEntries(PONTOS.map((p) => [p.chave, coleta.pontos[p.chave].bl ?? ""])));
  const [erro, setErro] = useState("");
  const quando = `${dm(coleta.dia)} ${coleta.hora}`;

  async function salvar() {
    setErro("");
    try {
      const corrigida = await enviarJson<AguaDoProcesso>(`/aguas/processo/${coleta.id}`, { dia, hora, pontos, observacao }, "PUT");
      if (!lancar) {
        aoMudar(corrigida);
        setModo(null);
        return;
      }
      const so = (v: Record<string, string>) => Object.fromEntries(pontos.map((p) => [p, v[p] ?? ""]));
      aoMudar(await enviarJson<AguaDoProcesso>(`/aguas/processo/${coleta.id}/resultados`, { ct: so(ct), bl: so(bl) }, "PUT"));
      setModo(null);
    } catch (e) {
      setErro(mensagem(e, "Não foi possível salvar."));
    }
  }

  function menorQue1(tipo: "ct" | "bl") {
    const todos = Object.fromEntries(pontos.map((p) => [p, "<1"]));
    if (tipo === "ct") setCt({ ...ct, ...todos });
    else setBl({ ...bl, ...todos });
  }

  const colunas = PONTOS.length + (pode ? 5 : 4);
  return (
    <>
      <tr>
        <th scope="row">{quando}</th>
        {PONTOS.map((p) => {
          const l = coleta.pontos[p.chave];
          return <td key={p.chave}>{l.coletado ? `${l.ct ?? "…"} / ${l.bl ?? "…"}` : "-"}</td>;
        })}
        <td>{coleta.observacao ?? ""}</td>
        <td>{coleta.quem}</td>
        <td>
          <span className={classeDaSituacao(coleta.situacao)}>{coleta.situacao}</span>
        </td>
        {pode && (
          <td className="acoes-celula">
            <button type="button" className="link-botao" aria-label={`Editar a coleta de ${quando}`} onClick={() => setModo("editar")}>
              Editar
            </button>
            <button type="button" className="link-botao" aria-label={`Excluir a coleta de ${quando}`} onClick={() => setModo("excluir")}>
              Excluir
            </button>
          </td>
        )}
      </tr>
      {modo && (
        <tr>
          <td colSpan={colunas}>
            <div className="corrigir-horario" role="group" aria-label={modo === "editar" ? `Editar a coleta de ${quando}` : `Excluir a coleta de ${quando}`}>
              {modo === "editar" ? (
                <>
                  <div className="linha-formulario">
                    <label className="campo campo-hora">
                      Data
                      <CampoData max={hojeSP()} value={dia} onChange={(e) => setDia(e.target.value)} />
                    </label>
                    <label className="campo campo-hora">
                      Hora
                      <CampoHora value={hora} onChange={(e) => setHora(e.target.value)} />
                    </label>
                    <label className="campo">
                      Observação
                      <input maxLength={60} value={observacao} onChange={(e) => setObservacao(e.target.value)} />
                    </label>
                  </div>
                  <div className="botoes-tipo" role="group" aria-label="Pontos coletados">
                    {PONTOS.map((p) => (
                      <button
                        key={p.chave}
                        type="button"
                        className="botao-secundario botao-tipo"
                        aria-pressed={pontos.includes(p.chave)}
                        onClick={() => setPontos((a) => (a.includes(p.chave) ? a.filter((x) => x !== p.chave) : [...a, p.chave]))}
                      >
                        {p.nome}
                      </button>
                    ))}
                  </div>
                  {lancar && (
                    <p className="texto-secundario">C.T. em 48 h, B.L. em 120 h. Apague o número para tirar um resultado.</p>
                  )}
                  {lancar && PONTOS.filter((p) => pontos.includes(p.chave)).map((p) => (
                    <div key={p.chave} className="linha-formulario">
                      <label className="campo campo-hora">
                        {p.nome} C.T.
                        <input maxLength={10} data-col="ct" onKeyDown={(e) => enterProximaLinha(e)} value={ct[p.chave]} onChange={(e) => setCt({ ...ct, [p.chave]: e.target.value })} />
                      </label>
                      <label className="campo campo-hora">
                        {p.nome} B.L.
                        <input maxLength={10} data-col="bl" onKeyDown={(e) => enterProximaLinha(e)} value={bl[p.chave]} onChange={(e) => setBl({ ...bl, [p.chave]: e.target.value })} />
                      </label>
                    </div>
                  ))}
                  {lancar && (
                  <div className="botoes-lado">
                    <button type="button" className="botao botao-simples" onClick={() => menorQue1("ct")}>
                      C.T. &lt;1 em todos
                    </button>
                    <button type="button" className="botao botao-simples" onClick={() => menorQue1("bl")}>
                      B.L. &lt;1 em todos
                    </button>
                  </div>
                  )}
                </>
              ) : (
                <ConfirmarExclusao tipo="coletas_agua_processo" id={coleta.id} oQue={`a coleta de ${quando}`} aoExcluir={aoExcluir} aoCancelar={() => setModo(null)} />
              )}
              {erro && (
                <p className="mensagem-erro" role="alert">
                  {erro}
                </p>
              )}
              {modo === "editar" && (
                <div className="botoes-lado">
                  <button type="button" className="botao botao-principal" disabled={pontos.length === 0} onClick={() => void salvar()}>
                    Salvar
                  </button>
                  <button type="button" className="botao botao-simples" onClick={() => setModo(null)}>
                    Cancelar
                  </button>
                </div>
              )}
            </div>
          </td>
        </tr>
      )}
    </>
  );
}

/** Os desvios da água do processo: a coleta com crescimento, com a data e os pontos que cresceram (081). */
function Desvios({ dados, aoMudar }: { dados: DesviosDaAgua | null; aoMudar: (d: DesviosDaAgua) => void }) {
  if (!dados) return <p className="carregando">Carregando...</p>;
  const abertos = dados.desvios.filter((d) => d.aberto);
  return (
    <div className="cartao" aria-label="Desvios da água do processo">
      <h2>
        Desvios abertos <span className="contador">{abertos.length}</span>
      </h2>
      <p className="texto-secundario">Coleta com crescimento: C.T. ou B.L. com número (o &lt;1 não conta). Clique para ver os pontos e encerrar.</p>
      {dados.desvios.length === 0 && <p className="texto-secundario">Nenhum desvio no último ano.</p>}
      {dados.desvios.map((d) => (
        <CartaoDoDesvio key={d.coleta_id} desvio={d} pode={dados.pode_encerrar} aoMudar={aoMudar} />
      ))}
    </div>
  );
}

function CartaoDoDesvio({ desvio: d, pode, aoMudar }: { desvio: DesvioDaAgua; pode: boolean; aoMudar: (d: DesviosDaAgua) => void }) {
  const [nota, setNota] = useState("");
  const [erro, setErro] = useState("");
  const quando = `${dm(d.dia)} ${d.hora}`;
  async function encerrar() {
    setErro("");
    try {
      aoMudar(await enviarJson<DesviosDaAgua>(`/aguas/processo/${d.coleta_id}/encerrar-desvio`, { nota }));
    } catch (e) {
      setErro(mensagem(e, "Não foi possível encerrar."));
    }
  }
  return (
    <details className="coleta-agua" open={d.aberto}>
      <summary>
        <strong>Coleta de {quando}</strong> · {d.pontos.map((p) => p.ponto).join(", ")}{" "}
        <span className={d.aberto ? "etiqueta etiqueta-nao-ok" : "etiqueta etiqueta-ok"}>{d.aberto ? "Aberto" : "Encerrado"}</span>
      </summary>
      <div className="tabela-rolagem">
        <table className="tabela">
          <thead>
            <tr>
              <th scope="col">Ponto</th>
              <th scope="col">C.T. 48h</th>
              <th scope="col">B.L. 120h</th>
            </tr>
          </thead>
          <tbody>
            {d.pontos.map((p) => (
              <tr key={p.ponto}>
                <th scope="row">{p.ponto}</th>
                <td>{p.ct ?? "…"}</td>
                <td>{p.bl ?? "…"}</td>
              </tr>
            ))}
          </tbody>
        </table>
      </div>
      <p className="texto-secundario">Coletado por {d.quem}.</p>
      {!d.aberto && (
        <p className="texto-secundario">
          Encerrado em {d.encerrado_em} por {d.encerrado_por}: {d.nota}
        </p>
      )}
      {d.aberto && pode && (
        <div className="corrigir-horario" role="group" aria-label={`Encerrar o desvio de ${quando}`}>
          <label className="campo">
            O que foi feito (a ação do desvio)
            <input maxLength={300} value={nota} onChange={(e) => setNota(e.target.value)} />
          </label>
          {erro && (
            <p className="mensagem-erro" role="alert">
              {erro}
            </p>
          )}
          <button type="button" className="botao botao-principal" disabled={nota.trim().length < 3} onClick={() => void encerrar()}>
            Encerrar o desvio
          </button>
        </div>
      )}
    </details>
  );
}
